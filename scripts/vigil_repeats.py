"""Check agreement between identical controls in published native watches."""
from __future__ import annotations

import argparse
from collections import Counter
import json

from actor_research import artifacts
import verify_research
import vigil_results as scores


VOTES = "correct_ballots_per_civilian"
WIN = "village_win"


def count(value, unit):
    """Recover exact four-seat counts from the six-place public projection."""
    n = round(scores.measured(value) * unit)
    if not 0 <= n <= unit or abs(value - n / unit) > 0.00000051:
        raise ValueError("Invalid control outcome")
    return n


def describe(panel):
    """Each start contributes once, even when the two controls disagree."""
    base = panel["reference"]
    arms = set(panel["arms"])
    seeds = panel["seeds"]
    if (base == "repeat" or not {base, "repeat"} <= arms or panel["seats"] != 4
            or len(arms) != len(panel["arms"]) or not seeds or len(set(seeds)) != len(seeds)):
        raise ValueError("Expected controls from distinct four-seat starts")
    totals = Counter()
    comparisons = {}
    changes = {}
    for metric, unit, field in ((WIN, 1, "winner"), (VOTES, 3, "correct_votes")):
        raw = panel["metrics"][metric]
        if set(raw) != arms or any(len(r["points"]) != len(seeds) for r in raw.values()):
            raise ValueError("Incomplete control comparison")
        values = {k: [count(value, unit) for value in raw[k]["points"]] for k in sorted(arms)}
        pairs = list(zip(values[base], values["repeat"], strict=True))
        changes[field] = {s for s, (a, b) in zip(seeds, pairs, strict=True) if a != b}
        totals[field + "_changes"] = len(changes[field])
        if metric == WIN:
            totals["reference_wins"] = sum(values[base])
            totals["repeat_wins"] = sum(values["repeat"])
        comparisons[metric] = {}
        for name, column in values.items():
            if name in (base, "repeat"):
                continue
            above = sum(v > max(pair) for v, pair in zip(column, pairs, strict=True))
            below = sum(v < min(pair) for v, pair in zip(column, pairs, strict=True))
            comparisons[metric][name] = dict(above=above, below=below, within=len(seeds) - above - below)
    totals["both_changed"] = len(changes["winner"] & changes["correct_votes"])
    totals["same_winner_different_votes"] = len(changes["correct_votes"] - changes["winner"])
    totals["starts"] = len(seeds)
    return dict(counts=dict(totals), against_both=comparisons)


def combine(panels):
    result = {}
    combined, omitted = Counter(), Counter()
    seen = set()
    for name, panel in sorted(panels.items()):
        if "repeat" not in panel["arms"]:
            continue
        if seen.intersection(panel["seeds"]):
            raise ValueError("A start appears in more than one repeat schedule")
        seen.update(panel["seeds"])
        row = describe(panel)
        combined.update(row["counts"])
        result[name] = dict(assembly=panel["assembly"], config=panel["config"], **row)
        if name == "coordination":
            # The test players were muted partway through this one block.
            i = panel["seeds"].index(931)
            fields = {k: {a: dict(points=[r["points"][i]]) for a, r in panel["metrics"][k].items()}
                      for k in (VOTES, WIN)}
            omitted.update(describe(dict(panel, seeds=[931], metrics=fields))["counts"])
    if not result:
        raise ValueError("No complete repeats")
    sensitivity = {}
    if omitted:
        other = combined.copy()
        other.subtract(omitted)
        sensitivity["without_931"] = dict(other)
    return dict(study="vigil.repeats.v1", panels=result, counts=dict(combined), **sensitivity)


def published():
    docs = scores.DOCS
    verify_research.verify(docs)
    index = artifacts.read_json(docs / "evidence.json")
    return combine({name: scores.read_panel(docs / "results", name) for name in index["panels"]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Include comparison with both controls for every variant")
    args = parser.parse_args()
    result = published()
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
        return
    fields = ("starts", "winner_changes", "correct_votes_changes", "both_changed", "same_winner_different_votes")
    print("panel", *fields, sep="\t")
    for name, row in result["panels"].items():
        print(name, *(row["counts"][k] for k in fields), sep="\t")
    for name in ("counts", "without_931"):
        if name in result:
            print(name, *(result[name][k] for k in fields), sep="\t")


if __name__ == "__main__":
    main()
