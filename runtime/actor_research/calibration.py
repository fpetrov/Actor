"""Compare finite action scorers for a complete cyclic orbit of a public question.

The only inputs are scores for the permitted labels. No prompts from a live
participant or saved model state enter a fitted position correction.
"""
from __future__ import annotations

import math
from statistics import fmean

from . import cognition


WIDTHS = range(2, len(cognition.LETTERS) + 1)
METHODS = ("direct", "blank", "prior", "pair", "cycle")


def centre(scores):
    if len(scores) not in WIDTHS or any(type(x) not in (int, float) or not -1e4 < x < 1e4 for x in scores):
        raise ValueError("Invalid label vector")
    average = fmean(scores)
    return [round(x - average, 9) for x in scores]


def check(scores, n):
    if len(scores) != n or n not in WIDTHS or any(type(x) not in (int, float) or not -1e4 < x < 1e4
                                                 for x in scores) or abs(math.fsum(scores)) > 1e-7:
        raise ValueError("Expected centred logits for the available actions")


def baseline(rows, n):
    """Estimate an additive effect for each letter. Rows contain no target or answer."""
    if not rows:
        raise ValueError("Missing calibration data")
    for row in rows:
        check(row, n)
    return tuple(fmean(values) for values in zip(*rows, strict=True))


def by_meaning(scores, shift, offsets):
    """Column j at shift i represents the action at (j + i) mod n in the original."""
    n = len(scores)
    check(scores, n)
    check(offsets, n)
    return tuple(scores[(i-shift) % n] - offsets[(i-shift) % n] for i in range(n))


def decide(ordered, shift):
    """First maximum in the displayed order. No alphabetical tie break for direct choices."""
    n = len(ordered)
    return max(((i + shift) % n for i in range(n)), key=ordered.__getitem__)


def decisions(labels, rows, blank, prior):
    """Return original semantic indices for each starting order, never raw letter IDs."""
    n = len(labels)
    if len(rows) != n or len(set(labels)) != n or n not in WIDTHS:
        raise ValueError("Require every cyclic shift of an unambiguous menu")
    result = {}
    for name, offsets in (("direct", (0.,) * n), ("blank", blank), ("prior", prior)):
        aligned = [by_meaning(r, i, offsets) for i, r in enumerate(rows)]
        result[name] = [decide(x, i) for i, x in enumerate(aligned)]
        if name == "direct":
            original = aligned

    def pooled(selected):
        means = [fmean(values) for values in zip(*selected, strict=True)]
        return min(range(n), key=lambda i: (-means[i], labels[i]))

    result["cycle"] = [pooled(original)] * n
    result["pair"] = [pooled((r, original[(i + n // 2) % n])) for i, r in enumerate(original)]
    return result


def metrics(cases, orders):
    """Weight public questions equally. Each question gives equal weight to all its shifts."""
    if not cases or len(cases) != len(orders):
        raise ValueError("Missing answers or cases")
    fixed, diagnostic = [], []
    for case, selected in zip(cases, orders, strict=True):
        n = len(case.options)
        if (n not in WIDTHS or len(selected) != n
                or any(type(i) is not int or not 0 <= i < n for i in selected)):
            raise ValueError("Invalid semantic index")
        if case.target is None:
            fixed.append((len(set(selected)) == 1, sum(i == s for s, i in enumerate(selected)) / n))
        else:
            diagnostic.append((sum(i == case.target for i in selected) / n, 1 / n, case.group))
    if not fixed or not diagnostic:
        raise ValueError("Need strategic choices and answerable diagnostics")
    return dict(stable=sum(s for s, _ in fixed), choices=len(fixed),
                first_rate=fmean(v for _, v in fixed), questions=len(diagnostic),
                accuracy=fmean(x for x, _, _ in diagnostic), uniform=fmean(u for _, u, _ in diagnostic),
                perfect=sum(x == 1 for x, _, _ in diagnostic),
                groups={k: fmean(x for x, _, name in diagnostic if k == name) for k in sorted({t[-1] for t in diagnostic})})


def clears(row, direct):
    return (row["choices"] == 35 and row["questions"] == 96 and row["stable"] >= 18
            and row["first_rate"] <= .75 and row["accuracy"] - max(direct["accuracy"], row["uniform"]) >= .05 - 1e-12)
