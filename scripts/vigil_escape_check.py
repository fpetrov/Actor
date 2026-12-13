"""Watch a local controller react to a visible pursuer at night.

Only the fixture chooses the starting formation. Scripted actors never attack,
and the controller cannot see the fixture, the other clients or the evaluator.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import time

from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import jobs, keeper, pb
from actor_vigil.play import BEAST, distance

import play_vigil
import vigil_play_stats as stats
import vigil_room as local
from vigil_street_check import autonomous, command, require


def visible(v):
    person = v.person(BEAST)
    return person and not (person.wounded or person.flying or person.restrained)


async def sample(session, duration):
    start = time.monotonic()
    begin = jobs.read_view(session)[1]
    require(visible(begin), "No visible night encounter")
    pos = begin.watch.position
    require(begin.work.HasField("workshop"), "Missing workshop on encounter")
    door = begin.work.workshop
    initial_door = distance(pos, door)
    threat = begin.person(BEAST).at
    post = keeper.refuge_from(begin, threat)
    print("Visible at", round(distance(pos, threat)), "px, initial post", post or "none", flush=True)
    first = None
    peak = travel = movement = 0.
    still = stats.Stillness()
    home = stats.Stillness()
    mobile = stats.Stillness()
    pursuit = 0.
    previous = pos
    count = 0
    while True:
        v = jobs.read_view(session)[1]
        w = v.watch
        now = time.monotonic()
        require(v.phase == "night" and w.can_move and not (w.out or w.wounded or w.changing), "Mobility changed")
        count += 1
        elapsed = now - start
        travel += distance(previous, w.position)
        previous = w.position
        delta = distance(pos, previous)
        if first is None and delta > 5:
            first = elapsed
        movement = max(movement, delta)
        peak = max(peak, distance(threat, previous))
        danger = visible(v) and distance(v.person(BEAST).at, previous) <= 130
        if visible(v):
            pursuit = max(pursuit, distance(v.person(BEAST).at, threat))
        still.sample(now, previous, bool(danger))
        # The recommended workplace can change as the witness runs. Keep
        # measuring the same door for the full twelve-second observation.
        home.sample(now, previous, distance(door, previous) <= 45)
        mobile.sample(now, previous, True)
        if elapsed >= duration:
            break
        await local.wait_watch(session, lambda q: q.stamp.revision > w.stamp.revision, timeout=2)
    return dict(observations=count, initial_px=round(distance(pos, threat)), initial_post=post,
                start_to_door_px=round(initial_door, 2),
                first_motion_s=None if first is None else round(first, 3),
                path_px=round(travel), max_motion_px=round(movement), farthest_from_starting_beast_px=round(peak),
                visible_pursuit_px=round(pursuit), mobile=mobile.counts(),
                near_beast=still.counts(), near_workshop=home.counts())


async def follow(actor, pursuer, worker):
    """Follow only a presently visible traveller, then stop without attacking."""
    first = local.state(actor)
    try:
        async with asyncio.timeout(5):
            while True:
                w = local.state(actor)
                other = jobs.read_view(actor)[1].person(worker)
                if not other or other.wounded or w.stamp.phase != "night":
                    break
                if distance(w.position, other.at) > 42:
                    step = await pursuer.run("vigil.navigate", dict(place="person", target=worker, within=25))
                    if step.status != "succeeded":
                        break
                await local.wait_watch(actor, lambda q: q.stamp.revision > w.stamp.revision)
    except TimeoutError:
        pass
    finally:
        await pursuer.cancel()
    return round(distance(first.position, local.state(actor).position))


async def exercise(sessions, args):
    traveller, actor = sessions[2], sessions[-1]
    await play_vigil.seats(sessions[:-1])
    await local.start_watch(sessions)
    require(local.state(actor).role in ("vampire", "werewolf"), "Expected a marked fourth seat")
    require(local.state(traveller).trade == 2, "Expected the herbalist")
    worker = SkillScheduler(traveller, SkillRegistry.discover())
    pursuer = SkillScheduler(actor, SkillRegistry.discover())
    await asyncio.gather(command(worker, "navigate", place=args.place, within=18), command(pursuer, "runes"))
    require(local.state(actor).runes == 3, "Rune trip failed")
    # Meet near the public landmark on a normal route from the central square.
    await command(pursuer, "navigate", place="belfry", within=18)
    origin = local.state(traveller).position
    if distance(local.state(actor).position, origin) > 96:
        approach = asyncio.create_task(pursuer.run("vigil.navigate",
                                   dict(place="point", x=origin.x, y=origin.y, within=12)))
        try:
            await local.wait_watch(actor, lambda w: distance(w.position, origin) <= 93, timeout=25)
        finally:
            await pursuer.cancel()
            await approach
        await local.wait_watch(actor, lambda w: not w.route_remaining)
    print("Waiting for dusk", round(distance(local.state(actor).position, origin)), flush=True)
    phases = set()

    def dark(w):
        phases.add(w.stamp.phase)
        return pb.ACTION_KIND_TRANSFORM in w.available

    await local.wait_watch(actor, dark, timeout=106)
    await command(pursuer, "interact", operation="transform")
    await local.wait_watch(traveller, lambda _: visible(jobs.read_view(traveller)[1]), timeout=6)
    async with autonomous([traveller]):
        if args.follow:
            async with asyncio.TaskGroup() as group:
                read = group.create_task(sample(traveller, 12))
                chase = group.create_task(follow(actor, pursuer, local.state(traveller).earshot.self))
            result, moved = read.result(), chase.result()
            result["pursuit_px"] = moved
            require(moved > 60 and result["visible_pursuit_px"] > 60, "Did not observe pursuit")
        else:
            result = await sample(traveller, 12)
    result["briefing"] = "patrol_briefing" in phases
    print("Encounter", result, flush=True)
    if not args.baseline:
        require(result["first_motion_s"] is not None and result["first_motion_s"] < 2.5,
                "No timely reaction to a close visible pursuer")
        require(result["max_motion_px"] > 100 and result["near_beast"]["longest_still_s"] < 2.5,
                "Did not continue away from the encounter")
        require(result["farthest_from_starting_beast_px"] > result["initial_px"] + 75,
                "No separation from the place of the encounter")
    return result


async def check(args):
    async with local.room(args.player, args.output, 4, seed=args.seed) as sessions:
        result = await exercise(sessions, args)
    result.update(seed=args.seed, baseline=args.baseline, place=args.place, follow=args.follow)
    with (args.output / "escape.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
    print("Verified", result, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=2632)
    parser.add_argument("--follow", action="store_true", help="Move toward the traveller for up to five seconds")
    parser.add_argument("--place", choices=("workshop", "shop", "engineer"), default="workshop")
    parser.add_argument("--baseline", action="store_true", help="Measure the initial response without requiring motion")
    parser.add_argument("--output", type=Path, required=True)
    asyncio.run(check(parser.parse_args()))
