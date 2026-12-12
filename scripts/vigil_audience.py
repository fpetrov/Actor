"""Compare complete replay to branching for eight hypothetical Vigil listeners."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time

from actor_autonomy import beliefs
from actor_research import artifacts as files, stats
from actor_vigil import audience, dialogue, events, pb, social_memory
from actor_vigil.dialogue import Statement
from actor_vigil.social_memory import Ledger, Receipt


ROSTER = tuple(range(1, 9))
AUTHOR = ROSTER[0]
PEERS = ROSTER[1:]


def council(size):
    """Fixed stress histories, including repeated and inconsistent reports."""
    for i in range(size):
        intent = ("deny", "report", "accuse")[i % 3]
        speaker = i % 5 + 2
        who = speaker if intent == "deny" else (i + 3) % 7 + 2
        yield Receipt(i+1, 1, float(i), "council", speaker, 0, Statement(intent, who))


def replay(receipts, memory):
    forecasts = []
    for listener in PEERS:
        for subject in PEERS:
            if subject == listener:
                continue
            watch = pb.WatchObservation(role="villager", stamp={"round": 1, "day": 1},
                earshot={"self": listener, "participants": [{"ref": r, "name": str(r)} for r in ROSTER]})
            model = Ledger(watch, "forecast", memory=memory)
            for r in receipts:
                model._record(r)
            before = model.risk(subject)
            informed = model.suspect() == subject
            model._record(Receipt(len(receipts)+1, 1, 0., "talk", AUTHOR, listener, Statement("report", subject)))
            forecasts.append(audience.Forecast(before, model.risk(subject),
                                               not informed and model.suspect() == subject))
    return tuple(forecasts)


def branch(receipts, memory):
    forecasts = []
    for listener in PEERS:
        model = audience.listener_model(ROSTER, listener, receipts, memory)
        forecasts.extend(audience.predict(model, AUTHOR, subject) for subject in PEERS if subject != listener)
    return tuple(forecasts)


def compare(receipts, memory, samples):
    observations = {"replay": [], "branch": []}
    reference = replay(receipts, memory)
    if len(reference) != 42:
        raise ValueError("Missing forecasts")
    for i in range(4 + samples):
        methods = [replay, branch] if i % 2 == 0 else [branch, replay]
        for method in methods:
            start = time.perf_counter_ns()
            value = method(receipts, memory)
            elapsed = time.perf_counter_ns() - start
            if value != reference:
                raise ValueError("Forecast changed")
            if i >= 4:
                observations[method.__name__].append(elapsed/1e6)
    times = {k: {p: stats.quantile(v, q) for p, q in (("p50_ms", .5), ("p95_ms", .95))}
             for k, v in observations.items()}
    return dict(exact=len(reference), new_support=sum(x.new_support for x in reference)), times


def execute(output, samples):
    if not 8 <= samples <= 256:
        raise ValueError("Choose 8–256 samples per method")
    config = dict(study="vigil.audience.v1", roster=len(ROSTER), warmup=4, samples=samples,
                  order="alternating", sizes=(0, 8, 48), memory=social_memory.MEMORIES)
    run = files.Run(output, config)
    report, profile = {}, {}
    for memory in config["memory"]:
        for size in config["sizes"]:
            key = f"{memory}-{size}"
            report[key], profile[key] = compare(tuple(council(size)), memory, samples)
            print(key, stats.rounded(profile[key], 3), flush=True)
    run.finish({"config_sha256": run.config, "comparison": report},
               [sys.modules[__name__], files, stats, beliefs, audience, dialogue, events, social_memory],
               timing=stats.rounded(profile))
    files.verify(run.path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=64)
    parser.add_argument("--output", type=Path, required=True)
    execute(**vars(parser.parse_args()))
