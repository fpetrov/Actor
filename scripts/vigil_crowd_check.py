"""Measure the first five seconds with seven moving agents and a scripted visitor.

Only the public opening synchronizes the eight listeners. The diagnostic
compares opportunities and local exposure. Neither reaches a controller.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
import math
from pathlib import Path
import sys

from actor_research import artifacts as files
from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import dialogue, initiative, neighbours, social, social_memory, strategy, street
from actor_vigil.play import distance
import play_vigil
import vigil_room as local
import vigil_street_check as field
import vigil_study


PROMPTS = {"open": "Есть идеи?", "named": "{name}, а ты что думаешь?"}
ERRANDS = frozenset(("invite_kit", "invite_watch", "invite_bell"))
WINDOW = 5


def anchor(w, caller, prompt):
    return next((r for r in w.earshot.recent if r.day == 1 and r.kind == "talk" and not r.target
                 and r.person == caller and r.words == prompt), None)


def gaps(values):
    ordered = sorted(values)
    return sum(round(b-a, 2) < .60 for a, b in zip(ordered, ordered[1:]))


def summary(guests, caller, named, prompt):
    """One author's echo per offer. Never infer that an outsider heard it."""
    refs = {w.earshot.self for w in guests}
    if len(guests) != 8 or len(refs) != 8 or caller not in refs or named not in refs - {caller}:
        raise ValueError("Unexpected company")
    starts = []
    replies = []
    heard = {}
    for w in guests:
        mine = w.earshot.self
        first = anchor(w, caller, prompt)
        if (not first or not WINDOW <= first.age <= WINDOW + 3 or w.stamp.day != 1
                or w.stamp.phase != "day" or w.out):
            raise ValueError("Incomplete opening")
        roster = {p.ref: p.name for p in w.earshot.participants}
        if roster.keys() != refs:
            raise ValueError("Incomplete directory")
        names = dialogue.vocabulary(roster)
        events = []
        previous = None
        for r in w.earshot.recent:
            if (not math.isfinite(r.age) or r.age < 0 or previous and
                    (r.number != previous.number + 1 or r.age > previous.age + .01)):
                raise ValueError("Broken listener sequence")
            previous = r
            if r.number <= first.number or r.day != 1 or r.kind not in ("talk", "call", "whisper", "aside"):
                continue
            if r.person not in refs or r.target not in refs | {0} or r.person == caller:
                raise ValueError("Unexpected speaker or target")
            if r.kind == "aside" and mine not in (r.person, r.target):
                raise ValueError("Unrelated private delivery")
            delta = round(first.age-r.age, 2)
            if delta < 0:
                raise ValueError("Reversed receipt clock")
            if delta >= WINDOW:
                continue
            note = dialogue.interpret(r.words, names)
            if mine == r.person and note.intent in ERRANDS:
                starts.append(delta)
            if mine == caller and r.target == caller and note.intent == "uncertain":
                replies.append((r.person == named, delta))
            if mine != r.person:
                events.append(delta)
        heard[mine] = (len(events), gaps(events))
    return dict(offers=len(starts), offers_before_1_5s=sum(t < 1.5 for t in starts), close_offers=gaps(starts),
                replies=len(replies), first_reply_s=min((t for _, t in replies), default=None),
                from_first=sum(int(match) for match, _ in replies),
                visitor_heard=heard[caller][0], visitor_close=heard[caller][1],
                listeners_with_close=sum(int(n > 0) for _, n in heard.values()))


async def ready_owner(sessions):
    """Use a host observation received after the last profession selection."""
    host, = [s for s in sessions if local.state(s).host]
    prior = local.state(host).stamp
    if prior.phase != "lobby":
        raise RuntimeError("Expected the lobby before the opening")
    w = await local.wait_watch(host, lambda w: w.stamp.phase != "lobby"
                               or w.stamp.round != prior.round or w.stamp.revision > prior.revision, timeout=4)
    if (not w.host or w.players != len(sessions) or w.stamp.phase != "lobby"
            or w.stamp.round != prior.round):
        raise RuntimeError("The lobby changed before the opening")


def stopped(controllers):
    """Include only aggregate lifecycle codes in a failed local check."""
    allowed = {"session_disconnected", "participation_failure", "event_routing_degraded",
               "participation_episode_limit", "participation_decision_limit", "participation_usage_limit",
               "participation_timeout", "brain_timeout", "brain_error", "cleanup_failed", "watch_result",
               "match_identity_missing", "vigil_strategy_changed"}
    codes = Counter()
    for controller in controllers:
        report = controller.result
        if report is None:
            codes["missing"] += 1
        elif report.status != "cancelled":
            codes[report.reason if report.reason in allowed else "other"] += 1
    return dict(codes)


async def opening(sessions, case):
    agents, guest = sessions[:-1], sessions[-1]
    await play_vigil.seats(agents)
    await ready_owner(sessions)
    await local.start_watch(sessions)
    origin = [local.state(s).position for s in agents]
    book = local.state(guest).earshot
    named = local.state(agents[0]).earshot.self
    name = next(p.name for p in book.participants if p.ref == named)
    prompt = PROMPTS[case].format(name=name)
    lexicon = dialogue.vocabulary({p.ref: p.name for p in book.participants})
    if street.invitation(prompt, lexicon, 0, book.self) != (dialogue.Statement("room_opinion"),
                                                          named if case == "named" else 0):
        raise ValueError("The question is ambiguous for this roster")
    await field.command(SkillScheduler(guest, SkillRegistry.discover()), "say", voice="talk", text=prompt)
    await asyncio.gather(*(local.wait_watch(s, lambda w: anchor(w, book.self, prompt), timeout=4) for s in sessions))

    def enough(w):
        r = anchor(w, book.self, prompt)
        return r and r.age >= WINDOW + .5

    controllers = ()
    try:
        async with field.autonomous(agents) as controllers:
            await asyncio.gather(*(local.wait_watch(s, enough, timeout=9) for s in sessions))
            end = [local.state(s) for s in sessions]
    except (RuntimeError, TimeoutError):
        if reasons := stopped(controllers):
            print("Early stops", reasons, flush=True)
        raise
    result = summary(end, book.self, named, prompt)
    result["moved_48px"] = sum(distance(a, w.position) >= 48 for a, w in zip(origin, end[:-1], strict=True))
    return result


async def check(player, output, seed):
    run = files.Run(output, dict(study="vigil.crowd.v1", build=vigil_study.identify(player),
        profiles=[p.sha256 for p in strategy.varied(7)], seed=seed, guests=8, channels="personal",
        prompts=list(PROMPTS), seconds=WINDOW, close_s=.60))
    results = {}
    for case in PROMPTS:
        async with local.room(player, output / case, 8, seed=seed, channels="personal") as guests:
            results[case] = await opening(guests, case)
        print(case, results[case], flush=True)
    run.finish(dict(config_sha256=run.config, results=results),
               [sys.modules[__name__], dialogue, initiative, neighbours, social, social_memory, strategy,
                street, play_vigil, local, field, vigil_study, files])
    files.verify(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=2632)
    args = parser.parse_args()
    asyncio.run(check(args.player, args.output, args.seed))
