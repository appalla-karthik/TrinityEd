"""Versioned screening history and aggregate diagnostics, independent of live alerts."""
import json
import logging
import math
from bisect import bisect_right
from functools import lru_cache
from pathlib import Path

from django.conf import settings

from .forms import feature_label
from .models import RiskEvent
from .utils.dropout import predict, fields
from .utils.ml_models import check_tree
from .utils.shapley import explain

logger = logging.getLogger(__name__)
MIN_SAMPLE = 30


@lru_cache(maxsize=2)
def read_reference(path, modified, version):
    data = json.loads(path.read_bytes())
    if data["schema"] != 1 or data["version"] != version:
        return None
    for key in ("1", "2"):
        item = data["terms"][key]
        names = list(fields(int(key)))
        support = item["support"]
        if (item["features"] != names or len(item["folds"]) != 5 or not support["centers"]
                or len(item["profiles"]) != len(names) or not item["groups"]
                or any(len(row) != len(names) for row in [support["mean"], support["scale"], *support["centers"]])
                or not all(v > 0 for v in support["scale"]) or not support["limit"] > 0):
            raise ValueError("Invalid reference dimensions")
        for binning in item["profiles"]:
            if (len(binning["edges"]) + 1 != len(binning["counts"]) or
                    sum(binning["counts"]) != data["train"] or binning["low"] > binning["high"]):
                raise ValueError("Invalid reference histogram")
        for fold in item["folds"]:
            if not math.isfinite(fold["bias"]) or not fold["trees"]:
                raise ValueError("Invalid refit")
            for tree in fold["trees"]:
                check_tree(tree, len(names))
    return data


def reference(version):
    path = Path(settings.RISK_MODEL_PATH).with_name("monitoring.json")
    try:
        return read_reference(path, path.stat().st_mtime_ns, version)
    except (OSError, TypeError, ValueError, KeyError, ArithmeticError):
        logger.warning("Monitoring reference unavailable", exc_info=True)
        return None


def diagnostics(model, semester, values):
    report = reference(model["version"])
    if not report:
        return None
    term = report["terms"][str(semester)]
    support = term["support"]
    outside = [dict(feature=feature_label(name), low=p["low"], high=p["high"], value=v)
               for name, v, p in zip(term["features"], values, term["profiles"])
               if v < p["low"] or v > p["high"]]
    z = [(v-m)/s for v, m, s in zip(values, support["mean"], support["scale"])]
    distance = min(math.dist(z, center) for center in support["centers"])
    scores = [predict(fold, values) for fold in term["folds"]]
    votes = sum(v >= model["threshold"] for v in scores)
    flagged = predict(model, values) >= model["threshold"]
    return dict(low=round(100*min(scores), 2), high=round(100*max(scores), 2), votes=votes,
                disagreement=votes != (5 if flagged else 0), outside=outside,
                distance=round(distance, 3), limit=round(support["limit"], 3),
                unusual=bool(outside) or distance > support["limit"])


def observation(record, selected, source):
    keys = selected["features"]
    values = [getattr(record, name) for name in keys]
    base, effects = explain(selected, values)
    return dict(semester=record.semester, version=selected["version"], source=source,
                score=predict(selected, values), cutoff=selected["threshold"],
                inputs=dict(zip(keys, values)), baseline=base, effects=dict(zip(keys, effects)),
                checks=diagnostics(selected, record.semester, values))


def record_event(record, models, source, using="default"):
    if not models:
        return
    selected = models[str(record.semester)]
    if not selected.get("shap"):
        return
    events = RiskEvent.objects.using(using)
    last = events.filter(snapshot_id=record.pk).order_by("-pk").first()
    if last and last.version == selected["version"] and last.inputs == {
        key: getattr(record, key) for key in selected["features"]
    }:
        return
    events.create(snapshot_id=record.pk, **observation(record, selected, source))


def drift(profile, values):
    actual = [0] * len(profile["counts"])
    for value in values:
        actual[bisect_right(profile["edges"], value)] += 1
    # Add a half-observation in each bin to handle empty categories.
    def smooth(counts):
        total = sum(counts) + .5 * len(counts)
        return [(c+.5)/total for c in counts]
    expected = profile["counts"]
    psi = sum((a-b)*math.log(a/b) for a, b in zip(smooth(actual), smooth(expected)))
    return dict(psi=psi if len(values) >= MIN_SAMPLE else None, actual=actual, expected=expected,
                edges=profile["edges"], outside=sum(v < profile["low"] or v > profile["high"] for v in values))


def measures(matrix):
    tn, fp, fn, tp = matrix
    n = sum(matrix)
    return dict(n=n, positive=tp+fn, flagged=tp+fp, accuracy=(tp+tn)/n if n else None,
                recall=tp/(tp+fn) if tp+fn else None, fpr=fp/(fp+tn) if fp+tn else None,
                precision=tp/(tp+fp) if tp+fp else None, matrix=matrix)
