from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_http_methods, require_POST
from django.views.decorators.debug import sensitive_post_parameters

from TrinityEd_app.models import Student
from .forms import MentorSignupForm
from .models import MentorApplication, User


@sensitive_post_parameters("password1", "password2")
@require_http_methods(["GET", "POST"])
def mentor_signup(request):
    if request.user.is_authenticated:
        return redirect("home")
    form = MentorSignupForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        with transaction.atomic():
            applicant = form.save(commit=False)
            applicant.role = "applicant"
            applicant.is_active = False
            applicant.save()
            MentorApplication.objects.create(
                user=applicant, institution=form.cleaned_data["institution"],
                department=form.cleaned_data["department"],
            )
        return redirect("mentor_submitted")
    return render(request, "accounts/signup.html", {"form": form, "mentor": True})


def available_mentors():
    return User.objects.filter(role="mentor", is_active=True).order_by("first_name", "username")


@login_required
@xframe_options_sameorigin
def mentoring(request):
    if not request.user.is_admin_user:
        return HttpResponseForbidden()
    applications = MentorApplication.objects.select_related("user", "reviewed_by")
    students = Student.objects.select_related("user", "mentor").order_by("name", "pk")
    return render(request, "accounts/mentoring.html", {
        "pending": applications.filter(status="pending").order_by("submitted_at"),
        "history": applications.exclude(status="pending").order_by("-reviewed_at")[:20],
        "mentors": available_mentors().annotate(load=Count("mentees")),
        "students": students,
        "unassigned": students.filter(mentor=None).count(),
    })


@login_required
@require_POST
@transaction.atomic
def review(request, pk):
    if not request.user.is_admin_user:
        return HttpResponseForbidden()
    decision = request.POST.get("decision")
    if decision not in ("approve", "reject"):
        return HttpResponseBadRequest("Choose approve or reject.")
    application = get_object_or_404(MentorApplication.objects.select_for_update(), pk=pk)
    approved = decision == "approve"
    changed = MentorApplication.objects.filter(pk=pk, status="pending").update(
        status="approved" if approved else "rejected",
        reviewed_by=request.user, reviewed_at=timezone.now(),
    )
    if not changed:
        messages.warning(request, "This application has already been reviewed.")
    elif approved:
        updated = User.objects.filter(pk=application.user_id, role="applicant", is_active=False).update(
            role="mentor", is_active=True,
        )
        if not updated:
            transaction.set_rollback(True)
            return HttpResponseBadRequest("The applicant account has changed.")
        messages.success(request, "Mentor approved. You can now assign students.")
    else:
        messages.success(request, "Application declined. Sign-in remains disabled.")
    return redirect("mentoring")


@login_required
@require_POST
@transaction.atomic
def assign(request, pk):
    if not request.user.is_admin_user:
        return HttpResponseForbidden()
    student = get_object_or_404(Student.objects.select_for_update(), pk=pk)
    key = request.POST.get("mentor")
    if key is None or (key and not (key.isascii() and key.isdecimal() and len(key) <= 18)):
        return HttpResponseBadRequest("Select a mentor or Unassigned.")
    mentor = get_object_or_404(available_mentors().select_for_update(), pk=key) if key else None
    if request.POST.get("previous", "") != str(student.mentor_id or ""):
        messages.warning(request, "Assignment changed. Check the current mentor and try again.")
    else:
        student.mentor = mentor
        student.save(update_fields=["mentor"])
        messages.success(request, f"Mentor assignment updated for {student.name}.")
    return redirect("mentoring")
