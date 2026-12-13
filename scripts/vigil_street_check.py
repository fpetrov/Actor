"""Rehearse a spontaneous request from a nearby player without choosing a recipient."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path

from actor_runtime.episodes import EpisodeLimits, MatchEpisodeController
from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import companion, dialogue, jobs, strategy
from actor_vigil.match import VigilMatchPolicy
from actor_vigil.play import distance
from actor_vigil.social_brain import CompanyBrain
import play_vigil
import vigil_room as local


OFFERS = {
    "walk": ("Давайте вместе ходить", "along"),
    "kit": ("Сходите за повязкой, пожалуйста", "accept_kit"),
    "order": ("Помогите с заказами", "accept_order"),
    "hello": ("Привет, ребята!", "hello"),
    "passing": ("Привет! Как дела?", "about_watch"),
    "bell": ("Можете созвать сход?", "accept_bell"),
}


def require(yes, msg):
    if not yes:
        raise RuntimeError(msg)


@asynccontextmanager
async def autonomous(group):
    """Ordinary installed match flow. Stop the short exercise without claiming a game result."""
    controllers = [MatchEpisodeController(s, SkillRegistry.discover(),
                   lambda profile=p: CompanyBrain(profile), VigilMatchPolicy(),
                   limits=EpisodeLimits(duration_seconds=110, restart_cooldown_seconds=.15))
                   for s, p in zip(group, strategy.varied(len(group)), strict=True)]
    running = [asyncio.create_task(c.run()) for c in controllers]
    try:
        yield controllers
    finally:
        await asyncio.gather(*(c.cancel() for c in controllers))
        reports = await asyncio.gather(*running)
    require(all(r.status == "cancelled" for r in reports), "A participant stopped before the check")


async def command(steps, skill, **values):
    result = await steps.run("vigil." + skill, values)
    require(result.status == "succeeded", f"{skill} failed with {result.reason}")


async def stroll(steps, leader, volunteer):
    # A short public path at the square. The volunteer chooses its movement
    # independently, with no access to this destination or the leader's view.
    origin = local.state(leader).position
    start = local.state(volunteer).position
    peer = local.state(leader).earshot.self
    await local.wait_watch(leader, lambda w: "talk" in w.earshot.available, timeout=5)
    # A fixed eastward offset can be unreachable. Take the path to
    # the mill and release the lease after the first short stretch.
    x, y = dialogue.MILL
    route = asyncio.create_task(steps.run("vigil.navigate", dict(place="point", x=x, y=y)))
    try:
        await local.wait_watch(leader, lambda w: distance(w.position, origin) >= 90, timeout=5)
    finally:
        await steps.cancel()
        await route
    end = (await local.wait_watch(leader, lambda w: not w.route_remaining)).position
    follower = await local.wait_watch(volunteer, lambda w: distance(w.position, end) <= 45
                                       and distance(w.position, start) >= 28, timeout=6)
    require(companion.acceptance(jobs.read_view(volunteer)[1], peer), "Arrival without a walk agreement")
    await command(steps, "say", voice="talk", text="Разойдёмся")
    await local.wait_watch(volunteer, lambda w: any(
        row.person == peer and row.words == "Разойдёмся" for row in w.earshot.recent))
    require(not companion.acceptance(jobs.read_view(volunteer)[1], peer), "A public request was not revoked")
    return dict(leader_px=round(distance(origin, end)), volunteer_px=round(distance(start, follower.position)),
                gap_px=round(distance(follower.position, end)), released=True)


async def exercise(sessions, case):
    agents, leader = sessions[:-1], sessions[-1]
    steps = SkillScheduler(leader, SkillRegistry.discover())
    await play_vigil.seats(agents)
    await local.start_watch(sessions)
    guest = local.state(leader).earshot
    names = dialogue.vocabulary({p.ref: p.name for p in guest.participants})
    group = {local.state(s).earshot.self: s for s in agents}
    invite, expected = OFFERS[case]

    async def greet():
        await command(steps, "say", voice="talk", text=invite)
        await asyncio.gather(*(local.wait_watch(s, lambda w: any(row.words == invite and row.person == guest.self
            and not row.target for row in w.earshot.recent)) for s in agents))

    if case != "passing":
        await greet()

    def replies(w):
        return [r for r in w.earshot.recent if r.person in group and r.kind == "talk" and r.target == guest.self
                and dialogue.interpret(r.words, names).intent == expected]

    async with autonomous(agents):
        if case == "passing":
            await local.wait_watch(agents[0], lambda w: w.route_remaining > 30, timeout=6)
            await greet()
        w = await local.wait_watch(leader, replies, timeout=8)
        reply = replies(w)[0]
        volunteer = group[reply.person]
        origin = next(r for r in w.earshot.recent if r.words == invite and r.person == guest.self)
        delay = round(origin.age - reply.age, 2)
        gap = round(distance(w.position, local.state(volunteer).position))
        await local.wait_watch(volunteer, lambda w: any(r.person == w.earshot.self and r.words == reply.words
                                                       for r in replies(w)))
        print("Heard", case, expected, flush=True)
        outcome = {}
        if case == "walk":
            outcome = await stroll(steps, leader, volunteer)
        elif case == "kit":
            receipt = await local.wait_watch(volunteer, lambda w: w.coins == 0 and any(
                i.item == "Bandage" and i.count for i in w.inventory), timeout=20)
            outcome = dict(remaining_coins=receipt.coins, stocked=True)
        elif case == "order":
            await local.wait_watch(volunteer, lambda _: local.work(volunteer).order.completed_today > 0, timeout=65)
            outcome = dict(delivered=True)
        elif case == "bell":
            await local.wait_watch(volunteer, lambda w: w.stamp.phase == "discussion", timeout=85)
            outcome = dict(council=True, caller=jobs.read_view(volunteer)[1].called_by_self)
            require(outcome["caller"], "Another player called the council")
        # Check the complete overlap window even if the action finished quickly.
        if case in ("hello", "passing", "walk", "kit"):
            await local.wait_watch(leader, lambda w: any(r.words == invite and r.person == guest.self
                                                         and r.age >= 7 for r in w.earshot.recent), timeout=10)
        final = replies(local.state(leader))
        require(len(final) == 1 and final[0].number == reply.number, "Duplicate or missing volunteer")
        return dict(case=case, recipients=len(agents), echoes=1, delay_s=delay, contact_px=gap, **outcome)


async def check(player, output, case):
    async with local.room(player, output, 4, seed=2632) as sessions:
        result = await exercise(sessions, case)
    with (output / "street.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
    print("Verified", result, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--case", choices=OFFERS, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(check(args.player, args.output, args.case))
