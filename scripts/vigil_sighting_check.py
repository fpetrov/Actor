"""Check private rune evidence and subsequent speech in a muted local watch."""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import dialogue, jobs, pb
from actor_vigil.play import distance
import play_vigil
import vigil_room as local
from vigil_street_check import autonomous, command, require


async def exercise(sessions, *, baseline=False, council=False, near=False):
    # The fixture choreographs a meeting with ordinary local skills. Only
    # the eyewitness runs a Brain. It has access to its own session alone.
    witness, listener, caller, actor = sessions
    await play_vigil.seats(sessions[:-1])
    await local.start_watch(sessions)
    require(local.state(actor).role in ("vampire", "werewolf"), "Expected a marked fourth seat")
    steps = [SkillScheduler(s, SkillRegistry.discover()) for s in sessions]
    await command(steps[3], "navigate", place="rune", within=10)
    site = local.state(actor).position
    marked = local.state(actor).earshot.self
    await command(steps[0], "navigate", place="point", x=site.x, y=site.y, within=14)
    # Stop on approach, outside sight radius but inside potential calling distance.
    approach = 118 if near else 218
    if distance(site, local.state(listener).position) > approach:
        move = asyncio.create_task(steps[1].run("vigil.navigate",
                                   dict(place="point", x=site.x, y=site.y, within=10)))
        try:
            await local.wait_watch(listener, lambda w: distance(w.position, site) <= approach, timeout=16)
        finally:
            await steps[1].cancel()
            await move
        await local.wait_watch(listener, lambda w: not w.route_remaining)
    gaps = [round(distance(site, local.state(s).position)) for s in sessions[:3]]
    print("Witness, listener and control distances", gaps, flush=True)
    require(gaps[0] < 76 < min(gaps[1:]), "Wrong sight distances in fixture")
    shared = jobs.read_view(witness)[1]
    other = shared.person(local.state(listener).earshot.self)
    require(other and "call" in other.addressable, "No open path to a listener")
    require(("talk" in other.addressable) == near, "Unexpected range to the listener")
    await command(steps[3], "interact", operation="interact")
    require(local.state(actor).runes == 1, "No collection")

    def sightings(w):
        return [r for r in w.earshot.recent if r.kind == "sight_rune"]

    private = await local.wait_watch(witness, sightings, timeout=3)
    observer = private.earshot.self
    sight, = sightings(private)
    require(sight.person == marked and not sight.words, "Identity or visibility mismatch")
    lexicon = dialogue.vocabulary({p.ref: p.name for p in private.earshot.participants})

    def reports(w, phase):
        return [r for r in w.earshot.recent if (r.kind == "council") == (phase == "council")
                and r.person == observer and dialogue.interpret(r.words, lexicon)
                == dialogue.Statement("report", marked)]

    async with autonomous([witness]):
        w = await local.wait_watch(witness, lambda w: any(r.age >= 6 for r in sightings(w)), timeout=9)
        before = reports(w, "day")
        receivers = [bool(reports(local.state(s), "day")) for s in (listener, actor)]
        require(not any(sightings(local.state(s)) for s in sessions[1:]), "A private sight leaked")
        result = dict(distances_px=gaps, private_sights=1, other_sights=0, day=[r.kind for r in before],
                      public=bool(before and not before[0].target),
                      heard_by_listener=receivers[0], heard_by_actor=receivers[1],
                      delay_s=round(sightings(w)[0].age - before[0].age, 2) if before else None)
        print("Street", result, flush=True)
        if not baseline:
            # The observer may have walked into talking range before speaking.
            # Require the actual public receipts rather than a guessed volume.
            require(len(before) == 1 and before[0].kind in ("talk", "call") and result["public"]
                    and all(receivers), "No single public warning")
        if council:
            await command(steps[2], "navigate", place="belfry", within=14)
            ready = await local.wait_watch(caller, lambda w: pb.ACTION_KIND_RING in w.available
                                           or w.stamp.phase in ("ringing", "discussion"), timeout=80)
            if pb.ACTION_KIND_RING in ready.available:
                await command(steps[2], "interact", operation="ring")
            await local.wait_watch(caller, lambda w: w.stamp.phase == "discussion", timeout=10)
            fire = await local.wait_watch(caller, lambda w: reports(w, "council"), timeout=20)
            result["public_council"] = len(reports(fire, "council"))
            require(result["public_council"] == 1, "No identifiable public testimony")
        return result


async def check(args):
    async with local.room(args.player, args.output, 4, seed=args.seed) as sessions:
        result = await exercise(sessions, baseline=args.baseline, council=args.council, near=args.near)
    result.update(seed=args.seed, baseline=args.baseline, council=args.council, near=args.near)
    with (args.output / "sighting.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
    print("Verified", result, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=2632)
    parser.add_argument("--near", action="store_true", help="Place the listener in normal speaking range")
    parser.add_argument("--baseline", action="store_true", help="Record the first street reaction without requiring it")
    parser.add_argument("--council", action="store_true", help="Also require public testimony at the council")
    parser.add_argument("--output", type=Path, required=True)
    asyncio.run(check(parser.parse_args()))
