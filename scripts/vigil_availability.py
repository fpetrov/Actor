"""Localize a missing exchange opportunity without revealing any owner's inventory or route."""
from __future__ import annotations

from collections import Counter
import sys

from actor_research import stock
import vigil_analysis

PANELS = ("sharing",)
SIDES = ("supply", "need")
MATCHED = ("stock_pairs", "talk_pairs", "close_pairs")
FLAGS = ("both", "different_people", "same_day", "same_revision", "mutual_speech", "mutual_contact")


def design(panel):
    if panel not in PANELS:
        raise ValueError("Require the observed exchange panel")
    return dict(study="vigil.availability.v1", panel=panel, unit="room", observer="owner_stock",
                contact="same_day_and_revision", timing="retrospective")


def collect(_seed, _arm, people, settings):
    if settings.get("stock") is not True or len(people) != 4 or len({p["ref"] for p in people}) != 4:
        raise ValueError("Require four distinct observed guests")
    # The existing checker owns the exact revision join and validates signed peer ids.
    matched = stock.contacts(people)
    days = {k: set() for k in SIDES}
    out = {}
    for k in SIDES:
        samples = [(p["ref"], day, others) for p in people for _, day, kind, others in p["stock"] if kind == k]
        days[k] = {(ref, day) for ref, day, _ in samples}
        out[k] = int(bool(samples))
        out[k + "_samples"] = len(samples)
        out[k + "_speech"] = int(any(others for _, _, others in samples))
        out[k + "_contact"] = int(any(peer > 0 for _, _, others in samples for peer in others))
    different = [(t, u) for i, t in days["need"] for j, u in days["supply"] if i != j]
    return dict(out, both=out["need"] * out["supply"], different_people=int(bool(different)),
                same_day=int(any(t == u for t, u in different)),
                same_revision=int(bool(matched["stock_pairs"])), mutual_speech=int(bool(matched["talk_pairs"])),
                mutual_contact=int(bool(matched["close_pairs"])))


def validate(row, cell):
    keys = set(FLAGS) | {k + suffix for k in SIDES for suffix in ("", "_speech", "_contact")}
    samples = {k + "_samples" for k in SIDES}
    if (set(row) != keys | samples or any(type(row[k]) is not int or row[k] not in (0, 1) for k in keys)
            or any(type(row[k]) is not int or not 0 <= row[k] < 10**7 for k in samples)):
        raise ValueError("Malformed supply counts")
    for k in SIDES:
        if (row[k] != int(row[k + "_samples"] > 0)
                or not row[k + "_contact"] <= row[k + "_speech"] <= row[k]
                or row["mutual_contact"] > row[k + "_contact"] or row["mutual_speech"] > row[k + "_speech"]):
            raise ValueError("Inconsistent observations on one side")
    if row["both"] != row["supply"] * row["need"] or any(row[a] < row[b] for a, b in zip(FLAGS, FLAGS[1:])):
        raise ValueError("A contact cannot precede the conditions it requires")
    for k, metric in zip(FLAGS[-3:], MATCHED, strict=True):
        n = cell[metric]
        if type(n) is not int or n < 0 or row[k] != int(n > 0):
            raise ValueError("Contact flag disagrees with paired score")


def calculate(panel, plan, blocks, cells, totals):
    design(panel)
    seeds = {str(s) for s in plan.seeds}
    if (plan.seats != 4 or not seeds or len(seeds) != len(plan.seeds)
            or any(not a.stock for a in plan.arms.values())
            or any(set(d) != set(plan.arms) for d in (blocks, cells, totals))):
        raise ValueError("Incomplete stock experiment")
    result = {}
    for name, rows in blocks.items():
        if set(rows) != seeds or set(cells[name]) != seeds:
            raise ValueError("Missing stock observation")
        out = Counter(rooms=len(rows))
        for seed, row in rows.items():
            validate(row, cells[name][seed])
            out.update(row)
        counts = totals[name]["counts"]
        if counts["games"] != len(rows) or any(
                sum(c[metric] for c in cells[name].values()) != counts.get(metric, 0) for metric in MATCHED):
            raise ValueError("Different number of watches or available pairs")
        result[name] = dict(out)
    return dict(arms=result)


def run(panel, scores, logs, output, root=None, replay=None):
    vigil_analysis.analyze(panel, scores, logs, output, root=root, replay=replay, study=sys.modules[__name__],
                           modules=(stock,))


if __name__ == "__main__":
    vigil_analysis.main(sys.modules[__name__])
