"""Which immediate controls were offered to this owner when the field agenda was empty?"""
from __future__ import annotations

from collections import Counter

from actor_autonomy.director import Pause
from . import rests


# Only no-argument interactions. An indexed offer, speech in another lane
# or a destination for a possible journey needs a different denominator.
DIRECT = ("job", "begin", "salvage", "pickup", "ring", "transform", "interact", "rescue", "torch")
STAGES = {
    "civilian": ("day", "night"),
    "marked": ("day_short", "day_ready", "night_human", "cooling", "visible", "alone"),
}
COLUMNS = ("seconds", "with_choice", *DIRECT)


def stage(x):
    if x["phase"] not in ("day", "night"):
        raise ValueError("A field pause requires an active watch")
    if x["role"] == "villager":
        return x["phase"]
    if x["phase"] == "day":
        return "day_ready" if x["runes"] >= 3 else "day_short"
    if not x["night_form"]:
        return "night_human"
    if x["cooling"]:
        return "cooling"
    # Visibility refers to the adapter's current list of uninjured,
    # non-flying people. No inference about who is behind that appearance.
    return "visible" if x["visible"] else "alone"


def controls(frame):
    if "vigil.interact" not in frame.legal:
        return ()
    x = frame.facts
    return tuple(action for action in DIRECT if x["can." + action]
                 and (action != "rescue" or x["item.bandage"])
                 and (action != "interact" or not x["night_form"] or not x["cooling"]))


class Observer:
    """Accumulate seconds by stage and mask, without copying a frame or an actor handle."""
    def __init__(self):
        self.boundary = None
        self.periods = 0
        self.data = {}

    def __call__(self, pause: Pause):
        f = pause.before
        if self.boundary is None:
            self.boundary = f.boundary[:2]
        elif self.boundary != f.boundary[:2]:
            raise ValueError("A pause observer belongs to one guest in one watch")
        if pause.cause != "no_goal" or pause.purpose not in rests.FIELD:
            return
        self.periods += 1
        values = self.data.setdefault(stage(f.facts), Counter())
        values["seconds"] += pause.seconds
        options = controls(f)
        if options:
            values["with_choice"] += pause.seconds
            for op in options:
                values[op] += pause.seconds

    def export(self):
        return {"periods": self.periods, "stages": {
            name: {k: c[k] for k in COLUMNS} for name, c in self.data.items()
        }}


def measure(player):
    report, sample = player["summary"], player["field_choices"]
    exact = rests.joint(report)
    side = "civilian" if report["role"] == "villager" else "marked"
    periods = sum(r["count"] for r in report["rests"]
                  if r["cause"] == "no_goal" and r["purpose"] in rests.FIELD)
    if (not isinstance(sample, dict) or set(sample) != {"periods", "stages"}
            or type(sample["periods"]) is not int or sample["periods"] != periods
            or not isinstance(sample["stages"], dict) or len(sample["stages"]) > periods
            or bool(sample["stages"]) != bool(periods)
            or not sample["stages"].keys() <= set(STAGES[side])):
        raise ValueError("Different field sample")
    counts = Counter(field_profiles=1)
    total = 0.
    for name, row in sample["stages"].items():
        if (not isinstance(row, dict) or set(row) != set(COLUMNS) or not all(rests.seconds(v) for v in row.values())
                or row["with_choice"] > row["seconds"] or max(row[k] for k in DIRECT) > row["with_choice"]
                or sum(row[k] for k in DIRECT) + .00001 < row["with_choice"]
                or name == "cooling" and row["interact"]):
            raise ValueError("Inconsistent field choice durations")
        total += row["seconds"]
        for key, value in row.items():
            counts[f"field_{side}_{name}_{key}"] += value
            counts["field_any_" + key] += value
    if abs(total - exact["field_no_goal_s"]) > (len(report["rests"]) + len(STAGES[side])) * 1e-6:
        raise ValueError("Field sample disagrees with timed intervals")
    return counts
