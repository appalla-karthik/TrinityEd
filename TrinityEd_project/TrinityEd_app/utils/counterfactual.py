"""Exact search on the stated academic grid. Does not write to a student record."""
from math import floor
from .dropout import predict


def splits(node, index):
    if isinstance(node, list):
        feature, threshold, left, right = node
        if feature == index:
            yield floor(threshold) + 1
        yield from splits(left, index)
        yield from splits(right, index)


def alternatives(record, model, target, lock_units=False, lock_grade=False):
    term = record.semester
    prefix = f"s{term}_"
    keys = model["features"]
    vector = [getattr(record, name) for name in keys]
    unit_idx, grade_idx = (keys.index(prefix + name) for name in ("approved", "grade"))
    units, grade = vector[unit_idx], vector[grade_idx]
    enrolled = getattr(record, prefix + "enrolled")
    available = enrolled - getattr(record, prefix + "without_evaluations")
    evaluated = getattr(record, prefix + "evaluations")
    cap = max(units, min(available, evaluated))
    start = predict(model, vector)
    result = dict(semester=term, current=round(start * 100, 2), target=target, units=units,
                  grade=grade, limit=cap, plans=[], checked=0)
    if start < target / 100:
        return dict(result, status="below")

    # On each interval between tree splits all scores are identical, so its
    # smallest admissible integer always dominates every larger one.
    options = {units}
    if not lock_units and cap > units:
        options.add(units + 1)
        for tree in model["trees"]:
            options.update(n for n in splits(tree, unit_idx) if units < n <= cap)
    grades = {grade}
    if not lock_grade:
        grades.update(k / 2 for k in range(max(20, floor(grade * 2) + 1), 41))

    candidates = []
    for n in sorted(options):
        for g in sorted(grades):
            if n == units and g == grade:
                continue
            if n == 0 or g < 10:
                continue
            vector[unit_idx], vector[grade_idx] = n, g
            score = predict(model, vector)
            result["checked"] += 1
            if score < start:
                candidates.append((n, g, score))

    def plan(row):
        n, g, score = row
        return dict(units=n, grade=g, score=round(100 * score, 2), drop=round(100 * (start-score), 2))

    def cost(row):
        n, g, score = row
        return ((n - units) / max(1, enrolled) + (g - grade) / 20,
                int(n != units) + int(g != grade), score, n, g)

    matches = sorted((row for row in candidates if row[2] < target / 100), key=cost)
    if not matches:
        if candidates:
            result["closest"] = plan(min(candidates, key=lambda row: (row[2], cost(row))))
        return dict(result, status="unreachable")

    # The cheapest qualifying grade for each pass count. Omit alternatives
    # that require at least as much of both inputs as a cheaper solution.
    frontier = []
    for row in matches:
        if not any(n <= row[0] and g <= row[1] for n, g, _ in frontier):
            frontier.append(row)
    result["plans"] = [plan(row) for row in frontier[:3]]
    best = min(candidates, key=lambda row: (row[2], cost(row)))
    if best[2] < matches[0][2] and best not in frontier[:3]:
        result["lowest"] = plan(best)
    return dict(result, status="found")
