import json
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from .models import AcademicSnapshot, RiskEvent, RiskOutcome, Student
from .monitoring import diagnostics, drift, reference, record_event
from .utils.ml_models import load_model


class MonitoringTests(TestCase):
    def setUp(self):
        self.mentor = User.objects.create(username="mentor", role="mentor")
        self.client.force_login(self.mentor)
        self.student = Student.objects.create(mentor=self.mentor, name="A")
        self.base = dict(admission_grade=140, prior_grade=140, fees_current=True, debtor=False,
                         scholarship=False, s1_credited=0, s1_enrolled=6, s1_evaluations=6,
                         s1_approved=2, s1_grade=11, s1_without_evaluations=0)
        self.timeline = reverse("risk_timeline")
        self.monitor = reverse("risk_monitor")
        self.outcome = reverse("risk_outcome",args=[self.student.pk])
        self.today = timezone.localdate()

    def create(self):
        return AcademicSnapshot.objects.create(student=self.student, **self.base)

    def test_staff_only_and_sample_is_read_only(self):
        response = self.client.get(self.timeline, {"student":"demo"})
        self.assertEqual(len(response.json()["events"]), 5)
        self.assertFalse(RiskEvent.objects.exists())
        self.client.force_login(User.objects.create(username="learner"))
        for url in (self.timeline, self.monitor, self.outcome):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(self.outcome, {}).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(self.monitor).status_code,302)

    def test_history_versions_and_deduplication(self):
        record = self.create()
        record.save()
        call_command("sync_risk_alerts")
        self.assertEqual(RiskEvent.objects.count(),1)
        record.s1_approved = 4
        record.save()
        other = {k:dict(v,version="0"*64) for k,v in load_model().items()}
        record_event(record,other,"Model sync")
        record.__dict__.update(s2_credited=0,s2_enrolled=6,s2_approved=6,
                               s2_evaluations=6,s2_grade=14,s2_without_evaluations=0)
        record.save()
        events = self.client.get(self.timeline,{"student":record.pk}).json()["events"]
        self.assertEqual([e["semester"] for e in events],[1,1,1,2])
        self.assertEqual(events[0]["inputs"]["s1_approved"],2)
        self.assertNotEqual(events[0]["version"],events[2]["version"])
        self.assertEqual(events[2]["source"],"Model sync")
        self.assertEqual(len(events[-1]["effects"]),17)
        self.assertEqual(len(self.client.get(self.monitor,{"term":1}).json()["versions"]),2)
        record.delete()
        self.assertFalse(RiskEvent.objects.exists())

    def test_failed_history_rolls_back_record(self):
        with patch("TrinityEd_app.signals.record_event",side_effect=ValueError):
            with self.assertRaises(ValueError):
                self.create()
        self.assertFalse(AcademicSnapshot.objects.exists())

    def test_monitoring_checks(self):
        models=load_model()
        for key,model in models.items():
            report = reference(model["version"])
            term = report["terms"][key]
            for groups in term["groups"].values():
                combined = [sum(column) for column in zip(*groups.values())]
                self.assertEqual(combined, [model["metrics"][x] for x in ("tn","fp","fn","tp")])
            self.assertEqual(len(term["folds"]),5)
        first=models["1"]
        row = [self.base[k] for k in first["features"]]
        row[0]=0
        check=diagnostics(first,1,row)
        self.assertTrue(check["unusual"])
        self.assertTrue(check["outside"])
        self.assertLessEqual(check["low"],check["high"])
        self.assertIn(check["votes"],range(6))
        self.assertEqual(drift(dict(low=0, high=1, edges=[1], counts=[15,15]), [0,1]*15)["psi"],0)
        self.assertIsNone(drift(dict(low=0,high=1,edges=[1],counts=[15,15]),[0]*29)["psi"])

    def test_outcomes_and_temporal_separation(self):
        record=self.create()
        data=dict(verified="yes",result="dropout",observed_on=self.today)
        self.assertEqual(self.client.post(self.outcome,data).status_code,400)
        RiskEvent.objects.update(recorded_at=timezone.now()-timedelta(days=35))
        for change in ({"verified":"no"},{"observed_on":self.today+timedelta(days=1)},{"result":"other"}):
            self.assertEqual(self.client.post(self.outcome,{**data,**change}).status_code,400)
        self.assertTrue(self.client.post(self.outcome,data).json()["saved"])
        self.assertEqual(self.client.post(self.outcome,data).status_code,409)
        self.assertEqual(RiskOutcome.objects.get().recorded_by,self.mentor)
        record.s1_approved=6
        record.s1_grade=15
        record.save()
        report=self.client.get(self.monitor,{"term":1}).json()
        self.assertEqual(report["n"],1)
        self.assertEqual(report["flagged"],0)
        self.assertIsNone(report["drift"][0]["psi"])
        self.assertEqual(report["validation"],{"n":1})
        self.assertEqual(self.client.get(self.monitor,{"term":1,"days":30}).json()["validation"]["n"],0)
        self.assertEqual(self.client.get(self.monitor,{"term":2}).json()["n"],0)

    def test_cohort_metrics_and_cutoff(self):
        for i in range(30):
            student=Student.objects.create(mentor=self.mentor, name=str(i))
            record=AcademicSnapshot.objects.create(student=student, **self.base)
            RiskOutcome.objects.create(snapshot=record, observed_on=self.today,
                                       result="dropout" if i<20 else "graduate")
        RiskEvent.objects.update(recorded_at=timezone.now()-timedelta(days=10))
        report=self.client.get(self.monitor,{"term":1}).json()
        self.assertEqual(report["validation"]["matrix"],[0,10,0,20])
        self.assertEqual(report["validation"]["recall"],1)
        self.assertEqual(report["local"],{})
        self.assertGreater(report["drift"][0]["psi"],.25)
        self.assertEqual(report["checked"],30)

    def test_stale_reference_and_invalid_requests(self):
        self.assertEqual(self.client.get(self.monitor,{"term":4}).status_code,400)
        self.assertEqual(self.client.get(self.timeline,{"student":"bad"}).status_code,400)
        with TemporaryDirectory() as folder:
            path=Path(folder)/"dropout.json"
            path.write_bytes(Path(settings.RISK_MODEL_PATH).read_bytes())
            path.with_name("monitoring.json").write_text(json.dumps({"schema":1,"version":"stale"}))
            with self.settings(RISK_MODEL_PATH=path):
                self.assertEqual(self.client.get(self.monitor).status_code,503)
                self.create()
                self.assertIsNone(RiskEvent.objects.get().checks)
