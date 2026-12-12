"""Measure overlap of day-to-day objective choices in checked Vigil transcripts."""
from __future__ import annotations

from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from pathlib import Path

from actor_research import artifacts as files
from actor_vigil import training
import vigil_audit
import vigil_debrief
import vigil_matrix

ROOT = Path(__file__).resolve().parents[1]


def counts(root, panel):
    docs = ROOT / "docs/research"
    index = files.read_json(docs / "evidence.json")["panels"][panel]
    scores = docs / "results" / ("vigil-" + panel)
    plan = vigil_matrix.Panel.model_validate(files.read_json(ROOT / "experiments/vigil-social" / f"{panel}.json"))
    vigil_audit.audited_panel(root, scores, docs / "results" / index["logs"], plan)
    total, openings = Counter(), Counter()
    masks = defaultdict(Counter)

    def collect(seed, name, players, config):
        total["games"] += 1
        for person in players:
            rows, _ = training.restore(person["learn"])
            if len(rows) != len(person["actions"]):
                raise ValueError("Missing action or transition")
            if rows and person["summary"]["role"] == "villager":
                openings[rows[0].action] += 1
            for entry, action in zip(rows, person["actions"], strict=True):
                if entry.action != action["goal"]:
                    raise ValueError("Tactic differs from recorded action")
                total["decisions"] += 1
                if len(entry.legal) > 1:
                    total["multichoice"] += 1
                    total["first_choice"] += entry.action == entry.legal[0]
                    masks[(entry.key, tuple(sorted(entry.legal)))][entry.action] += 1

    vigil_debrief.blocks(root, scores, collect)
    return dict(panel=panel, **total, openings=dict(openings), state_masks=len(masks),
                varied=sum(len(row) > 1 for row in masks.values()))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--panel", required=True, choices=("channels", "agents", "live"))
    args = parser.parse_args()
    print(json.dumps(counts(args.root, args.panel), indent=2))
