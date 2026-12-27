from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from .models import AcademicSnapshot, Alert
from .utils.dropout import predict
from .utils.ml_models import load_model


class LabTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.mentor = User.objects.create(username="mentor", role="mentor")
        cls.student = User.objects.create(username="learner", role="student")
        cls.student.student.mentor = cls.mentor
        cls.student.student.save(update_fields=["mentor"])

    def setUp(self):
        self.client.force_login(self.mentor)
        self.url = reverse("screening")
        self.lab = reverse("analytics")
        self.inputs = dict(action="counterfactual", target=30, admission_grade=140, prior_grade=140,
                           fees_current="Yes", debtor="No", scholarship="No", s1_enrolled=6,
                           s1_credited=0, s1_approved=2, s1_evaluations=6, s1_grade=11,
                           s1_without_evaluations=0)

    def search(self, **options):
        response = self.client.post(self.url, {**self.inputs, **options})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def test_search_is_minimum_against_exhaustive_grid_and_does_not_write(self):
        for term in (1, 2):
            model = load_model()[str(term)]
            prior = {} if term == 1 else dict(s2_enrolled=8, s2_approved=2, s2_credited=0,
                                               s2_evaluations=7, s2_grade=11, s2_without_evaluations=2)
            result = self.search(**prior, student_id=self.student.student.pk)
            self.assertEqual(result["limit"], 6)
            values = {**self.inputs, **prior, "fees_current":1, "debtor":0, "scholarship":0}
            scores = {}
            for n in range(2, 7):
                for j in range(22, 41):
                    values[f"s{term}_approved"] = n
                    values[f"s{term}_grade"] = j / 2
                    score = predict(model, [values[k] for k in model["features"]])
                    scores[n,j/2] = score
            matches = [(n,g) for (n,g),v in scores.items() if v < .30]
            self.assertTrue(matches)
            cost = lambda pair: ((pair[0]-2) / values[f"s{term}_enrolled"] + (pair[1]-11)/20,
                                 (pair[0]!=2)+(pair[1]!=11), scores[pair])
            first = result["plans"][0]
            self.assertEqual((first["units"], first["grade"]), min(matches, key=cost))
            for plan in result["plans"]:
                score = scores[plan["units"], plan["grade"]]
                self.assertLess(score, .30)
                self.assertEqual(plan["score"], round(score*100, 2))
        self.assertFalse(AcademicSnapshot.objects.exists())
        self.assertFalse(Alert.objects.exists())

    def test_locks_and_target_boundaries(self):
        self.assertEqual(self.search(lock_grade=1)["plans"][0]["grade"], 11)
        self.assertEqual(self.search(lock_units=1)["status"], "unreachable")
        self.assertEqual(self.search(target=80)["status"], "below")
        miss = self.search(target=1)
        self.assertEqual(miss["plans"], [])
        self.assertEqual(miss["closest"]["score"], 6.58)
        self.assertEqual(self.search(s1_evaluations=2, lock_grade=1)["checked"], 0)
        for bad in ({"target":0},{"target":"NaN"},{"target":100},{"s1_approved":7},{"s2_grade":12}):
            self.assertEqual(self.client.post(self.url, {**self.inputs, **bad}).status_code, 400)

    def test_access(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(self.lab).status_code, 403)
        self.assertEqual(self.client.post(self.url, self.inputs).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(self.lab).status_code, 302)

    def test_report_matches_served_models(self):
        report = self.client.get(self.lab).json()
        for key, model in load_model().items():
            term = report["terms"][key]
            matrix = term["matrix"]
            self.assertEqual(matrix[str(term["cutoff"])], [model["metrics"][k] for k in ("tn","fp","fn","tp")])
            self.assertAlmostEqual(term["auc"], model["metrics"]["auc"])
            self.assertEqual(sum(row[2] for row in term["calibration"]), report["test"])
            last = report["test"]
            for i in range(1, 100):
                tn, fp, fn, tp = matrix[str(i)]
                self.assertEqual(tp+fn, report["positives"])
                self.assertEqual(tn+fp+fn+tp, report["test"])
                self.assertLessEqual(tp+fp, last)
                last = tp+fp
            self.assertEqual(len(term["comparison"]), 4)
            self.assertEqual(term["comparison"][0]["matrix"], matrix["50"])
            for row in term["comparison"]:
                self.assertEqual(len(row["folds"]), 5)
                self.assertAlmostEqual(sum(row["folds"])/5, row["mean"])
            for row in term["summary"]:
                self.assertAlmostEqual(row["mean"], model["shap"]["global"][row["index"]])
            for i, row in enumerate(term["correlation"]):
                self.assertEqual(len(row), len(term["features"]))
                self.assertEqual(row[i], 1)

    def test_stale_report_fails_closed(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "dropout.json"
            path.write_bytes(Path(settings.RISK_MODEL_PATH).read_bytes())
            with self.settings(RISK_MODEL_PATH=path):
                self.assertEqual(self.client.get(self.lab).status_code, 503)
                path.with_name("analytics.json").write_text('{"schema":1,"model":"outdated"}')
                self.assertEqual(self.client.get(self.lab).status_code, 503)
