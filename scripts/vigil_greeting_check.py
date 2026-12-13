"""Check street replies when several local controllers first get to act late.

One stationary group with full mutual hearing. A missing observation costs
time on the clock. It never refreshes the age of a message. The guest asks
once. An agent can hear another's answer only after the delivery interval.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from actor_research import artifacts
from actor_vigil import dialogue, initiative, jobs, neighbours, social, social_memory, strategy
import vigil_group_turns as turns

PROMPTS = {"hello": ("Привет!", "hello"), "opinion": ("Что думаете?", "uncertain"),
           "work": ("Как дела?", "about_watch")}
PAUSES = ("everyone", "first", "resume")


def listen(seats, pause, gap, delivery, case="hello", *, target=0):
    """One fresh group per case. The first speaker has the lowest reference."""
    if (any(type(x) is not int for x in (seats, gap, delivery, target)) or seats not in (4, 8)
            or pause not in PAUSES or not 0 <= gap <= 31 or case not in PROMPTS
            or delivery not in (1, 2) or target not in range(seats)):
        raise ValueError("Unrecognised delay fixture")
    prompt, expected = PROMPTS[case]
    names = {r: turns.NAMES[r - 1] for r in range(1, seats + 1)}
    lexicon = dialogue.vocabulary(names)
    agents = [p.open() for p in strategy.varied(seats - 1)]
    history = [(0, dict(kind="talk", person=seats, words=prompt, target=target))]
    answers = []
    for tick in range(32):
        for me, agent in enumerate(agents, 1):
            if tick < gap and (pause == "everyone" or me == 1 and (pause != "resume" or tick > 0)):
                continue
            heard = [(at, row) for at, row in history if at <= tick and (
                row["kind"] != "aside" or me in (row["person"], row["target"]))]
            view = turns.scene(seats, "greeting", me, tick, heard, names, client_timing=True)
            agent.clock = lambda: 20. + tick / 5
            frame = agent.observe(jobs.from_view(view, str(me), "greeting"), view)
            line = agent.initiative.voice(frame, view, agent.clock())
            if not line:
                continue
            row = dict(person=me, words=line["text"], kind=line["voice"], target=line.get("target", 0))
            history.append((tick + delivery, row))
            if agent.initiative.log[-1]["reply"] != 1:
                continue
            if (row["kind"] != "talk" or row["target"] != seats or target not in (0, me)
                    or dialogue.interpret(row["words"], lexicon).intent != expected):
                raise ValueError("Unexpected reply to this visitor")
            answers.append([tick, me])
    return answers


def plan(case):
    return dict(study="vigil.greetings.v1", seats=[4, 8], tick_ms=200, delivery_ticks=[1, 2],
                pause=list(PAUSES), gap_ticks=list(range(31)), case=case, prompt=list(PROMPTS[case]))


def scenarios(cfg):
    for n in cfg["seats"]:
        for delivery in cfg["delivery_ticks"]:
            for pause in cfg["pause"]:
                yield f"{n}-{delivery}-{pause}", n, delivery, pause


def totals(cfg, answers):
    counts = Counter(silent=0, single=0, multiple=0)
    if type(answers) is not dict or set(answers) != {key for key, *_ in scenarios(cfg)}:
        raise ValueError("Missing observation schedule")
    for key, n, _, pause in scenarios(cfg):
        if type(answers[key]) is not list:
            raise ValueError("Expected a list of responses")
        for gap, row in zip(cfg["gap_ticks"], answers[key], strict=True):
            if type(row) is not list or any(type(p) is not list or len(p) != 2 for p in row):
                raise ValueError("Expected tick and speaker only")
            if len(row) >= n:
                raise ValueError("Too many speakers")
            for tick, me in row:
                if type(tick) is not int or type(me) is not int:
                    raise ValueError("Invalid tick or speaker")
                first = gap if pause == "everyone" or me == 1 else 0
                if not 1 <= me < n or not max(2, first) <= tick <= 30:
                    raise ValueError("Impossible reply")
            if row != sorted(row) or len(row) != len({me for _, me in row}):
                raise ValueError("Duplicate or out-of-order speaker")
            counts["multiple" if len(row) > 1 else "single" if row else "silent"] += 1
    return dict(counts)


def run(output, case):
    cfg = plan(case)
    trial = artifacts.Run(output, cfg)
    by_scenario = {key: [listen(n, pause, gap, delivery, case) for gap in cfg["gap_ticks"]]
                   for key, n, delivery, pause in scenarios(cfg)}
    counts = totals(cfg, by_scenario)
    trial.finish(dict(config_sha256=trial.config, answers=by_scenario, totals=counts),
                 [sys.modules[__name__], artifacts, turns, dialogue, initiative, jobs, neighbours,
                  social, social_memory, strategy])
    artifacts.verify(output)
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=PROMPTS, default="hello")
    parser.add_argument("--output", type=Path, required=True)
    print(json.dumps(run(**vars(parser.parse_args())), sort_keys=True))
