"""Check whether travellers pick up a public thread after a pause.

Stage only the opening line. The speaker then returns to ordinary control.
The fourth guest calls the council, never speaks and measures what it heard.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
import json
from pathlib import Path

from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import dialogue as d

import play_vigil
import vigil_room as local
from vigil_street_check import autonomous, command, require


def read(w, peers):
    """One ear, one authority clock. No words, names or handles leave the room."""
    require(w.stamp.phase == "discussion" and w.phase_duration_seconds == 60, "Expected one minute")
    lexicon = d.vocabulary({p.ref: p.name for p in w.earshot.participants})
    rows = []
    for r in w.earshot.recent:
        if r.kind != "council" or r.day != w.stamp.day or r.person not in peers:
            continue
        require(not r.target, "Unexpected private turn")
        note = d.interpret(r.words, lexicon)
        second = w.phase_duration_seconds - w.phase_seconds_left - r.age
        rows.append(dict(at_s=round(second, 2), actor=peers[r.person], intent=note.intent,
                         about=peers.get(note.subject, 0)))
    return rows


def summarize(topic, active, rows):
    """An address is a question. Only a subsequent reply from that guest counts."""
    if topic not in ("basis", "opinion") or type(active) is not bool or type(rows) is not list:
        raise ValueError("Invalid conversation")
    claim = "accuse" if topic == "basis" else "report"
    target = 3 if topic == "basis" else 2
    if not 1 <= len(rows) <= 12:
        raise ValueError("Empty or over budget")
    previous = -1.
    counts = Counter()
    questions = []
    for i, row in enumerate(rows):
        if (type(row) is not dict or set(row) != {"at_s", "actor", "intent", "about"}
                or type(row["at_s"]) not in (int, float) or not max(-.5, previous) <= row["at_s"] <= 45
                or type(row["actor"]) is not int or row["actor"] not in (1, 2, 3)
                or type(row["about"]) is not int or not 0 <= row["about"] <= 4
                or type(row["intent"]) is not str or row["intent"] not in d.SAYINGS.keys() | d.QUESTIONS.keys()):
            raise ValueError("Invalid public turn")
        previous = row["at_s"]
        counts[row["actor"]] += 1
        if row["intent"] in d.QUESTIONS:
            questions.append(i)
    first = rows[0]
    if (max(counts.values()) > 4 or first["actor"] != 3 or first["intent"] != claim
            or first["about"] != 2 or first["at_s"] > 3):
        raise ValueError("Unexpected opening")
    if topic == "opinion" and not any(r["actor"] == 2 and r["intent"] == "deny"
                                      for r in rows[:questions[0] if questions else None]):
        raise ValueError("Missing prior denial")
    gaps = [round(b["at_s"] - a["at_s"], 2) for a, b in zip(rows, rows[1:])]
    data = dict(turns=len(rows), speakers=len(counts), questions=len(questions),
                shortest_s=min(gaps, default=None))
    if len(questions) != int(active):
        raise ValueError("Missing or repeated question")
    if active:
        if min(gaps) < .65:
            raise ValueError("Near-simultaneous public turns")
        i, = questions
        q = rows[i]
        gap = round(q["at_s"] - rows[i-1]["at_s"], 2)
        # The local echo and the remote observer can be one frame apart.
        if (not 23 <= q["at_s"] <= 38 or gap < 9 or q["actor"] == target
                or q["intent"] != "ask_" + topic or q["about"] != target):
            raise ValueError("Question lost its public context")
        answers = ("basis_guess",) if topic == "basis" else ("caution",)
        replies = [r for r in rows[i+1:] if r["actor"] == target and r["intent"] in answers]
        if len(replies) != 1 or replies[0]["about"]:
            raise ValueError("Missing or ungrounded answer")
        lag = round(replies[0]["at_s"] - q["at_s"], 2)
        if not .7 <= lag <= 8:
            raise ValueError("Overlapping or stale answer")
        data.update(question_s=q["at_s"], quiet_s=gap, delay_s=lag, reply=replies[0]["intent"])
    return data


async def exercise(sessions, topic, active):
    await play_vigil.seats(sessions[:-1])
    await local.start_watch(sessions)
    steps = [SkillScheduler(s, SkillRegistry.discover()) for s in sessions]

    async def run(i, skill="interact", **kwargs):
        await command(steps[i], skill, **kwargs)

    await local.gather_at_bell(sessions, run, 3)
    peers = {local.state(s).earshot.self: i for i, s in enumerate(sessions, 1)}
    require(len(peers) == 4 and all(local.state(s).role == "villager" for s in sessions[:3]),
            "Unexpected seats")
    names = {p.ref: p.name for p in local.state(sessions[2]).earshot.participants}
    ref = local.state(sessions[1]).earshot.self
    line = (d.OPINION.format(who=names[ref]) if topic == "basis" else d.phrase(d.Statement("report", ref), names))
    await run(2, "say", voice="council", text=line)
    async with autonomous(sessions[:3], follow_up=active):
        await asyncio.gather(*(local.wait_watch(s, lambda w: w.stamp.phase == "discussion"
                               and w.phase_seconds_left <= 17, timeout=50) for s in sessions))
        views = [read(local.state(s), peers) for s in sessions]
    rows = views[-1]
    common = [(r["actor"], r["intent"], r["about"]) for r in rows]
    require(all([(r["actor"], r["intent"], r["about"]) for r in v] == common for v in views),
            "Public history did not agree")
    return dict(topic=topic, active=active, listeners=len(views), rows=rows)


async def check(player, output, seed, topic, active):
    async with local.room(player, output, 4, seed=seed) as sessions:
        result = await exercise(sessions, topic, active)
    result["seed"] = seed
    with (output / "floor.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
    print("Conversation", result["rows"], flush=True)
    print("Verified", summarize(topic, active, result["rows"]), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--topic", choices=("basis", "opinion"), required=True)
    parser.add_argument("--control", action="store_true")
    args = parser.parse_args()
    asyncio.run(check(args.player, args.output, 2632, args.topic, not args.control))
