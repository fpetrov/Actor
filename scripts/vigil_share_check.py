"""An ordinary fourth client asks one nearby traveller for an existing bandage.

The script buys the starting stock and operates the requesting seat.
Only the first traveller's installed brain may decide whether to speak
and whether to drop anything. Other bags are read by the evaluator only.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import dialogue, jobs
from actor_vigil.play import distance
import play_vigil
import vigil_play_stats as stats
import vigil_room as local
from vigil_street_check import autonomous, command, require


LINE = "Дай бинт, пожалуйста"


def ground(session):
    return [s for s in jobs.read_view(session)[1].nearby.sites if s.kind == "pickup"]


def heard(w, names, asker, donor):
    """Read both directed turns in the same local timeline, with no global line IDs."""
    rows = [r for r in w.earshot.recent if r.day == 1]
    prompt = [r for r in rows if r.person == asker and r.target == donor and r.kind == "whisper"
              and r.words == LINE]
    if not prompt:
        return []
    question, = prompt
    answers = []
    for r in rows:
        if r.number <= question.number or r.person != donor:
            continue
        intent = dialogue.interpret(r.words, names).intent
        if intent not in ("lay", "no_spare", "spare"):
            continue
        require(r.kind == "whisper" and r.target == asker, "The answer went to a different audience")
        answers.append((intent, round(question.age - r.age, 2)))
    return answers


async def exercise(sessions, event):
    donor, supplier, _, guest = sessions
    await play_vigil.seats(sessions[:3])
    await local.start_watch(sessions)
    steps = [SkillScheduler(s, SkillRegistry.discover()) for s in sessions]

    def bags():
        return [sum(i.count for i in local.state(s).inventory if i.item == "Bandage") for s in sessions]

    count = 2 if event == "spare" else 1
    require(all(not local.state(s).inventory and local.state(s).coins == 3 for s in sessions), "Not a fresh start")
    await asyncio.gather(*(command(steps[i], "market", item="Bandage", max_spend=3) for i in range(count)))
    require(bags() == [1, count - 1, 0, 0] and all(local.state(s).coins == 0 for s in sessions[:count]),
            "Purchases unconfirmed")
    if count == 2:
        await command(steps[1], "interact", operation="drop", slot=1, item="Bandage")
        await local.wait_until(lambda: ground(donor), 4, "second purchase on the ground")
        await command(steps[0], "navigate", place="pickup", within=12)
        await command(steps[0], "interact", operation="pickup")
    at = local.state(donor).position
    await command(steps[3], "navigate", place="point", x=at.x, y=at.y, within=7)
    require(bags() == [count, 0, 0, 0] and not ground(donor) and not ground(guest), "Ambiguous opening")
    gap = distance(local.state(guest).position, at)
    require(gap <= 11, "No contact")
    asker = local.state(guest).earshot.self
    target = local.state(donor).earshot.self
    names = dialogue.vocabulary({p.ref: p.name for p in local.state(guest).earshot.participants})

    def answer(w):
        return heard(w, names, asker, target)

    await command(steps[3], "say", text=LINE, voice="whisper", target=target)
    await local.wait_watch(donor, lambda w: any(r.person == asker and r.target == target
                           and r.kind == "whisper" and r.words == LINE for r in w.earshot.recent))
    async with stats.listening([donor]) as observers, autonomous([donor]):
        response, = answer(await local.wait_watch(guest, answer, timeout=5))
        intent, delay = response
        print("Answer", intent, "after", delay, "s", flush=True)
        if event == "spare":
            await local.wait_until(lambda: bags()[0] == 1 and ground(guest), 4, "a real donation")
            pile, = ground(guest)
            require(pile.item == "Bandage" and pile.quantity == 1 and bags() == [1, 0, 0, 0],
                    "Expected a single physical drop")
            # Give the requesting client a moment to notice the item,
            # independently of whether the donor recorded the action.
            await local.wait_watch(guest, lambda w: any(r.person == target and r.target == asker
                                   and r.age >= 1. for r in w.earshot.recent), timeout=3)
            await command(steps[3], "navigate", place="pickup", within=12)
            await command(steps[3], "interact", operation="pickup")
        await local.wait_watch(guest, lambda w: any(r.person == asker and r.words == LINE
                               and r.age >= 4.5 for r in w.earshot.recent), timeout=6)
        replies = answer(local.state(guest))
        seen = sum([r[0] for r in answer(local.state(s))] == [intent] for s in (donor, guest))
        kept, other, witness, received = bags()
    observer, = observers
    summary = observer.counts(asker)
    require(not summary["incomplete"], "Donor missed a receipt")
    counts = summary["street"]
    return dict(event=event, start=count, response=intent, delay_s=delay, contact_px=round(gap, 2),
                heard=seen, replies=len(replies), kept=kept, received=received,
                others=other + witness, unclaimed=len(ground(guest)),
                requested=counts["requests"], accepted=counts["accepted"], declined=counts["declined"],
                laid=summary["after_accepting"]["laid"])


async def check(player, output, seed, event):
    async with local.room(player, output, 4, seed=seed) as sessions:
        result = await exercise(sessions, event)
    result["seed"] = seed
    with (output / "share.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
    print("Observed", result, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--event", choices=("spare", "last"), required=True)
    args = parser.parse_args()
    asyncio.run(check(args.player, args.output, 2632, args.event))
