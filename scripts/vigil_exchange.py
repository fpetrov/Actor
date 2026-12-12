"""A controlled four-person dialogue on the actual client and authority.

All speech up to the two agreements comes from Initiative. Afterwards a
scripted visitor tests a private question, a past injury and a call for aid.
No controller receives another seat's perception. Only the evaluator checks
the agreement, delivery and action traces.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
import math
from pathlib import Path
import sys
import time

from actor_autonomy import JobQueue
from actor_research import artifacts as files, repair
from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import appeals, clarification, dialogue, duties, initiative, skills as installed, social, social_memory
import vigil_learning
import vigil_room as local
import vigil_study


def ensure(condition, name):
    if not condition:
        raise RuntimeError(name)


async def exercise(players, screen, *, withdrawal=False):
    start = time.monotonic()
    await vigil_learning.ready(players, range(4))
    opening = [local.state(s) for s in players]
    ensure(all(not w.inventory and not w.selected and w.coins == 3 for w in opening), "Expected empty bags")
    people = sorted(players, key=lambda player: local.state(player).earshot.self)
    refs = [local.state(s).earshot.self for s in people]
    registry = SkillRegistry.discover()
    schedulers = [SkillScheduler(s, registry) for s in people]
    agents = [social.Perspective(clarify="pause", wording=repair.regional) for _ in people]
    turns = []
    skills = Counter()

    async def perform(i, skill, **fields):
        result = await schedulers[i].run("vigil." + skill, fields)
        ensure(result.status == "succeeded", f"Seat {i} could not use {skill} ({result.reason})")
        skills[skill] += 1

    def refresh():
        for i, p in enumerate(agents):
            p(people[i])

    async def await_line(i, words):
        await local.wait_watch(people[i], lambda w: any(r.words == words for r in w.earshot.recent))

    async def speak(i, mode, *, expected=None, target=None, words=None, listeners=None):
        await local.wait_watch(people[i], lambda w: mode in w.earshot.available)
        p = agents[i]
        if expected:
            frame = p(people[i])
            args = p.initiative.voice(frame, p.view, p.clock())
            ensure(args is not None and args["voice"] == mode, f"Seat {i} missed {expected} in {mode}")
            chosen = p.initiative.log[-1]
            ensure(chosen["choice"] == expected, f"Expected {expected}, got {chosen['choice']}")
            ensure(args["target"] == refs[target], "Unexpected listener")
            turns.append([mode, chosen["topic"], expected])
        else:
            args = dict(voice=mode, text=words)
            if target is not None:
                args.update(target=refs[target])
        await perform(i, "say", **args)
        if listeners is None:
            listeners = (i, target) if mode == "aside" else range(4)
        await asyncio.gather(*(await_line(j, args["text"]) for j in listeners))
        refresh()

    origin = opening[0].position
    if screen:
        # Keep everyone close enough to overhear whispers while separating
        # the silhouettes of the two pairs. Leave the visible client still.
        spectator = people.index(players[0])
        offsets = [(-20, 2), (-8, -5), (19, 2), (5, 4)]
        await asyncio.gather(*(perform(i, "navigate", place="point", x=origin.x+x, y=origin.y+y, within=3.)
                               for i, (x, y) in enumerate(offsets) if i != spectator))
    await speak(0, "aside", expected="invite_kit", target=1)
    await speak(1, "aside", expected="accept_kit", target=0)
    await speak(2, "whisper", expected="invite_watch", target=3)
    ensure(agents[3].book.turns[-1].intent == "unknown" and not agents[3].book.assignment,
           "An unfamiliar question carried hidden meaning")
    await speak(3, "whisper", expected="repeat", target=2)
    ensure(agents[2].frame.facts.get("awaiting_reply"), "Speaker left before clarification")
    await speak(2, "whisper", expected="invite_watch", target=3)
    await speak(3, "whisper", expected="accept_watch", target=2)
    ensure([a.book.assignment for a in agents] == ["", "kit", "", "watch"], "Missing private task")
    ensure(all(a.book.allies == {refs[i ^ 1]} for i, a in enumerate(agents)), "Bystander joined the pair")
    ensure("pledged_kit" in {g.name for g in social.Company()(agents[1].frame).goals},
           "Agreement did not create a purchase goal")
    heard = [len(p.book.turns) for p in agents]
    ensure(heard == [6, 6, 4, 4], "Unexpected aside or whisper distribution")
    ensure(all(p.book.volunteers.get(refs[3]) == "watch" for p in agents),
           "Could not infer the volunteer from the public repair")
    if screen:
        await local.wait_until(lambda: (screen / "04-journal.png").is_file(), 12, "visible exchange")
    await speak(3, "aside", words="Кто-нибудь заметил оборотня?", target=0)
    await speak(0, "aside", expected="nothing", target=3)
    if screen:
        await local.wait_until(lambda: (screen / "ready.txt").is_file(), 12, "dialogue frames")
    helper = next(i for i in (1, 0, 3, 2) if not agents[i].book.cursed)
    speaker, away, observer = [i for i in range(4) if i != helper]
    await asyncio.gather(perform(helper, "market", item="Bandage", max_spend=3),
                         perform(away, "navigate", place="point", x=1215., y=733.))
    await perform(helper, "navigate", place="point", x=origin.x, y=origin.y, within=5.)
    refresh()
    ensure(agents[helper].frame.facts["item.bandage"], "Missing purchase")
    peer = agents[away]
    last = peer.book.last
    heard_by = [helper, speaker, observer]
    await speak(speaker, "talk", words="I just had my wound treated", target=helper, listeners=heard_by)
    ensure(all(not p.frame.facts["heard_request"] for p in agents), "False alarm after treatment")
    control = {}
    if withdrawal:
        # Script the two conflicting accounts. No genuine wound, command
        # from another traveller or test inventory is injected.
        await speak(speaker, "call", words="Я ранен у мельницы!", listeners=heard_by)
        await speak(observer, "talk", words="Мне уже помогли.", listeners=heard_by)
        volunteer = agents[helper]
        ensure(volunteer.frame.facts["heard_request"], "A bystander revoked the speaker's call")
        # Let the caller's cooldown pass while everyone is still in earshot.
        await local.wait_watch(people[speaker], lambda w: "call" in w.earshot.available)
        refresh()
        route = next(g for g in social.Company()(volunteer.frame).goals if g.name == "answer")
        step = route.recipe.steps[0].action
        ensure(step.arguments["aid_receipt"] == volunteer.frame.facts["heard_id"], "Unrelated route")
        here = volunteer.view.watch.position
        def moved(w):
            return math.hypot(w.position.x - here.x, w.position.y - here.y)
        async with asyncio.TaskGroup() as group:
            walk = group.create_task(schedulers[helper].run(step.name, dict(step.arguments)))
            await local.wait_watch(people[helper], lambda w: moved(w) > 10, timeout=4)
            await speak(speaker, "call", words="Мне больше не нужна повязка!", listeners=heard_by)
        result = walk.result()
        ensure(result.reason == "destination_changed" and result.commands_sent >= 2,
               "Did not stop the installed Skill after hearing the withdrawal")
        stopped = await local.wait_watch(people[helper], lambda w: not w.route_remaining, timeout=3)
        check = await local.wait_watch(people[helper], lambda w: w.stamp.revision > stopped.stamp.revision + 3)
        ensure(not check.route_remaining and abs(moved(check) - moved(stopped)) <= 3,
               "Stop did not persist on a subsequent authority observation")
        refresh()
        stop = moved(volunteer.view.watch)
        ensure(8 < stop < 200 and not volunteer.frame.facts["heard_request"]
               and volunteer.frame.facts["item.bandage"], "Did not retire the unresolved walk")
        control = dict(bystander_ignored=True, own_call_withdrawn=True, walked_before_stop=round(stop, 1),
                       cancelled_commands=result.commands_sent)
        await perform(helper, "navigate", place="point", x=origin.x, y=origin.y, within=5.)
        refresh()
    await speak(speaker, "call", words="Помогите раненой у лавки!", listeners=heard_by)
    volunteer = agents[helper]
    agenda = social.Company()(volunteer.frame)
    task = next((g for g in agenda.goals if g.name == "answer"), None)
    ensure(task and not volunteer.frame.facts["patient"], "There should be a lead but no visible casualty")
    await speak(helper, "talk", expected="respond", target=speaker, listeners=heard_by)
    async with JobQueue(duties.controller_port(people[helper], volunteer, scheduler=schedulers[helper])) as queue:
        result = await queue.submit(task.recipe, priority=task.priority).wait()
        ensure(result.status == "succeeded" and result.confirmed, "No confirmed arrival at the shop")
    refresh()
    shop = volunteer.view.work.shop
    pos = volunteer.view.watch.position
    gap = math.hypot(pos.x - shop.x, pos.y - shop.y)
    ensure(gap <= 28 and volunteer.frame.facts["item.bandage"], "A rumour cannot heal an invisible patient")
    ensure(peer.book.last == last and not peer.frame.facts["heard_request"]
           and "answer" not in {g.name for g in social.Company()(peer.frame).goals}, "Visitor heard across the map")
    return dict(**control, empty_start=True, choices=turns, initial_receipts=heard, pairs=2, overheard_volunteer=2,
                false_alarm=False, left_earshot=True, approach_confirmed=result.confirmed,
                gap=round(gap, 1), conserved_bandage=True, skills=dict(skills), seconds=round(time.monotonic()-start, 2))


async def main(args):
    # A controlled example with a villager in the position of the shopper.
    # This is a fixed exercise, never a new draw for win-rate estimation.
    seed = 704
    run = files.Run(args.output, dict(study="vigil.exchange.v2", withdrawal=args.withdrawal, display=args.display, seed=seed,
                                     seats=4, build=vigil_study.identify(args.player), channels="personal"))
    room = args.output / "room"
    async with local.room(args.player, room, seats=4, seed=seed, channels="personal", display=args.display) as players:
        result = await exercise(players, room / "frames" if args.display else None, withdrawal=args.withdrawal)
    run.finish(dict(config_sha256=run.config, **result), [sys.modules[__name__], social, social_memory, initiative,
                appeals, dialogue, installed, clarification, repair, local, vigil_learning, vigil_study, files])
    files.verify(args.output)
    print(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--display", choices=("640x360", "960x540", "1280x720", "1600x900"))
    parser.add_argument("--withdrawal", action="store_true", help="Check a retracted request before the shop trip")
    asyncio.run(main(parser.parse_args()))
