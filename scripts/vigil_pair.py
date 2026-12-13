"""Optional, local comparison of two councils with a consenting player.

Only the explicit play command opens a window. It starts at most one watch.
The coordinator keeps the order and local records separate from the player.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from contextlib import redirect_stdout
import json
import os
from pathlib import Path

from actor_research import artifacts as files
from actor_runtime import __version__
from actor_vigil import strategy
import play_vigil
import vigil_checks
import vigil_matrix
import vigil_play_stats
import vigil_study


STUDY = "vigil.impressions.v1"
QUESTIONS = ("natural", "space", "on_topic")
ARMS = ("control", "follow_up")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def order(seed, slot):
    """Balance the two orders within successive pairs of anonymous slots."""
    require(all(type(x) is int and 0 <= x < 2**31 for x in (seed, slot)), "Invalid seed or slot")
    code = files.digest([STUDY, seed, slot // 2])
    return (int(code[0], 16) % 2) ^ (slot % 2)


def options(role, player=None, directory=None):
    args = ["--role", role, "--seats", "4", "--name", "Иней", "--mute", "--varied"]
    if player is not None:
        args.extend(["--player", str(player)])
    if directory is not None:
        args.extend(["--output", str(directory)])
    return play_vigil.options(args)


def setup(seed, slot, role, player):
    order(seed, slot)
    require(role in play_vigil.PRACTICE_SEEDS, "Unknown role")
    for isolated in (False, True):
        vigil_checks.check_runtime(play_vigil.local.ROOT, isolated=isolated)
    sources = [__file__, play_vigil.__file__, vigil_play_stats.__file__, vigil_study.__file__,
               vigil_matrix.__file__, vigil_checks.__file__]
    profiles = [[p.sha256 for p in strategy.varied(3, follow_up=bool(i))] for i in range(2)]
    return dict(study=STUDY, runtime=__version__, build=vigil_study.identify(player),
                code=vigil_matrix.source(), helpers={Path(f).name: files.checksum(f) for f in sources},
                profiles=profiles, role=role, watch_seed=play_vigil.PRACTICE_SEEDS[role], seed=seed, slot=slot)


def prepare(root, seed, slot, role, player=None):
    config = setup(seed, slot, role, options(role, player).player)
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    files.save(root / "plan.json", config)


def plan(root):
    path = root / "plan.json"
    require(not root.is_symlink() and not path.is_symlink(), "Linked plan")
    config = files.read_json(path)
    require(config["study"] == STUDY and config["role"] in play_vigil.PRACTICE_SEEDS, "Wrong study")
    order(config["seed"], config["slot"])
    return config


def previous_rating(root, n):
    if n == 1:
        return None
    path = root / "rating-1.json"
    require(not path.is_symlink(), "Linked first rating")
    return files.checksum(path)


def receipt(root, n, config):
    require(n in (1, 2), "Unknown round")
    directory = root / f"round-{n}"
    path = directory / "debrief.json"
    require(not directory.is_symlink() and not path.is_symlink(), "Linked report")
    report = files.read_json(path, 256 * 1024)
    require(report["schema"] == "vigil.local-debrief.v1" and "scripted" not in report
            and type(report["agents"]) is list and len(report["agents"]) == 3
            and type(report["councils"]) is list, "Expected a four-seat home watch")
    first = next(iter(report["councils"]), None)
    witnessed = bool(first and type(first["day"]) is int and first["day"] == 1 and first["confirmed"] is True
                     and type(first["agents"]) is list and len(first["agents"]) == 3
                     and all(type(v) is int and v >= 0 for v in (first["human"], *first["agents"])))
    return dict(plan=files.digest(config), number=n, debrief=files.checksum(path),
                witnessed=witnessed, previous=previous_rating(root, n))


def rating(root, n, config, scores=None):
    check = receipt(root, n, config)
    files.check_plan(root / f"receipt-{n}.json", check)
    path = root / f"rating-{n}.json"
    require(not path.is_symlink(), "Linked rating")
    if scores is None:
        entry = files.read_json(path)
        scores = entry["scores"]
    require(type(scores) is list and (not scores or check["witnessed"] and len(scores) == len(QUESTIONS)
            and all(type(v) is int and 1 <= v <= 5 for v in scores)),
            "Expected three ratings from 1 to 5 for a confirmed first council, or skip")
    result = dict(receipt=files.digest(check), scores=scores)
    return path, result


def read_rating(root, n, config):
    path, expected = rating(root, n, config)
    files.check_plan(path, expected)
    return expected["scores"]


async def play(root, n, player=None):
    config = plan(root)
    require(n in (1, 2), "Unknown round")
    if n == 2:
        read_rating(root, 1, config)
    previous = previous_rating(root, n)
    require(not (root / f"receipt-{n}.json").exists() and not (root / f"rating-{n}.json").exists(),
            "This round already has a record")
    args = options(config["role"], player, root / f"round-{n}")
    inputs = (config["seed"], config["slot"], args.role, args.player)
    files.check_plan(root / "plan.json", setup(*inputs))
    active = order(*inputs[:2]) ^ (n - 1)
    args.lineup = strategy.varied(3, follow_up=bool(active))
    print("Один дозор с тремя агентами. Сводка останется в папке организатора.", flush=True)
    # Keep the automatic speech counts out of the participant's rating.
    with open(os.devnull, "w") as sink, redirect_stdout(sink):
        result = await play_vigil.run(args)
    require(result and result.get("passed") is True, "The watch ended without a verified outcome")
    files.check_plan(root / "plan.json", setup(*inputs))
    record = receipt(root, n, config)
    require(record["previous"] == previous, "The first rating changed during this watch")
    files.save(root / f"receipt-{n}.json", record)


def score(roots):
    tally = {k: dict(control=0, tie=0, follow_up=0) for k in QUESTIONS}
    slots, sequence = set(), Counter()
    included = 0
    baseline = None
    for root in roots:
        config = plan(root)
        slot = config["slot"]
        setting = files.digest({k: v for k, v in config.items() if k != "slot"})
        require(slot not in slots and baseline in (None, setting), "Repeated slot or different comparison")
        slots.add(slot)
        baseline = setting
        first = order(config["seed"], slot)
        pair = [read_rating(root, n, config) for n in (1, 2)]
        if not all(pair):
            continue
        included += 1
        sequence[ARMS[first]] += 1
        control, follow = pair[first], pair[1-first]
        for key, a, b in zip(QUESTIONS, control, follow, strict=True):
            tally[key]["tie" if a == b else "follow_up" if b > a else "control"] += 1
    require(slots, "No pairs")
    return dict(study=STUDY, setting_sha256=baseline, pairs=len(slots), included=included,
                skipped=len(slots)-included,
                shown_first={a: sequence[a] for a in ARMS}, higher=tally)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_subparsers(dest="mode", required=True)
    start = modes.add_parser("prepare", help="Create one private plan, no game window")
    start.add_argument("--seed", type=int, required=True)
    start.add_argument("--slot", type=int, required=True)
    start.add_argument("--role", choices=play_vigil.PRACTICE_SEEDS, default="werewolf")
    watch = modes.add_parser("play", help="Launch a single muted local game")
    ballot = modes.add_parser("rate", help="Save one voluntary rating without free text")
    votes = ballot.add_mutually_exclusive_group(required=True)
    votes.add_argument("--scores", type=int, nargs=3, metavar=QUESTIONS)
    votes.add_argument("--skip", action="store_true")
    for command in (start, watch, ballot):
        command.add_argument("root", type=Path)
    for command in (start, watch):
        command.add_argument("--player", type=Path)
    for command in (watch, ballot):
        command.add_argument("round", type=int, choices=(1, 2))
    modes.add_parser("score", help="Print paired counts").add_argument("roots", type=Path, nargs="+")
    args = p.parse_args(argv)
    try:
        if args.mode == "prepare":
            prepare(args.root, args.seed, args.slot, args.role, args.player)
        elif args.mode == "play":
            asyncio.run(play(args.root, args.round, args.player))
        elif args.mode == "rate":
            path, record = rating(args.root, args.round, plan(args.root), [] if args.skip else args.scores)
            files.save(path, record)
        else:
            print(json.dumps(score(args.roots), sort_keys=True, indent=2))
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        p.error(str(exc))
    except KeyboardInterrupt:
        p.exit(130, "Сравнение прервано. Локальные записи сохранены до последнего подтверждения.\n")


if __name__ == "__main__":
    main()
