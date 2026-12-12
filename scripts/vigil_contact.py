"""Controlled comparison of visible contact after a directed promise in Vigil.

One player invites the second to stay close, then walks east. Only the
volunteer chooses a response and runs a field agenda. Other guests are
scripted. No match outcome is inferred from these short exercises.
"""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
import sys
import time

from actor_autonomy import director
from actor_research import artifacts, contact
from actor_runtime.skills import SkillRegistry, SkillScheduler, reserve_skill
from actor_vigil import companion, dialogue, duties, initiative, jobs, keeper, play, skills, social, social_memory, strategy
import vigil_learning
import vigil_room as local
import vigil_study


CASES = ("standard", "companion", "warning", "parting")
SEED = 704


def ensure(value, message):
    if not value:
        raise RuntimeError(message)


async def exercise(sessions, case, profile):
    await vigil_learning.ready(sessions, range(4))
    people = sorted(sessions, key=lambda s: local.state(s).earshot.self)
    leader, guest, witness, _ = people
    registry = SkillRegistry.discover()
    schedulers = {s: SkillScheduler(s, registry) for s in people}
    host, volunteer = (local.state(s).earshot.self for s in (leader, guest))
    ensure(local.state(guest).role == "villager", "Expected the volunteer role for this exercise")
    minds = {s: profile.open() for s in people}

    async def say(s, args):
        result = await schedulers[s].run("vigil.say", args)
        ensure(result.status == "succeeded", "Unconfirmed speech in contact check")

    async def hear(turn):
        await asyncio.gather(*(local.wait_watch(s, lambda w: any(row.words == turn["text"]
                              for row in w.earshot.recent)) for s in people))
        for s in people:
            minds[s](s)

    await local.wait_watch(leader, lambda w: "talk" in w.earshot.available)
    invite = dict(target=volunteer, voice="talk", text=dialogue.phrase(dialogue.Statement("stay"), {}))
    await say(leader, invite)
    await hear(invite)
    p = minds[guest]
    ensure(not p.book.assignment and not p.frame.facts.get("companion_receipt"), "An offer assigned work")
    reply = p.initiative.voice(p.frame, p.view, p.clock())
    ensure(reply and reply.get("target") == host and reply["voice"] == "talk"
           and p.initiative.log[-1]["choice"] == "along", "Volunteer did not agree")
    await say(guest, reply)
    await hear(reply)
    ensure(p.book.assignment == "stay" and p.book.companion == host, "Missing confirmation")
    ensure(all(not minds[s].book.assignment and not minds[s].frame.facts.get("companion_receipt")
               for s in people if s is not guest), "Wrong traveller acquired the assignment")
    ensure(all(minds[s].book.volunteers.get(volunteer) == "stay" for s in people),
           "Bystanders did not hear both turns")
    cards = await asyncio.gather(*(schedulers[s].run("vigil.consult", {"topic": "companion"}) for s in people))
    for s, card in zip(people, cards, strict=True):
        ensure(card.status == "succeeded" and not card.commands_sent, "Rule lookup issued a command or failed")
        token = card.output["card"]["accepted"]
        if s is guest:
            ensure(token and token["target"] == host and token["contact"] == "near"
                   and token["companion_receipt"] == p.view.watch.earshot.recent[-1].number,
                   "Missing or unrelated private confirmation")
        else:
            ensure(token is None, "Another guest inherited the confirmation")
    observer = contact.Contact(p.view, host, time.monotonic())
    start = p.view.watch.position
    origin = local.state(leader).position
    env = duties.controller_port(guest, p, scheduler=schedulers[guest])
    records = []
    agent = director.Director(env, social.Company(convene=True), wake=social.wake,
                              urgency=social.urgency, record=records.append)

    async def lead():
        await asyncio.sleep(.9)
        # Leave the inviter able to speak during the walk, even on a fast
        # client. Use this same departure condition in all four exercises.
        await local.wait_watch(leader, lambda w: "talk" in w.earshot.available, timeout=5.)
        task = dict(place="point", x=origin.x+96., y=origin.y, within=5.)
        result = await schedulers[leader].run("vigil.navigate", task)
        ensure(result.status == "succeeded", "Leader did not finish the marked walk")
        return round(play.distance(origin, local.state(leader).position), 3)

    async def monitor():
        # Read the volunteer's guest observation stream independently of
        # planning and movement. Polling a repeated frame earns no new time.
        while time.monotonic() < observer.until:
            await local.wait_watch(guest, lambda w: w.stamp.revision > observer.revision, timeout=2.)
            _, view = jobs.read_view(guest)
            observer.sample(view, time.monotonic())
        return observer.finish(time.monotonic())

    async def interrupt(voice):
        await local.wait_watch(guest, lambda w: play.distance(start, w.position) > 4 and w.route_remaining > 6,
                               timeout=6.)
        if case == "parting":
            text = "Не иди за мной."
            speaker = host
            receipt = await voice.run("vigil.say", dict(voice="talk", target=volunteer, text=text))
            ensure(receipt.status == "succeeded", "Leader could not end the walk")
        else:
            text = dialogue.phrase(dialogue.Statement("danger"), {})
            speaker = local.state(witness).earshot.self
            await say(witness, dict(voice="call", text=text))
        await local.wait_watch(guest, lambda w: any(r.person == speaker and r.words == text
                                                   and (case != "parting" or r.target == volunteer)
                                                   for r in w.earshot.recent))
        return True

    async with reserve_skill(schedulers[leader], "vigil.say") as lanes, asyncio.TaskGroup() as group:
        motion = group.create_task(lead())
        sample = group.create_task(monitor())
        if case in ("warning", "parting"):
            alert = group.create_task(interrupt(lanes["reaction"]))
        activity = await agent.run(seconds=companion.WINDOW)
    ensure(activity.reason == "timeout", "Unexpected end of contact exercise")
    following = [r for r in records if r.choice == "accompany"]
    ensure(all(r.before.facts["escort"] == host
               and r.before.facts.get("companion_receipt") == observer.receipt for r in following),
           "Wrong partner or receipt")
    reached = sum(r.result.status == "succeeded" and r.result.confirmed > 0 for r in following)
    stopped = sum(r.result.reason in ("destination_changed", "cancelled", "operation_cancelled")
                  and not r.after.facts.get("companion_receipt")
                  and (case == "warning" and r.after.facts["heard_danger"]
                       or case == "parting" and not r.after.facts["assignment"]) for r in following)
    result = dict(contact=sample.result(), overheard=2, volunteer=True, only_volunteer=True, cards=len(cards),
                  displacement=motion.result(), jobs=activity.jobs, attempts=len(following),
                  arrivals=reached, stopped=stopped, alert=case == "warning" and alert.result(),
                  released=case == "parting" and alert.result() and not p.book.companion and not p.book.assignment)
    print(case, result, flush=True)
    validate(case, result)
    return result


def validate(case, result):
    record = result["contact"]
    durations = [record[k] for k in contact.BANDS]
    ensure(case in CASES
           and all(type(result[k]) is int and result[k] >= 0 for k in ("jobs", "attempts", "arrivals", "stopped"))
           and type(record["samples"]) is int and type(record["reunions"]) is int
           and 0 <= record["reunions"] <= record["samples"] // 2
           and record["initial"] == "near" and record["final"] in contact.BANDS[:3] and record["samples"] >= 2
           and all(type(t) in (float, int) and 0 <= t <= companion.WINDOW for t in durations)
           and abs(sum(durations) - companion.WINDOW) <= .000003 and record["excluded"] < .5,
           "Incomplete or inconsistent contact coverage")
    ensure(result["overheard"] == 2 and result["cards"] == 4
           and result["volunteer"] is True and result["only_volunteer"] is True
           and 86 <= result["displacement"] <= 106 and result["alert"] is (case == "warning")
           and result["released"] is (case == "parting")
           and 0 <= result["arrivals"] + result["stopped"] <= result["attempts"] <= result["jobs"],
           "Control or attribution mismatch")
    if case == "companion":
        ensure(record["reunions"] and result["arrivals"], "No confirmed reunion after separation")
    if case in ("warning", "parting"):
        ensure(result["stopped"] > 0 and result["arrivals"] == 0, "No verified interruption on new information")
    if case == "parting":
        ensure(result["attempts"] == 1, "Restarted an unwanted walk")


async def run(player, output, cases):
    ensure(len(set(cases)) == len(cases) and set(cases) <= set(CASES), "Expected unique cases")
    profiles = dict(standard=strategy.build(mode="rules"),
                    companion=strategy.load(local.ROOT / "examples/vigil/companion.json"))
    out = artifacts.Run(output, dict(study="vigil.contact.v1", seed=SEED, seats=4, channels="personal",
                    window=companion.WINDOW, cap=contact.CAP, cases=list(cases),
                    profiles={k: p.sha256 for k, p in profiles.items()}, build=vigil_study.identify(player)))
    checks = {}
    for case in cases:
        path = output / case
        profile = profiles["standard" if case == "standard" else "companion"]
        async with local.room(player, path, seats=4, seed=SEED, channels="personal") as sessions:
            async with asyncio.timeout(40):
                result = await exercise(sessions, case, profile)
        worker = local.check_native_logs(path, 4, False)
        lines = worker.read_bytes().splitlines()
        ensure(b"VIGIL_STUDY seeded-v1" in lines and b"VIGIL_CHANNELS 7" in lines, "Wrong room mode")
        logs = local.native_process_logs(path, 4, False)
        checks[case] = dict(**result, logs=artifacts.digest([artifacts.checksum(f) for f in logs]))
    out.finish(dict(config_sha256=out.config, checks=checks),
               [sys.modules[__name__], artifacts, contact, companion, dialogue, duties, initiative, jobs,
                keeper, play, skills, social, social_memory, strategy, director, local, vigil_learning, vigil_study])
    artifacts.verify(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--cases", nargs="+", choices=CASES, default=CASES)
    args = parser.parse_args()
    asyncio.run(run(args.player, args.output, args.cases))
