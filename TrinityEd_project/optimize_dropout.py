"""Tune solely on out-of-fold training predictions, then compare on the old test split."""
import hashlib
import json
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier, HistGradientBoostingClassifier
from sklearn.metrics import (accuracy_score, recall_score, precision_score, f1_score,
                             confusion_matrix, roc_auc_score)
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split
from threadpoolctl import threadpool_limits

from benchmark_dropout import DIGEST, ROOT, SEED
from TrinityEd_app.utils.dropout import fields, predict
from TrinityEd_app.utils.shapley import attach_explanations


def export_node(tree, rate, index=0):
    if tree.children_left[index] == -1:
        return float(tree.value[index, 0, 0] * rate)
    return [int(tree.feature[index]), float(tree.threshold[index]),
            export_node(tree, rate, tree.children_left[index]),
            export_node(tree, rate, tree.children_right[index])]


def metrics(y, p, threshold):
    pred = p >= threshold
    tn, fp, fn, tp = confusion_matrix(y, pred).ravel().tolist()
    return dict(accuracy=accuracy_score(y, pred), recall=recall_score(y, pred),
                precision=precision_score(y, pred), f1=f1_score(y, pred),
                auc=roc_auc_score(y, p), tn=tn, fp=fp, fn=fn, tp=tp)


def train():
    path = ROOT / "uci697.zip"
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Unexpected UCI archive")
    df = pd.read_csv(path, sep=";")
    train_idx, test_idx = train_test_split(df.index, stratify=df.Target, test_size=.2, random_state=SEED)
    y = (df.Target == "Dropout").to_numpy()
    target = y[train_idx]
    cv = StratifiedKFold(5, shuffle=True, random_state=SEED)
    result = {"schema": 1, "source": DIGEST, "terms": {}}
    report = {}
    for term in (1, 2):
        names = fields(term)
        X = df[list(names.values())].to_numpy(dtype=float)
        train = X[train_idx]
        baseline = HistGradientBoostingClassifier(max_leaf_nodes=15, random_state=SEED)
        academic = np.delete(train, [2, 3, 4], axis=1)
        old = cross_val_predict(baseline, academic, target, cv=cv, method="predict_proba")[:, 1]
        base = metrics(target, old, .5)
        choices = []
        for depth, leaf, count in [(2, 15, 120), (3, 12, 110), (4, 20, 100)]:
            model = GradientBoostingClassifier(max_depth=depth, min_samples_leaf=leaf,
                                               n_estimators=count, learning_rate=.06, random_state=SEED)
            prob = cross_val_predict(model, train, target, cv=cv, method="predict_proba")[:, 1]
            for step in range(25, 56):
                threshold = step / 100
                scores = metrics(target, prob, threshold)
                choices.append((scores, threshold, model))
        floor = max(base["accuracy"], max(c[0]["accuracy"] for c in choices) - .007)
        valid = [c for c in choices if c[0]["accuracy"] >= floor and c[0]["recall"] > base["recall"]]
        best, threshold, model = max(valid, key=lambda c: (c[0]["recall"], c[0]["accuracy"]))
        model.fit(train, target)
        item = dict(features=list(names), threshold=threshold,
                    bias=float(np.log(target.mean() / (1 - target.mean()))),
                    trees=[export_node(t.tree_, model.learning_rate) for t in model.estimators_[:, 0]],
                    importance=model.feature_importances_.tolist())
        result["terms"][str(term)] = item
        restored = json.loads(json.dumps(item))
        test = X[test_idx]
        attach_explanations(item, train, test)
        prob = np.array([predict(restored, row) for row in test])
        np.testing.assert_allclose(prob, model.predict_proba(test)[:, 1], atol=1e-12, rtol=0)
        report[str(term)] = dict(baseline_cv=base, selected_cv=best, threshold=threshold,
                                 params=model.get_params(), test=metrics(y[test_idx], prob, threshold))
        item["metrics"] = report[str(term)]["test"]
        print(term, threshold, report[str(term)]["test"], flush=True)
    for filename, data in [("dropout.json", result), ("optimized_results.json", report)]:
        dest = ROOT / filename
        tmp = dest.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, allow_nan=False, indent=2 if data is report else None)+"\n")
        tmp.replace(dest)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        train()
