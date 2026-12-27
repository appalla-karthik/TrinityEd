from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from .models import AcademicSnapshot, Alert, Attendance, CounsellingSession, Fee, Performance, Student
from .utils.ml_models import assess, load_model


def semester(n, passed):
    return {
        f"s{n}_credited": 0, f"s{n}_enrolled": 6, f"s{n}_evaluations": 6,
        f"s{n}_approved": passed, f"s{n}_grade": 15 if passed else 0,
        f"s{n}_without_evaluations": 0,
    }


class RiskTests(TestCase):
    def setUp(self):
        self.low = Student.objects.create(name="A")
        self.high = Student.objects.create(name="B")
        self.blank = Student.objects.create(name="C", average_score=8, attendance_percentage=80)
        self.base = dict(admission_grade=140, prior_grade=140, fees_current=True,
                         debtor=False, scholarship=False)
        AcademicSnapshot.objects.create(student=self.low, **self.base, **semester(1, 6))
        self.record = AcademicSnapshot.objects.create(student=self.high, **self.base, **semester(1, 0))

    def test_scoring(self):
        model = load_model()
        self.assertIsNone(assess(self.blank, model)["risk_score"])
        self.assertFalse(assess(self.low, model)["flagged"])
        first = assess(self.high, model)
        self.assertEqual(first["semester"], 1)
        self.assertEqual(first["risk_score"], 87.23)
        self.record.__dict__.update(semester(2, 0))
        self.record.save()
        second = assess(Student.objects.get(pk=self.high.pk), model)
        self.assertEqual(second["semester"], 2)
        self.assertEqual(second["risk_score"], 88.90)
        self.assertEqual(second["threshold"], .37)
        self.high.refresh_from_db()
        self.assertFalse(self.high.is_at_risk)

    def test_missing_and_invalid_model(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "missing.json"
            with override_settings(RISK_MODEL_PATH=path):
                self.assertEqual(assess(self.high, load_model())["risk_level"], "Model unavailable")
                path.write_text("{}")
                with self.assertLogs("TrinityEd_app.utils.ml_models", level="ERROR"):
                    self.assertIsNone(load_model())

    def test_input_validation(self):
        for key, value in [("s2_grade", 14), ("s1_grade", 21), ("s1_approved", 7),
                           ("prior_grade", 201), ("debtor", None)]:
            self.record.refresh_from_db()
            setattr(self.record, key, value)
            with self.subTest(key=key), self.assertRaises(ValidationError):
                self.record.save()

    def test_alert_lifecycle(self):
        alert = Alert.objects.get()
        self.assertEqual(alert.student, self.high)
        self.record.__dict__.update(semester(1, 6))
        self.record.save()
        alert.refresh_from_db()
        self.assertTrue(alert.is_read)
        self.record.__dict__.update(semester(1, 0))
        self.record.save()
        self.assertFalse(Alert.objects.get().is_read)
        self.record.delete()
        self.assertTrue(Alert.objects.get().is_read)

    def test_mentor(self):
        mentor = User.objects.create(username="m", role="mentor")
        Student.objects.all().update(mentor=mentor)
        self.client.force_login(mentor)
        response = self.client.get("/mentor_dashboard/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["at_risk"], 1)
        self.assertEqual(len(response.context["model_metrics"]), 2)
        self.assertContains(response, "Insufficient data")
        detail = self.client.get(f"/mentor_dashboard/{self.low.pk}/")
        self.assertEqual(detail.context["total_students"], 1)
        self.assertEqual(detail.context["at_risk"], 0)
        for url in ("/alerts/", "/attendance/", "/performance/", "/students/", "/fees/"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_admin_form(self):
        from .admin import SnapshotForm
        self.client.force_login(User.objects.create_superuser(username="admin", role="admin"))
        response = self.client.get(reverse("admin:TrinityEd_app_student_change", args=[self.blank.pk]))
        self.assertContains(response, "s1_enrolled")
        form = SnapshotForm(data={**self.base, **semester(1, 0), "student": self.blank.pk})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertFalse(form.save().debtor)
        self.assertTrue(Alert.objects.filter(student=self.blank).exists())

    def test_read_persists(self):
        call_command("sync_risk_alerts")
        mentor = User.objects.create(username="m", role="mentor")
        Student.objects.all().update(mentor=mentor)
        self.client.force_login(mentor)
        alert = Alert.objects.get()
        response = self.client.post("/alerts/mark-read/", {"ids": [alert.pk]}, content_type="application/json")
        self.assertEqual(response.json()["updated"], 1)
        call_command("sync_risk_alerts")
        self.assertFalse(Alert.objects.filter(is_read=False).exists())

    def test_student_access(self):
        user = User.objects.create(username="s")
        self.client.force_login(user)
        for url in ("/mentor_dashboard/", "/alerts/", "/alerts/mark-read/",
                    f"/student/{self.high.pk}/", f"/student/{self.high.pk}/edit/"):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.get(f"/student/{user.student.pk}/").status_code, 200)
        Fee.objects.create(student=self.high, total_fee=999)
        Fee.objects.create(student=user.student, total_fee=100, paid=30)
        self.assertEqual(self.client.get("/fees/").context["total_pending"], 70)
        self.assertEqual(self.client.get("/progress/").context["gpa_data"], "[]")
        with override_settings(GEMINI_API_KEY=None):
            self.assertEqual(self.client.post("/chatbot_api/").status_code, 503)

    def test_shared_desktop_controls(self):
        for role, pages in [
            ("student", ["progress", "chatbot", "counselling", "resources"]),
            ("mentor", ["mentor_dashboard", "attendance", "performance", "fee_status", "alerts", "student_list"]),
        ]:
            user = User.objects.create(username=role, role=role)
            self.client.force_login(user)
            urls = [reverse(page) for page in pages]
            if role == "student":
                urls.append(reverse("student", args=[user.student.pk]))
            for url in urls:
                with self.subTest(url=url):
                    page = self.client.get(url)
                    self.assertEqual(page.headers["X-Frame-Options"], "SAMEORIGIN")
                    self.assertContains(page, 'id="dock"', count=1)
                    self.assertContains(page, 'class="app dock-exit"', count=1)
                    self.assertContains(page, "desktop/dock.js", count=1)
                    self.assertContains(page, "desktop/window.js", count=1)
                    self.assertContains(page, "desktop/window.css", count=1)
                    self.assertNotContains(page, "cdn.tailwindcss.com")
                    for control in ("btnClose", "btnMinimize", "btnMaximize"):
                        self.assertContains(page, f'id="{control}"', count=1)


class StudentDashboardTests(TestCase):
    def setUp(self):
        user = User.objects.create(username="alexa", role="student", first_name="Alexa")
        self.client.force_login(user)
        self.student = user.student
        self.url = reverse("student", args=[self.student.pk])

    def test_summary_does_not_create_history(self):
        Student.objects.filter(pk=self.student.pk).update(average_score=8.9, attendance_percentage=95)
        page = self.client.get(self.url)
        self.assertContains(page, "Welcome back, Alexa")
        self.assertEqual(page.context["activity"], {"attendance": [], "scores": [], "sessions": []})

    def test_student_activity(self):
        first = date(2026, 5, 1)
        for i in range(14):
            Attendance.objects.create(student=self.student, date=first + timedelta(days=i),
                                      status="Present", percentage=80 + i)
        Attendance.objects.create(student=Student.objects.create(name="B"), date=first + timedelta(days=15),
                                  status="Absent", percentage=0)
        Performance.objects.create(student=self.student, subject="Art", test_name="</script>",
                                   score=8, max_score=10, test_date=first)
        for status in ("pending", "confirmed", "cancelled"):
            CounsellingSession.objects.create(student=self.student, scheduled_time=timezone.now(),
                                              name="Alexa", email="a@example.org", status=status)
        page = self.client.get(self.url)
        activity = page.context["activity"]
        self.assertEqual([r["value"] for r in activity["attendance"]], list(range(82, 94)))
        self.assertEqual(activity["scores"][0]["value"], 80)
        self.assertContains(page, r"\u003C/script\u003E")
        self.assertCountEqual([s["label"] for s in activity["sessions"]], ["Pending", "Confirmed"])

    def test_counselling_includes_only_upcoming_sessions(self):
        now = timezone.now()
        for day, status in [(-1, "confirmed"), (2, "pending"), (3, "cancelled")]:
            CounsellingSession.objects.create(
                student=self.student, name="Alexa", email="a@example.org",
                scheduled_time=now + timedelta(days=day), status=status,
            )
        page = self.client.get(reverse("counselling"))
        self.assertContains(page, "Mentor to be assigned", count=1)
        self.assertContains(page, "data-cancel=", count=1)
        self.assertEqual(page.context["sessions"][0].status, "pending")

    def test_profile_and_resources(self):
        page = self.client.get(reverse("edit_profile", args=[self.student.pk]))
        self.assertContains(page, 'name="student_name"')
        resources = self.client.get(reverse("resources"))
        self.assertContains(resources, " download ", count=3)
        self.assertNotContains(resources, 'href="#"')

    def test_chart_data_and_mentor_averages(self):
        day = date(2026, 3, 5)
        other = Student.objects.create(name="Another")
        for student, percent in ((self.student, 90), (other, 70)):
            Attendance.objects.create(student=student, date=day, percentage=percent, status="Present")
        Performance.objects.create(student=self.student, subject='Art "A" & B',
                                   test_name="Unit", score=9, max_score=10, test_date=day)
        progress = self.client.get(reverse("progress"))
        self.assertEqual(progress.context["grade_summary"][0]["score"], 90)
        self.assertEqual(progress.context["attendance_data"], "[90.0]")
        mentor = User.objects.create(username="faculty", role="mentor")
        Student.objects.all().update(mentor=mentor)
        self.client.force_login(mentor)
        page = self.client.get(reverse("mentor_dashboard"))
        self.assertEqual(page.context["attendance_data"], "[80.0]")
        self.assertContains(page, "&amp; B")

    def test_public_start_page(self):
        self.client.logout()
        page = self.client.get(reverse("home"))
        self.assertContains(page, "desktop/utilities.css", count=1)
        self.assertNotContains(page, "cdn.tailwindcss.com")
        for section in ("mission", "how", "students", "mentors"):
            self.assertContains(page, f'id="{section}"', count=1)
            self.assertContains(page, f'href="#{section}"', count=1)

    def test_profile_confirmation_is_consumed_on_dashboard(self):
        saved = self.client.post(reverse("edit_profile", args=[self.student.pk]),
                                 {"student_name": "Alexa Tay"}, follow=True)
        self.assertRedirects(saved, self.url)
        self.assertContains(saved, 'class="toast success"', count=1)
        self.assertContains(saved, "Profile updated successfully!", count=1)
        progress = self.client.get(reverse("progress"))
        self.assertNotContains(progress, "Profile updated successfully!")
        self.assertContains(progress, 'class="activity-rings"')

    def test_only_student_dock_uses_normalized_icons(self):
        self.assertContains(self.client.get(self.url), 'class="dock-tile"', count=6)
        self.client.force_login(User.objects.create(username="another_mentor", role="mentor"))
        self.assertNotContains(self.client.get(reverse("mentor_dashboard")), 'class="dock-tile"')
