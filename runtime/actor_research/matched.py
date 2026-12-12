"""Exact sensitivity summaries for paired, discrete outcomes in small panels."""
from __future__ import annotations

from collections import Counter
from fractions import Fraction


def contrast(differences, *, unit=1):
    """Assume exchangeable treatments within an independent block under the null.

    Sign flips preserve ties and each paired magnitude. Count the exact
    two-sided tail of the sum, using integral score units to avoid roundoff.
    """
    values = tuple(differences)
    if (not 2 <= len(values) <= 64 or type(unit) is not int or unit < 1 or unit > 10_000
            or any(type(x) is not int or abs(x) > 128 for x in values)):
        raise ValueError("Expected bounded, paired integer outcomes")
    counts = Counter({0: 1})
    for d in values:
        after = Counter()
        for score, n in counts.items():
            after[score + d] += n
            after[score - d] += n
        counts = after
    total = sum(values)
    extreme = sum(n for s, n in counts.items() if abs(s) >= abs(total))
    n = len(values)
    others = [(total - d) / ((n - 1) * unit) for d in values]
    return dict(delta=total / (n * unit), blocks=n, better=sum(d > 0 for d in values),
                worse=sum(d < 0 for d in values), tied=values.count(0), assignments=2 ** n,
                extreme=extreme, p=extreme / 2 ** n, leave_one_out=[min(others), max(others)])


def family(series):
    """Holm step-down across all supplied outcomes and treatment pairs."""
    if not 1 <= len(series) <= 1024:
        raise ValueError("Expected a bounded family of paired contrasts")
    results = {name: contrast(diffs, unit=unit) for name, (diffs, unit) in series.items()}
    ordered = sorted(results.values(), key=lambda r: Fraction(r["extreme"], r["assignments"]))
    last = Fraction(0)
    for i, row in enumerate(ordered):
        p = Fraction(row["extreme"], row["assignments"])
        last = min(Fraction(1), max(last, (len(results) - i) * p))
        row["holm"] = float(last)
    return results
