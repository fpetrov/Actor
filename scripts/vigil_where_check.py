"""Ask for a remembered stop, without giving a traveller the answer.

The test caller knows public names, the ordinary meeting and its own
heard lines. A separate reader checks reported landmarks against the
speaker's own daytime views. It cannot suggest a speaker or a route.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from contextlib import asynccontextmanager
import json
import math
from pathlib import Path

from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import dialogue, jobs
import play_vigil
import vigil_room as local
from vigil_street_check import autonomous, command, meet, require


class Stops:
    """Count approaches and near frames independently of the policy and its memory."""
    def __init__(self):
        self.before = set()
        self.inside = Counter()
        self.best = Counter()
        self.last = -1

    def sample(self, view):
        w = view.watch
        if w.stamp.revision <= self.last:
            return
        self.last = w.stamp.revision
        if (view.phase != "day" or w.stamp.day != 1 or w.out or w.transformed
                or w.wounded or w.flight_remaining or not w.can_move or w.changing):
            self.inside.clear()
            return
        for key in dialogue.LANDMARKS:
            if key == "mill":
                xy = dialogue.MILL
            elif view.work.HasField(key):
                place = getattr(view.work, key)
                xy = place.x, place.y
            else:
                self.inside[key] = 0
                continue
            gap = math.hypot(w.position.x - xy[0], w.position.y - xy[1])
            if gap >= 80:
                self.before.add(key)
            if gap <= 42 and key in self.before:
                self.inside[key] += 1
                self.best[key] = max(self.inside[key], self.best[key])
            else:
                self.inside[key] = 0


@asynccontextmanager
async def observing(group):
    checks = {ref: Stops() for ref in group}

    async def run(ref, owner):
        while True:
            view = jobs.read_view(owner)[1]
            checks[ref].sample(view)
            if view.phase != "day":
                return
            await local.wait_watch(owner, lambda w: w.stamp.revision > view.watch.stamp.revision, timeout=5)

    async with asyncio.TaskGroup() as tasks:
        observers = [tasks.create_task(run(ref, owner)) for ref, owner in group.items()]
        try:
            yield checks
        finally:
            for task in observers:
                task.cancel()


def reports(w, caller, question, names, group, mode, target):
    """Measure the question and the reply in a single personal timeline."""
    rows = [r for r in w.earshot.recent if r.day == 1 and r.kind == mode]
    prompts = [r for r in rows if r.words == question and r.person == caller and r.target == target]
    if not prompts:
        return []
    prompt, = prompts
    after = []
    for r in rows:
        if r.person not in group or r.number <= prompt.number:
            continue
        note = dialogue.interpret(r.words, names)
        if note.intent not in ("last_stop", "no_stop"):
            continue
        require(r.target == (caller if target else 0), "Address changed")
        after.append((r.person, note, round(prompt.age - r.age, 2)))
    return after


async def exercise(sessions, event):
    agents, player = sessions[:3], sessions[3]
    steps = SkillScheduler(player, SkillRegistry.discover())
    await play_vigil.seats(agents)
    await local.start_watch(sessions)
    guest = local.state(player).earshot
    names = dialogue.vocabulary({p.ref: p.name for p in guest.participants})
    group = {local.state(s).earshot.self: s for s in agents}
    caller = guest.self
    mode = "council" if event == "public" else "talk"
    question = "Кто где был?" if event == "public" else "Где ты был?"
    target = min(group) if event == "spawn" else 0
    trip = None
    if event == "mill":
        await command(steps, "say", voice="talk", text="Пойдём вместе к мельнице?")
    if event == "spawn":
        await command(steps, "say", voice=mode, target=target, text=question)
        await local.wait_watch(group[target], lambda w: any(r.person == caller and r.words == question
                               and r.target == target for r in w.earshot.recent))

    def answers(w):
        return reports(w, caller, question, names, group, mode, target)

    async with observing(group) as paths, autonomous(agents):
        if event == "mill":
            def accepted(w):
                return [r.person for r in w.earshot.recent if r.kind == "talk" and r.target == caller
                        and r.person in group and dialogue.interpret(r.words, names).intent == "accept_meet"]
            target, = accepted(await local.wait_watch(player, accepted, timeout=8))
            trip = await meet(steps, player, group[target], names, False)
            await local.wait_watch(player, lambda w: "talk" in w.earshot.available, timeout=4)
            await command(steps, "say", voice=mode, target=target, text=question)
        if event == "public":
            await local.wait_watch(player, lambda w: w.stamp.phase == "discussion"
                                   and 51 < w.phase_seconds_left <= 53, timeout=98)
            await command(steps, "say", voice=mode, text=question)
        w = await local.wait_watch(player, answers, timeout=10)
        speaker, note, lag = answers(w)[0]
        print("Heard", note.intent, mode, "after", lag, "s", flush=True)
        require(not target or speaker == target, "A different traveller answered")
        # Re-check the complete response window for a chorus or a change of speaker.
        limit = 9 if mode == "council" else 6
        w = await local.wait_watch(player, lambda w: any(
            r.person == caller and r.words == question and r.age >= limit + .25
            for r in w.earshot.recent), timeout=limit + 2)
        agreed = 0
        for session in sessions if not target else (player, group[target]):
            if [(a, b) for a, b, _ in answers(local.state(session))] == [(speaker, note)]:
                agreed += 1
        return dict(event=event, voice=mode, matched=bool(target and speaker == target), heard=agreed,
                    replies=len(answers(w)), response=note.intent, place=note.place, delay_s=lag,
                    approach=note.place in paths[speaker].before, frames=paths[speaker].best[note.place],
                    trip=trip)


async def check(player, output, seed, event):
    async with local.room(player, output, 4, seed=seed) as sessions:
        result = await exercise(sessions, event)
    result["seed"] = seed
    with (output / "where.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
    print("Observed", result, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--event", choices=("spawn", "mill", "public"), required=True)
    args = parser.parse_args()
    asyncio.run(check(args.player, args.output, 2632, args.event))
