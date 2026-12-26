"""Replay the benchmark through Django without persisting any student records."""
import os
import json
import hashlib

import django
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

from benchmark_dropout import DIGEST, ROOT, SEED

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "TrinityEd_project.settings")
django.setup()

from TrinityEd_app.models import AcademicSnapshot, Student
from TrinityEd_app.utils.ml_models import load_model, assess
from TrinityEd_app.utils.dropout import fields
from TrinityEd_app.utils.shapley import build_reference, explain


def verify():
    path = ROOT / "uci697.zip"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == DIGEST
    df = pd.read_csv(path, sep=";")
    train, test = train_test_split(df.index, stratify=df.Target, test_size=.2, random_state=SEED)
    model = load_model()
    report = json.loads((ROOT / "optimized_results.json").read_text())
    for term in (1, 2):
        selected = model[str(term)]
        ref = selected["shap"]
        X = df[list(fields(term).values())].to_numpy(dtype=float)
        reference = build_reference(selected, X[train])
        assert all(ref[k] == v for k, v in reference.items()), "SHAP background differs from training partition"
        counts = dict(tp=0, tn=0, fp=0, fn=0)
        effects = []
        for row in df.loc[test].to_dict("records"):
            student = Student(name="Verification")
            AcademicSnapshot(student=student, **{k: row[v] for k, v in fields(term).items()})
            prediction = assess(student, model)
            assert prediction["semester"] == term
            base, contributions = explain(selected, [row[key] for key in fields(term).values()])
            reconstructed = 100 / (1 + np.exp(-(base + sum(contributions))))
            assert abs(reconstructed - prediction["risk_score"]) <= .0050001
            effects.append(contributions)
            flag = prediction["flagged"]
            correct = flag == (row["Target"] == "Dropout")
            counts[("t" if correct else "f") + ("p" if flag else "n")] += 1
        expected = report[str(term)]["test"]
        assert all(expected[k] == v for k, v in counts.items()), counts
        assert len(effects) == ref["test_size"]
        np.testing.assert_allclose(np.mean(np.abs(effects), axis=0), ref["global"], atol=1e-10, rtol=0)
        print(f"Semester {term} matched {counts}, {len(effects)} SHAP explanations and global means")


if __name__ == "__main__":
    verify()
