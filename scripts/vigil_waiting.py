"""Bound time spent in the field without a goal, once per owner before pooling."""
from __future__ import annotations

import argparse
from collections import Counter
import math
from pathlib import Path
import sys

from actor_research import artifacts, conversations, rests, stats
import verify_research
import vigil_audit
import vigil_debrief
import vigil_matrix


BASE = Path(__file__).resolve().parents[1]
PANELS = ("coordination", "routes", "inquiry", "professions")
SIDES = ("civilian", "marked")
WAITS = tuple("wait_" + k for k in sorted(rests.PURPOSES))
CAUSES = tuple("pause_" + k for k in sorted(conversations.PAUSES))
BUDGET = ("seconds", "active_s", "waiting_s", "overhead_s", "low_s", "high_s", *WAITS, *CAUSES)
EVENTS = ("rest_periods", *("wake_" + k for k in sorted(rests.WAKE)))
EXACT = ("field_no_goal_s", *EVENTS)
EPS = .0001  # Up to eight separately rounded personal budgets per room.


def collect(_seed, _arm, players, _settings):
    sides = {team: Counter() for team in SIDES}
    exact = ["rests" in p["summary"] for p in players]
    if not players or any(exact) != all(exact):
        raise ValueError("Incomplete pause observations")
    for p in players:
        s = p["summary"]
        if (s["role"] not in ("villager", "vampire", "werewolf")
                or not all(rests.seconds(s[k]) for k in ("active_s", "overhead_s"))
                or s["active_s"] + s["overhead_s"] + s["waiting_s"] > s["seconds"] + EPS):
            raise ValueError("Inconsistent participant budget")
        r = sides["civilian" if s["role"] == "villager" else "marked"]
        lo, hi = rests.field_bounds(s)
        r.update(people=1, seconds=s["seconds"], active_s=s["active_s"], waiting_s=s["waiting_s"],
                 overhead_s=s["overhead_s"], low_s=lo, high_s=hi)
        r.update({"wait_" + k: n for k, n in s["waits"].items()})
        r.update({"pause_" + k: n for k, n in s["pause_causes"].items()})
        if all(exact):
            r.update(rests.joint(s))
    columns = ("people", *BUDGET, *(EXACT if all(exact) else ()))
    return stats.rounded({team: {k: r[k] for k in columns} for team, r in sides.items()})


def check(s, people, exact):
    cols = {*BUDGET, *(EXACT if exact else ()), "people"}
    if (set(s) != cols or type(s["people"]) is not int or s["people"] != people
            or any(type(n) not in (int, float) or not 0 <= n <= 10**9 or not math.isfinite(n)
                   for n in s.values())
            or s["seconds"] <= 0 or s["seconds"] > people * 3600
            or s["active_s"] + s["waiting_s"] + s["overhead_s"] > s["seconds"] + EPS
            or abs(sum(s[k] for k in CAUSES) - s["waiting_s"]) > EPS
            or abs(sum(s[k] for k in WAITS) + s["pause_recipe"] - s["waiting_s"]) > EPS):
        raise ValueError("Invalid side budget")
    field = sum(s["wait_" + k] for k in sorted(rests.FIELD))
    no_goal = s["pause_no_goal"]
    # Aggregating per-player bounds can only narrow the aggregate interval.
    if (s["low_s"] > s["high_s"] or s["high_s"] > min(no_goal, field) + EPS
            or s["low_s"] < no_goal + field - sum(s[k] for k in WAITS) - EPS):
        raise ValueError("Inconsistent field bounds")
    if exact and (not s["low_s"] - EPS <= s["field_no_goal_s"] <= s["high_s"] + EPS
                  or any(type(s[k]) is not int for k in EVENTS)
                  or sum(s[k] for k in EVENTS[1:]) != s["rest_periods"]):
        raise ValueError("Inconsistent joint pauses")


def describe(counts):
    rates = {k[:-2] + "_share": counts[k] / counts["seconds"]
             for k in ("active_s", "waiting_s", "low_s", "high_s")}
    rates["no_goal_share"] = counts["pause_no_goal"] / counts["seconds"]
    if "field_no_goal_s" in counts:
        rates["field_no_goal_share"] = counts["field_no_goal_s"] / counts["seconds"]
    return dict(counts=dict(counts), rates=rates)


def aggregate(plan, blocks, cells, totals):
    if any(set(d) != set(plan.arms) for d in (blocks, cells, totals)):
        raise ValueError("Different treatment arms")
    combined = {s: Counter() for s in SIDES}
    arms = {}
    for arm, rows in blocks.items():
        if set(rows) != {str(i) for i in plan.seeds} or set(rows) != set(cells[arm]):
            raise ValueError("Different starting blocks")
        sides = {s: Counter() for s in SIDES}
        source = totals[arm]["counts"]
        exact = "rest_profiles" in source
        for seed, row in rows.items():
            if set(row) != set(SIDES):
                raise ValueError("Missing side")
            for s in SIDES:
                check(row[s], plan.seats - 1 if s == "civilian" else 1, exact)
                sides[s].update(row[s])
            c = Counter(row["civilian"])
            c.update(row["marked"])
            metrics = cells[arm][seed]
            for k, measure in {"no_goal_share": "pause_no_goal", "retired_share": "pause_retired",
                               "work_share": "active_s", **({"field_no_goal_share": "field_no_goal_s"}
                                                            if exact else {})}.items():
                if abs(metrics[k] - c[measure] / c["seconds"]) > 1e-6:
                    raise ValueError("Different measured share")
        arm_total = sides["civilian"].copy()
        arm_total.update(sides["marked"])
        for k in ("people", "active_s", "seconds", *WAITS, *CAUSES, *(EXACT if exact else ())):
            if abs(arm_total[k] - source.get(k, 0)) > EPS:
                raise ValueError("Different public time totals")
        if exact and arm_total["people"] != source["rest_profiles"]:
            raise ValueError("Incomplete arm")
        for s in SIDES:
            combined[s].update(sides[s])
        arms[arm] = {s: describe(sides[s]) for s in SIDES}
    if len({"rest_profiles" in r["counts"] for r in totals.values()}) != 1:
        raise ValueError("Different measurement methods")
    overall = combined["civilian"].copy()
    overall.update(combined["marked"])
    return stats.rounded(dict(all=describe(overall), sides={s: describe(combined[s]) for s in SIDES}, arms=arms))


def design(panel):
    if panel not in PANELS:
        raise ValueError("Require a panel specified in the waiting protocol")
    return dict(study="vigil.waiting.v1", panel=panel)


def run(panel, scores, logs, output, root=None, replay=None):
    cfg = design(panel)
    plan = vigil_matrix.Panel.model_validate(artifacts.read_json(BASE / f"experiments/vigil-social/{panel}.json"))
    raw = artifacts.read_json(scores / "config.json")["panel"]
    if plan != vigil_matrix.Panel.model_validate(raw):
        raise ValueError("Different panel")
    scored, checked = artifacts.verify(scores), artifacts.verify(logs)
    verify_research.check_logs(artifacts.read_json(logs / "config.json"), artifacts.read_json(logs / "report.json"),
                               scored, raw)
    cfg.update(scores=scored.get("source_manifest_sha256") or artifacts.checksum(scores / "manifest.json"),
               logs=checked.get("source_manifest_sha256") or artifacts.checksum(logs / "manifest.json"))
    if replay:
        if ("blocks.json" not in artifacts.verify(replay)["files_sha256"]
                or cfg != artifacts.read_json(replay / "config.json")):
            raise ValueError("Different sources")
        blocks = artifacts.read_json(replay / "blocks.json")
    else:
        vigil_audit.audited_panel(root, scores, logs, plan)
        _, data = vigil_debrief.blocks(root, scores, collect)
        blocks = {arm: {str(s): row for s, row in cells.items()} for arm, cells in data.items()}
    report = aggregate(plan, blocks, artifacts.read_json(scores / "cells.json", 8_000_000)["values"],
                       artifacts.read_json(scores / "report.json")["totals"])
    out = artifacts.Run(output, cfg)
    artifacts.save(output / "blocks.json", blocks)
    out.finish(dict(config_sha256=out.config, **report), [sys.modules[__name__], artifacts, conversations, rests,
               stats, vigil_audit, vigil_debrief, vigil_matrix, verify_research])
    artifacts.verify(output)
    if replay:
        artifacts.match(replay, output, include=("blocks.json",))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", required=True, choices=PANELS)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--root", type=Path)
    source.add_argument("--replay", type=Path)
    for name in ("scores", "logs", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    run(**vars(parser.parse_args()))
