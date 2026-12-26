"""Offline UCI 697 benchmark. Run with python benchmark_dropout.py."""
import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.base import clone
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, balanced_accuracy_score, confusion_matrix,
                             f1_score, precision_score, recall_score, roc_auc_score)
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parent / "ml_models"
SOURCE = "https://archive.ics.uci.edu/static/public/697/predict+students+dropout+and+academic+success.zip"
DIGEST = "e90e55fd65ec462ae283ebeb2cca409319e3460ed898d8754f62fb35cc83a65d"
SEED = 42


def benchmark():
    path = ROOT / "uci697.zip"
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Unexpected UCI archive. Verify the download and schema.")
    data = pd.read_csv(path, sep=";")
    assert data.Target.value_counts().to_dict() == {"Graduate": 2209, "Dropout": 1421, "Enrolled": 794}
    y = (data.Target == "Dropout").astype(int)
    train, test = train_test_split(data.index, stratify=data.Target, test_size=0.2, random_state=SEED)
    assert not set(train).intersection(test)
    cv = StratifiedKFold(5, shuffle=True, random_state=SEED)
    candidates = {
        "logistic": make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)),
        "forest": RandomForestClassifier(n_estimators=200, min_samples_leaf=5, random_state=SEED),
        "boosting": HistGradientBoostingClassifier(max_iter=100, max_leaf_nodes=15, random_state=SEED),
    }
    report = {
        "source": SOURCE, "sha256": DIGEST, "sklearn": sklearn.__version__, "seed": SEED,
        "target": "Dropout vs Graduate or Enrolled at normal course duration",
        "training": data.Target.loc[train].value_counts().to_dict(),
        "test": data.Target.loc[test].value_counts().to_dict(),
        "majority_accuracy": float(1 - y.loc[test].mean()),
        "threshold": 0.5, "selection": "Highest mean five-fold training F1 within each semester",
        "semesters": {},
    }
    features = ["Admission grade", "Previous qualification (grade)"]
    for term in ("1st", "2nd"):
        features += [c for c in data if c.startswith(f"Curricular units {term} sem (")]
        assert len(features) == (8 if term == "1st" else 14)
        X = data[features]
        assert np.isfinite(X).all().all()
        scores = {key: float(cross_val_score(estimator, X.loc[train], y.loc[train],
                                             cv=cv, scoring="f1").mean())
                  for key, estimator in candidates.items()}
        winner = max(scores, key=scores.get)
        model = clone(candidates[winner]).fit(X.loc[train], y.loc[train])
        artifact = ROOT / f"uci697_{term}.joblib"
        joblib.dump(model, artifact, compress=3)
        # Round-trip the locally fitted estimator before scoring.
        restored = joblib.load(artifact)
        prob = restored.predict_proba(X.loc[test])[:, 1]
        pred = (prob >= 0.5).astype(int)
        truth = y.loc[test]
        tn, fp, fn, tp = confusion_matrix(truth, pred).ravel().tolist()
        report["semesters"][term] = {
            "features": features.copy(), "cv_f1": scores, "selected": winner,
            "accuracy": accuracy_score(truth, pred), "balanced_accuracy": balanced_accuracy_score(truth, pred),
            "precision": precision_score(truth, pred), "recall": recall_score(truth, pred),
            "f1": f1_score(truth, pred), "roc_auc": roc_auc_score(truth, prob),
            "tn": tn, "fp": fp, "fn": fn, "tp": tp,
        }
    output = json.dumps(report, indent=2, allow_nan=False)
    (ROOT / "uci697_results.json").write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        benchmark()
