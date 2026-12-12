"""Explicit, paired comparisons of multiple strategic interventions on two game outcomes."""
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


def summarize(panel):
    pairs = [(a, panel["reference"]) for a in panel["arms"] if a != panel["reference"]] + list(DIRECT)
    if len(pairs) != len(set(pairs)):
        raise ValueError("Repeated comparison")
    series = {}
    for metric, unit in [("village_win", 1), ("correct_ballots_per_civilian", panel["seats"] - 1)]:
        groups = panel["metrics"][metric]
        def integers(name):
            values = groups[name]["points"]
            if (len(values) != len(panel["seeds"])
                    or any(abs(round(x * unit) - x * unit) > .00001 or x < 0 for x in values)
                    or metric == "village_win" and any(x not in (0, 1) for x in values)):
                raise ValueError("Expected discrete public scores on complete paired starts")
            return [round(x * unit) for x in values]
        for a, b in pairs:
            differences = [x - y for x, y in zip(integers(a), integers(b), strict=True)]
            series[f"{metric}/{a}_minus_{b}"] = (differences, unit)
    return stats.rounded(dict(config=panel["config"], comparisons=len(series),
                              starts=panel["seeds"], paired=matched.family(series)), digits=10)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--results", type=Path, default=scores.DOCS / "results")
    args = p.parse_args()
    print(json.dumps(summarize(scores.read_panel(args.results, "agents")), indent=2))
