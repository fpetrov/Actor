"""Small paired experiments. The unit of uncertainty is a seed, not a player."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
import math
import random
from statistics import fmean


def quantile(values, p):
    if not 0 <= p <= 1:
        raise ValueError("Invalid percentile")
    seq = sorted(values)
    if not seq:
        return None
    place = (len(seq) - 1) * p
    left = int(place)
    return seq[left] + (seq[math.ceil(place)] - seq[left]) * (place - left)


def blocks(pairs: Iterable[tuple[int, float]]):
    groups = defaultdict(list)
    for seed, value in pairs:
        if type(seed) is not int or not math.isfinite(value):
            raise ValueError("Expected integer blocks and finite measurements")
        groups[seed].append(value)
    return {k: fmean(v) for k, v in groups.items()}


def paired(a: Mapping[int, float], b: Mapping[int, float], *, draws=2000, seed=417):
    """Percentile bootstrap of paired mean differences, conditional on fitted policies."""
    if not a or a.keys() != b.keys() or type(draws) is not int or not 100 <= draws <= 10000:
        raise ValueError("Expected matching nonempty blocks and a bounded resampling budget")
    delta = [a[s] - b[s] for s in sorted(a)]
    if not all(math.isfinite(v) for v in delta):
        raise ValueError("Non-finite block difference")
    n = len(delta)
    out = {"blocks": n, "delta": fmean(delta), "ci95": None}
    if n >= 2:
        rng = random.Random(seed)
        means = [fmean(rng.choices(delta, k=n)) for _ in range(draws)]
        out["ci95"] = [quantile(means, .025), quantile(means, .975)]
    return out


def factorial(reference, first, second, both):
    """Main effects and difference-in-differences for four paired cells."""
    if not reference or not (reference.keys() == first.keys() == second.keys() == both.keys()):
        raise ValueError("Require the same nonempty blocks in all four cells")
    def average(a, b):
        return {k: (a[k] + b[k]) / 2 for k in reference}
    return {
        "first": paired(average(first, both), average(reference, second)),
        "second": paired(average(second, both), average(reference, first)),
        "interaction": paired({k: both[k] - second[k] for k in reference},
                              {k: first[k] - reference[k] for k in reference}),
    }


def rounded(value, digits=6):
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("Cannot report a non-finite statistic")
        return round(value, digits)
    if isinstance(value, (list, tuple)):
        return [rounded(v, digits) for v in value]
    if isinstance(value, dict):
        return {str(k): rounded(v, digits) for k, v in value.items()}
    return value
