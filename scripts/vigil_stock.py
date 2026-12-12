"""How often do a confirmed spare purchase and a later appeal coincide in the same room?

This is a retrospective diagnostic. A daytime purchase cannot establish the
remaining supply or the proximity of two travellers when night comes.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

from actor_research import artifacts as files
import vigil_audit
import vigil_debrief
import vigil_matrix


ROOT = Path(__file__).resolve().parents[1]


def observe(_seed, _treatment, players, _config):
    team = [p for p in players if p["summary"]["role"] == "villager"]
    buyers = {p["ref"] for p in team if any(a["goal"] == "reserve" and a["ok"] for a in p["actions"])}
    days = {(p["ref"], a["day"]) for p in team for a in p["actions"]
            if a["goal"] == "reserve" and a["ok"] and a["phase"] == "day"}
    calls = [(p["ref"], r) for p in team for r in p["speech"]
             if r["status"] == "succeeded" and r["choice"] in ("request", "summon")]
    others = sum(bool(buyers - {ref}) for ref, r in calls)
    earlier = sum(r["phase"] == "night" and any(i != ref and day == r["day"] for i, day in days)
                  for ref, r in calls)
    return dict(rooms=1, civilians=len(team), bought_reserve=len(buyers), calls=len(calls),
                rooms_with_calls=int(bool(calls)), cooccurring_calls=others, cooccurring_rooms=int(bool(others)),
                night_calls_after_daytime_purchase=earlier, rooms_with_day_then_night=int(bool(earlier)))


def diagnostic(name, root):
    plan = vigil_matrix.Panel.model_validate(files.read_json(ROOT / "experiments/vigil-social" / f"{name}.json"))
    docs = ROOT / "docs/research"
    scores = docs / "results" / ("vigil-" + name)
    logs = docs / "results" / files.read_json(docs / "evidence.json")["panels"][name]["logs"]
    vigil_audit.audited_panel(root, scores, logs, plan)
    _, groups = vigil_debrief.blocks(root, scores, observe)
    total = Counter()
    for rows in groups.values():
        for row in rows.values():
            total.update(row)
    return dict(panel=name, config_sha256=files.verify(scores)["config_sha256"], **total)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--panel", choices=("channels", "agents"), required=True)
    p.add_argument("--root", type=Path, required=True, help="Private matrix directory for that panel")
    args = p.parse_args()
    print(json.dumps(diagnostic(args.panel, args.root), indent=2))
