"""Human-reviewed student support. Predictions and local observations are separate evidence."""
from datetime import date, timedelta
from hashlib import sha256
import json

from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .forms import feature_label
from .models import Attendance, Intervention, Performance, RiskEvent, Student
from .monitor_views import staff_only
from .views import visible_students


def suggestions(student, event):
    options = []

    def add(kind, title, reason, action, days, weight=0):
        options.append(dict(kind=kind, title=title, reason=reason, action=action, days=days, weight=weight))

    if student.need_counselling == "yes":
        add("counselling", "Counselling check-in", "Student profile · Counselling requested.",
            "Ask about a preferred time and offer a private meeting with the counselling team.", 2, 4)
    if event:
        prefix = f"s{event.semester}_"
        x = event.inputs

        def evidence(keys):
            key = max(keys, key=event.effects.get)
            effect = event.effects[key]
            if effect <= .0005:
                return "", 0
            return f" {feature_label(key)} contributed +{effect:.3f} SHAP log-odds.", effect

        passed, enrolled = x[prefix+"approved"], x[prefix+"enrolled"]
        if passed < enrolled or (enrolled and x[prefix+"grade"] < 12):
            note, weight = evidence([prefix+"approved", prefix+"grade"])
            add("academic", "Academic recovery plan",
                f"Semester {event.semester} · {passed} of {enrolled} units passed, mean grade {x[prefix+'grade']:g}/20."+note,
                "Review outstanding units together. Pick one priority unit, agree on a study plan and check the next assessment.", 7, weight)
        if x[prefix+"without_evaluations"]:
            add("assessments", "Review missing evaluations",
                f"Semester {event.semester} · {x[prefix+'without_evaluations']} units without evaluation.",
                "Check whether assessments are missing or pending. Discuss available assessment dates with the course team.", 3, .5)
        if x["debtor"] or not x["fees_current"]:
            note, weight = evidence(["fees_current", "debtor"])
            add("funding", "Financial assistance referral",
                "Enrollment record · Outstanding debt or tuition was not current at enrollment."+note,
                "Verify the current situation privately. If the student wants support, offer a financial aid appointment.", 3, weight)
        if event.checks and (event.checks["unusual"] or event.checks["disagreement"]):
            add("verify", "Verify screening inputs", "Model check · Unfamiliar inputs or disagreement across refits.",
                "Compare the submitted semester data with the academic record and discuss the context before acting.", 2, 5)
    # Attendance.date and Performance.test_date use the server calendar (date.today).
    day = date.today()
    attendance = list(Attendance.objects.filter(student=student, date__lte=day)
                      .order_by("-date", "-pk").values_list("status", flat=True)[:10])
    missed = attendance.count("Absent")
    if missed >= 2:
        add("attendance", "Attendance check-in",
            f"Attendance register · {missed} absences in the last {len(attendance)} entries.",
            "Check the register, ask about barriers to attending and agree on a catch-up plan.", 3, .7)
    recent = list(Performance.objects.filter(student=student, test_date__lte=day)
                  .order_by("-test_date", "-pk")[:5])
    if recent:
        weakest = min(recent, key=lambda item: item.percentage)
        if weakest.percentage < 60:
            add("subject", f"{weakest.subject} tutoring",
                f"Course record · {weakest.test_name} on {weakest.test_date}, {weakest.percentage:g}% in {weakest.subject}.",
                f"Review missed questions in {weakest.subject}, arrange a tutoring session and agree on a practice check.", 7, .6)
    add("checkin", "Mentor check-in",
        ("Saved score crossed the review cutoff." if event and event.score >= event.cutoff else "Routine student support."),
        "Ask the student about priorities, agree on one next step and review progress together.", 7 if event and event.score>=event.cutoff else 14)
    for item in options:
        item["evidence"] = sha256(json.dumps([event.pk if event else None, item],sort_keys=True).encode()).hexdigest()
    return sorted(options,key=lambda item:-item["weight"])


def editable(user, plan):
    return user.pk == plan.owner_id or user.is_superuser or user.is_admin_user


def serialize(plan, user, current):
    before = plan.baseline
    after = plan.followup if plan.closed_at else current
    delta = None
    if (before and after and plan.started_at and after.recorded_at > plan.started_at
            and before.version == after.version and before.semester == after.semester):
        delta = round(100*(after.score-before.score),2)
    return dict(id=plan.pk, student=plan.student_id, student_name=plan.student.name, title=plan.title,
                kind=plan.kind, reason=plan.reason, action=plan.action, status=plan.status,
                owner=plan.owner.username if plan.owner else "Unassigned", editable=editable(user,plan),
                revision=plan.revision, due=plan.due, overdue=not plan.closed_at and plan.due<timezone.localdate(),
                outcome=plan.get_outcome_display(), notes=plan.notes, created=plan.created_at,
                started=plan.started_at, closed=plan.closed_at, delta=delta,
                before=round(before.score*100,2) if before else None,
                after=round(after.score*100,2) if delta is not None else None)


def invalid(message, status=400):
    return JsonResponse({"error":message},status=status)


def change(request, student, event):
    data = request.POST
    op = data.get("op")
    today = timezone.localdate()
    if op in ("create","reschedule"):
        try:
            due = date.fromisoformat(data.get("due",""))
        except ValueError:
            return invalid("Choose a follow-up date.")
        if not today <= due <= today+timedelta(days=365):
            return invalid("Schedule the follow-up within the next year.")
    if op == "create":
        suggestion = next((row for row in suggestions(student,event) if row["kind"]==data.get("kind")),None)
        if not suggestion or data.get("evidence") != suggestion["evidence"]:
            return invalid("Student evidence changed. Refresh suggestions.",409)
        action = data.get("action","").strip()
        if not 1 <= len(action) <= 600:
            return invalid("Enter an action of up to 600 characters.")
        try:
            with transaction.atomic():
                plan = Intervention.objects.create(student=student, owner=request.user, baseline=event,
                    kind=suggestion["kind"], title=suggestion["title"], reason=suggestion["reason"],
                    action=action, due=due)
        except IntegrityError:
            return invalid("An open plan already exists for this support type.",409)
    else:
        raw = data.get("id","")
        if not raw.isascii() or not raw.isdecimal() or len(raw)>18:
            return invalid("Choose a plan.")
        plan = Intervention.objects.select_for_update().filter(student=student,pk=raw).first()
        if not plan or not editable(request.user, plan):
            return invalid("Only the assigned mentor or an administrator can update this plan.",403)
        if plan.closed_at or str(plan.revision) != data.get("revision"):
            return invalid("This plan changed or closed. Refresh the list.",409)
        if op=="start" and plan.status=="planned":
            plan.status="active"
            plan.started_at=timezone.now()
            plan.baseline=event
        elif op=="reschedule":
            plan.due=due
        elif op=="cancel" or (op=="complete" and plan.status=="active"):
            notes=data.get("notes","").strip()
            if not 1<=len(notes)<=600:
                return invalid("Write a short review or cancellation reason.")
            if op=="complete":
                outcome=data.get("outcome","")
                if outcome not in ("improved","unchanged","declined","unknown"):
                    return invalid("Choose the observed result.")
                plan.outcome=outcome
                plan.followup=event
            plan.notes=notes
            plan.status="completed" if op=="complete" else "cancelled"
            plan.closed_at=timezone.now()
        else:
            return invalid("This action is unavailable.")
        plan.revision+=1
        plan.save()
    return JsonResponse({"saved":True,"id":plan.pk})


@staff_only
@require_http_methods(["GET","POST"])
@transaction.atomic
def interventions(request):
    data = request.POST if request.method=="POST" else request.GET
    key = data.get("student","")
    if not key.isascii() or not key.isdecimal() or len(key)>18:
        return invalid("Choose a student.")
    students=visible_students(request.user)
    if request.method=="POST":
        students=students.select_for_update()
    student=students.filter(pk=key).first()
    if not student:
        return invalid("Student unavailable.",404)
    event=RiskEvent.objects.filter(snapshot_id=key).order_by("-pk").first()
    if request.method=="POST":
        return change(request,student,event)
    plans=Intervention.objects.filter(student__in=students).select_related("owner","student","baseline","followup").order_by("due","-pk")
    queue=plans.filter(closed_at__isnull=True)
    if data.get("scope")=="student":
        queue=queue.filter(student=student)
    today=timezone.localdate()
    rows=list(queue.values("pk","student_id","student__name","due","title","owner__username","status"))
    return JsonResponse(dict(student=student.name, today=today, max_date=today+timedelta(days=365),
        screening=dict(score=round(event.score*100,2),semester=event.semester,
                       flagged=event.score>=event.cutoff) if event else None,
        queue=rows, suggestions=suggestions(student,event),
        plans=[serialize(plan,request.user,event) for plan in plans.filter(student=student)]))
