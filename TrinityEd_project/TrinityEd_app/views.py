import json
import requests

from django.shortcuts import render, redirect
from django.conf import settings


from django.utils import timezone

import logging
from django.shortcuts import get_object_or_404, redirect, render
from django.contrib.auth.decorators import login_required
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.contrib.auth import get_user_model
from django.db.models import Avg
from datetime import timedelta
from django.http import JsonResponse
from django.contrib import messages
from accounts.models import MentorApplication, User
from django.http import HttpResponseForbidden
from TrinityEd_app.utils.ml_models import assess, load_model
from TrinityEd_app.models import Fee, Alert, CounsellingSession, Progress, Student, Attendance, Performance
from TrinityEd_app.forms import ScreeningForm, StudentForm

logger = logging.getLogger(__name__)
User = get_user_model()



def staff_access(user):
    return user.is_mentor or user.is_admin_user or user.is_superuser


def visible_students(user):
    students = Student.objects.select_related("user", "academic_snapshot")
    if user.is_admin_user:
        return students
    if user.is_mentor:
        return students.filter(mentor=user)
    return students.filter(user=user) if user.is_student else students.none()


@login_required
@xframe_options_sameorigin
def fee_status(request):
    fees = Fee.objects.filter(student__in=visible_students(request.user)).select_related("student")
    today = timezone.localdate()
    rows = []
    by_due_month = {}
    for fee in fees.order_by("due_date"):
        rows.append({"name": fee.student.name, "total_fee": fee.total_fee, "paid": fee.paid,
                     "pending": max(0, fee.total_fee - fee.paid), "due_date": fee.due_date})
        month = fee.due_date.strftime("%Y-%m") if fee.due_date else "No due date"
        by_due_month[month] = by_due_month.get(month, 0) + float(fee.paid)
    return render(request, "feestatus.html", {
        "students": rows, "today": today,
        "total_collected": sum(row["paid"] for row in rows),
        "total_pending": sum(row["pending"] for row in rows),
        "due_soon": sum(1 for row in rows if row["pending"] and row["due_date"]
                        and today <= row["due_date"] <= today + timedelta(days=7)),
        "months": json.dumps(list(by_due_month)),
        "fee_collected": json.dumps(list(by_due_month.values())),
    })


# ------------------- Student Management -------------------
@login_required
def add_student(request):
    logged_in_students = User.objects.filter(last_login__isnull=False, role='student')
    existing_student_ids = Student.objects.values_list('user_id', flat=True)
    eligible_users = logged_in_students.exclude(id__in=existing_student_ids)

    if request.method == "POST":
        form = StudentForm(request.POST)
        if form.is_valid():
            student = form.save()
            logger.info(f"New student added: {student.name}")
            return redirect('student_list')
    else:
        form = StudentForm()
        form.fields['user'].queryset = eligible_users

    context = {"form": form}
    logger.debug(f"Add student context: {context}")
    return render(request, "add_student.html", context)

@login_required
@xframe_options_sameorigin
def student_list(request):
    students = visible_students(request.user)
    context = {"students": students}
    logger.debug(f"Student list context: {context}")
    return render(request, "student_list.html", context)

@login_required
def learner_detail(request, pk):
    learner = get_object_or_404(User, pk=pk)
    context = {"learner": learner}
    logger.debug(f"Learner detail context for pk {pk}: {context}")
    return render(request, "learner_detail.html", context)

# ------------------- Dashboards -------------------
def home(request):
    return render(request, 'home.html')

@login_required
@xframe_options_sameorigin
def mentor_dashboard(request, student_id=None):
    if not staff_access(request.user):
        return HttpResponseForbidden()
    students = visible_students(request.user).order_by("pk")
    student = None
    if student_id is not None:
        students = students.filter(pk=student_id)
        student = get_object_or_404(students)

    model = load_model()
    risk_data = [assess(item, model) for item in students]
    total_students = len(risk_data)
    at_risk = sum(row["flagged"] for row in risk_data)
    alerts = Alert.objects.filter(student__in=students).order_by("-timestamp")
    alerts_sent = alerts.count()

    attendance_records = list(
        Attendance.objects.filter(student__in=students).values("date")
        .annotate(average=Avg("percentage")).order_by("-date")[:12]
    )[::-1]
    attendance_labels = [a["date"].strftime("%b %d") for a in attendance_records]
    attendance_data = [round(a["average"], 2) for a in attendance_records]

    subjects = Performance.objects.filter(student__in=students).order_by().values_list("subject", flat=True).distinct()
    performance_subjects = list(subjects)
    performance_data = [
        float(Performance.objects.filter(student__in=students, subject=sub).aggregate(avg=Avg("percentage"))["avg"] or 0)
        for sub in performance_subjects
    ] if subjects else [0] * len(performance_subjects)

    distribution = {key: 0 for key in ("Very_High", "High", "Medium", "Low", "Very_Low")}
    for row in risk_data:
        if row["risk_score"] is not None:
            distribution[row["risk_level"].replace(" ", "_")] += 1
    summary = ("UCI 697 semester screening. Scores require local validation. "
               "Missing academic snapshots are excluded." if model else "Risk model unavailable.")
    insights = {
        "executive_summary": summary,
        "key_findings": [f"{sum(distribution.values())} of {total_students} assessed. "
                         f"{at_risk} flagged for review."],
        "risk_distribution": distribution,
        "student_insights": [
            {**row, "analysis": row["primary_risk_factors"]}
            for row in risk_data if row["flagged"]
        ],
    }
    thresholds = {f"Semester {term} review threshold": f"{item['threshold']:.0%}"
                  for term, item in (model or {}).items()}
    latest = model["2"] if model else {}
    labels = [key.replace("_", " ").title() for key in latest.get("features", [])]
    importance = latest.get("importance", [])
    context = {
        "student": student,
        "screening_form": ScreeningForm(),
        "pending_count": MentorApplication.objects.filter(status="pending").count() if request.user.is_admin_user else 0,
        "unassigned_count": Student.objects.filter(mentor=None).count() if request.user.is_admin_user else 0,
        "assessed_count": sum(distribution.values()),
        "total_students": total_students,
        "at_risk": at_risk,
        "alerts_sent": alerts_sent,
        "attendance_labels": json.dumps(attendance_labels),
        "attendance_data": json.dumps(attendance_data),
        "performance_subjects": json.dumps(performance_subjects),
        "performance_data": json.dumps(performance_data),
        "risk_data": risk_data,
        "insights": insights,
        "risk_labels": json.dumps([level.replace("_", " ") for level in distribution]),
        "risk_counts": json.dumps(list(distribution.values())),
        "alerts": alerts[:5],
        "model_metrics": {
            f"UCI semester {term}": {**item["metrics"], "f1_score": item["metrics"]["f1"]}
            for term, item in (model or {}).items() if "metrics" in item
        },
        "feature_importance_labels": json.dumps(labels),
        "feature_importance_data": json.dumps(importance),
        "risk_calc_summary": {"Model": summary, **thresholds},
    }
    return render(request, "mentor_dashboard.html", context)

# Helper methods
# ------------------- Attendance -------------------
@login_required
@xframe_options_sameorigin
def attendance_view(request):
    students = visible_students(request.user)
    total_students = students.count()
    avg_attendance = students.aggregate(avg=Avg("attendance_percentage"))["avg"] or 0
    model = load_model()
    student_attendance = []
    class_attendance = {}
    for student in students:
        percent = student.attendance_percentage
        group = f"Year {student.year}"
        student_attendance.append({
            "name": student.name, "class_name": group, "attendance": percent,
            "status": "At Risk" if percent < 70 else "Average" if percent < 80 else "Good",
        })
        class_attendance.setdefault(group, []).append(percent)
    chart_labels = sorted(class_attendance)
    chart_data = [sum(class_attendance[k]) / len(class_attendance[k]) for k in chart_labels]

    context = {
        'total_students': total_students,
        'avg_attendance': round(avg_attendance, 2),
        'at_risk_students': sum(assess(item, model)["flagged"] for item in students),
        'student_attendance': student_attendance,
        'class_names': chart_labels,
        'chart_labels': json.dumps(chart_labels),
        'chart_data': json.dumps(chart_data),
    }
    logger.debug(f"Attendance view context: {context}")
    return render(request, 'attendance.html', context)

# ------------------- Performance -------------------
@login_required
@xframe_options_sameorigin
def performance_view(request):
    students = visible_students(request.user)
    total_students = students.count()
    top_student = max(students, key=lambda item: item.average_score, default=None)
    top_student_name = top_student.name if top_student else "N/A"
    scores = [item.average_score * 10 for item in students]
    avg_score = sum(scores) / total_students if total_students else 0
    top_score = highest_score = max(scores, default=0)
    lowest_score = min(scores, default=0)
    needs_improvement = needs_improvement_count = sum(x < 70 for x in scores)
    needs_improvement_percent = round(100 * needs_improvement / total_students, 2) if total_students else 0
    good_count = sum(x >= 80 for x in scores)
    average_count = total_students - good_count - needs_improvement
    groups = {}
    for student in students:
        groups.setdefault(f"Year {student.year}", []).append(student.average_score * 10)
    chart_labels = sorted(groups)
    chart_data = [round(sum(groups[k]) / len(groups[k]), 2) for k in chart_labels]

    context = {
        'total_students': total_students,
        'avg_score': round(avg_score, 2),
        'top_student': top_student_name,
        'top_score': round(top_score, 2),
        'needs_improvement': needs_improvement,
        'needs_improvement_percent': needs_improvement_percent,
        'highest_score': highest_score,
        'lowest_score': lowest_score,
        'chart_labels': json.dumps(chart_labels),
        'chart_data': json.dumps(chart_data),
        'pie_data': json.dumps([good_count, average_count, needs_improvement_count]),
    }
    logger.debug(f"Performance view context: {context}")
    return render(request, 'performance.html', context)

# ------------------- Alerts -------------------
@login_required
@xframe_options_sameorigin
def alerts_view(request):
    if not staff_access(request.user):
        return HttpResponseForbidden()
    alerts_list = Alert.objects.filter(is_read=False, student__in=visible_students(request.user)).order_by('-timestamp')
    context = {"alerts": alerts_list}
    logger.debug(f"Alerts view context: {context}")
    return render(request, "alerts.html", context)

@login_required
def mark_alert_read(request):
    if not staff_access(request.user):
        return HttpResponseForbidden()
    if request.method != "POST":
        return JsonResponse({"status": "error"}, status=405)
    try:
        data = json.loads(request.body)
        ids = data.get("ids", [data.get("id")])
        if not isinstance(ids, list) or not all(type(i) is int and 0 < i < 2**63 for i in ids):
            raise ValueError
    except (ValueError, AttributeError):
        return JsonResponse({"status": "error"}, status=400)
    updated = Alert.objects.filter(pk__in=ids, is_read=False, student__in=visible_students(request.user)).update(is_read=True)
    return JsonResponse({"status": "success", "updated": updated})


# ------------------- Student Dashboard -------------------
@login_required
@xframe_options_sameorigin
def student(request, student_id):
    try:
        student_obj = Student.objects.select_related('user', 'mentor').get(id=student_id)
    except Student.DoesNotExist:
        messages.error(request, f"Student with ID {student_id} not found.")
        logger.warning(f"Student {student_id} not found")
        return redirect('student_list')

    if not visible_students(request.user).filter(pk=student_obj.pk).exists():
        return HttpResponseForbidden()
    gpa = float(student_obj.average_score or 0)
    gpa_out_of_10 = min(round(gpa, 2), 10.0) if gpa else 0.0
    attendance_rate = float(student_obj.attendance_percentage or 0)
    credits_earned = student_obj.credits_earned or 0
    total_credits = student_obj.total_credits or 0
    incidents = student_obj.incidents_count or 0
    notifications = Alert.objects.filter(student=student_obj).order_by('-timestamp')[:5]
    name = student_obj.name.strip() or (student_obj.user.username if student_obj.user else "Student")
    attendance = Attendance.objects.filter(student=student_obj).order_by("-date", "-pk")[:12]
    performances = student_obj.performances.order_by("-test_date", "-pk")[:12]
    sessions = student_obj.sessions.filter(status__in=("pending", "confirmed")).order_by("scheduled_time")
    activity = {
        "attendance": [
            {"date": item.date.isoformat(), "value": item.percentage, "label": item.status}
            for item in reversed(list(attendance))
        ],
        "scores": [
            {"date": item.test_date.isoformat(), "value": item.percentage,
             "label": f"{item.subject} · {item.test_name}"}
            for item in reversed(list(performances))
        ],
        "sessions": [
            {"date": item.scheduled_time.isoformat(), "label": item.get_status_display()}
            for item in sessions
        ],
    }
    context = {
        "student_name": name,
        "assigned_mentor": student_obj.mentor if student_obj.mentor and student_obj.mentor.is_active and student_obj.mentor.is_mentor else None,
        "first_name": name.split()[0],
        "initials": "".join(part[0].upper() for part in name.split()[:2]),
        "own_dashboard": student_obj.user_id == request.user.pk,
        "has_login": bool(student_obj.user_id),
        "student_year": student_obj.year,
        "student_course": "" if student_obj.course == "Default Course" else student_obj.course,
        "enrollment_no": student_obj.enrollment_no,
        "activity": activity,
        "student_id": student_obj.id,
        "grade": student_obj.grade or "",
        "email": student_obj.user.email if student_obj.user else "",
        "phone": student_obj.phone or ((student_obj.user.phone_number or "") if student_obj.user else ""),
        "dropout_risk": assess(student_obj, load_model())["risk_level"],
        "gpa": gpa_out_of_10,
        "attendance_rate": attendance_rate,
        "credits_earned": credits_earned,
        "total_credits": total_credits,
        "incidents": incidents,
        "notifications": notifications,
        "need_counselling": student_obj.need_counselling,
        "area_of_interest": student_obj.area_of_interest or "",
    }
    return render(request, "student.html", context)

# ------------------- Progress -------------------
@login_required
@xframe_options_sameorigin
def progress(request, student_id=None):
    student = get_object_or_404(Student, id=student_id) if student_id else Student.objects.filter(user=request.user).first()
    if not student:
        messages.error(request, "No student data found.")
        logger.warning("No student data found for progress view")
        return redirect('home')

    progress = Progress(student=student)

    performances = Performance.objects.filter(student=student).order_by('test_date')
    if performances.exists():
        gpa_labels = [p.test_date.strftime("%b %d") for p in performances]
        gpa_data = [float(p.percentage) for p in performances]
    else:
        gpa_labels, gpa_data = [], []
    progress.gpa_labels = gpa_labels
    progress.gpa_data = gpa_data

    attendance_records = Attendance.objects.filter(student=student).order_by('date')
    attendance_by_month = {}
    for att in attendance_records:
        month = att.date.strftime("%b %Y")
        attendance_by_month.setdefault(month, []).append(float(att.percentage))
    if attendance_by_month:
        attendance_labels = list(attendance_by_month.keys())
        attendance_data = [round(sum(vals) / len(vals), 2) for vals in attendance_by_month.values()]
    else:
        attendance_labels, attendance_data = [], []
    progress.attendance_labels = attendance_labels
    progress.attendance_data = attendance_data

    subjects = Performance.objects.filter(student=student).order_by().values_list('subject', flat=True).distinct()
    if subjects:
        subject_labels = list(subjects)
        subject_data = [
            round(float(Performance.objects.filter(student=student, subject=sub).aggregate(avg=Avg('percentage'))['avg'] or 0), 2)
            for sub in subject_labels
        ]
    else:
        subject_labels, subject_data = [], []
    progress.subject_labels = subject_labels
    progress.subject_data = subject_data

    grade_summary = []
    for sub, score in zip(subject_labels, subject_data):
        if score >= 80:
            grade = 'A'
        elif score >= 70:
            grade = 'B'
        elif score >= 60:
            grade = 'C'
        else:
            grade = 'D'
        grade_summary.append({'subject': sub, 'grade': grade, 'score': score})
    progress.grade_summary = grade_summary

    incident_list = [f"Incident {i+1}" for i in range(student.incidents_count or 0)] if student.incidents_count > 0 else ["No incidents recorded."]
    progress.incidents_count = student.incidents_count
    progress.incident_list = incident_list


    attendance_table = Attendance.objects.filter(student=student).order_by('-date')[:10]
    context = {
        'student': student,
        'gpa_labels': json.dumps(progress.gpa_labels),
        'gpa_data': json.dumps(progress.gpa_data),
        'attendance_labels': json.dumps(progress.attendance_labels),
        'attendance_data': json.dumps(progress.attendance_data),
        'subject_labels': json.dumps(progress.subject_labels),
        'subject_data': json.dumps(progress.subject_data),
        'grade_summary': progress.grade_summary,
        'incident_list': progress.incident_list,
        'attendance_table': attendance_table,
    }
    return render(request, 'progress.html', context)

# ------------------- Counselling -------------------
# ... (other imports and views remain unchanged)

# ------------------- Counselling -------------------

# ... (existing imports and views remain unchanged)

# ------------------- Counselling -------------------
@login_required
@xframe_options_sameorigin
def counselling(request):
    student = Student.objects.filter(user=request.user).first()
    if not student:
        messages.error(request, "No student data found.")
        logger.warning(f"No student data found for user {request.user.username}")
        return redirect('home')

    mentors = User.objects.filter(role='mentor', is_active=True, pk=student.mentor_id)

    if request.method == "POST":
        name = request.POST.get('name')
        email = request.POST.get('email')
        mentor_id = request.POST.get('mentor')
        scheduled_time = request.POST.get('scheduled_time')

        if not all([name, email, mentor_id, scheduled_time]):
            messages.error(request, "All fields are required.")
            logger.warning(f"Incomplete form data for counselling session by {request.user.username}")
        else:
            try:
                mentor = mentors.get(pk=mentor_id)
                scheduled_time_dt = timezone.datetime.strptime(scheduled_time, '%Y-%m-%dT%H:%M')
                if settings.USE_TZ:
                    scheduled_time_dt = timezone.make_aware(scheduled_time_dt)
                if scheduled_time_dt < timezone.now():
                    messages.error(request, "Cannot book a session in the past.")
                    logger.warning(f"Attempted to book past session by {request.user.username}")
                else:
                    CounsellingSession.objects.create(
                        student=student,
                        name=name,
                        email=email,
                        mentor=mentor,
                        scheduled_time=scheduled_time_dt,
                        status='pending'
                    )
                    messages.success(request, "Session booked successfully! You will receive a confirmation soon.")
                    logger.info(f"Counselling session booked for {name} with {mentor.username if mentor else 'Unassigned'} at {scheduled_time}")
            except User.DoesNotExist:
                messages.error(request, "Selected mentor is invalid.")
                logger.error(f"Invalid mentor ID {mentor_id} for user {request.user.username}")
            except ValueError as e:
                messages.error(request, "Invalid date/time format. Please try again.")
                logger.error(f"Invalid date/time format: {e}")
            except Exception as e:
                messages.error(request, "An error occurred while booking the session.")
                logger.error(f"Error booking counselling session: {e}")

        return redirect('counselling')

    context = {
        'student': student,
        'mentors': mentors,
        'sessions': student.sessions.select_related('mentor').exclude(
            status='cancelled').filter(scheduled_time__gte=timezone.now()).order_by('scheduled_time'),
        'screening': assess(student, load_model())['risk_level'],
        'latest_tests': student.performances.order_by('-test_date', '-pk')[:4],
    }
    logger.debug(f"Counselling context for user {request.user.username}: {context}")
    return render(request, "counselling.html", context)

@login_required
def cancel_session(request, session_id):
    if request.method == "POST":
        try:
            session = CounsellingSession.objects.get(id=session_id, student__user=request.user)
            session.status = 'cancelled'
            session.save()
            return JsonResponse({'success': True})
        except CounsellingSession.DoesNotExist:
            return JsonResponse({'success': False, 'message': 'Session not found or unauthorized.'})
    return JsonResponse({'success': False, 'message': 'Invalid request method.'})

# ... (rest of your views remain unchanged)

# ---------------- Chatbot UI ----------------
@login_required
@xframe_options_sameorigin
def chatbot_view(request):
    """Render chatbot UI page (Gemini based)."""
    student = Student.objects.filter(user=request.user).first()
    return render(request, "chatbot.html", {"student": student})

# ---------------- Chatbot API ----------------
@login_required
def chatbot_api(request):
    if not settings.GEMINI_API_KEY:
        return JsonResponse({'reply': 'Chatbot unavailable'}, status=503)
    if request.method == "POST":
        try:
            data = json.loads(request.body.decode("utf-8"))
            user_message = data.get("message", "")
            history = data.get("history", [])

            if not user_message:
                return JsonResponse({"reply": "⚠️ Please type a message."})

            # Build conversation history (Gemini only accepts "user" and "model")
            contents = []
            for h in history:
                role = "user" if h["role"] == "user" else "model"
                contents.append({"role": role, "parts": [{"text": h["content"]}]})

            # Add the latest user input
            contents.append({"role": "user", "parts": [{"text": user_message}]})

            # Gemini API call
            url = f"https://generativelanguage.googleapis.com/v1/models/gemini-1.5-flash:generateContent"
            payload = {"contents": contents}
            headers = {"Content-Type": "application/json", "x-goog-api-key": settings.GEMINI_API_KEY}

            response = requests.post(url, headers=headers, json=payload, timeout=20)
            response.raise_for_status()
            result = response.json()

            reply_text = result["candidates"][0]["content"]["parts"][0]["text"].strip()
            return JsonResponse({"reply": reply_text})

        except (requests.RequestException, KeyError, ValueError, IndexError, TypeError, AttributeError):
            return JsonResponse({"reply": "Chatbot unavailable"}, status=502)

    return JsonResponse({"reply": "Invalid request method"}, status=405)

@login_required
@xframe_options_sameorigin
def resources(request):
    context = {}
    logger.debug("Rendering resources page")
    return render(request, "resources.html", context)

@login_required
def edit_profile(request, student_id):
    student = get_object_or_404(Student, id=student_id)
    if not visible_students(request.user).filter(pk=student.pk).exists():
        return HttpResponseForbidden()

    if request.method == "POST":
        try:
            # Update basic fields
            student.name = request.POST.get("student_name", student.name)
            student.phone = request.POST.get("phone", student.phone)
            student.grade = request.POST.get("grade", student.grade)
            student.area_of_interest = request.POST.get("area_of_interest", student.area_of_interest)

            # Update need_counselling (stored as 'yes'/'no')
            need_counselling = request.POST.get("need_counselling", "no").lower()
            student.need_counselling = "yes" if need_counselling in ["yes", "true", "1"] else "no"

            # Update email if user exists
            email = request.POST.get("email")
            if email and student.user and (request.user.is_admin_user or student.user_id == request.user.pk):
                student.user.email = email
                student.user.save()
                logger.info(f"Updated email for user {student.user.username} to {email}")

            # Save student changes
            student.save(update_fields=["name", "phone", "grade", "area_of_interest", "need_counselling"])
            logger.info(f"Updated profile for student {student.id} ({student.name})")
            messages.success(request, "Profile updated successfully!")
            return redirect("student", student_id=student.id)

        except Exception as e:
            logger.error(f"Error updating profile for student {student.id}: {e}")
            messages.error(request, "An error occurred while updating the profile. Please try again.")

    # Prepare context safely
    context = {
        "student": student,
        "student_name": student.name or "",
        "phone": student.phone or "",
        "grade": student.grade or "",
        "email": student.user.email if student.user else "",
        "area_of_interest": student.area_of_interest or "",
        "dropout_risk": assess(student, load_model())["risk_level"],
        "need_counselling": student.need_counselling,  # Pass the current value
    }
    logger.debug(f"Rendering edit_profile page for student {student.id} with context: {context}")
    return render(request, "edit_profile.html", context)
