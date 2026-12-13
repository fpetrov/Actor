"""Compare civilian beliefs at the first confirmed vote with the end of the watch."""
from __future__ import annotations

from collections import Counter
from math import isclose, isfinite
import sys

from actor_research import horizons, perspectives, stats
from actor_vigil import dialogue, events, social_memory
import vigil_analysis
import vigil_results

PANELS = tuple(vigil_results.EXTRA)
METRICS = ("decision_brier", "later_brier_change")
COUNTS = ("viewers", "missing", "incomplete", "scored", "later_receipts",
          "with_later", "improved", "worsened")
ERRORS = ("at_vote", "at_end", "all_final")
EPS = 1e-6


def design(panel):
    if panel not in PANELS:
        raise ValueError("Unknown native comparison")
    return dict(study="vigil.cutoff.v1", panel=panel, tolerance=EPS, day=1,
                cutoff="confirmed_vote_revision", population="controlled_villagers")


def snapshot(player, roster, memory):
    """Do not condition on delivered vote target, outcome, survival or later evidence."""
    commands = [a for a in player["actions"] if a["day"] == 1 and a["goal"] == "vote" and a["ok"]]
    if not commands:
        return "missing", None, 0
    if (len(commands) != 1 or commands[0]["phase"] != "voting"
            or type(commands[0]["revision"]) is not int or commands[0]["revision"] <= 0):
        raise ValueError("Ambiguous day-one ballot")
    seen = [e for e in player["events"] if e["revision"] <= commands[0]["revision"]]
    if player["evicted"] or any(e["number"] != i for i, e in enumerate(seen, 1)):
        return "incomplete", None, 0
    if any(not horizons.early(e) and not (e["day"] == 1 and e["phase"] == "voting") for e in seen):
        raise ValueError("Outside the first council")
    estimate = perspectives.inference(player["ref"], roster, seen, memory, audit=True)
    return "scored", estimate, len(player["events"]) - len(seen)


def collect(_seed, _name, players, cfg):
    roster = tuple(sorted(p["ref"] for p in players))
    hidden = [p["ref"] for p in players if p["summary"]["role"] in ("vampire", "werewolf")]
    if (len(hidden) != 1 or len(set(roster)) != len(players) or len(players) != cfg["seats"]
            or sum(p["summary"]["role"] == "villager" for p in players) != len(players) - 1):
        raise ValueError("Incomplete or ambiguous population")
    row = Counter(dict.fromkeys((*COUNTS, *ERRORS), 0))
    for p in players:
        if p["summary"]["role"] != "villager":
            continue
        row["viewers"] += 1
        status, early, later = snapshot(p, roster, cfg["memory"])
        end = perspectives.verify_replay(p, roster, cfg["memory"])
        row[status] += 1
        final = end.brier(hidden[0])
        row["all_final"] += final
        if early is not None:
            first = early.brier(hidden[0])
            row["at_vote"] += first
            row["at_end"] += final
            row["later_receipts"] += later
            row["with_later"] += bool(later)
            row["improved"] += first - final > EPS
            row["worsened"] += final - first > EPS
    return stats.rounded(row, digits=9)


def validate(row, cell, count):
    if (row.keys() != set((*COUNTS, *ERRORS))
            or any(type(row[k]) is not int or not 0 <= row[k] <= 4096 * count for k in COUNTS)
            or any(type(row[k]) not in (float, int) or not isfinite(row[k]) or row[k] < 0 for k in ERRORS)):
        raise ValueError("Unexpected or invalid measurement")
    n, late = row["scored"], row["with_later"]
    if (row["viewers"] != count or n + row["missing"] + row["incomplete"] != count
            or not row["improved"] + row["worsened"] <= late <= n
            or not late <= row["later_receipts"] <= 4096 * late
            or "controlled_correct" in cell and cell["verdicts"] == 0 and n):
        raise ValueError("Incorrect participant or receipt count")
    change = row["at_end"] - row["at_vote"]
    if (max(row["at_vote"], row["at_end"]) > 2 * n
            or not -EPS <= row["all_final"] - row["at_end"] <= 2 * (count-n) + EPS
            or change > 2 * row["worsened"] + EPS * n or -change > 2 * row["improved"] + EPS * n
            or abs(change) > EPS and not late
            or not isclose(row["all_final"] / count, cell["belief_brier"], abs_tol=6 * EPS)):
        raise ValueError("Role estimates disagree with the terminal observations")


def summary(rows):
    counts = {k: sum(r[k] for r in rows) for k in (*COUNTS, *ERRORS)}
    n = counts["scored"]
    return dict(**counts, decision_brier=counts["at_vote"] / n if n else None,
                final_brier=counts["at_end"] / n if n else None,
                later_brier_change=(counts["at_end"] - counts["at_vote"]) / n if n else None)


def calculate(panel, plan, blocks, cells, totals):
    design(panel)
    arms = plan.arms.keys()
    if arms != blocks.keys() or arms != cells.keys() or arms != totals.keys():
        raise ValueError("Missing treatment")
    seeds = {str(s) for s in plan.seeds}
    count = plan.seats - 1
    reports = {}
    for arm, rows in blocks.items():
        if rows.keys() != seeds or cells[arm].keys() != seeds:
            raise ValueError("Require the full set of starts")
        for key, row in rows.items():
            validate(row, cells[arm][key], count)
        r = reports[arm] = summary(rows.values())
        source = totals[arm]["counts"]
        if (r["viewers"] != source["villagers"] or r["scored"] > source.get("civilian_ballots", 0)
                or not isclose(r["all_final"], source["role_brier_sum"], abs_tol=r["viewers"] * 6 * EPS)):
            raise ValueError("Different terminal estimates or population")
    # Avoid displaying an arm comparison conditioned on who cast a ballot.
    # Retain the coverage report even when no full comparison is possible.
    complete = all(v["viewers"] == v["scored"] for v in reports.values())
    comparison = {}
    if complete:
        for metric in METRICS:
            samples = {arm: {s: summary([rows[str(s)]])[metric] for s in plan.seeds}
                       for arm, rows in blocks.items()}
            metrics = comparison[metric] = {}
            for arm, sample in samples.items():
                entry = metrics[arm] = dict(points=list(sample.values()))
                if arm != plan.reference:
                    paired = stats.paired(sample, samples[plan.reference])
                    entry.update(delta=paired["delta"], ci=paired["ci95"])
    return stats.rounded(dict(arms=reports, complete=complete, metrics=comparison), digits=9)


def run(panel, scores, logs, output, root=None, replay=None):
    vigil_analysis.analyze(panel, scores, logs, output, root=root, replay=replay, study=sys.modules[__name__],
                           modules=(horizons, perspectives, stats, dialogue, events, social_memory, vigil_results))


if __name__ == "__main__":
    vigil_analysis.main(sys.modules[__name__])
