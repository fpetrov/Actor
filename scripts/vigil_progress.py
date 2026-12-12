"""Inspect a running Vigil panel without exposing scores, private logs or conversation data."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from actor_research import artifacts as files
import vigil_audit
from vigil_matrix import Panel, trajectories


def room_state(path, seed, arm, expected):
    """An absent manifest can mean a live worker or an interrupted run. Never guess."""
    if path.is_symlink() or not path.is_dir():
        return ("invalid" if path.is_symlink() or path.exists() else "pending"), None
    if (path / "manifest.json").is_symlink() or (path / "config.json").is_symlink():
        return "invalid", None
    if not (path / "manifest.json").exists():
        return "unsealed", None
    try:
        match, _, manifest = trajectories(path, expected)
        audit = vigil_audit.inspect([(arm, path / f"room-{seed}", expected["seats"], False, expected["channels"],
                                      files.checksum(path / "manifest.json"))])
        if audit["totals"]["affected_rooms"]:
            return "native_error", None
        setup = match["fingerprint"]
        if not isinstance(setup, str) or not setup:
            return "invalid", None
        return "checked", (files.digest(manifest["source_sha256"]), setup)
    except (ValueError, OSError, TypeError, KeyError, IndexError, RuntimeError, ArithmeticError, AttributeError):
        return "invalid", None


def inspect(root: Path, plan: Panel, shards: int):
    if (not 1 <= shards <= len(plan.seeds) or root.is_symlink() or (root / "panel.json").is_symlink()):
        raise ValueError("Expected an original local panel directory and a valid shard count")
    config = files.read_json(root / "panel.json")
    if Panel.model_validate(config["panel"]) != plan:
        raise ValueError("Different plan")
    rows, sources, starts = [], set(), {s: set() for s in plan.seeds}
    for seed, arm in plan.order():
        settings = plan.settings(seed, arm, config["build"], config.get("guides"))
        state, signature = room_state(root / f"{seed}-{arm}", seed, arm, settings)
        if signature:
            source, setup = signature
            sources.add(source)
            starts[seed].add(setup)
        rows.append((seed, arm, state))
    # With no declared reference trajectory neither side of a mismatch can
    # be privileged. Hold the complete block or the cohort for inspection.
    totals, divisions, attention = Counter(), [Counter() for _ in range(shards)], []
    ready = Counter()
    for seed, arm, state in rows:
        if state == "checked" and len(sources) != 1:
            state = "sources_differ"
        if state == "checked" and len(starts[seed]) != 1:
            state = "starts_differ"
        shard = plan.seeds.index(seed) % shards
        if state == "checked":
            ready[seed] += 1
        elif state != "pending":
            attention.append(dict(seed=seed, arm=arm, state=state, shard=shard))
        totals[state] += 1
        divisions[shard][state] += 1
    count = sum(n == len(plan.arms) for n in ready.values())
    return dict(study="vigil.progress.v1", rooms=len(rows), checks=dict(totals),
                blocks=len(plan.seeds), complete_blocks=count, shards=[dict(c) for c in divisions],
                attention=attention)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True, help="Local panel with panel.json and room folders")
    p.add_argument("--config", type=Path, required=True, help="Original experiment configuration")
    p.add_argument("--shards", type=int, default=1, help="Use the same number as the room launchers")
    p.add_argument("--json", action="store_true", help="Emit machine-readable aggregate counts")
    args = p.parse_args(argv)
    try:
        snapshot = inspect(args.root, Panel.model_validate(files.read_json(args.config)), args.shards)
    except (ValueError, OSError, KeyError, TypeError, AttributeError):
        print("Cannot match the local panel, experiment configuration and shard count.", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(snapshot, sort_keys=True))
    else:
        checks = snapshot["checks"]
        print(f"Checked rooms {checks.get('checked', 0)}/{snapshot['rooms']} · "
              f"complete starts {snapshot['complete_blocks']}/{snapshot['blocks']}")
        for i, counts in enumerate(snapshot["shards"]):
            print(f"Shard {i} · {counts.get('checked', 0)}/{sum(counts.values())} checked · "
                  f"{counts.get('pending', 0)} not started")
        for row in snapshot["attention"]:
            print(f"Shard {row['shard']} · {row['seed']}-{row['arm']} · {row['state']}")
        if checks.get("unsealed"):
            print("Unsealed rooms may be running or interrupted. Check the worker before resuming.")
    return int(any(row["state"] != "unsealed" for row in snapshot["attention"]))


if __name__ == "__main__":
    sys.exit(main())
