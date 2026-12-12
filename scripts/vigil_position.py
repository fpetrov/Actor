"""Distinguish gameplay overrides from always choosing option A in a shuffled prompt."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

from actor_research import artifacts as files, positions, stats, strategy
from actor_vigil import counsel
import vigil_audit
import vigil_debrief
import vigil_guides
import vigil_matrix

STUDY = "vigil.positions.v1"
PANELS = ("live", "families-live")
ROOT = Path(__file__).resolve().parents[1]


def check(row, guide, seats):
    if set(row) != set(positions.COLUMNS) or any(type(n) is not int or n < 0 for n in row.values()):
        raise ValueError("Invalid option counts")
    a, used, changed = row["first"], row["used"], row["changed"]
    both = row["changed_first"]
    if (used > seats * 6 or a + changed - both > used or both > min(a, changed)
            or row["first_default"] < a - both or row["first_default"] > used - both
            or sum(row[f"width_{n}"] for n in positions.WIDTHS) != used
            or sum(row[k] for k in ("sent", "withheld", "failed")) != used
            or not 0 <= a - row["first_silent"] - row["first_sent"] <= row["failed"]
            or row["first_silent"] > row["withheld"] or row["first_sent"] > row["sent"]
            or guide in ("first_choice", "cached") and a != used
            or guide in (None, "rules") and used):
        raise ValueError("Inconsistent position counts")


def report(plan, blocks, totals):
    if set(blocks) != set(plan.arms) or set(blocks) != set(totals):
        raise ValueError("Different position experiment")
    result = {}
    for arm, samples in blocks.items():
        if set(samples) != {str(seed) for seed in plan.seeds}:
            raise ValueError("Missing or duplicate starting setup")
        combined = Counter()
        for row in samples.values():
            check(row, plan.arms[arm].guide, plan.seats)
            combined.update(row)
        original = totals[arm]["counts"]
        if (combined["used"] != original.get("model_used", 0)
                or combined["changed"] != original.get("model_changes", 0)):
            raise ValueError("Position counts disagree with room totals")
        expected = sum(combined[f"width_{n}"] / n for n in positions.WIDTHS)
        result[arm] = dict(counts=combined, uniform_expected=expected,
                           first_rate=combined["first"] / combined["used"] if combined["used"] else None)
    return stats.rounded(dict(arms=result))


def execute(root, scores, logs, output, panel):
    plan = vigil_matrix.Panel.model_validate(files.read_json(ROOT / "experiments/vigil-social" / f"{panel}.json"))
    audit = vigil_audit.audited_panel(root, scores, logs, plan)
    table = None
    if any(arm.guide == "cached" for arm in plan.arms.values()):
        table = strategy.load(ROOT / "docs/research/results/counsel-v1", "qwen")
        if table != vigil_guides.first_table():
            raise ValueError("Original Qwen table is no longer the first-option policy")

    def examine(_seed, _name, players, cfg):
        mode = cfg.get("strategy", {}).get("guide")
        if mode not in (None, "rules", "cached", "first_choice") and mode not in vigil_guides.LOCAL:
            raise ValueError("Unrecognized comparison")
        row = Counter()
        for p in players:
            row.update(positions.counts(p, first_only=mode == "first_choice",
                                        cached=table if mode == "cached" else None))
        return row

    _, data = vigil_debrief.blocks(root, scores, examine)
    blocks = stats.rounded(data)
    totals = files.read_json(scores / "report.json", 8_000_000)["totals"]
    result = report(plan, blocks, totals)
    if any(a.guide == "first_choice" for a in plan.arms.values()):
        values = files.read_json(scores / "cells.json", 8_000_000)["values"]
        for arm, rooms in blocks.items():
            for seed, row in rooms.items():
                if row["used"] - row["first"] != values[arm][seed]["nonfirst"]:
                    raise ValueError("First-option comparison differs from native scores")
    source = files.verify(scores).get("source_manifest_sha256") or files.checksum(scores / "manifest.json")
    run = files.Run(output, dict(study=STUDY, scores=source, logs=audit,
                                 order=files.digest(vigil_guides.first_table())))
    files.save(output / "blocks.json", blocks)
    run.finish(dict(config_sha256=run.config, **result),
               [sys.modules[__name__], vigil_audit, vigil_debrief, vigil_guides, vigil_matrix,
                positions, strategy, counsel, files, stats])
    files.verify(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--panel", choices=PANELS, required=True)
    for flag in ("root", "scores", "logs", "output"):
        p.add_argument("--" + flag, type=Path, required=True)
    execute(**vars(p.parse_args()))
