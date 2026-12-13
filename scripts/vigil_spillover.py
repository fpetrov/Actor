"""Where did the first-day time go? Split the three civilians by whether they had a choice."""
from __future__ import annotations

from collections import Counter
from statistics import fmean
import sys

from actor_research import morning, stats
import vigil_analysis


PANELS = ("morning", "steward")
GROUPS = ("eligible", "others")
MEASURES = ("ready", "work", "kit")


def design(panel):
    if panel not in PANELS:
        raise ValueError("Expected an opening experiment")
    return dict(study="vigil.spillover.v1", panel=panel, ticks=morning.END, civilians=3,
                group_by="recorded_first_job_choice")


def collect(seed, _arm, people, settings):
    choices = settings["first_jobs"]
    policy = morning.Opening(tuple(choices))
    morning.check_assignment(people, seed, choices)
    checked = morning.counts(people, policy)
    result = {name: dict.fromkeys(("n", *MEASURES), 0) for name in GROUPS}
    for person in people:
        row = person["morning"]
        if row["role"] == "villager":
            group = result["eligible" if row["chosen"] is not None else "others"]
            group["n"] += 1
            for k, n in morning.score(row, policy).items():
                group[k] += n
    if checked["morning_seats"] != 3 or checked["morning_eligible"] != result["eligible"]["n"]:
        raise ValueError("Unexpected civilian population")
    return result


def validate(row, cell):
    if type(row) is not dict or set(row) != set(GROUPS):
        raise ValueError("Missing opening group")
    combined = Counter()
    for part in row.values():
        if (type(part) is not dict or set(part) != {"n", *MEASURES}
                or any(type(n) is not int or n < 0 for n in part.values())):
            raise ValueError("Expected an anonymous group of civilian time totals")
        limit = part["n"] * morning.END
        kit, work = part["kit"], part["work"]
        if (part["n"] > 3 or max(kit, work) > limit
                or not max(0, kit + work - limit) <= part["ready"] <= min(kit, work)):
            raise ValueError("Impossible overlap between public work and supplies")
        combined.update(part)
    if (combined["n"] != 3 or row["eligible"]["n"] != cell["opening_choices"]
            or any(round(combined[k] / 30, 6) != cell[f"morning_{k}_s"] for k in MEASURES)):
        raise ValueError("Opening groups disagree with published watch")
    return combined


def summarize(rows):
    out = {}
    for name in GROUPS:
        sample = [row[name] for row in rows if row[name]["n"]]
        out[name] = dict(starts=len(sample), people=sum(g["n"] for g in sample),
                         per_member_s={k: fmean(g[k] / (10 * g["n"]) for g in sample) if sample else None
                                       for k in MEASURES},
                         per_village_s={k: fmean(row[name][k] / 30 for row in rows) for k in MEASURES})
    return out


def calculate(panel, plan, blocks, cells, totals):
    design(panel)
    seeds = {str(s) for s in plan.seeds}
    if (not seeds or plan.seats != 4 or len(plan.seeds) != len(seeds)
            or any(set(data) != set(plan.arms) for data in (blocks, cells, totals))):
        raise ValueError("Incomplete panel")
    result = {}
    for arm, rows in blocks.items():
        if set(rows) != seeds or set(cells[arm]) != seeds:
            raise ValueError("Missing opening watch")
        total = Counter()
        for s, row in rows.items():
            total.update(validate(row, cells[arm][s]))
            total["eligible"] += row["eligible"]["n"]
        source = totals[arm]["counts"]
        if (total["n"] != source["morning_seats"] or source["games"] != len(rows)
                or any(total[k] != source["morning_" + k] for k in (*MEASURES, "eligible"))):
            raise ValueError("Different morning totals")
        result[arm] = dict(all=summarize(rows.values()), by_eligible={
            str(n): summarize([row for row in rows.values() if row["eligible"]["n"] == n])
            for n in sorted({row["eligible"]["n"] for row in rows.values()})})
    same = sum(len({rows[s]["eligible"]["n"] for rows in blocks.values()}) == 1 for s in seeds)
    return dict(arms=stats.rounded(result), equal_counts=same)


def run(panel, scores, logs, output, root=None, replay=None):
    vigil_analysis.analyze(panel, scores, logs, output, root=root, replay=replay, study=sys.modules[__name__],
                           modules=(morning, stats))


if __name__ == "__main__":
    vigil_analysis.main(sys.modules[__name__])
