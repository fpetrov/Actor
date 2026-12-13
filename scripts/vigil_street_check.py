"""Rehearse spontaneous requests from a nearby player, including invitations by name."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import math
from pathlib import Path

from actor_runtime.episodes import EpisodeLimits, MatchEpisodeController
from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import companion, dialogue, jobs, neighbours, strategy
from actor_vigil.match import VigilMatchPolicy
from actor_vigil.play import distance
from actor_vigil.social_brain import CompanyBrain
import play_vigil
import vigil_play_stats as stats
import vigil_room as local


OFFERS = {
    "walk": ("Давайте вместе ходить", "along"),
    "named": ("Пойдём вместе?", "along"),
    "detour": ("Народ, кто со мной?", "along"),
    "kit": ("Сходите за повязкой, пожалуйста", "accept_kit"),
    "order": ("Помогите с заказами", "accept_order"),
    "hello": ("Привет, ребята!", "hello"),
    "chat": ("Привет!", "hello"),
    "quick": ("Привет!", "hello"),
    "resume": ("Привет!", "hello"),
    "passing": ("Привет! Как дела?", "about_watch"),
    "bell": ("Можете созвать сход?", "accept_bell"),
    "mill": ("Пойдём вместе к мельнице?", "accept_meet"),
    "cancel": ("Встретимся у мельницы?", "accept_meet"),
}
SUPPLIES = {"short": ("Resin", 2, "decline"), "packed": ("Bandage", 3, "ready")}
for _case, (_, _, _answer) in SUPPLIES.items():
    OFFERS[_case] = (OFFERS["kit"][0], _answer)


def require(yes, msg):
    if not yes:
        raise RuntimeError(msg)


@asynccontextmanager
async def autonomous(group, *, follow_up=True):
    """Ordinary installed match flow. Stop the short exercise without claiming a game result."""
    controllers = [MatchEpisodeController(s, SkillRegistry.discover(),
                   lambda profile=p: CompanyBrain(profile), VigilMatchPolicy(),
                   limits=EpisodeLimits(duration_seconds=110, restart_cooldown_seconds=.15))
                   for s, p in zip(group, strategy.varied(len(group), follow_up=follow_up), strict=True)]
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


async def meet(steps, leader, volunteer, names, cancel):
    place = dialogue.MILL
    caller = local.state(leader).earshot.self
    responder = local.state(volunteer).earshot.self

    def gap(w):
        return math.dist((w.position.x, w.position.y), place)

    def heard(w, intent):
        return any(r.person == responder and r.target == caller and r.kind == "talk"
                   and dialogue.interpret(r.words, names) == dialogue.Statement(intent, place="mill")
                   for r in w.earshot.recent)

    require(heard(local.state(leader), "accept_meet"), "An unrelated acceptance")
    start = gap(local.state(volunteer))
    if cancel:
        await local.wait_watch(volunteer, lambda w: gap(w) < start - 12 and w.route_remaining > 60, timeout=3)
        await local.wait_watch(leader, lambda w: "talk" in w.earshot.available, timeout=4)
        await command(steps, "say", voice="talk", text="Разойдёмся")
        await local.wait_watch(volunteer, lambda w: any(r.person == caller and r.words == "Разойдёмся"
                               for r in w.earshot.recent), timeout=3)
        released = await local.wait_watch(volunteer, lambda w: not w.route_remaining, timeout=2)
        require(gap(released) > 60, "Only stopped after reaching the mill")
        return dict(start_px=round(start), released_px=round(gap(released)))
    await command(steps, "navigate", place="point", x=place[0], y=place[1], within=35)
    at = await local.wait_watch(volunteer, lambda w: gap(w) <= 40, timeout=10)
    heard_at = await local.wait_watch(leader, lambda w: heard(w, "arrived"), timeout=5)
    require(start > 100 and gap(heard_at) <= 40 and not heard_at.out, "Expected both travellers at the mill")
    return dict(start_px=round(start), volunteer_px=round(gap(at)), caller_px=round(gap(heard_at)), arrived=True)


async def follow_up(steps, leader, volunteer, reply, names, case):
    """Send the invitation as soon as allowed, after typing, or not at all."""
    here = local.state(volunteer).position
    def elapsed(w):
        return next((r.age for r in w.earshot.recent if r.number == reply.number), 0.)
    w = await local.wait_watch(leader, lambda w: (case == "quick" or elapsed(w) >= 3)
                               and "talk" in w.earshot.available)
    offset = round(distance(here, local.state(volunteer).position))
    waited = round(elapsed(w), 2)
    print("After greeting", offset, "px", flush=True)
    require(offset < 32, "Speaker walked away during the typing interval")
    if case == "resume":
        again = await local.wait_watch(volunteer, lambda w: distance(here, w.position) >= 52, timeout=8)
        return dict(typing_px=offset, resumed_px=round(distance(again.position, here)))
    follow = "Пойдём вместе?"
    if case == "quick":
        require(local.state(volunteer).earshot.cooldown > 0, "Missed the volunteer's cooldown")
    await command(steps, "say", voice="talk", text=follow)
    def accepted(w):
        return [r for r in w.earshot.recent if r.number > reply.number and r.kind == reply.kind
                and r.target == w.earshot.self and dialogue.interpret(r.words, names).intent == "along"]
    w = await local.wait_watch(leader, accepted, timeout=7)
    require([r.person for r in accepted(w)] == [reply.person], "A different neighbour answered the invitation")
    await local.wait_watch(volunteer, lambda w: companion.acceptance(jobs.read_view(volunteer)[1], reply.target))
    walked = await stroll(steps, leader, volunteer)
    require(len(accepted(local.state(leader))) == 1, "More than one follow-up volunteer")
    return dict(typing_px=offset, waited_s=waited, same_speaker=True, **walked)


async def prepare(session, case):
    """Take the same trip with or without a purchase. Start the conversation back in the square."""
    w = local.state(session)
    require(w.coins == 3 and not w.inventory, "Expected the ordinary empty bag")
    steps = SkillScheduler(session, SkillRegistry.discover())
    if case == "kit":
        # Same trip as the other two conditions without spending a coin.
        await command(steps, "navigate", place="shop", within=18)
    else:
        item, cost, _ = SUPPLIES[case]
        await command(steps, "market", item=item, max_spend=cost)
    await command(steps, "navigate", place="point", x=w.position.x, y=w.position.y, within=5.)
    w = local.state(session)
    if case in SUPPLIES:
        require(w.coins == 3 - cost and any(i.item == item and i.count for i in w.inventory),
                "Failed to prepare the shopping case")
    return dict(starting_coins=w.coins, carried_kit=any(i.item == "Bandage" and i.count for i in w.inventory))


def check_counts(case, seats, *, first=False):
    rows = stats.summary(seats, True)["agents"]
    require(len(rows) == 3 and all(s["street"] and not s["incomplete"] for s in rows),
            "Missing listeners or incomplete local counts")
    totals = {key: sum(s["street"][key] for s in rows)
              for key in ("accepted", "answers", "requests", "declined", "ready")}
    expected = 0 if case in ("hello", "resume", "passing", *SUPPLIES) else 2 if case == "detour" else 1
    require(totals["accepted"] == expected, "Local counts disagree with confirmed commitments")
    require(totals["answers"] == int(case in ("hello", "chat", "quick", "resume", "passing")),
            "Local counts disagree with the guest's greeting or question")
    if case == "named" or first:
        require(totals["requests"] == 1, "A named request was attributed to bystanders")
    if first:
        require(totals["declined"] == int(case == "short") and totals["ready"] == int(case == "packed"),
                "Unexpected answer to the named request")
        return {k: totals[k] for k in ("accepted", "answers", "declined", "ready")}
    return dict(accepted=totals["accepted"], answers=totals["answers"])


def action_count(case, rows):
    """Cross-check the guest's observations against what the volunteer could confirm."""
    keys = [key for s in rows for key, n in s["after_accepting"].items() for _ in range(n)]
    expected = {"walk": "walked", "named": "walked", "quick": "walked", "chat": "walked",
                "mill": "at_place", "detour": "at_place", "kit": "bandage", "bell": "bell", "order": "order"}
    require(keys == ([expected[case]] if case in expected else []), "Wrong outcome in the local debrief")
    return keys


async def exercise(sessions, case, *, counts=False, first=False):
    agents, leader = sessions[:-1], sessions[-1]
    steps = SkillScheduler(leader, SkillRegistry.discover())
    await play_vigil.seats(agents)
    await local.start_watch(sessions)
    guest = local.state(leader).earshot
    names = dialogue.vocabulary({p.ref: p.name for p in guest.participants})
    group = {local.state(s).earshot.self: s for s in agents}
    initial = await prepare(agents[0], case) if first and case != "walk" else {}
    invite, expected = OFFERS[case]
    if case == "named" or first:
        # Use a public handle from the caller's own directory. The last
        # name would normally be the last person to answer a group request.
        chosen = local.state(agents[0]).earshot.self if first else max(group)
        handle = next(p.name for p in guest.participants if p.ref == chosen)
        invite = f"{handle}, {invite}"

    async def greet():
        await command(steps, "say", voice="talk", text=invite)
        await asyncio.gather(*(local.wait_watch(s, lambda w: any(row.words == invite and row.person == guest.self
            and not row.target for row in w.earshot.recent)) for s in agents))

    if case != "passing":
        await greet()

    def replies(w):
        suitable = {expected, *neighbours.ACTIVITY.values()} if case == "passing" else {expected}
        return [r for r in w.earshot.recent if r.person in group and r.kind == "talk" and r.target == guest.self
                and dialogue.interpret(r.words, names).intent in suitable]

    async with autonomous(agents), stats.listening(agents if counts else []) as observers:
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
        print("Heard", case, dialogue.interpret(reply.words, names).intent, flush=True)
        if first:
            require(reply.person == chosen, "A bystander answered the first seat's invitation")
        outcome = dict(initial)
        if case in ("walk", "named"):
            if case == "named":
                require(reply.person == chosen, "A bystander took the named invitation")
            outcome = await stroll(steps, leader, volunteer)
        elif case == "detour":
            await local.wait_watch(leader, lambda w: "talk" in w.earshot.available and
                                   any(r.number == reply.number and r.age > 2.5 for r in w.earshot.recent))
            require(companion.acceptance(jobs.read_view(volunteer)[1], guest.self), "Missing first agreement")
            await command(steps, "say", voice="talk", text="Пойдём вместе к мельнице?")
            def accepted(w):
                return [r for r in w.earshot.recent if r.person in group and r.target == guest.self
                        and r.kind == "talk" and dialogue.interpret(r.words, names).intent == "accept_meet"]
            w = await local.wait_watch(leader, accepted, timeout=6)
            require([r.person for r in accepted(w)] == [reply.person], "Another neighbour took the invitation")
            await local.wait_watch(volunteer, accepted, timeout=2)
            require(not companion.acceptance(jobs.read_view(volunteer)[1], guest.self), "Old escort still live")
            outcome = await meet(steps, leader, volunteer, names, False)
            require(len(accepted(local.state(leader))) == 1, "Late duplicate meeting agreement")
            outcome.update(same_speaker=True)
        elif case in ("chat", "quick", "resume"):
            outcome = await follow_up(steps, leader, volunteer, reply, names, case)
        elif case in ("mill", "cancel"):
            outcome = await meet(steps, leader, volunteer, names, case == "cancel")
        elif case == "kit":
            # Meet the volunteer at the shop. The questioner has no
            # access to the transaction except through an audible line.
            await command(steps, "navigate", place="shop", within=30)
            receipt = await local.wait_watch(volunteer, lambda w: w.coins == 0 and any(
                i.item == "Bandage" and i.count for i in w.inventory), timeout=20)
            await local.wait_watch(leader, lambda w: any(
                r.person == reply.person and r.target == guest.self and r.number > reply.number
                and r.kind == "talk" and dialogue.interpret(r.words, names).intent == "kit_done"
                for r in w.earshot.recent), timeout=5)
            outcome.update(remaining_coins=receipt.coins, stocked=True, reported=True)
        elif case == "order":
            await local.wait_watch(volunteer, lambda _: local.work(volunteer).order.completed_today > 0, timeout=65)
            outcome = dict(delivered=True)
        elif case == "bell":
            await local.wait_watch(volunteer, lambda w: w.stamp.phase == "discussion", timeout=85)
            outcome = dict(council=True, caller=jobs.read_view(volunteer)[1].called_by_self)
            require(outcome["caller"], "Another player called the council")
        # Check the complete overlap window even if the action finished quickly.
        if case in ("hello", "chat", "quick", "resume", "passing", "walk", "named", "kit", "mill", "cancel", *SUPPLIES):
            await local.wait_watch(leader, lambda w: any(r.words == invite and r.person == guest.self
                                                         and r.age >= 7 for r in w.earshot.recent), timeout=10)
        final = replies(local.state(leader))
        require(len(final) == 1 and final[0].number == reply.number, "Duplicate or missing volunteer")
        if case in SUPPLIES:
            turns = [r for r in local.state(leader).earshot.recent if r.person in group and r.target == guest.self
                     and r.number > origin.number and dialogue.interpret(r.words, names).intent in
                     ("decline", "accept_kit", "kit_done", "ready")]
            require(len(turns) == 1 and turns[0].number == reply.number, "Unexpected second answer")
            outcome.update(answer=expected, other_answers=0)
    if counts:
        outcome["local_counts"] = check_counts(case, observers, first=first)
        outcome["local_effects"] = action_count(case, stats.summary(observers, True)["agents"])
    return dict(case=case, recipients=len(agents), echoes=1, delay_s=delay, contact_px=gap,
                first_replied=volunteer is agents[0], **outcome)


# Seeded-v1 draws. The operator can check the first guest's allegiance after
# the exercise. The caller, agent profiles and their actions do not get a seed.
FIRST = {2632: "villager", 2607: "werewolf", 2609: "vampire"}


async def check(player, output, case, seed=2632, *, counts=False, first=False):
    first = first or case in SUPPLIES
    if first and case not in ("walk", "kit", *SUPPLIES):
        raise ValueError("Use a walk or kit invitation when addressing the first seat")
    async with local.room(player, output, 4, seed=seed) as sessions:
        result = await exercise(sessions, case, counts=counts, first=first)
        require(local.state(sessions[0]).role == FIRST[seed], "Unexpected practice draw")
        if first:
            require(result["first_replied"], "Another traveller answered the invitation")
        result["first_addressed"] = first
        result["seed"] = seed
    with (output / "street.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
    print("Verified", result, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--case", choices=OFFERS, required=True)
    parser.add_argument("--seed", type=int, choices=FIRST, default=2632,
                        help="2632 places the hidden role last, 2607 or 2609 places it first")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--counts", action="store_true", help="Compare the guest's echoes to the private counters")
    parser.add_argument("--first", action="store_true", help="Call the first agent by name for a walk or kit")
    args = parser.parse_args()
    if args.first and args.case not in ("walk", "kit", *SUPPLIES):
        parser.error("Use --first with --case walk or kit")
    asyncio.run(check(args.player, args.output, args.case, args.seed, counts=args.counts, first=args.first))
