"""Offline stress test for replies in a fully connected, stationary group.

All actors are within private speaking distance. A 200 ms tick is also
the delivery delay. No simulation of pathfinding, network loss or votes.
Each listener sees only simulated receipts for words they could hear.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import sys
from time import perf_counter_ns

from actor_runtime import __version__
from actor_vigil import dialogue, jobs, pb, strategy
from actor_vigil.handbook import handbook
from actor_vigil.neighbours import CHAT_SECONDS
from actor_vigil.play import View


NAMES = ("Лев", "Настя", "Ива", "Мирон", "Рада", "Фрол", "Ян", "Иней")
VOICES = ("talk", "whisper", "aside", "call")
SPEECH = handbook().speech
DELAYS = {v.id: v.seconds for v in SPEECH.voices} | {"council": SPEECH.meetingSeconds}
EARLIEST = math.ceil(DELAYS["talk"] * 5)
END = math.ceil(CHAT_SECONDS * 5)
TYPING = {"early": None, "normal": 15, "late": 23}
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
    "named": ("{name}, пойдём вместе?", "along"),
    "discuss": ("Давайте обсуждать", "compare"),
    "opinions": ("Что думаете?", "uncertain"),
    "quiet": ("Почему все молчат?", "listening"),
}
FOLLOW_UPS = {
    "chat_walk": ("Привет!", "hello", "Пойдём вместе?", "along"),
    "chat_work": ("Привет!", "hello", "Как дела?", "about_watch"),
    "chat_kit": ("Привет!", "hello", "Купите бинт", "accept_kit"),
    "chat_end": ("Привет!", "hello", "", ""),
    "walk_mill": ("Давайте ходить вместе", "along", "Пойдём вместе к мельнице?", "accept_meet"),
    "walk_shop": ("Народ, кто со мной?", "along", "Встретимся у лавки?", "accept_meet"),
}


def scene(n, case, me, step, heard, names, *, client_timing=False):
    council = case in ("discuss", "opinions", "quiet")
    phase = "discussion" if council else "day"
    stamp = pb.Stamp(round=1, day=1, phase=phase, revision=step+1)
    last = next(((tick, row["kind"]) for tick, row in reversed(heard) if row["person"] == me), None)
    remaining = 0.
    if client_timing and last:
        remaining = max(0., DELAYS[last[1]] - (step - last[0])/5)
    # Retain the original six-tick approximation for replay of the v1 archive.
    cooldown = remaining > 0 if client_timing else bool(last and step - last[0] < 6)
    ear = dict(self=me, participants=[dict(ref=i, name=text) for i, text in names.items()],
               cooldown=remaining,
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
    people = [dict(ref=i, at=dict(x=1000+i, y=740), addressable=[] if remaining else VOICES)
              for i in names if i != me] if not council else []
    seats = [dict(number=i, name=name, person_ref=i) for i, name in names.items()] if council else []
    return View(step+1, w, work, pb.NearbyObservation(stamp=stamp, people=people),
                pb.CouncilObservation(stamp=stamp, self=me if council else 0, seats=seats))


def exercise(n, case, durations, *, client_timing=False):
    names = {i: NAMES[i-1] for i in range(1, n+1)}
    lexicon = dialogue.vocabulary(names)
    agents = [profile.open() for profile in strategy.varied(n-1)]
    text, expected = CASES[case]
    text = text.format(name=names[n-1])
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
            v = scene(n, case, me, step, heard, names, client_timing=client_timing)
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
            if case == "named" and me != n-1:
                raise RuntimeError("A bystander took a named invitation")
            if row["kind"] != "council" and row["target"] != n:
                raise RuntimeError("Street reply addressed to the wrong player")
            if note.intent == expected and first is None:
                first = step/5
            replies[note.intent] += 1
        turns.extend(pending)
    return dict(responses=dict(replies), matched=replies[expected], first_s=first,
                other_heard=dict(other_heard), other_direct=dict(other_direct))


def follow_up(n, case, *, timing=None):
    """Use the original 3 s interval on v1 or a specified client-timing variant."""
    from actor_vigil import social
    start, reply, follow, expected = FOLLOW_UPS[case]
    agents = [p.open() for p in strategy.varied(n-1)]
    names = {i: NAMES[i-1] for i in range(1, n+1)}
    history = [(0, dict(person=n, words=start, target=0, kind="talk"))]
    speaker = first = holding = 0
    at = responded = None
    answers = []
    late = False
    for step in range(52):
        if follow and speaker and step == at:
            history.append((step, dict(person=n, words=follow, target=0, kind="talk")))
        pending = []
        for me, p in enumerate(agents, 1):
            heard = [(tick, row) for tick, row in history
                     if row["kind"] != "aside" or me in (row["person"], row["target"])]
            v = scene(n, "greeting", me, step, heard, names, client_timing=timing is not None)
            p.clock = lambda: 20. + step/5
            frame = p.observe(jobs.from_view(v, str(me), "test"), v)
            if me == speaker and first < step < at:
                holding += int(social.Company()(frame).wait_reason == "conversation")
            if me == speaker and timing and step >= first + END:
                # A second request at 4.6 s may itself be pending when the
                # first hold ends. Measure the greeting separately, then
                # check for a stale wait after the reply has been delivered.
                late |= p.conversation.listening(p.clock())
                if not follow or responded is not None and step > at + responded:
                    late |= bool(frame.facts.get("awaiting_reply"))
            elif me == speaker and not timing and step >= first + 26:
                late |= bool(frame.facts.get("awaiting_reply"))
            words = p.initiative.voice(frame, v, p.clock())
            if not words:
                continue
            if timing and (v.watch.earshot.cooldown or words["voice"] not in v.watch.earshot.available):
                raise RuntimeError("Reply attempted while speaking was unavailable")
            if words["voice"] != "talk" or words.get("target") != n:
                raise RuntimeError("Unexpected addressee or channel during follow-up")
            intent = dialogue.interpret(words["text"], p.book.lexicon).intent
            if not speaker:
                first, speaker = step, me
                at = EARLIEST if timing == "early" else first + TYPING[timing or "normal"]
                if timing and not follow:
                    at = first + END
            elif follow and step >= at and responded is None:
                responded = step - at
            answers.append((me, intent))
            pending.append((step, dict(person=me, words=words["text"], target=n, kind="talk")))
        history.extend(pending)
    reference = [(speaker, reply)] + ([(speaker, expected)] if follow else [])
    data = dict(intents=[intent for _, intent in answers], matched=answers == reference,
                same_speaker=len(answers) == 2 and answers[1][0] == speaker if follow else None,
                chat_wait_ticks=holding, still_waiting=late)
    if timing is not None:
        data.update(typing_ticks=at-first-1 if at else None, response_ticks=responded,
                    during_cooldown=bool(follow and at and (at-first)/5 < DELAYS["talk"]))
    return data


def steps_for(case):
    return TYPING if FOLLOW_UPS[case][2] else ("normal",)


def run(repeats, *, client_timing=False):
    durations = dict(first=[], warm=[])
    cases = {}
    for _ in range(repeats):
        for n in (4, 8):
            for case in CASES:
                key = f"{n}-{case}"
                result = exercise(n, case, durations, client_timing=client_timing)
                if result != cases.setdefault(key, result):
                    raise RuntimeError("Repeat changed a scripted decision")
    timings = {}
    for stage, values in durations.items():
        values.sort()
        timings[stage] = dict(samples=len(values), **{f"p{i}_us": round(values[(len(values)*i-1)//100]/1e3, 2)
                                                       for i in (50, 95, 99)})
    if client_timing:
        pairs = {f"{n}-{key}-{t}": follow_up(n, key, timing=t)
                 for n in (4, 8) for key in FOLLOW_UPS for t in steps_for(key)}
    else:
        pairs = {f"{n}-{key}": follow_up(n, key) for n in (4, 8) for key in FOLLOW_UPS}
    result = dict(runtime=__version__, ticks=36, tick_ms=200, repeats=repeats, cases=cases,
                  follow_ups=pairs, timings=timings)
    if client_timing:
        result["client_timing"] = True
    return result


def study(path, result):
    """Keep timing samples out of deterministic comparisons."""
    from actor_research import artifacts as files
    from actor_vigil import (clarification, companion, discussion, initiative, neighbours,
                             requests, sharing, social, social_memory, street)

    cases, pairs = result["cases"], result["follow_ups"]
    client = result.get("client_timing", False)
    variants = [f"{key}-{t}" for key in FOLLOW_UPS for t in steps_for(key)] if client else list(FOLLOW_UPS)
    for outcomes, fixtures in ((cases, CASES), (pairs, variants)):
        if set(outcomes) != {f"{n}-{key}" for n in (4, 8) for key in fixtures}:
            raise ValueError("Incomplete set of group scenarios")
    config = dict(study="vigil.turns.v1", tables=[4, 8], tick_ms=result["tick_ms"],
                  single_ticks=result["ticks"], follow_up_ticks=52, typing_ticks=15,
                  single=list(CASES), follow_ups=variants, fixtures_sha256=files.digest([NAMES, CASES, FOLLOW_UPS]))
    if client:
        config.update(study="vigil.turns.v2", delays=DELAYS, first_legal_tick=EARLIEST, typing_ticks=TYPING,
                      silence_ticks=END)
    run = files.Run(path, config)
    report = dict(config_sha256=run.config, cases=cases, follow_ups=pairs,
                  replies=sum(sum(case["responses"].values()) for case in cases.values()),
                  follow_ups_matched=sum(pair["matched"] for pair in pairs.values()))
    modules = [sys.modules[__name__], files, dialogue, jobs, strategy, clarification, companion, discussion,
               initiative, neighbours, requests, sharing, social, social_memory, street]
    if client:
        modules.append(sys.modules[handbook.__module__])
    run.finish(report, modules, timing=dict(runtime=result["runtime"], repeats=result["repeats"],
                                            single_cases=result["timings"]))
    files.verify(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, choices=range(1, 51), default=3)
    parser.add_argument("--study", action="store_true", help="create a replayable research directory")
    parser.add_argument("--client-timing", action="store_true",
                        help="Use per-voice cooldowns, temporarily hidden address options and varied typing speed")
    args = parser.parse_args()
    result = run(args.repeats, client_timing=args.client_timing)
    if args.study:
        study(args.output, result)
    else:
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
    print(result["runtime"], result["timings"])
