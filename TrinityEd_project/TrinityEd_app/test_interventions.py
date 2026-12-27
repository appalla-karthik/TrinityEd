from datetime import date, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from .models import AcademicSnapshot, Alert, Attendance, Intervention, Performance, Student
from .tests import semester


class InterventionTests(TestCase):
    def setUp(self):
        self.owner=User.objects.create(username="mentor",role="mentor")
        self.other=User.objects.create(username="other",role="mentor")
        self.client.force_login(self.owner)
        self.student=Student.objects.create(mentor=self.owner, name="Learner",need_counselling="yes")
        self.record=AcademicSnapshot.objects.create(student=self.student,admission_grade=140,
            prior_grade=140,fees_current=False,debtor=True,scholarship=False,**semester(1,1))
        self.url=reverse("interventions")
        self.today=timezone.localdate()

    def read(self):
        return self.client.get(self.url,{"student":self.student.pk}).json()

    def request(self,op,**kwargs):
        return self.client.post(self.url,{"student":self.student.pk,"op":op,**kwargs})

    def create(self):
        option=next(row for row in self.read()["suggestions"] if row["kind"]=="academic")
        self.payload=dict(kind="academic",evidence=option["evidence"],action="Review unit one",due=self.today)
        result=self.request("create",**self.payload)
        self.assertEqual(result.status_code,200)
        return result.json()["id"]

    def test_evidence_and_missing_screening(self):
        Performance.objects.create(subject="Algebra",student=self.student,score=43,test_name="Quiz")
        Performance.objects.create(subject="Future",student=self.student,score=2,test_name="Next",
                                   test_date=date.today()+timedelta(days=1))
        for days in (0,1):
            Attendance.objects.create(student=self.student,status="Absent",date=date.today()-timedelta(days=days))
        result=self.read()
        lookup={r["kind"]:r for r in result["suggestions"]}
        self.assertIn("SHAP",lookup["academic"]["reason"])
        self.assertIn("Algebra",lookup["subject"]["title"])
        self.assertIn("attendance",lookup)
        self.assertIn("funding",lookup)
        self.assertIn("counselling",lookup)
        self.record.delete()
        self.assertIsNone(self.read()["screening"])
        self.assertEqual(self.request("create",kind="academic",evidence=lookup["academic"]["evidence"],
            action="Check",due=self.today).status_code,409)
        self.assertFalse(Intervention.objects.exists())

    def test_full_review_with_followup(self):
        pk=self.create()
        self.assertEqual(self.request("create",**self.payload).status_code,409)
        self.assertEqual(self.request("complete",id=pk,revision=1,notes="Early",outcome="improved").status_code,400)
        self.assertTrue(self.request("start",id=pk,revision=1).json()["saved"])
        self.assertEqual(self.request("start",id=pk,revision=1).status_code,409)
        self.assertIsNone(self.read()["plans"][0]["delta"])
        self.record.s1_approved=6
        self.record.save()
        delta=self.read()["plans"][0]["delta"]
        self.assertLess(delta,0)
        self.assertTrue(self.request("complete",id=pk,revision=2,notes="Passed",outcome="improved").json()["saved"])
        self.assertFalse(self.read()["queue"])
        self.record.s1_approved=0
        self.record.save()
        self.assertEqual(self.read()["plans"][0]["delta"],delta)
        self.assertEqual(self.request("cancel",id=pk,revision=3,notes="late").status_code,409)
        history=self.client.get(reverse("risk_timeline"),{"student":self.student.pk}).json()
        self.assertEqual(history["plans"][0]["outcome"],"improved")
        self.assertIsNotNone(history["plans"][0]["followup_id"])

    def test_schedule_and_cancel(self):
        before=Alert.objects.count()
        pk=self.create()
        self.assertEqual(self.request("reschedule",id=pk,revision=1,due=self.today-timedelta(days=1)).status_code,400)
        self.assertTrue(self.request("reschedule",id=pk,revision=1,due=self.today+timedelta(days=1)).json()["saved"])
        self.assertEqual(self.request("cancel",id=pk,revision=2,notes=" ").status_code,400)
        self.assertTrue(self.request("cancel",id=pk,revision=2,notes="Student declined").json()["saved"])
        self.assertEqual(Alert.objects.count(),before)
        self.assertFalse(self.read()["queue"])

    def test_permissions(self):
        pk=self.create()
        self.student.mentor = self.other
        self.student.save(update_fields=["mentor"])
        self.client.force_login(self.other)
        self.assertFalse(self.read()["plans"][0]["editable"])
        self.assertEqual(self.request("start",id=pk,revision=1).status_code,403)
        self.client.force_login(User.objects.create(username="student"))
        self.assertEqual(self.client.get(self.url).status_code,403)
        self.assertEqual(self.request("start",id=pk,revision=1).status_code,403)
        self.client.force_login(User.objects.create(username="admin",role="admin"))
        self.assertEqual(self.request("start",id=pk,revision=1).status_code,200)

    def test_different_semesters_do_not_mix(self):
        pk=self.create()
        self.request("start",id=pk,revision=1)
        self.record.__dict__.update(semester(2,6))
        self.record.save()
        self.assertIsNone(self.read()["plans"][0]["delta"])
