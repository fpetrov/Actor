"""Rehearse three public questions with three independent local Vigil agents.

The fourth seat is a scripted guest. Its questions and the debrief never
become inputs to another policy except by ordinary in-game delivery.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import pb, strategy
from actor_vigil.dialogue import interpret, vocabulary
from actor_vigil.discussion import RESPONSES

import play_vigil
import vigil_play_stats as stats
import vigil_room as room


PROMPTS = ((7, "Давайте обсуждать"), (22, "Что думаете?"), (39, "Почему все молчат?"))


def matching(windows):
    """Check the type of the first line against this particular guest question."""
    prompts = [interpret(text, vocabulary({})).intent for _, text in PROMPTS]
    return sum(window[0]["intent"] in RESPONSES[prompt]
               for prompt, window in zip(prompts, windows, strict=True) if window)


def after_prompt(w, text):
    """Use one ordinary guest's personal echo. A nearby reply in time need not be causal."""
    me = w.earshot.self
    roster = {p.ref: p.name for p in w.earshot.participants}
    lexicon = vocabulary(roster)
    rows = [r for r in w.earshot.recent if r.kind == "council" and r.day == w.stamp.day]
    prompt, = [r for r in rows if r.person == me and r.words == text]
    replies = [r for r in rows if r.number > prompt.number and r.person in roster and r.person != me
               and 0 <= prompt.age - r.age <= 9]
    return [dict(delay_s=round(prompt.age - r.age, 2), intent=interpret(r.words, lexicon).intent)
            for r in replies]


async def ask(guest):
    steps = SkillScheduler(guest, SkillRegistry.discover())
    w = await room.wait_watch(guest, lambda w: w.stamp.phase == "discussion", timeout=110)
    if w.phase_duration_seconds != 60:
        raise RuntimeError("Use a 60-second council")
    observed = []
    for elapsed, text in PROMPTS:
        await room.wait_watch(guest, lambda w: w.stamp.phase == "discussion" and
                              0 <= (60 - elapsed) - w.phase_seconds_left < 2, timeout=30)
        result = await steps.run("vigil.say", {"voice": "council", "text": text})
        if result.status != "succeeded":
            raise RuntimeError(f"Question not acknowledged at {elapsed} seconds")
        w = await room.wait_watch(guest, lambda w: w.stamp.phase == "discussion" and
                                  w.phase_seconds_left <= 60 - elapsed - 9.5, timeout=15)
        observed.append(after_prompt(w, text))
        print("Window", elapsed, observed[-1], flush=True)
    await room.wait_watch(guest, lambda w: pb.ACTION_KIND_VOTE in w.available, timeout=20)
    result = await steps.run("vigil.interact", {"operation": "vote", "index": 0})
    if result.status != "succeeded":
        raise RuntimeError("Abstention not confirmed")
    return observed


async def check(player, output, seed):
    async with room.room(player, output, 4, seed=seed) as sessions:
        agents, guest = sessions[:-1], sessions[-1]
        await play_vigil.seats(agents)
        async with asyncio.TaskGroup() as group:
            questions = group.create_task(ask(guest))
            match = room.match(agents, 360, brain="vigil-company", lineup=strategy.varied(3))
            watch = group.create_task(stats.observe(agents, True, match))
        result, report = watch.result()
        if not result["passed"] or not report or not report["councils"]:
            raise RuntimeError("Missing terminal outcome or public speech counts")
        first = report["councils"][0]
        if not first["confirmed"] or first["human"] != len(PROMPTS):
            raise RuntimeError("Public council count does not match the scripted guest")
        flow = report["exchanges"][0]
        turns = [window[0] for window in questions.result() if window]
        if (not flow["confirmed"] or flow["invitations"] != len(PROMPTS)
                or flow["next_within_9s"] != len(turns) or flow["continued"] or flow["unknown"]
                or flow["reply_phrases"] != matching(questions.result())):
            raise RuntimeError("Public counts do not match the guest's own nine-second windows")
    report = dict(report, scripted=True, seed=seed, windows=questions.result())
    with (output / "rehearsal.json").open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
    print("Verified", first, flow, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True, help="Vigil executable")
    parser.add_argument("--output", type=Path, required=True, help="Fresh local log directory")
    parser.add_argument("--seed", type=int, choices=(2602, 2614, 2632), default=2602)
    args = parser.parse_args()
    asyncio.run(check(args.player, args.output, args.seed))
