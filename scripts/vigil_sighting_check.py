"""Check private rune evidence and subsequent speech in a muted local watch."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
import json
from pathlib import Path
import time

from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import dialogue, jobs, pb
from actor_vigil.play import distance
import play_vigil
import vigil_play_stats as stats
import vigil_room as local
from vigil_street_check import autonomous, command, require


async def approach(session, step, site, radius):
    """Stage a participant on the road without teleporting or changing their view."""
    if distance(site, local.state(session).position) <= radius:
        return
    move = asyncio.create_task(step.run("vigil.navigate", dict(place="point", x=site.x, y=site.y, within=10)))
    try:
        await local.wait_watch(session, lambda w: distance(w.position, site) <= radius, timeout=16)
    finally:
        await step.cancel()
        await move
    await local.wait_watch(session, lambda w: not w.route_remaining)


async def request_watch(sessions, invite, site, stack):
    witness, _, _, actor = sessions
    origin = local.state(witness).position
    initial = round(distance(origin, site))
    require(90 <= initial <= 144, "The volunteer must start beyond sight range but hear ordinary speech")
    peer = local.state(witness).earshot.self
    guest = local.state(actor).earshot
    words = dialogue.vocabulary({p.ref: p.name for p in guest.participants})
    seats = await stack.enter_async_context(stats.listening(sessions[:-1]))
    await command(invite, "say", voice="talk", target=peer, text="Проверьте алтари")
    await local.wait_watch(witness, lambda w: any(r.target == peer and r.person == guest.self
                           and r.kind == "talk" for r in w.earshot.recent))
    # From here on only the brain may move the volunteer. The request
    # contains no place coordinates, seed, role or route.
    await stack.enter_async_context(autonomous([witness]))
    await local.wait_watch(actor, lambda w: any(
        r.person == peer and r.target == guest.self and r.kind == "talk"
        and dialogue.interpret(r.words, words).intent == "accept_watch" for r in w.earshot.recent), timeout=7)
    close = await local.wait_watch(witness, lambda w: distance(w.position, site) <= 50
                                   and stats.near_altar(jobs.read_view(witness)[1]), timeout=8)
    progress = round(distance(origin, close.position))
    require(progress >= 40, "The volunteer was already at the altar")
    print("Accepted the watch", initial, progress, flush=True)
    # Give the guest time to make a decision. A volunteer who brushes
    # past the altar on the way to another task cannot pass this check.
    began = time.monotonic()
    await local.wait_watch(actor, lambda _: time.monotonic() - began >= 2, timeout=4)
    return seats, dict(start_px=initial, moved_px=progress, waited_s=round(time.monotonic() - began, 2))


def caller_receipt(witness, caller):
    """The autonomous witness can reach the bell before the scripted fallback."""
    require(witness.at_council and caller.at_council and witness.called_by_self != caller.called_by_self,
            "Expected exactly one personal bell receipt")
    return bool(witness.called_by_self)


async def exercise(sessions, *, baseline=False, council=False, near=False, invited=False):
    # The fixture choreographs a meeting with ordinary local skills. Only
    # the eyewitness runs a Brain. It has access to its own session alone.
    witness, listener, caller, actor = sessions
    await play_vigil.seats(sessions[:-1])
    await local.start_watch(sessions)
    require(local.state(actor).role in ("vampire", "werewolf"), "Expected a marked fourth seat")
    steps = [SkillScheduler(s, SkillRegistry.discover()) for s in sessions]
    await command(steps[3], "navigate", place="rune", within=10)
    site = local.state(actor).position
    async with AsyncExitStack() as stack:
        if invited:
            await asyncio.gather(approach(witness, steps[0], site, 129), approach(listener, steps[1], site, 118))
            seats, trip = await request_watch(sessions, steps[3], site, stack)
        else:
            await command(steps[0], "navigate", place="point", x=site.x, y=site.y, within=14)
            await approach(listener, steps[1], site, 118 if near else 218)
        result = await collection(sessions, steps, site, near, baseline, council, invited, stack)
        if invited:
            tally = stats.summary(seats, True)["agents"][0]
            require(not tally["incomplete"] and tally["street"]["accepted"] == 1
                    and tally["after_accepting"]["altar"] == 1, "The observer did not confirm the altar trip")
            result["trip"] = dict(**trip, accepted=1, altar=1)
        return result


async def collection(sessions, steps, site, near, baseline, council, invited, stack):
    witness, listener, caller, actor = sessions
    marked = local.state(actor).earshot.self
    gaps = [round(distance(site, local.state(s).position)) for s in sessions[:3]]
    print("Witness, listener and control distances", gaps, flush=True)
    require(gaps[0] < 76 < min(gaps[1:]), "Wrong sight distances in fixture")
    # The witness can still be on cooldown after accepting. Use the
    # silent listener to check the fixture, then require the actual receipts.
    source, recipient = (listener, witness) if invited else (witness, listener)
    shared = jobs.read_view(source)[1]
    other = shared.person(local.state(recipient).earshot.self)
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

    if not invited:
        await stack.enter_async_context(autonomous([witness]))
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
        # Give the witness the first chance to convene. A second caller
        # must never receive credit for a council started by someone else.
        ready = await local.wait_watch(caller, lambda w: (w.clock >= .65 and pb.ACTION_KIND_RING in w.available)
                                       or w.stamp.phase in ("ringing", "discussion"), timeout=80)
        attempted = None
        if ready.stamp.phase == "day" and pb.ACTION_KIND_RING in ready.available:
            attempted = await steps[2].run("vigil.interact", dict(operation="ring"))
        await local.wait_watch(caller, lambda w: w.stamp.phase == "discussion", timeout=10)
        await local.wait_watch(witness, lambda w: w.stamp.phase == "discussion", timeout=3)
        own = caller_receipt(jobs.read_view(witness)[1], jobs.read_view(caller)[1])
        if attempted is None:
            require(own, "No one confirmed the call")
        elif own:
            require(attempted.status != "succeeded", "Two participants claimed a single call")
        else:
            require(attempted.status == "succeeded", "Missing fallback acknowledgement")
        result["witness_called"] = own
        fire = await local.wait_watch(caller, lambda w: reports(w, "council"), timeout=20)
        result["public_council"] = len(reports(fire, "council"))
        require(result["public_council"] == 1, "No identifiable public testimony")
    return result


async def check(args):
    if args.invited and (args.baseline or not args.near):
        raise ValueError("An invited observer requires --near and the current policy")
    async with local.room(args.player, args.output, 4, seed=args.seed) as sessions:
        result = await exercise(sessions, baseline=args.baseline, council=args.council, near=args.near,
                                invited=args.invited)
    result.update(seed=args.seed, baseline=args.baseline, council=args.council, near=args.near, invited=args.invited)
    with (args.output / "sighting.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
    print("Verified", result, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=2632)
    parser.add_argument("--near", action="store_true", help="Place the listener in normal speaking range")
    parser.add_argument("--invited", action="store_true", help="Ask the witness to check an altar from the road")
    parser.add_argument("--baseline", action="store_true", help="Record the first street reaction without requiring it")
    parser.add_argument("--council", action="store_true", help="Also require public testimony at the council")
    parser.add_argument("--output", type=Path, required=True)
    asyncio.run(check(parser.parse_args()))
