"""Offline stress test for replies in a fully connected, stationary group.

All actors are within private speaking distance. A 200 ms tick is also
the delivery delay. No simulation of pathfinding, network loss or votes.
Only real public or directed word receipts enter the next personal view.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from time import perf_counter_ns

from actor_runtime import __version__
from actor_vigil import dialogue, jobs, pb, strategy
from actor_vigil.play import View


NAMES = ("Лев", "Настя", "Ива", "Мирон", "Рада", "Фрол", "Ян", "Иней")
VOICES = ("talk", "whisper", "aside", "call")
CASES = {
    "greeting": ("Привет, ребята!", "hello"),
    "walk": ("Давайте вместе ходить", "along"),
    "mill": ("Пойдём к мельнице?", "accept_meet"),
    "kit": ("Купите бинт", "accept_kit"),
    "poor": ("Купите бинт", "decline"),
    "mixed": ("Купите бинт", "accept_kit"),
    "dusk": ("Встретимся у лавки?", "decline"),
    "idle": ("", ""),
    "quotation": ("Мне сказали «Пойдём к мельнице»", ""),
    "negation": ("Не идите за мной", ""),
    "other": ("Пойдём к мельнице?", "accept_meet"),
    "private": ("Пойдём к мельнице?", "accept_meet"),
    "discuss": ("Давайте обсуждать", "compare"),
    "opinions": ("Что думаете?", "uncertain"),
    "quiet": ("Почему все молчат?", "listening"),
}


def scene(n, case, me, step, heard, names):
    council = case in ("discuss", "opinions", "quiet")
    phase = "discussion" if council else "day"
    stamp = pb.Stamp(round=1, day=1, phase=phase, revision=step+1)
    cooldown = any(row["person"] == me and step - tick < 6 for tick, row in heard)
    ear = dict(self=me, participants=[dict(ref=i, name=text) for i, text in names.items()],
               channels=(*VOICES, "council"), available=[] if council or cooldown else VOICES,
               recent=[dict(day=1, number=i+1, age=(step - tick)/5, **r)
                       for i, (tick, r) in enumerate(heard)])
    action = pb.ACTION_KIND_SPEAK if council else pb.ACTION_KIND_SAY
    coins = 0 if case == "poor" or case == "mixed" and me != n-1 else 3
    w = pb.WatchObservation(stamp=stamp, role="villager", clock=.59 if case in ("dusk", "idle") else .51,
        can_move=not council, position=dict(x=1000+me, y=740), coins=coins, players=n,
        available=[] if cooldown else [action], earshot=ear,
        phase_duration_seconds=60 if council else 0, phase_seconds_left=36-step/5 if council else 0)
    work = pb.WorkObservation(stamp=stamp, shop=dict(x=1100, y=760), belfry=dict(x=980, y=750))
    people = [dict(ref=i, at=dict(x=1000+i, y=740), addressable=VOICES)
              for i in names if i != me] if not council else []
    seats = [dict(number=i, name=name, person_ref=i) for i, name in names.items()] if council else []
    return View(step+1, w, work, pb.NearbyObservation(stamp=stamp, people=people),
                pb.CouncilObservation(stamp=stamp, self=me if council else 0, seats=seats))


def exercise(n, case, durations):
    names = {i: NAMES[i-1] for i in range(1, n+1)}
    lexicon = dialogue.vocabulary(names)
    agents = [profile.open() for profile in strategy.varied(n-1)]
    text, expected = CASES[case]
    prompt = dict(person=n, target=1 if case in ("private", "other") else 0, words=text,
                  kind="council" if case in ("discuss", "opinions", "quiet") else
                       "aside" if case == "private" else "talk")
    turns = [(0, prompt)] if text else []
    replies, other_heard, other_direct = Counter(), Counter(), Counter()
    first = None
    for step in range(36):
        pending = []
        for me, p in enumerate(agents, 1):
            heard = [(tick, row) for tick, row in turns
                     if row["kind"] != "aside" or me in (row["person"], row["target"])]
            v = scene(n, case, me, step, heard, names)
            p.clock = lambda: 20. + step/5
            started = perf_counter_ns()
            f = p.observe(jobs.from_view(v, str(me), "exercise"), v)
            words = p.initiative.voice(f, v, p.clock())
            durations["warm" if step else "first"].append(perf_counter_ns() - started)
            if not words:
                continue
            row = dict(person=me, words=words["text"], target=words.get("target", 0), kind=words["voice"])
            pending.append((step, row))
            note = dialogue.interpret(row["words"], lexicon)
            if p.initiative.log[-1]["reply"] != 1 or not heard or heard[0][1] != prompt:
                if row["target"] == n:
                    other_direct[note.intent] += 1
                elif row["kind"] != "aside":
                    other_heard[note.intent] += 1
                continue
            if row["kind"] != prompt["kind"] or prompt["target"] and me != prompt["target"]:
                raise RuntimeError("Reply widened the channel or ignored the addressee")
            if row["kind"] != "council" and row["target"] != n:
                raise RuntimeError("Street reply addressed to the wrong player")
            if note.intent == expected and first is None:
                first = step/5
            replies[note.intent] += 1
        turns.extend(pending)
    return dict(responses=dict(replies), matched=replies[expected], first_s=first,
                other_heard=dict(other_heard), other_direct=dict(other_direct))


def run(repeats):
    durations = dict(first=[], warm=[])
    cases = {}
    for _ in range(repeats):
        for n in (4, 8):
            for case in CASES:
                key = f"{n}-{case}"
                result = exercise(n, case, durations)
                if result != cases.setdefault(key, result):
                    raise RuntimeError("Repeat changed a scripted decision")
    timings = {}
    for stage, values in durations.items():
        values.sort()
        timings[stage] = dict(samples=len(values), **{f"p{i}_us": round(values[(len(values)*i-1)//100]/1e3, 2)
                                                       for i in (50, 95, 99)})
    return dict(runtime=__version__, ticks=36, tick_ms=200, repeats=repeats, cases=cases, timings=timings)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, choices=range(1, 51), default=3)
    args = parser.parse_args()
    result = run(args.repeats)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
    print(result["runtime"], result["timings"])
