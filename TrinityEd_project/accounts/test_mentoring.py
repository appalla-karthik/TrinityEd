import os
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.hashers import make_password
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from TrinityEd_app.models import Alert, CounsellingSession, Student
from .models import MentorApplication, User


class MentoringTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("reviewer", role="admin")
        cls.mentor = User.objects.create_user("mentor", role="mentor", first_name="Dev")
        cls.other = User.objects.create_user("second", role="mentor")
        cls.student = User.objects.create_user("learner", first_name="Arun").student
        cls.student.mentor = cls.mentor
        cls.student.save()
        cls.application = dict(username="newmentor", first_name="Mia", last_name="Roy",
                               email="mia@example.org", department="Science", institution="University",
                               password1="Lake!Study6432", password2="Lake!Study6432")

    def apply(self):
        self.assertRedirects(self.client.post(reverse("mentor_signup"), {
            **self.application, "role": "admin", "is_staff": True, "is_active": True,
        }), reverse("mentor_submitted"))
        self.item = MentorApplication.objects.get()
        self.review = reverse("review_mentor", args=[self.item.pk])
        self.credentials = dict(username=self.item.user.username, password=self.application["password1"])

    def test_approval_and_status(self):
        self.apply()
        self.assertEqual(self.item.user.role, "applicant")
        self.assertFalse(self.item.user.is_active or self.item.user.is_staff)
        self.assertFalse(Student.objects.filter(user=self.item.user).exists())
        self.assertContains(self.client.post(reverse("login"), self.credentials), "awaiting admin approval")
        self.assertNotContains(self.client.post(reverse("login"), dict(self.credentials, password="wrong")),
                               "awaiting admin approval")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("mentoring")), "mia@example.org")
        self.assertRedirects(self.client.post(self.review, {"decision": "approve"}), reverse("mentoring"))
        self.client.post(self.review, {"decision": "reject"})
        self.item.refresh_from_db()
        self.assertEqual(self.item.reviewed_by, self.admin)
        self.assertEqual(self.item.status, "approved")
        self.assertTrue(self.item.user.is_active and self.item.user.is_mentor)
        self.client.logout()
        result = self.client.post(reverse("login"), self.credentials, follow=True)
        self.assertContains(result, "No students assigned yet")
        self.assertNotContains(result, "Arun")

    def test_rejected_and_invalid(self):
        bad = self.client.post(reverse("mentor_signup"), dict(self.application, department=""))
        self.assertContains(bad, "id_department_error")
        self.assertFalse(MentorApplication.objects.exists())
        self.apply()
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.review).status_code, 405)
        self.assertEqual(self.client.post(self.review, {"decision": "grant"}).status_code, 400)
        self.client.post(self.review, {"decision": "reject"})
        self.client.logout()
        self.assertContains(self.client.post(reverse("login"), self.credentials), "declined")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_admin_only(self):
        self.apply()
        assign = reverse("assign_mentor", args=[self.student.pk])
        for user in (self.mentor, self.student.user):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("mentoring")).status_code, 403)
            self.assertEqual(self.client.post(self.review, {"decision": "approve"}).status_code, 403)
            self.assertEqual(self.client.post(assign, {"mentor": user.pk}).status_code, 403)
        self.client.force_login(self.admin)
        for key in (self.item.user_id, self.student.user_id, self.admin.pk):
            self.assertEqual(self.client.post(assign, {"mentor": key}).status_code, 404)
        self.assertEqual(self.client.post(assign, {}).status_code, 400)
        guarded = Client(enforce_csrf_checks=True)
        guarded.force_login(self.admin)
        self.assertEqual(guarded.post(self.review, {"decision": "approve"}).status_code, 403)
        self.assertEqual(guarded.post(assign, {"mentor": ""}).status_code, 403)

    def test_reassignment_and_unassignment(self):
        url = reverse("assign_mentor", args=[self.student.pk])
        admin = Client()
        admin.force_login(self.admin)
        self.client.force_login(self.mentor)
        self.assertContains(self.client.get(reverse("student_list")), "Arun")
        self.assertContains(self.client.get(reverse("student", args=[self.student.pk])), "Dev")
        self.assertRedirects(admin.post(url, {"previous": self.mentor.pk, "mentor": self.other.pk}),
                             reverse("mentoring"))
        self.assertNotContains(self.client.get(reverse("student_list")), "Arun")
        self.assertEqual(self.client.get(reverse("student", args=[self.student.pk])).status_code, 403)
        self.client.force_login(self.other)
        self.assertContains(self.client.get(reverse("student_list")), "Arun")
        admin.post(url, {"previous": self.mentor.pk, "mentor": ""})
        self.student.refresh_from_db()
        self.assertEqual(self.student.mentor, self.other)
        admin.post(url, {"previous": self.other.pk, "mentor": ""})
        self.student.refresh_from_db()
        self.assertIsNone(self.student.mentor)
        self.assertNotContains(self.client.get(reverse("student_list")), "Arun")

    def test_private_records_and_actions(self):
        hidden = Student.objects.create(mentor=self.other, name="HiddenLearner")
        alert = Alert.objects.create(student=hidden, title="HiddenAlert", description="HiddenLearner")
        self.client.force_login(self.mentor)
        for route in ("mentor_dashboard", "alerts", "attendance", "performance", "student_list", "fee_status"):
            self.assertNotContains(self.client.get(reverse(route)), "HiddenLearner")
        self.assertEqual(self.client.get(reverse("mentor_dashboard", args=[hidden.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("edit_profile", args=[hidden.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("screening"), {"student_id": hidden.pk}).status_code, 404)
        self.assertEqual(self.client.get(reverse("risk_timeline"), {"student": hidden.pk}).status_code, 400)
        self.assertEqual(self.client.get(reverse("interventions"), {"student": hidden.pk}).status_code, 404)
        self.assertEqual(self.client.post(reverse("interventions"), {"student": hidden.pk}).status_code, 404)
        self.client.post(reverse("mark_alert_read"), {"ids": [alert.pk]}, content_type="application/json")
        alert.refresh_from_db()
        self.assertFalse(alert.is_read)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("mentor_dashboard")), "HiddenLearner")

    def test_counselling_uses_only_assignment(self):
        self.client.force_login(self.student.user)
        page = self.client.get(reverse("counselling"))
        self.assertEqual(list(page.context["mentors"]), [self.mentor])
        data = dict(name="Arun", email="arun@example.org",
                    scheduled_time=(timezone.now()+timedelta(days=3)).strftime("%Y-%m-%dT%H:%M"))
        self.client.post(reverse("counselling"), dict(data, mentor=self.other.pk))
        self.assertFalse(CounsellingSession.objects.exists())
        self.client.post(reverse("counselling"), dict(data, mentor=self.mentor.pk))
        self.assertEqual(CounsellingSession.objects.get().mentor, self.mentor)

    def test_reviewer_bootstrap(self):
        with patch.dict(os.environ, TRINITY_REVIEWER_HASH=make_password("LocalTestOnly")):
            call_command("bootstrap_reviewer")
            call_command("bootstrap_reviewer")
            admin = User.objects.get(username="trinity_reviewer")
            self.assertTrue(admin.check_password("LocalTestOnly"))
            self.assertTrue(admin.is_admin_user)
            self.assertFalse(admin.is_staff or admin.is_superuser)
            admin.role = "mentor"
            admin.save()
            with self.assertRaises(CommandError):
                call_command("bootstrap_reviewer")
