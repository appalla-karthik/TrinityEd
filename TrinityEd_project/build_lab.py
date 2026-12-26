"""Build aggregate diagnostics offline. No benchmark rows are served by Django."""
import hashlib
import json

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier, HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, brier_score_loss, confusion_matrix,
                             f1_score, precision_recall_curve, roc_auc_score, roc_curve)
from sklearn.model_selection import StratifiedKFold, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from benchmark_dropout import DIGEST, ROOT, SEED
from TrinityEd_app.utils.dropout import fields, predict
from TrinityEd_app.utils.shapley import explain


def counts(y, scores, cutoff):
    return confusion_matrix(y, scores >= cutoff, labels=[0, 1]).ravel().tolist()


def diagnostics(y, scores):
    fpr, tpr, _ = roc_curve(y, scores)
    precision, recall, _ = precision_recall_curve(y, scores)
    bins = np.minimum((scores * 10).astype(int), 9)
    calibration = []
    for b in range(10):
        mask = bins == b
        if mask.any():
            calibration.append([float(scores[mask].mean()), float(y[mask].mean()), int(mask.sum())])
    return dict(auc=roc_auc_score(y, scores), ap=average_precision_score(y, scores),
                roc=np.column_stack([fpr, tpr]).round(6).tolist(),
                pr=np.column_stack([recall[::-1], precision[::-1]]).round(6).tolist(),
                brier=brier_score_loss(y, scores), calibration=calibration,
                matrix={str(i): counts(y, scores, i / 100) for i in range(1, 100)})


def compare(x, y, test, truth, params, deployed):
    folds = StratifiedKFold(5, shuffle=True, random_state=SEED)
    models = {
        "Gradient boosting": GradientBoostingClassifier(**params),
        "Histogram boosting": HistGradientBoostingClassifier(max_leaf_nodes=15, random_state=SEED),
        "Random forest": RandomForestClassifier(n_estimators=200, min_samples_leaf=5, random_state=SEED),
        "Logistic regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)),
    }
    results = []
    for i, (name, estimator) in enumerate(models.items()):
        f1 = []
        for train, valid in folds.split(x, y):
            estimator.fit(x[train], y[train])
            f1.append(float(f1_score(y[valid], estimator.predict_proba(x[valid])[:, 1] >= .5)))
        scores = estimator.fit(x, y).predict_proba(test)[:, 1]
        if i == 0:
            np.testing.assert_allclose(scores, deployed, atol=1e-12, rtol=0)
            scores = deployed
        results.append(dict(name=name, folds=f1, mean=float(np.mean(f1)), std=float(np.std(f1)),
                            auc=roc_auc_score(truth, scores), matrix=counts(truth, scores, .5)))
    return results


def summary(term, x):
    shap = np.asarray([explain(term, row)[1] for row in x])
    means = np.abs(shap).mean(axis=0)
    np.testing.assert_allclose(means, term["shap"]["global"], atol=1e-12, rtol=0)
    return [dict(index=int(i), mean=float(means[i]),
                 quantiles=np.percentile(shap[:, i], [5, 25, 50, 75, 95]).round(6).tolist(),
                 positive=int((shap[:, i] > 0).sum())) for i in np.argsort(-means)]


def build():
    path = ROOT / "uci697.zip"
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Unexpected UCI archive")
    raw = (ROOT / "dropout.json").read_bytes()
    models = json.loads(raw)
    params = json.loads((ROOT / "optimized_results.json").read_bytes())
    data = pd.read_csv(path, sep=";")
    train, test = train_test_split(data.index, stratify=data.Target, test_size=.2, random_state=SEED)
    y = (data.Target == "Dropout").to_numpy()
    report = dict(schema=1, model=hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest(), train=len(train), test=len(test),
                  positives=int(y[test].sum()), seed=SEED, terms={})
    for key, model in models["terms"].items():
        names = fields(int(key))
        assert list(names) == model["features"] and models["source"] == DIGEST
        x = data[list(names.values())].to_numpy(dtype=float)
        scores = np.array([predict(model, row) for row in x[test]])
        result = diagnostics(y[test], scores)
        result["cutoff"] = round(model["threshold"] * 100)
        assert result["matrix"][str(result["cutoff"])] == [model["metrics"][k] for k in ("tn","fp","fn","tp")]
        result["comparison"] = compare(x[train], y[train], x[test], y[test], params[key]["params"], scores)
        result["correlation"] = np.corrcoef(x[train], rowvar=False).round(5).tolist()
        result["features"] = list(names)
        result["summary"] = summary(model, x[test])
        report["terms"][key] = result
        print(key, result["auc"], result["ap"], result["brier"], flush=True)
    dest = ROOT / "analytics.json"
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8")
    tmp.replace(dest)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        build()
