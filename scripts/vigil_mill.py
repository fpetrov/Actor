"""Reproduce races between the last sluice input and a completed workshop.

Optional fault injection delays existing guest input without changing the
authority, the decision, resources, game clock or observed puzzle values.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import deque
import json
from pathlib import Path
from unittest.mock import patch

from actor_runtime.skills import SkillError, SkillRegistry, SkillScheduler
from actor_vigil import ACT, pb
from actor_vigil.play import Player
import vigil_room as local
from vigil_learning import ready


async def probe(session, latency):
    scheduler = SkillScheduler(session, SkillRegistry.discover())
    logs, original = deque(maxlen=6), Player.send
    delayed = False

    async def measured(player, capability, request):
        nonlocal delayed
        if capability != ACT or request.kind != pb.ACTION_KIND_TOOL:
            return await original(player, capability, request)
        initial = player.view()
        progress = initial.work.puzzle.progress
        inject = latency if not delayed and progress > .94 else 0.
        row = dict(start=round(progress, 4), key=request.hold or request.tool, delay=inject)
        if inject:
            delayed = True
            await asyncio.sleep(inject)
        try:
            await original(player, capability, request)
        except SkillError as ex:
            row.update(failure=ex.code, receipt=ex.details.get("code", ""))
            raise
        finally:
            latest = player.view()
            row.update(end=round(latest.work.puzzle.progress, 4),
                       closed=not latest.work.HasField("puzzle"),
                       change=latest.watch.coins - initial.watch.coins)
            logs.append(row)

    with patch.object(Player, "send", measured):
        result = await scheduler.run("vigil.craft", {})
    await asyncio.sleep(.4)
    state, work = local.state(session), local.work(session)
    return {"status": result.status, "reason": result.reason, "commands": result.commands_sent,
            "delayed": delayed, "final_wage": state.coins - 3,
            "final_open": work.HasField("puzzle"), "last_inputs": list(logs)}


async def study(args):
    args.output.mkdir(parents=True, mode=0o700, exist_ok=False)
    rows = []
    for n in range(args.rooms):
        settings = {"seed": args.start + n} if args.start is not None else {}
        async with local.room(args.player, args.output / f"mill-{n}", **settings) as sessions:
            await ready(sessions, (3, 1))
            row = await probe(sessions[0], args.delay)
            rows.append(row)
            print(n, json.dumps(row), flush=True)
    (args.output / "summary.json").write_text(json.dumps(rows, indent=2) + "\n")
    if not all((r["status"] == "succeeded") == (r["final_wage"] == 2 and not r["final_open"]) for r in rows):
        raise SystemExit("Workshop report and later authoritative readback disagree")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rooms", type=int, default=4, choices=range(1, 33))
    parser.add_argument("--start", type=int)
    parser.add_argument("--delay", type=float, default=.32)
    args = parser.parse_args()
    if not 0 <= args.delay <= .6:
        parser.error("Choose 0–600 ms delay in seconds")
    asyncio.run(study(args))
