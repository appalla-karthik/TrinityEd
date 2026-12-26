"""Exact empirical interventional SHAP for the exported shallow boosted trees.

A tree is a sum of leaf values times path indicators. By linearity, each
leaf only needs the distinct features on its path (other players are dummies).
We store counts of training rows satisfying each subset of the path, never
the student records. Contributions and baseline are in raw log-odds.
"""
from functools import lru_cache
from math import comb, exp, isclose

from .dropout import as_float32, predict


def leaves(node, path=()):
    if not isinstance(node, list):
        yield node, path
        return
    index, threshold, left, right = node
    yield from leaves(left, path + ((index, threshold, True),))
    yield from leaves(right, path + ((index, threshold, False),))


def paths(model):
    for tree in model["trees"]:
        yield from leaves(tree)


def build_reference(model, training):
    """Run at export time on the train partition only."""
    import numpy as np
    x = np.asarray(training, dtype=np.float32).astype(float)
    counts = []
    for _, path in paths(model):
        # Repeated splits on one feature must use the same source row.
        bits = {}
        for i, threshold, left in path:
            bits[i] = bits.get(i, True) & ((x[:, i] <= threshold) == left)
        mask = np.zeros(len(x), dtype=int)
        for j, condition in enumerate(bits.values()):
            mask += condition.astype(int) << j
        histogram = np.bincount(mask, minlength=1 << len(bits))
        counts.append([int(sum(histogram[b] for b in range(len(histogram)) if b & s == s))
                       for s in range(len(histogram))])
    return {"size": len(x), "counts": counts}


@lru_cache(maxsize=8192)
def leaf_effects(counts, passed):
    # Coalition S supplies the student's values for S and one reference
    # row for the complement. E[path] is zero if S fails any required test.
    full = len(counts) - 1
    n = full.bit_length()
    v = [counts[full ^ s] / counts[0] if passed & s == s else 0.0
         for s in range(full + 1)]
    return tuple(
        sum((v[s | (1 << j)] - v[s]) / (n * comb(n - 1, s.bit_count()))
            for s in range(full + 1) if not s & (1 << j))
        for j in range(n)
    )


def explain(model, values):
    ref = model["shap"]
    x = as_float32(values)
    base = model["bias"]
    effects = [0.0] * len(x)
    for (weight, path), counts in zip(paths(model), ref["counts"], strict=True):
        bits = {}
        for i, threshold, left in path:
            bits[i] = bits.get(i, True) and ((x[i] <= threshold) == left)
        if (len(counts) != 1 << len(bits) or counts[0] != ref["size"] or counts[0] <= 0
                or any(type(c) is not int or not 0 <= c <= counts[0] for c in counts)):
            raise ValueError("Invalid SHAP reference")
        passed = sum(1 << j for j, ok in enumerate(bits.values()) if ok)
        base += weight * counts[-1] / counts[0]
        for i, effect in zip(bits, leaf_effects(tuple(counts), passed)):
            effects[i] += weight * effect
    raw = base + sum(effects)
    if not isclose(1 / (1 + exp(-raw)), predict(model, values), rel_tol=0, abs_tol=1e-10):
        raise ValueError("SHAP contributions do not reconstruct this score")
    return base, effects


def attach_explanations(model, train, test):
    """Include global mean absolute SHAP on the external benchmark split."""
    import numpy as np
    model["shap"] = build_reference(model, train)
    effects = [explain(model, row)[1] for row in test]
    model["shap"]["global"] = np.mean(np.abs(effects), axis=0).tolist()
    model["shap"]["test_size"] = len(test)
