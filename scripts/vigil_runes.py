"""Observe rune approach distances and real interaction acknowledgements in private local rooms."""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import time
from unittest.mock import patch

from actor_runtime.skills import SkillScheduler, SkillRegistry
from actor_vigil import ACT, pb
from actor_vigil.duties import controller_port
from actor_vigil.play import Player
from vigil_learning import ready
import vigil_room as local


async def diagnose(session):
    scheduler = SkillScheduler(session, SkillRegistry.discover())
    env = controller_port(session)
    start = time.monotonic()
    trace, underlying = [], Player.send

    def snapshot(event, f):
        x = f.facts
        trace.append(dict(event=event, time=round(time.monotonic() - start, 3), distance=x["near.rune"],
                          available=x["can.interact"], route=x["distance"], runes=x["runes"]))

    async def measured(player, cap, request):
        if cap == ACT and request.kind == pb.ACTION_KIND_INTERACT:
            snapshot("attempt", env.read())
            await underlying(player, cap, request)
            snapshot("accepted", env.read())
        else:
            await underlying(player, cap, request)

    async def watch():
        frame = env.read()
        snapshot("start", frame)
        while frame.status == "playing":
            nxt = await env.wait_newer(frame)
            if (nxt.facts["can.interact"] != frame.facts["can.interact"]
                    or nxt.facts["runes"] != frame.facts["runes"]
                    or 0 <= nxt.facts["near.rune"] < 45 and nxt.facts["near.rune"] != frame.facts["near.rune"]):
                snapshot("observation", nxt)
            frame = nxt

    observer = asyncio.create_task(watch())
    try:
        with patch.object(Player, "send", measured):
            result = await scheduler.run("vigil.runes", {})
    finally:
        observer.cancel()
        await asyncio.gather(observer, return_exceptions=True)
    snapshot("end", env.read())
    return {"status": result.status, "reason": result.reason, "seconds": round(result.duration_seconds, 3),
            "total": trace[-1]["runes"], "commands": result.commands_sent, "trace": trace}


async def study(args):
    if not 1 <= len(args.seeds) <= 24 or len(set(args.seeds)) != len(args.seeds):
        raise ValueError("Use distinct seeds within the room budget")
    args.output.mkdir(parents=True, mode=0o700, exist_ok=False)
    rows = []
    for seed in args.seeds:
        async with local.room(args.player, args.output / f"case-{seed}", seats=4, seed=seed) as sessions:
            await ready(sessions, (0, 1, 2, 3))
            marked = next(s for s in sessions if local.state(s).role in ("werewolf", "vampire"))
            data = await diagnose(marked)
        (args.output / f"trace-{seed}.json").write_text(json.dumps(data, indent=2) + "\n")
        rows.append({"seed": seed, **{k: v for k, v in data.items() if k != "trace"}})
        print(json.dumps(rows[-1]), flush=True)
    (args.output / "summary.json").write_text(json.dumps(rows, indent=2) + "\n")
    if not all(r["status"] == "succeeded" and r["total"] == 3 for r in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seeds", type=int, nargs="+", required=True)
    asyncio.run(study(parser.parse_args()))
