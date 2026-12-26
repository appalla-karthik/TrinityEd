"""Shared UCI 697 input order and portable gradient boosting inference."""
import math
from struct import pack, unpack

BASE = {
    "admission_grade": "Admission grade",
    "prior_grade": "Previous qualification (grade)",
    "fees_current": "Tuition fees up to date",
    "debtor": "Debtor",
    "scholarship": "Scholarship holder",
}
UNITS = ("credited", "enrolled", "evaluations", "approved", "grade", "without_evaluations")


def fields(term):
    names = BASE.copy()
    for index, suffix in enumerate(("1st", "2nd")[:term], 1):
        for key in UNITS:
            names[f"s{index}_{key}"] = f"Curricular units {suffix} sem ({key.replace('_', ' ')})"
    return names


def as_float32(values):
    # sklearn's decision trees compare single-precision inputs to double thresholds.
    return [unpack("f", pack("f", value))[0] for value in values]


def predict(model, values):
    x = as_float32(values)
    total = model["bias"]
    for tree in model["trees"]:
        node = tree
        while isinstance(node, list):
            feature, split, left, right = node
            node = left if x[feature] <= split else right
        total += node
    return 1 / (1 + math.exp(-total))
