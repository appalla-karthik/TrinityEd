import csv
import io
import itertools
from math import exp, log

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from .models import AcademicSnapshot, Alert, Student, RiskEvent
from .screening import COLUMNS
from .utils.dropout import predict
from .utils.ml_models import assess, load_model
from .utils.shapley import build_reference, explain


class AttributionTests(SimpleTestCase):
    def test_exact_against_permutations_with_repeated_split_and_correlated_background(self):
        model = dict(bias=-.45, trees=[
            [0, 5., [0, 2., -.4, [1, 3., .3, .7]], [2, 5., .4, .5]],
            [1, 2., -.1, .25],
        ])
        background = [[1, 0, 1], [3, 4, 1], [7, 3, 9], [2, 1, 3]]
        model["shap"] = build_reference(model, background)
        for x in ([3, 2, 1], [7, 4, 8], [2.000000001, 1, 2]):
            def value(coalition):
                logits = []
                for z in background:
                    p = predict(model, [x[i] if i in coalition else z[i] for i in range(3)])
                    logits.append(log(p / (1 - p)))
                return sum(logits) / len(logits)

            expected = [0.] * 3
            for order in itertools.permutations(range(3)):
                for pos, feature in enumerate(order):
                    expected[feature] += (value(order[:pos+1]) - value(order[:pos])) / 6
            base, effects = explain(model, x)
            self.assertAlmostEqual(base, value([]), places=12)
            for a, b in zip(expected, effects):
                self.assertAlmostEqual(a, b, places=12)


class ScreeningTests(TestCase):
    def setUp(self):
        self.url = reverse("screening")
        self.mentor = User.objects.create(username="faculty", role="mentor")
        self.client.force_login(self.mentor)
        self.student = Student.objects.create(mentor=self.mentor, name="Test")
        self.other = Student.objects.create(mentor=self.mentor, name="Other")
        self.row = dict(student_id=self.student.pk, admission_grade=140, prior_grade=140,
                        fees_current="Yes", debtor="no", scholarship=0, s1_credited=0,
                        s1_enrolled=6, s1_evaluations=6, s1_approved=0, s1_grade=0,
                        s1_without_evaluations=0)

    def read(self):
        return self.client.get(self.url, {"student_id": self.student.pk}).json()

    def upload(self, rows, token=None):
        csvfile = io.StringIO()
        writer = csv.DictWriter(csvfile, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
        return self.client.post(self.url, {
            "mode": "csv", "action": "save" if token else "preview", "confirmation": token or "",
            "file": SimpleUploadedFile("data.csv", csvfile.getvalue().encode("utf-8-sig")),
        })

    def test_reassign_blocks_commit_and_mixed_csv(self):
        data = dict(self.row, revision=self.read()["revision"], action="preview")
        preview = self.client.post(self.url, data).json()
        self.student.mentor = None
        self.student.save(update_fields=["mentor"])
        result = self.client.post(self.url, dict(data, action="save", confirmation=preview["confirmation"]))
        self.assertEqual(result.status_code, 400)
        self.assertEqual(self.upload([dict(self.row, student_id=self.other.pk), self.row]).status_code, 400)
        self.assertFalse(AcademicSnapshot.objects.exists())

    def test_preview_and_live_update(self):
        rev = self.read()["revision"]
        data = dict(self.row, revision=rev, action="preview")
        preview = self.client.post(self.url, data).json()
        result = preview["result"]
        self.assertEqual(result["risk_score"], 87.23)
        self.assertEqual(len(result["factors"]), 11)
        self.assertEqual(result["training_size"], 3539)
        self.assertEqual(result["benchmark_size"], 885)
        self.assertFalse(AcademicSnapshot.objects.exists())
        self.assertFalse(RiskEvent.objects.exists())
        self.assertFalse(Alert.objects.exists())
        post = dict(data, action="save", confirmation=preview["confirmation"])
        self.assertEqual(self.client.post(self.url, post).status_code, 200)
        self.assertEqual(self.client.post(self.url, post).status_code, 400)
        self.assertFalse(Alert.objects.get().is_read)
        saved = self.read()
        self.assertEqual(saved["result"], result)
        data.update(revision=saved["revision"], s2_enrolled=6, s2_approved=0,
                    s2_grade=0, s2_credited=0, s2_evaluations=6, s2_without_evaluations=0)
        preview = self.client.post(self.url, data).json()
        result = preview["result"]
        self.assertEqual(result["risk_score"], 88.9)
        self.assertEqual(len(result["factors"]), 17)
        raw = result["baseline"] + sum(f["effect"] for f in result["factors"])
        self.assertAlmostEqual(100/(1+exp(-raw)), result["risk_score"], delta=.005)
        self.client.post(self.url, dict(data, action="save", confirmation=preview["confirmation"]))
        self.assertEqual(self.read()["result"]["semester"], 2)
        self.assertEqual(assess(Student.objects.get(pk=self.student.pk), load_model())["risk_score"], 88.9)
        self.assertEqual(self.upload([self.row]).status_code, 400)

    def test_csv_atomicity_and_confirmation(self):
        rows = [self.row, dict(self.row, student_id=self.other.pk, s1_approved=6, s1_grade=15)]
        for change in ({"s1_approved":7}, {"s2_grade":12}, {"student_id":self.student.pk},
                       {"student_id":234567}, {"admission_grade":"nan"}, {"debtor":"maybe"}):
            self.assertEqual(self.upload([rows[0], dict(rows[1], **change)]).status_code, 400)
        preview = self.upload(rows).json()
        self.assertEqual(len(preview["records"]), 2)
        self.assertEqual(self.upload(rows, "bad").status_code, 400)
        self.assertEqual(self.upload([rows[0]], preview["confirmation"]).status_code, 400)
        self.assertFalse(AcademicSnapshot.objects.exists())
        self.assertFalse(RiskEvent.objects.exists())
        self.assertTrue(self.upload(rows, preview["confirmation"]).json()["saved"])
        self.assertEqual(AcademicSnapshot.objects.count(), 2)
        self.assertEqual(RiskEvent.objects.filter(source="CSV import").count(), 2)
        self.assertFalse(Alert.objects.get().is_read)
        rows[0].update(s1_approved=6, s1_grade=15)
        self.assertTrue(self.upload(rows, self.upload(rows).json()["confirmation"]).json()["saved"])
        self.assertTrue(Alert.objects.get().is_read)

    def test_example_cannot_be_saved(self):
        data = dict(self.row, student_id="demo", action="preview")
        self.assertEqual(self.client.post(self.url, data).json()["result"]["risk_score"], 87.23)
        self.assertEqual(self.client.post(self.url, dict(data, action="save")).status_code, 400)
        self.assertFalse(AcademicSnapshot.objects.exists())
        self.assertFalse(RiskEvent.objects.exists())

    def test_permissions_and_template(self):
        template = self.client.get(self.url, {"template":1})
        self.assertEqual(template.content.decode().strip().split(","), COLUMNS)
        self.client.force_login(User.objects.create(username="learner", role="student"))
        self.assertEqual(self.client.get(self.url, {"template":1}).status_code, 403)
        self.assertEqual(self.client.get(self.url, {"student_id":self.student.pk}).status_code, 403)
        self.assertEqual(self.client.post(self.url, self.row).status_code, 403)
        self.assertEqual(self.upload([self.row]).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    @override_settings(RISK_MODEL_PATH="missing.json")
    def test_unavailable(self):
        self.assertEqual(self.upload([self.row]).status_code, 503)
        self.assertFalse(AcademicSnapshot.objects.exists())
        self.assertFalse(RiskEvent.objects.exists())
