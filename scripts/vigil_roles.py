"""Join per-role, per-start observations to official outcomes, keeping only group counts."""
from __future__ import annotations

from collections import Counter
import math

from actor_research import artifacts

ROLES = ("villager", "vampire", "werewolf")
FIELDS = ("seats", "won", "alive", "seconds", "speeches")


def count(row, key):
    value = row.get(key, 0)
    if type(value) is not int or not 0 <= value < 1_000_000_000:
        raise ValueError(f"Invalid role count for {key}")
    return value


def duration(row, key):
    value = row.get(key, 0)
    if type(value) not in (int, float) or not 0 <= value < 1e9 or not math.isfinite(value):
        raise ValueError("Invalid observed duration")
    return value


def room(plan, raw, outcome):
    villagers = plan.seats - 1
    won = outcome["village_win"]
    if type(won) not in (int, float) or won not in (0, 1):
        raise ValueError("Require a final result for the village")
    survivors = outcome["civilian_survival"]
    if type(survivors) not in (int, float) or not 0 <= survivors <= 1:
        raise ValueError("Invalid survival fraction")
    groups = {}
    for role in ROLES:
        if raw.get("seats_" + role) and any(key + "_" + role not in raw for key in FIELDS):
            raise ValueError("Each represented role requires all observations, including zero counts")
        row = {key: (duration if key == "seconds" else count)(raw, f"{key}_{role}") for key in FIELDS}
        seats = row["seats"]
        eligible = seats == villagers if role == "villager" else seats <= 1
        if (not eligible
                or row["won"] != (won if role == "villager" else 1 - won) * seats
                or row["alive"] > seats or row["seconds"] > (plan.seconds + 1) * seats
                or (not seats and row["speeches"])):
            raise ValueError("Role coverage or result disagrees with room")
        if seats:
            # Empty roles have no estimate. Victories count watches, not successful seats.
            groups[role] = row
    if len(groups) != 2 or abs(groups["villager"]["alive"] / villagers - survivors) > 1e-6:
        raise ValueError("Expected one marked participant and matching civilian survival")
    return groups


def project(plan, blocks, records, cells, totals):
    arms, seeds = set(plan.arms), {str(s) for s in plan.seeds}
    if not arms == blocks.keys() == records.keys() == cells.keys() == totals.keys():
        raise ValueError("Mismatched role comparisons")
    rosters = {}
    by_role = {role: {} for role in ROLES}
    for arm in plan.arms:
        if blocks[arm].keys() != seeds or cells[arm].keys() != seeds:
            raise ValueError("Missing or unexpected observations by role")
        sums = {r: Counter() for r in ROLES}
        for seed in sorted(seeds):
            groups = room(plan, blocks[arm][seed], cells[arm][seed])
            if rosters.setdefault(seed, set(groups)) != set(groups):
                raise ValueError("The marked role changed between variants on one start")
            for role, row in groups.items():
                sums[role].update(row)
        # Individual cells and the independently accumulated totals were rounded to microseconds.
        eps = (len(seeds) + 1) * 1e-6
        observed = records[arm]["counts"]
        for role, row in sums.items():
            for metric in FIELDS:
                col = f"{metric}_{role}"
                if metric == "seconds":
                    if abs(row[metric] - duration(observed, col)) > eps:
                        raise ValueError("Changed total duration for role")
                elif row[metric] != count(observed, col):
                    raise ValueError("Changed total for role")
            if row["seats"]:
                per_room = plan.seats - 1 if role == "villager" else 1
                by_role[role][arm] = dict(starts=row["seats"] // per_room, wins=row["won"] // per_room,
                                          seats=row["seats"], alive=row["alive"],
                                          seconds=round(row["seconds"], 6), lines=row["speeches"])
        scored = totals[arm]["counts"]
        if (count(scored, "people") != plan.seats * len(seeds)
                or count(scored, "civilian_survivors") != sums["villager"]["alive"]
                or count(scored, "village_wins") != by_role["villager"][arm]["wins"]
                or count(scored, "lines") != sum(row["speeches"] for row in sums.values())
                or abs(sum(row["seconds"] for row in sums.values()) - duration(scored, "person_s")) > 2 * eps):
            raise ValueError("Role counts do not reproduce the primary score")
    return {k: v for k, v in by_role.items() if v}


def read(root, score_name, plan, source, cells, totals):
    name = {"vigil-channels": "vigil-channel", "vigil-agents": "vigil-agent"}.get(score_name, score_name) + "-beliefs"
    folder = root / name
    meta = artifacts.verify(folder)
    cfg = dict(study="vigil.perspectives.v1", plan=plan.model_dump(), scores=source)
    details = artifacts.read_json(folder / "report.json")
    if ("blocks.json" not in meta["files_sha256"] or artifacts.digest(cfg) != meta["config_sha256"]
            or meta["config_sha256"] != details["config_sha256"]):
        raise ValueError("Unrelated or incomplete role report")
    blocks = artifacts.read_json(folder / "blocks.json", 8_000_000)
    return dict(archive=name, groups=project(plan, blocks, details["arms"], cells, totals))
