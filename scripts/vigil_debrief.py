"""Measure commitment and belief sensitivity after a frozen native panel has passed."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean
import sys

from actor_autonomy import beliefs
from actor_research import artifacts as files, cascades, perspectives, stats
from actor_vigil import dialogue, events, social_memory
import vigil_matrix


def samples(root, scores, evaluate=perspectives.evaluate):
    return blocks(root, scores, lambda _seed, _arm, players, cfg: evaluate(players, cfg["memory"]))


def blocks(root, scores, evaluate):
    """Bind every offline calculation to the exact graded set of owner trajectories."""
    meta = files.verify(scores)
    if "cells.json" not in meta["files_sha256"]:
        raise ValueError("Only regrade a complete social panel")
    config = files.read_json(scores / "config.json")
    if config != files.read_json(root / "panel.json"):
        raise ValueError("Scored source and private cohort differ")
    panel = vigil_matrix.Panel.model_validate(config["panel"])
    table = files.read_json(scores / "cells.json", 8_000_000)
    checksums = table["manifest_sha256"]
    if set(checksums) != {f"{seed}-{arm}" for seed, arm in panel.order()}:
        raise ValueError("Incomplete or expanded panel")
    data = defaultdict(dict)
    for seed, name in panel.order():
        trial = root / f"{seed}-{name}"
        cfg = panel.settings(seed, name, config["build"], config.get("guides"))
        # Keep the original score frozen. Newer reports may have extra
        # null fields. Bind to the exact scored file set and repeat the
        # per-game grade (including the runtime meter when applicable).
        record, players, _ = vigil_matrix.trajectories(trial, cfg)
        sha = files.checksum(trial / "manifest.json")
        if (checksums[trial.name] != sha or table["starts"][str(seed)] != record["fingerprint"]):
            raise ValueError("The scored trajectory has changed")
        data[name][seed] = evaluate(seed, name, players, cfg)
    return panel, data


def report(points):
    totals = Counter()
    for row in points.values():
        totals.update(row)
    ratios, paired = {}, {}

    def contrast(key, denominator, left, right):
        rows = {i: row for i, row in points.items() if row[denominator]}
        if not rows:
            paired[key] = None
            return
        def metric(k):
            return {i: row[k] / row[denominator] for i, row in rows.items()}
        a, b = metric(left), metric(right)
        paired[key] = {"first": fmean(a.values()), "second": fmean(b.values()), **stats.paired(a, b)}

    def ratio(k, d):
        ratios[k] = totals[k] / totals[d] if totals[d] else None

    for role in ("villager", "vampire", "werewolf"):
        for metric in ("won", "alive", "seconds", "confirmed", "operations", "speeches"):
            ratio(f"{metric}_{role}", f"seats_{role}")
    for task in ("", "_kit", "_watch", "_stay", "_bell", "_marked"):
        ratio("fulfilled" + task, "pledges" + task)
    ratio("rescued_caller", "rescues")
    for forecast in ("prior", "self_projection", "shared", "all_words"):
        for test in ("forecast_error_", "forecast_vote_"):
            ratio(test + forecast, "forecast_pairs")
        if forecast != "shared":
            contrast("shared_vs_" + forecast, "forecast_pairs", "forecast_error_shared",
                     "forecast_error_" + forecast)
    ratio("brier", "viewers")
    for name in perspectives.MEMORIES:
        ratio("replay_" + name, "viewers")
        if name != "evidence":
            contrast("evidence_vs_" + name, "viewers", "replay_evidence", "replay_" + name)
    for key in sorted(k for k in totals if k.startswith("effect_")):
        # A positive effect is the extra squared error after removal.
        ratio(key, "viewers")
        contrast(key, "viewers", key, "zero")
    return {"counts": totals, "rates": ratios, "paired": paired}


def execute(root, scores, output, openings=False):
    evaluate = cascades.evaluate if openings else perspectives.evaluate
    panel, data = samples(root, scores, evaluate)
    config = {"study": "vigil.openings.v1" if openings else "vigil.perspectives.v1", "plan": panel.model_dump(),
              "scores": files.checksum(scores / "manifest.json")}
    if openings:
        result = {}
        for name, points in data.items():
            counts = Counter()
            for block in points.values():
                counts.update(block)
            result[name] = {"counts": counts}
    else:
        result = {name: report(points) for name, points in data.items()}
    run = files.Run(output, config)
    files.save(run.path / "blocks.json", stats.rounded(data))
    run.finish(stats.rounded({"config_sha256": run.config, "arms": result}),
               [sys.modules[__name__], vigil_matrix, vigil_matrix.conversations,
                perspectives, vigil_matrix.bells, social_memory, dialogue, events, beliefs, files, stats, *([cascades] if openings else [])])
    files.verify(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="private completed panel")
    parser.add_argument("--scores", required=True, type=Path, help="corresponding verified aggregate")
    parser.add_argument("--output", required=True, type=Path, help="new public aggregate directory")
    parser.add_argument("--openings", action="store_true", help="analyse repeated accusations before ballots")
    execute(**vars(parser.parse_args()))
