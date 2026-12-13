"""Check Director intervals and separate task choice from time spent in a ceremony."""
from __future__ import annotations

from collections import Counter
import math


CAUSES = frozenset(("no_goal", "ineligible", "retired", "cooldown", "backoff"))
WAKE = frozenset(("timer", "signal", "boundary", "terminal", "cancelled", "error"))

# The names below belong to Vigil. Unknown reasons must be reviewed before being grouped.
FIELD = {"watch", "no_kit", "lookout", "nightfall"}
COUNCIL = {"council", "ceremony"}
SUPPORT = {"recovery", "workbench"}
SOCIAL = {"conversation", "exchange", "listen", "guard", "backup", "delegate", "warning"}
PURPOSES = FIELD | COUNCIL | SUPPORT | SOCIAL


def seconds(n):
    return type(n) in (int, float) and 0 <= n <= 3600 and math.isfinite(n)


def validate(report):
    causes, waits = report["pause_causes"], report["waits"]
    if (not isinstance(causes, dict) or not isinstance(waits, dict)
            or not causes.keys() <= CAUSES | {"recipe"} or not waits.keys() <= PURPOSES
            or not all(seconds(n) for n in (*causes.values(), *waits.values(), report["waiting_s"]))
            or not seconds(report["seconds"]) or report["waiting_s"] > report["seconds"] + 1e-5
            or abs(sum(causes.values()) - report["waiting_s"]) > 1e-5
            or abs(sum(waits.values()) + causes.get("recipe", 0.) - report["waiting_s"]) > 1e-5):
        raise ValueError("Inconsistent elapsed rest")
    if "rests" not in report:
        return
    rows = report["rests"]
    if type(rows) is not list or len(rows) > len(PURPOSES) * len(CAUSES) * len(WAKE):
        raise ValueError("Unbounded rest groups")
    seen, why, when = set(), Counter(), Counter()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"purpose", "cause", "wake", "count", "seconds"}:
            raise ValueError("Unexpected rest data")
        p, c, w = row["purpose"], row["cause"], row["wake"]
        if (not all(type(v) is str for v in (p, c, w)) or p not in waits or c not in causes or c not in CAUSES
                or w not in WAKE or (p, c, w) in seen or type(row["count"]) is not int
                or not 1 <= row["count"] <= 10**7 or not seconds(row["seconds"])):
            raise ValueError("Invalid or duplicate rest group")
        seen.add((p, c, w))
        why[p] += row["seconds"]
        when[c] += row["seconds"]
    # Each component in a saved trace has been rounded to six decimals.
    tolerance = (len(rows) + 1) * .00000051
    if (set(why) != set(waits) or set(when) != set(causes) - {"recipe"}
            or any(abs(why[k] - n) > tolerance for k, n in waits.items())
            or any(abs(when[k] - causes[k]) > tolerance for k in when)):
        raise ValueError("Rest groups disagree with separate purpose or cause totals")


def field_bounds(report):
    """Possible intersection of field purposes and no-goal pauses for one participant.

    Pauses *in* a job are excluded from both marginals. The bounds are
    descriptive constraints, not a confidence interval or proof of work available.
    """
    validate(report)
    waits = report["waits"]
    field = sum(n for k, n in waits.items() if k in FIELD)
    empty = report["pause_causes"].get("no_goal", 0.)
    high = min(empty, field)
    low = min(high, max(0., empty + field - sum(waits.values())))
    return low, high


def joint(report):
    """Only exact traces may supply event counts. Older amounts remain separate."""
    if "rests" not in report:
        raise ValueError("Missing joint rest observations")
    lo, hi = field_bounds(report)
    result = Counter(rest_profiles=1, field_no_goal_s=0., rest_periods=0)
    for row in report["rests"]:
        if row["purpose"] in FIELD and row["cause"] == "no_goal":
            result["field_no_goal_s"] += row["seconds"]
        result["rest_periods"] += row["count"]
        result["wake_" + row["wake"]] += row["count"]
    eps = (len(report["rests"]) + len(PURPOSES) + 1) * 1e-6
    if not lo - eps <= result["field_no_goal_s"] <= hi + eps:
        raise ValueError("Observed overlap lies outside its feasible range")
    return result
