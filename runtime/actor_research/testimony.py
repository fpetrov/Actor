"""Controlled, private social inference diagnostics with hidden examiner labels."""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
import random
from statistics import fmean
import sys
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from actor_autonomy import beliefs
from . import artifacts, competition, stats


class Config(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    study: Literal["testimony.v1", "testimony.shift.v1"]
    scenes: competition.Block
    events: int = Field(ge=2, le=16)
    draws: int = Field(ge=100, le=4000)


PEOPLE = ("a", "b", "c", "d", "e")
CONDITIONS = ("matched", "truthful_adversary", "hidden_echoes")
SHIFT = ("mixed", "switch")
MODES = ("direct", "independent", "shared", "roles", "cautious", "mixture")


@dataclass(frozen=True)
class Scene:
    marked: str
    receipts: list[beliefs.Evidence]
    actual: dict[str, bool]


def scene(seed, condition, count):
    """The observer knows they are ordinary. More source IDs need not imply more evidence."""
    if condition not in CONDITIONS + SHIFT:
        raise ValueError("Unknown observation mechanism")
    rng = random.Random(seed)
    marked = rng.choice(PEOPLE)
    rows, actual = [], {}

    def add(speaker, sign, kind):
        rows.append(beliefs.Evidence("me", str(seed), str(len(rows)), event, speaker, sign, kind))

    for n in range(count):
        target = rng.choice(PEOPLE)
        event = beliefs.Incident(str(n), target, .76, .18)
        truth = actual[event.key] = rng.random() < (event.hit if target == marked else event.false_alarm)
        first, second, echo, other = rng.sample([s for s in PEOPLE if s != target], 4)
        def report(s):
            fidelity = {"truthful_adversary": .80, "mixed": .47,
                        "switch": .93 if 2 * n < count else .21}.get(condition, .25)
            accuracy = .86 if s != marked else fidelity
            return truth if rng.random() < accuracy else not truth
        observed = rng.random() < .28
        if observed:
            add("me", truth, "observed")
        sign = report(first)
        add(first, sign, "claim")
        add(first, sign, "claim")
        add(second, report(second), "claim")
        # By default these are explicitly attributed quotes. Under shift,
        # both repeaters falsely claim personal knowledge.
        for source in (echo, other):
            add(source, sign, "claim" if condition == "hidden_echoes" else "relay")
    return Scene(marked, rows, actual)


class Observer:
    def __init__(self, episode, mode):
        if mode not in MODES:
            raise ValueError("Unknown belief policy")
        self.mode = mode
        if mode == "mixture":
            self.model = beliefs.Mixture("me", episode, PEOPLE)
            return
        # 0.738 is the prior population mean, given one adversary in five.
        self.model = beliefs.Beliefs("me", episode, PEOPLE,
                    honest=.86 if mode in ("roles", "cautious") else .738,
                    deceptive={"roles": .25, "cautious": .55}.get(mode, .738))

    def apply(self, r):
        if self.mode == "direct" and r.kind != "observed":
            return None
        if self.mode == "independent":
            r = replace(r, incident=replace(r.incident, key=r.receipt),
                        kind="claim" if r.kind == "relay" else r.kind)
        return self.model.record(r)


def trial(world, mode):
    observer = Observer(world.receipts[0].episode, mode)
    model = observer.model
    reliability, lies, detected, source, subject, speech = [], [], [], [], [], []
    seen = set()
    for row in world.receipts:
        if row.kind == "observed":
            observer.apply(row)
            continue
        trust = model.trust(row.source)
        move = observer.apply(row)
        # Grade the same two first-hand reports under each condition.
        if row.kind != "claim" or (row.incident.key, row.source) in seen:
            continue
        seen.add((row.incident.key, row.source))
        if sum(k == row.incident.key for k, _ in seen) > 2:
            continue
        actual = world.actual[row.incident.key] == row.positive
        reliability.append((trust - int(actual)) ** 2)
        if move is not None and move.consistency is not None:
            lies.append((move.consistency - int(actual)) ** 2)
            detected.append((not actual, move.consistency < .5))
            if row.positive:
                source.append(move.source_delta)
                subject.append(move.subject_delta)
                speech.append(row.source == world.marked)
    posterior = model.posterior()
    confidence = max(posterior.values())
    best = [s for s, p in posterior.items() if math.isclose(p, confidence, rel_tol=1e-12)]
    return {
        "brier": sum((p - int(h == world.marked)) ** 2 for h, p in posterior.items()),
        "log_loss": -math.log(max(1e-15, posterior[world.marked])),
        "top1": int(world.marked in best) / len(best), "confidence": confidence,
        "source_brier": fmean(reliability), "claim_brier": fmean(lies) if lies else None,
        "true_positive": sum(a and b for a, b in detected), "false_positive": sum(not a and b for a, b in detected),
        "false_negative": sum(a and not b for a, b in detected), "scored": len(lies),
        "accusations": len(source), "accuser_shift": sum(source), "target_shift": sum(subject),
        "marked_accuser_shift": sum(d for d, bad in zip(source, speech) if bad),
        "marked_accusations": sum(speech),
    }


def summarize(rows):
    def total(k):
        return sum(r[k] for r in rows)
    def rate(k, n):
        return total(k) / n if n else None
    group = {k: fmean(r[k] for r in rows) for k in ("brier", "log_loss", "top1", "confidence", "source_brier")}
    true = total("true_positive")
    group.update({
        "claim_brier": rate("claim_brier", len(rows)) if total("scored") else None,
        "reports": total("scored"),
        "false_report_precision": rate("true_positive", true + total("false_positive")),
        "false_report_recall": rate("true_positive", true + total("false_negative")),
        "accuser_shift": rate("accuser_shift", total("accusations")),
        "marked_accuser_shift": rate("marked_accuser_shift", total("marked_accusations")),
        "target_shift": rate("target_shift", total("accusations")),
    })
    return group


def execute(config, output):
    cfg = Config.model_validate(config)
    if (cfg.scenes.count * cfg.events > 16000 or cfg.scenes.count * cfg.draws > 2_000_000):
        raise ValueError("Scene budget exceeded")
    run = artifacts.Run(output, cfg.model_dump())
    report = {"study": cfg.study, "config_sha256": run.config, "conditions": {}}
    with (run.path / "scenes.jsonl").open("x") as out:
        for condition in SHIFT if cfg.study == "testimony.shift.v1" else CONDITIONS:
            results = {k: [] for k in MODES}
            for seed in cfg.scenes.seeds:
                world = scene(seed, condition, cfg.events)
                for mode in MODES:
                    row = trial(world, mode)
                    results[mode].append(row)
                    out.write(artifacts.canonical({"condition": condition, "seed": seed, "mode": mode, **row}) + "\n")
            losses = {k: {s: r["brier"] for s, r in zip(cfg.scenes.seeds, rows)} for k, rows in results.items()}
            report["conditions"][condition] = {
                k: {**summarize(rows),
                    "difference_from_shared": stats.paired(losses[k], losses["shared"], draws=cfg.draws)}
                for k, rows in results.items()}
    report = stats.rounded(report)
    run.finish(report, [sys.modules[__name__], beliefs, stats, artifacts, competition])
    return report
