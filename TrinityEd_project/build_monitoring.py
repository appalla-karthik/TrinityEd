"""Rebuild monitoring references from the same verified split as the live models."""
import hashlib
import json

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.model_selection import StratifiedKFold, train_test_split
from threadpoolctl import threadpool_limits

from benchmark_dropout import DIGEST, ROOT, SEED
from build_lab import counts
from optimize_dropout import export_node
from TrinityEd_app.utils.dropout import fields, predict


def profile(values):
    unique = np.unique(values)
    edges = unique[1:] if len(unique) <= 10 else np.unique(np.quantile(values, np.arange(.1, 1, .1)))
    edges = edges[edges > unique[0]]
    buckets = np.searchsorted(edges, values, side="right")
    return dict(low=float(unique[0]), high=float(unique[-1]), edges=edges.tolist(),
                counts=np.bincount(buckets, minlength=len(edges)+1).tolist())


def refits(x, y, params, test):
    result = []
    for fit, _ in StratifiedKFold(5, shuffle=True, random_state=SEED).split(x, y):
        model = GradientBoostingClassifier(**params).fit(x[fit], y[fit])
        rate = y[fit].mean()
        item = dict(bias=float(np.log(rate / (1-rate))),
                    trees=[export_node(t.tree_, model.learning_rate) for t in model.estimators_[:,0]])
        np.testing.assert_allclose([predict(item, row) for row in test], model.predict_proba(test)[:,1],
                                   atol=1e-12, rtol=0)
        result.append(item)
    return result


def build():
    archive = ROOT / "uci697.zip"
    if hashlib.sha256(archive.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Unexpected benchmark archive")
    data = pd.read_csv(archive, sep=";")
    train, test = train_test_split(data.index, stratify=data.Target, test_size=.2, random_state=SEED)
    y = (data.Target == "Dropout").to_numpy()
    params = json.loads((ROOT / "optimized_results.json").read_bytes())
    raw = (ROOT / "dropout.json").read_bytes().replace(b"\r\n", b"\n")
    exported = json.loads(raw)
    if exported["source"] != DIGEST:
        raise ValueError("Model trained on another dataset")
    report = dict(schema=1, version=hashlib.sha256(raw).hexdigest(), train=len(train), test=len(test), terms={})
    groups = {
        "Gender code": {"Code 0": data.Gender == 0, "Code 1": data.Gender == 1},
        "Age at enrollment": {"Under 25": data["Age at enrollment"] < 25, "25 and above": data["Age at enrollment"] >= 25},
        "Scholarship": {"No": data["Scholarship holder"] == 0, "Yes": data["Scholarship holder"] == 1},
    }
    for key, term in exported["terms"].items():
        names = fields(int(key))
        if term["features"] != list(names):
            raise ValueError("Unexpected feature order")
        x = data[list(names.values())].to_numpy(dtype=float)
        fit = x[train]
        scores = np.array([predict(term, row) for row in x[test]])
        audit = {}
        for title, subsets in groups.items():
            audit[title] = {}
            for label, subset in subsets.items():
                mask = subset.to_numpy()[test]
                audit[title][label] = counts(y[test][mask], scores[mask], term["threshold"])
        mean, scale = fit.mean(axis=0), fit.std(axis=0)
        scale[scale == 0] = 1
        z = (fit - mean) / scale
        clusters = KMeans(n_clusters=24, random_state=SEED, n_init=10).fit(z)
        distance = clusters.transform(z).min(axis=1)
        support = dict(mean=mean.tolist(), scale=scale.tolist(), centers=clusters.cluster_centers_.tolist(),
                       limit=float(np.quantile(distance, .99)))
        report["terms"][key] = dict(groups=audit, support=support, features=list(names),
            profiles=[profile(column) for column in fit.T],
            folds=refits(fit, y[train], params[key]["params"], x[test]))
        print("Verified semester", key, audit, flush=True)
    dest = ROOT / "monitoring.json"
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, allow_nan=False, separators=(",",":"))+"\n", encoding="utf-8")
    tmp.replace(dest)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        build()
