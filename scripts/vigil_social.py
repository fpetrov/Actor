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
from actor_vigil import (audience, counsel, dialogue, duties, initiative, jobs, keeper, partners,
                         social, social_learning, social_memory, training)
import vigil_guides
import vigil_learning
import vigil_room
import vigil_study


async def play(session, options, *, policy=None, speaker=None):
    start = time.monotonic()
    tape = training.Tape(duties.read(session))
    advisor, sources = policy or (None, None)
    actions = []
    def record(d):
        tape(d)
        x = d.before.facts
        actions.append({"goal": d.choice, "phase": x["phase"], "revision": x["revision"],
                        "day": x["day"], "ok": d.result.status == "succeeded" and d.result.confirmed > 0,
                        "reason": d.result.reason, "patient": x["patient"], "heard_id": x["heard_id"],
                        "escort": x["escort"] if d.choice == "accompany" else 0,
                        "avoided": x.get("avoid_id", 0) if d.choice == "avoid" else 0,
                        "backup": bool(x.get("bell_backup") and d.choice in ("assemble", "convene")),
                        "target": x["vote_ref"] if d.choice == "vote" else 0,
                        "seconds": d.result.elapsed})
    if speaker is not None and advisor is not None:
        raise ValueError("Use one speech selector at a time")
    try:
        driver, view = await social.participate(session, seconds=options.seconds, memory=options.memory,
            conduct=getattr(options, "conduct", "standard"),
            choice=advisor if speaker is None else speaker,
            communicate=not options.silent, renew=not options.locked, record=record, convene=not options.no_bell)
    finally:
        if isinstance(speaker, vigil_guides.LiveSpeaker):
            await speaker.close()
    metrics = speaker.gate.metrics if isinstance(speaker, vigil_guides.LiveSpeaker) else (
        speaker.metrics if speaker is not None else None)
    final = driver.env.read()
    rows, labels = tape.close(final)
    summary = vigil_study.participant_summary(driver, tape, time.monotonic() - start, final)
    book = view.book
    if book is None:
        raise RuntimeError("Missing owner-only perception")
    if view.initiative.audience is not None:
        view.profile.update({"audience_" + k: n for k, n in view.initiative.audience.metrics.items()})
    return stats.rounded({
        **({"advice": advisor.decisions, "sources": dict(sources)} if advisor is not None else {}),
        **({"inference": dict(metrics)} if metrics is not None else {}),
        "ref": book.me, "summary": summary, "actions": actions, "learn": training.records(rows, labels),
        "speech": view.initiative.log, "events": list(book.events), "profile": dict(view.profile),
        "assignment": book.assignment, "allies": sorted(book.allies), "evicted": book.counts["missed"],
        "estimates": book.estimates, "suspect": book.suspect(),
    })


async def run(args, *, bundle=None):
    if (not 1 <= len(args.seeds) <= 48 or len(set(args.seeds)) != len(args.seeds)
            or any(not 0 <= k < 2**31 for k in args.seeds) or not 10 <= args.seconds <= 900):
        raise ValueError("Use 1–48 different seeds and 10–900 seconds per natural watch")
    config = {"study": "vigil.social.v2", "seats": args.seats, "seeds": args.seeds,
              "memory": args.memory, "silent": args.silent, "renew": not args.locked,
              "convene": not args.no_bell, "channels": args.channels, "seconds": args.seconds,
              "build": vigil_study.identify(args.player)}
    if getattr(args, "conduct", "standard") != "standard":
        config["conduct"] = args.conduct
    if bundle is None and getattr(args, "guide", None):
        engine = vigil_guides.model([args.guide], args.local, args.device)
        bundle = vigil_guides.Bundle(args.guide, decisions=args.decisions, fitted=args.fitted, test=args.seeds,
                                     build=config["build"], engine=engine)
    if bundle is not None:
        if args.silent:
            raise ValueError("Use a communicating treatment with a social strategy")
        config["strategy"] = bundle.identity
    run = artifacts.Run(args.output, config)
    matches = []
    for index, seed in enumerate(args.seeds):
        async with vigil_room.room(args.player, run.path / f"room-{seed}", seats=args.seats,
                                   seed=seed, channels=args.channels) as sessions:
            await vigil_learning.ready(sessions, tuple(i % 6 for i in range(args.seats)))
            fingerprint = vigil_study.setup(sessions)
            worker = bundle.worker(len(sessions)) if bundle else None
            try:
                with_index = index + getattr(args, "offset", 0)
                async with asyncio.TaskGroup() as group:
                    playing = [group.create_task(play(s, args,
                        **(bundle.controls(with_index, i, worker) if bundle else {})))
                        for i, s in enumerate(sessions)]
            finally:
                if worker:
                    await worker.close()
            participants = [task.result() for task in playing]
        artifacts.save(run.path / f"private-{seed}.json", participants)
        meter = (stats.rounded(dict(usage=dict(worker.profile), latency=worker.times)) if worker else None)
        scores = conversations.grade(participants, meter=meter)
        match = {"seed": seed, "fingerprint": fingerprint, "winner": participants[0]["summary"]["result"],
                 **scores}
        if meter is not None:
            match["meter"] = meter
        artifacts.save(run.path / f"match-{seed}.json", match)
        matches.append(match)
        print("Watch", seed, match["winner"], scores["voices"], scores["intents"], flush=True)
    report = {"study": config["study"], "config_sha256": run.config, **conversations.summary(matches)}
    run.finish(report, [sys.modules[__name__], vigil_learning, vigil_room, vigil_study, artifacts, stats,
                        conversations, skills, duties, jobs, keeper, social, social_memory, dialogue,
                        initiative, training, director, beliefs, vigil_guides, social_learning, counsel,
                        audience, partners])
    artifacts.verify(run.path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seats", type=int, choices=range(2, 9), default=4)
    parser.add_argument("--seeds", type=int, nargs="+", required=True)
    parser.add_argument("--channels", choices=vigil_room.CHANNELS, required=True)
    parser.add_argument("--memory", choices=social_memory.MEMORIES, default="evidence")
    parser.add_argument("--conduct", choices=social.CONDUCT, default="standard")
    parser.add_argument("--seconds", type=int, default=285)
    parser.add_argument("--silent", action="store_true")
    parser.add_argument("--locked", action="store_true")
    parser.add_argument("--no-bell", action="store_true")
    parser.add_argument("--guide", help="rules, random, explore, ensemble, q, hybrid or a recorded probe name")
    parser.add_argument("--decisions", type=Path, help="verified offline language strategy folder")
    parser.add_argument("--fitted", type=Path, help="verified social return model")
    parser.add_argument("--local", type=Path, help="verified Qwen directory for live and live_cycle")
    parser.add_argument("--device", choices=("cpu", "mps"), default="cpu")
    asyncio.run(run(parser.parse_args()))
