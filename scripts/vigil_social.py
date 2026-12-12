"""Bounded native matches with one authority channel treatment and independent players."""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
import sys
import time

from actor_autonomy import beliefs, director
from actor_research import artifacts, conversations, stats
from actor_runtime import skills
from actor_vigil import dialogue, duties, initiative, jobs, keeper, social, social_memory, training
import vigil_learning
import vigil_room
import vigil_study


async def play(session, options):
    start = time.monotonic()
    tape = training.Tape(duties.read(session))
    actions = []
    def record(d):
        tape(d)
        x = d.before.facts
        actions.append({"goal": d.choice, "phase": x["phase"], "revision": x["revision"],
                        "day": x["day"], "ok": d.result.status == "succeeded" and d.result.confirmed > 0,
                        "reason": d.result.reason, "patient": x["patient"], "heard_id": x["heard_id"],
                        "target": x["vote_ref"] if d.choice == "vote" else 0,
                        "seconds": d.result.elapsed})
    driver, view = await social.participate(session, seconds=options.seconds, memory=options.memory,
        communicate=not options.silent, renew=not options.locked, record=record, convene=not options.no_bell)
    final = driver.env.read()
    rows, labels = tape.close(final)
    summary = vigil_study.participant_summary(driver, tape, time.monotonic() - start, final)
    book = view.book
    if book is None:
        raise RuntimeError("Missing owner-only perception")
    return stats.rounded({
        "ref": book.me, "summary": summary, "actions": actions, "learn": training.records(rows, labels),
        "speech": view.initiative.log, "events": list(book.events), "profile": dict(view.profile),
        "assignment": book.assignment, "allies": sorted(book.allies), "evicted": book.counts["missed"],
        "estimates": book.estimates, "suspect": book.suspect(),
    })


def identify(player):
    player = player.resolve(strict=True)
    assembly = player.parents[1] / "Resources/Data/Managed/Assembly-CSharp.dll"
    if not assembly.is_file():
        assembly = player.parent / (player.stem + "_Data") / "Managed/Assembly-CSharp.dll"
    return {"executable": artifacts.checksum(player), "assembly": artifacts.checksum(assembly)}


async def run(args):
    if (not 1 <= len(args.seeds) <= 48 or len(set(args.seeds)) != len(args.seeds)
            or any(not 0 <= k < 2**31 for k in args.seeds) or not 10 <= args.seconds <= 900):
        raise ValueError("Use 1–48 different seeds and 10–900 seconds per natural watch")
    config = {"study": "vigil.social.v1", "seats": args.seats, "seeds": args.seeds,
              "memory": args.memory, "silent": args.silent, "renew": not args.locked,
              "convene": not args.no_bell, "channels": args.channels, "seconds": args.seconds,
              "build": identify(args.player)}
    run = artifacts.Run(args.output, config)
    matches = []
    for seed in args.seeds:
        async with vigil_room.room(args.player, run.path / f"room-{seed}", seats=args.seats,
                                   seed=seed, channels=args.channels) as sessions:
            await vigil_learning.ready(sessions, tuple(i % 6 for i in range(args.seats)))
            fingerprint = vigil_study.setup(sessions)
            async with asyncio.TaskGroup() as group:
                playing = [group.create_task(play(s, args)) for s in sessions]
            participants = [task.result() for task in playing]
        artifacts.save(run.path / f"private-{seed}.json", participants)
        scores = conversations.grade(participants)
        match = {"seed": seed, "fingerprint": fingerprint, "winner": participants[0]["summary"]["result"],
                 **scores}
        artifacts.save(run.path / f"match-{seed}.json", match)
        matches.append(match)
        print("Watch", seed, match["winner"], scores["voices"], scores["intents"], flush=True)
    report = {"study": config["study"], "config_sha256": run.config, **conversations.summary(matches)}
    run.finish(report, [sys.modules[__name__], vigil_learning, vigil_room, vigil_study, artifacts, stats,
                        conversations, skills, duties, jobs, keeper, social, social_memory, dialogue,
                        initiative, training, director, beliefs])
    artifacts.verify(run.path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seats", type=int, choices=range(2, 9), default=4)
    parser.add_argument("--seeds", type=int, nargs="+", required=True)
    parser.add_argument("--channels", choices=vigil_room.CHANNELS, required=True)
    parser.add_argument("--memory", choices=social_memory.MEMORIES, default="evidence")
    parser.add_argument("--seconds", type=int, default=285)
    parser.add_argument("--silent", action="store_true")
    parser.add_argument("--locked", action="store_true")
    parser.add_argument("--no-bell", action="store_true")
    asyncio.run(run(parser.parse_args()))
