"""Inspect a running Vigil panel without exposing scores, private logs or conversation data."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from actor_research import artifacts as files, conversations
import vigil_audit
import vigil_room
from vigil_matrix import Panel, checked_game, trajectories


def batch(root: Path):
    """Check a sealed vigil_social batch before committing to a full panel."""
    if root.is_symlink():
        raise ValueError("Expected an original local capture")
    manifest = files.verify(root)
    config = files.read_json(root / "config.json")
    seeds, seats = config["seeds"], config["seats"]
    if (config["study"] != "vigil.social.v2" or type(seats) is not int or not 2 <= seats <= 8
            or not isinstance(seeds, list) or not 1 <= len(seeds) <= 48
            or any(type(s) is not int or not 0 <= s < 2**31 for s in seeds)
            or len(set(seeds)) != len(seeds) or config["channels"] not in vigil_room.CHANNELS
            or {p.name for p in root.glob("room-*")} != {f"room-{s}" for s in seeds}):
        raise ValueError("Unexpected pilot settings or rooms")
    matches = [checked_game(root, manifest, config, seed)[0] for seed in seeds]
    report = dict(study=config["study"], config_sha256=manifest["config_sha256"], **conversations.summary(matches))
    if files.read_json(root / "report.json") != report:
        raise ValueError("Unreproduced batch totals")
    seal = files.checksum(root / "manifest.json")
    rooms = [("batch", root / f"room-{s}", seats, False, config["channels"], seal) for s in seeds]
    totals = vigil_audit.inspect(rooms)["totals"]
    if totals["affected_rooms"]:
        raise ValueError("Native process error")
    result = dict(study="vigil.batch_check.v1", rooms=totals["rooms"], guests=totals["guests"])
    if config.get("lobby_retries"):
        result["lobby_restarts"] = sum(len(files.read_json(root / f"lobby-{s}.json")) for s in seeds)
    return result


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
    restarts = 0
    for seed, arm, state in rows:
        if state == "checked" and len(sources) != 1:
            state = "sources_differ"
        if state == "checked" and len(starts[seed]) != 1:
            state = "starts_differ"
        shard = plan.seeds.index(seed) % shards
        if state == "checked":
            ready[seed] += 1
            if plan.lobby_retries:
                restarts += len(files.read_json(root / f"{seed}-{arm}" / f"lobby-{seed}.json"))
        elif state != "pending":
            attention.append(dict(seed=seed, arm=arm, state=state, shard=shard))
        totals[state] += 1
        divisions[shard][state] += 1
    count = sum(n == len(plan.arms) for n in ready.values())
    result = dict(study="vigil.progress.v1", rooms=len(rows), checks=dict(totals),
                  blocks=len(plan.seeds), complete_blocks=count, shards=[dict(c) for c in divisions],
                  attention=attention)
    if plan.lobby_retries:
        result["lobby_restarts"] = restarts
    return result


def lobby_note(result):
    return f" · repeated lobby starts {result['lobby_restarts']}" if "lobby_restarts" in result else ""


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True, help="Local panel or finished vigil_social batch")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--config", type=Path, help="Original panel experiment configuration")
    mode.add_argument("--batch", action="store_true", help="Regrade all starts and check every process in a pilot")
    p.add_argument("--shards", type=int, default=1, help="Use the same number as the room launchers")
    p.add_argument("--json", action="store_true", help="Emit machine-readable aggregate counts")
    args = p.parse_args(argv)
    if args.batch:
        if args.shards != 1:
            p.error("Batch checks require a single capture")
        try:
            result = batch(args.root)
        except (ValueError, OSError, KeyError, TypeError, IndexError, RuntimeError, AttributeError, ArithmeticError):
            print("Cannot verify the complete batch. Check the scoring version, local files and native logs.",
                  file=sys.stderr)
            return 2
        print(json.dumps(result, sort_keys=True) if args.json else
              f"Verified {result['rooms']} rooms and {result['guests']} guests" + lobby_note(result))
        return 0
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
              f"complete starts {snapshot['complete_blocks']}/{snapshot['blocks']}" + lobby_note(snapshot))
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
