"""Explicit, paired comparisons of predeclared interventions on discrete game outcomes."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from actor_research import matched, stats
import vigil_results as scores


DIRECT = (
    ("terra_high", "terra_low"), ("astra_high", "astra_low"), ("sol_high", "sol_low"),
    ("terra_brief", "terra_low"), ("qwen_brief", "qwen"), ("qwen_rotate", "qwen"), ("qwen_cycle", "qwen"),
    ("hybrid", "q"), ("hybrid", "ensemble"),
)


def integers(panel, metric, unit, name):
    values = panel["metrics"][metric][name]["points"]
    if (len(values) != len(panel["seeds"])
            or any(abs(round(x * unit) - x * unit) > .00001 or x < 0 for x in values)
            or metric == "village_win" and any(x not in (0, 1) for x in values)):
        raise ValueError("Expected discrete public scores on complete paired starts")
    return [round(x * unit) for x in values]


def transfer(panel):
    """Paired speech, ballot, direct difference and interaction on correct civilian votes."""
    names = ("rules", "speech", "ballot", "both")
    if (panel["reference"] != "rules" or set(panel["arms"]) != set(names) or panel["seats"] != 4
            or len(set(panel["seeds"])) != len(panel["seeds"])):
        raise ValueError("Unrelated transfer experiment")
    unit = panel["seats"] - 1
    columns = [integers(panel, "correct_ballots_per_civilian", unit, k) for k in names]
    rows = list(zip(*columns, strict=True))
    series = {
        "speech": ([s + d - a - b for a, s, b, d in rows], 2 * unit),
        "ballot": ([b + d - a - s for a, s, b, d in rows], 2 * unit),
        "ballot_minus_speech": ([b - s for a, s, b, d in rows], unit),
        "interaction": ([d - b - s + a for a, s, b, d in rows], unit),
    }
    return stats.rounded(dict(config=panel["config"], comparisons=len(series),
                              starts=panel["seeds"], paired=matched.family(series)), digits=10)


def verdict(panel):
    names = ("formal", "plain_village", "plain_monster", "plain_both")
    if (panel["reference"] != "formal" or set(panel["arms"]) != {*names, "repeat"} or panel["seats"] != 4
            or len(set(panel["seeds"])) != len(panel["seeds"])):
        raise ValueError("Unrelated endorsement study")
    groups = {k: integers(panel, "resident_correct", 1, k) for k in panel["arms"]}
    rows = list(zip(*(groups[k] for k in names), strict=True))
    series = {
        "plain_village": ([v + b - f - m for f, v, m, b in rows], 2),
        "plain_monster": ([m + b - f - v for f, v, m, b in rows], 2),
        "interaction": ([b - m - v + f for f, v, m, b in rows], 1),
    }
    return stats.rounded(dict(config=panel["config"], comparisons=len(series),
                              starts=panel["seeds"], paired=matched.family(series)), digits=10)


def summarize(panel):
    pairs = [(a, panel["reference"]) for a in panel["arms"] if a != panel["reference"]] + list(DIRECT)
    if len(pairs) != len(set(pairs)):
        raise ValueError("Repeated comparison")
    series = {}
    for metric, unit in [("village_win", 1), ("correct_ballots_per_civilian", panel["seats"] - 1)]:
        groups = {name: integers(panel, metric, unit, name) for name in panel["arms"]}
        for a, b in pairs:
            differences = [x - y for x, y in zip(groups[a], groups[b], strict=True)]
            series[f"{metric}/{a}_minus_{b}"] = (differences, unit)
    return stats.rounded(dict(config=panel["config"], comparisons=len(series),
                              starts=panel["seeds"], paired=matched.family(series)), digits=10)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    reports = {"agents": summarize, "transfer": transfer, "verdict": verdict}
    p.add_argument("--panel", choices=reports, default="agents")
    p.add_argument("--results", type=Path, default=scores.DOCS / "results")
    args = p.parse_args()
    function = reports[args.panel]
    print(json.dumps(function(scores.read_panel(args.results, args.panel)), indent=2))
