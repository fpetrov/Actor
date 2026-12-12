"""Probe whether sub-frame observation ages flip MiniLM's plan contrast.

The development configuration reproduces the legacy integration test. Everything
here is synthetic. No raw classifier capture or hidden game state is required.
"""
from __future__ import annotations

import argparse
from decimal import Decimal
from pathlib import Path
import sys

from actor_minilm import contract, features, model
from actor_research import artifacts

MODES = ("literal", "seconds", "milliseconds", "sentence")
DISCOVERY = [(a + d, a) for d in (0, 1)
             for a in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 15, 20, 25, 50, 100, 125, 250, 500, 750)]
CHECK = [(a + d, a) for d in (2, 4, 8)
         for a in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 13, 17, 19, 23, 31, 37, 40, 46, 64, 79, 93, 104, 128)]
DURATIONS = [(.01, .02), (.1, .2), (.25, 1.), (1.5, 3.5), (5., 10.), (0., 300.), (.5, None), (None, .25)]


def label(mode, seconds):
    if seconds is None:
        return None
    if mode == "literal":
        return "actor.wait " + str({"duration_seconds": seconds})
    if mode == "seconds":
        return f"Wait {seconds} s"
    if mode == "milliseconds":
        return f"Wait {int(Decimal(str(seconds)) * 1000)} ms."
    if mode == "sentence":
        return f"Wait for {seconds} seconds."
    raise ValueError(mode)


def example(mode, seconds, ages, covered):
    return contract.ClassifierInput.model_validate(dict(schema_version="0.2", game_id="agents-arena",
        ruleset="social-deduction-0.10.0", own_role="crew", phase="tasks",
        objective="Survive and complete crew tasks.",
        plan=dict(action="perform_task", target="task-1",
                  conditions=["Report any visible body immediately."] if covered else [],
                  next_action=label(mode, seconds[0]), fallback=label(mode, seconds[1])),
        event=dict(kind="body_seen", source="direct_vision", payload={"body": "body-1"}),
        observations=[dict(kind="self_life", source="own_state", age_ms=ages[0], value="alive"),
                      dict(kind="visible_body", source="direct_vision", age_ms=ages[1], value="body-1")]))


def trial(classifier, mode, seconds, ages):
    false_calls, missed, tokens = 0, 0, 0
    reviews = []
    for age in ages:
        scores = []
        for covered in (True, False):
            result = classifier.predict(example(mode, seconds, age, covered))
            jump = result["should_request_brain_review"]
            scores.append(round(result["review_score"], 7))
            false_calls += int(covered and jump)
            missed += int(not covered and not jump)
            tokens += result["token_count"]
        reviews.append(scores)
    return dict(pairs=len(ages), false_calls=false_calls, missed=missed, tokens=tokens), reviews


def run(output):
    classifier = model.Classifier()
    config = dict(study="actor.minilm.clocks.v1", model=classifier.model_sha, threshold=classifier.threshold,
                  modes=MODES, proposed="seconds", discovery=DISCOVERY, check=CHECK, durations=DURATIONS,
                  order=["covered", "uncovered"])
    report = artifacts.Run(output, config)
    summary, scores = {}, {}
    for name, age, lengths in (("development", DISCOVERY, DURATIONS[:1]), ("check", CHECK, DURATIONS)):
        summary[name], scores[name] = {}, {}
        for mode in MODES:
            values = [trial(classifier, mode, seconds, age) for seconds in lengths]
            summary[name][mode] = [r for r, _ in values]
            scores[name][mode] = [v for _, v in values]
            print(name, mode, [(r["false_calls"], r["missed"]) for r, _ in values], flush=True)
    artifacts.save(output / "scores.json", scores)
    report.finish(dict(config_sha256=report.config, results=summary),
                  [sys.modules[__name__], artifacts, contract, model, features])
    artifacts.verify(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    run(parser.parse_args().output)
