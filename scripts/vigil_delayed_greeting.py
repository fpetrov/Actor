"""Let the initial greeting age before starting three local match controllers.

A short native stress test with movement. Nobody is required to answer.
Record the visitor's receipts separately from the speakers' own echoes.
"""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
import sys

from actor_research import artifacts as files
from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import dialogue, initiative, neighbours, social, social_memory, strategy
from actor_vigil.play import distance
import play_vigil
import vigil_audit
import vigil_room as local
import vigil_street_check as street
import vigil_study


GREETING = "Привет!"
GAPS = (1200, 1800)


def visitor_line(w, caller):
    rows = [r for r in w.earshot.recent if r.person == caller and r.day == 1 and r.kind == "talk"
            and not r.target and r.words == GREETING]
    if len(rows) > 1:
        raise ValueError("Repeated fixture")
    return rows[0] if rows else None


def opening(watches, caller):
    owners = {w.earshot.self for w in watches}
    if len(owners) != 4 or len(watches) != 4 or caller not in owners or not all(1 <= i <= 64 for i in owners):
        raise ValueError("Incomplete opening")
    confirmed, heard = {}, {}
    for w in watches:
        me = w.earshot.self
        start = visitor_line(w, caller)
        names = {p.ref: p.name for p in w.earshot.participants}
        if (not start or not 7 <= start.age <= 10 or w.stamp.day != 1 or w.stamp.phase != "day"
                or w.out or names.keys() != owners or len(w.earshot.participants) != 4):
            raise ValueError("Missing the common opening or the full response window")
        lexicon = dialogue.vocabulary(names)
        previous = None
        for r in w.earshot.recent:
            if (not 0 <= r.age <= 20 or previous and
                    (r.number != previous.number + 1 or r.age > previous.age + .01)):
                raise ValueError("Missing or misordered receipt")
            previous = r
            if (r.number <= start.number or r.target != caller or r.kind != "talk" or r.day != 1
                    or r.person not in owners - {caller} or me not in (caller, r.person)
                    or dialogue.interpret(r.words, lexicon).intent != "hello"):
                continue
            inbox = heard if me == caller else confirmed
            if r.person in inbox or not 0 <= r.age <= start.age:
                raise ValueError("Ambiguous or misordered answer")
            inbox[r.person] = round(1000 * (start.age - r.age))
    if not heard.keys() <= confirmed.keys():
        raise ValueError("The visitor heard an unconfirmed line")
    return dict(own_ms=sorted(confirmed.values()), visitor_ms=sorted(heard.values()))


async def exercise(sessions, gap):
    agents, guest = sessions[:-1], sessions[-1]
    await play_vigil.seats(agents)
    await local.start_watch(sessions)
    caller = local.state(guest).earshot.self
    await street.command(SkillScheduler(guest, SkillRegistry.discover()), "say", voice="talk", text=GREETING)

    async def through(age):
        def reached(w):
            line = visitor_line(w, caller)
            return line and line.age >= age
        await asyncio.gather(*(local.wait_watch(s, reached, timeout=11) for s in sessions))
        return [local.state(s) for s in sessions]

    at = await through(gap / 1000)
    elapsed = [round(1000 * visitor_line(w, caller).age) for w in at]
    if min(elapsed) < gap or max(elapsed) > gap + 1000:
        raise ValueError("Controller start outside the planned window")
    async with street.autonomous(agents):
        end = await through(7.3)
    result = opening(end, caller)
    result.update(youngest_ms=min(elapsed), oldest_ms=max(elapsed),
                  moved=sum(distance(a.position, b.position) >= 48 for a, b in zip(at[:-1], end[:-1], strict=True)))
    return result


async def run(player, output):
    run = files.Run(output, dict(study="vigil.delayed.v1", build=vigil_study.identify(player),
        profiles=[p.sha256 for p in strategy.varied(3)], seed=2632, guests=4, channels="personal",
        gaps_ms=list(GAPS), end_ms=7300, prompt="hello"))
    results, rooms = {}, []
    for gap in GAPS:
        folder = output / str(gap)
        async with local.room(player, folder, 4, seed=2632, channels="personal") as group:
            results[str(gap)] = await exercise(group, gap)
        rooms.append((str(gap), folder, 4, False, "personal", files.digest(results[str(gap)])))
        print(gap, results[str(gap)], flush=True)
    audit = vigil_audit.inspect(rooms)
    if audit["totals"]["affected_rooms"]:
        raise ValueError("Native validation failed")
    run.finish(dict(config_sha256=run.config, results=results, totals=audit["totals"],
                    logs_sha256=audit["logs_sha256"]),
               [sys.modules[__name__], dialogue, initiative, neighbours, social, social_memory, strategy,
                play_vigil, local, street, vigil_study, vigil_audit, files])
    files.verify(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    asyncio.run(run(**vars(parser.parse_args())))
