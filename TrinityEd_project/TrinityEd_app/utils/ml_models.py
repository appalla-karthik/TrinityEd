"""Dropout screening using the same feature order as optimize_dropout.py."""
from functools import lru_cache
import json
from hashlib import sha256
import logging
import math
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError

from .dropout import fields, predict

TITLE = "Academic risk review"
logger = logging.getLogger(__name__)


def check_tree(node, width):
    if isinstance(node, list):
        index, split, left, right = node
        if type(index) is not int or not 0 <= index < width or not math.isfinite(split):
            raise ValueError("Invalid split")
        check_tree(left, width)
        check_tree(right, width)
    elif not math.isfinite(node):
        raise ValueError("Invalid leaf")


@lru_cache(maxsize=2)
def read_model(path, modified):
    raw = path.read_text(encoding="utf-8")
    data = json.loads(raw)
    version = sha256(raw.encode()).hexdigest()
    if data["schema"] != 1:
        raise ValueError("Unsupported dropout model")
    for term in (1, 2):
        m = data["terms"][str(term)]
        m["version"] = version
        names = list(fields(term))
        if (m["features"] != names or not 0.3 < m["threshold"] < 0.8
                or not math.isfinite(m["bias"]) or not m["trees"]
                or len(m["importance"]) != len(names) or not all(map(math.isfinite, m["importance"]))):
            raise ValueError("Invalid model parameters")
        for tree in m["trees"]:
            check_tree(tree, len(names))
    return data["terms"]


def load_model():
    path = Path(settings.RISK_MODEL_PATH)
    try:
        return read_model(path, path.stat().st_mtime_ns)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        logger.exception("Dropout model unavailable")
        return None


def assess(student, model):
    row = dict(student_id=student.pk, student_name=student.name, grade_level=student.year,
               risk_score=None, flagged=False, semester=None, threshold=None,
               risk_level="Insufficient data" if model else "Model unavailable",
               primary_risk_factors="—")
    try:
        record = student.academic_snapshot
        record.full_clean(exclude=["student"], validate_unique=False, validate_constraints=False)
    except (ObjectDoesNotExist, ValidationError):
        record = None
    if model and record:
        row.update(score_snapshot(record, model))
    row["risk_level_hyphenated"] = row["risk_level"].lower().replace(" ", "-")
    return row


def score_snapshot(record, model):
    term = record.semester
    selected = model[str(term)]
    values = [getattr(record, key) for key in selected["features"]]
    score = predict(selected, values)
    cutoff = selected["threshold"]
    flagged = score >= cutoff
    enrolled = getattr(record, f"s{term}_enrolled")
    passed = getattr(record, f"s{term}_approved")
    return dict(
        risk_score=round(score * 100, 2), flagged=flagged, semester=term, threshold=cutoff,
        risk_level=("Very High" if score >= .8 else "High" if flagged
                    else "Medium" if score >= .30 else "Low" if score >= .15 else "Very Low"),
        primary_risk_factors=f"Semester {term} · {passed} of {enrolled} units approved",
    )


def sync_alert(student, model):
    from TrinityEd_app.models import Alert

    if not model:
        return
    row = assess(student, model)
    alerts = Alert.objects.filter(student=student, title=TITLE)
    if not row["flagged"]:
        alerts.update(is_read=True, type="info", description="Screening closed. No current review flag.")
        return
    description = (f"Semester {row['semester']} screening for {student.name} — "
                   f"{row['risk_score']} / 100. Verify records before taking any action.")
    alert, created = alerts.get_or_create(
        student=student, title=TITLE,
        defaults={"description": description, "type": "warning", "icon": "warning"},
    )
    if not created and (alert.description != description):
        alert.description = description
        alert.type = "warning"
        alert.is_read = False
        alert.save(update_fields=["description", "type", "is_read"])
