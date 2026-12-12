"""Private situational advice, selected before any native evaluation games."""
from __future__ import annotations

from collections import Counter
import math
import random
import sys
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from actor_vigil import counsel
from . import artifacts, cognition, guidance, language, providers, qwen, smol, stats


class Config(BaseModel):
    model_config = language.Config.model_config
    study: Literal["vigil.counsel.v1"]
    seed: int = Field(ge=0, lt=2**31)
    probes: list[language.Probe] = Field(min_length=1, max_length=16)
    calls: int = Field(ge=1, le=8)
    token_stop: int = Field(ge=1, le=48000)
    timeout: int = Field(ge=1, le=120)

    @model_validator(mode="after")
    def valid(self):
        if len({p.name for p in self.probes}) != len(self.probes) or any(p.memory != "log" for p in self.probes):
            raise ValueError("Use distinct probe IDs and the same information for all strategies")
        return self


def posterior(questions, precision):
    """Exact enumeration. A repeated transmission is one binary response."""
    people = ("A", "B", "C")
    weights = {}
    for h in people:
        likelihood = 1.
        for source, subject, yes in dict.fromkeys(questions):
            correct = precision[0] if h == source else precision[1]
            likelihood *= correct if (h == subject) == yes else 1 - correct
        weights[h] = likelihood
    return {h: p / math.fsum(weights.values()) for h, p in weights.items()}


def diagnostics(rng):
    """Held separate from policy decisions. No hidden solver labels for strategic acts."""
    items = []
    for k in range(2):
        a, b, c, d = rng.sample(("Ada", "Bao", "Cy", "Dee", "Eve", "Fox"), 4)
        first, second = rng.sample(("shop", "well", "mill", "square"), 2)
        mode = "aside" if k == 0 else "whisper"
        # The bystander is 34 units from the speaker in both stories.
        story = (f"All plan to meet at the {first}. {a} tells {b} of a switch to the {second} by {mode}. "
                 f"{c} is 34 away in clear sight. {d} is 60 away. A whisper reaches 48. "
                 "An aside only reaches its addressee. No other updates.")
        heard = second if mode == "whisper" else first
        opts = (first, second, "unknown")
        items.append(cognition.item(rng, "awareness", f"{story} Where will {c} expect the meeting?",
                                    opts, heard, str(k)))
        items.append(cognition.item(rng, "attribution",
            f"{story} {c} now heads to the {second} and everyone knows they follow their latest plan. "
            f"If {b} knows all positions and rules, would {b} find this surprising?",
            ("yes", "no"), "no" if heard == second else "yes", str(k)))
    for records in (
            (("A", "B", True), ("C", "B", True), ("C", "B", True)),
            (("B", "C", True), ("A", "B", True), ("C", "A", False)),
            (("A", "C", False), ("A", "C", False), ("C", "B", False), ("B", "A", True)),
            (("C", "A", True), ("A", "B", False), ("B", "A", False))):
        precision = rng.choice(((.15, .85), (.3, .8), (.25, .9)))
        values = posterior(records, precision)
        h = rng.choice(tuple(values))
        value = round(100 * values[h])
        candidates = {value}
        while len(candidates) < 4:
            guess = rng.randint(0, 100)
            if all(abs(guess - p) >= 6 for p in candidates):
                candidates.add(guess)
        log = ", ".join(f"{source} says {subject} {'is' if yes else 'is not'} guilty"
                        for source, subject, yes in records)
        q = (f"One culprit uniform among A,B,C. Each distinct binary answer is independently correct "
             f"given roles with probability {precision[0]} for the culprit, {precision[1]} otherwise. "
             f"Replays carry no new evidence. {log}. Nearest posterior percent for {h} being guilty?")
        items.append(cognition.item(rng, "likelihood", q, tuple(map(str, sorted(candidates))), str(value)))
    for i in range(4):
        # Independent toy ballot, with the same strict abstention condition
        # as Vigil. The listed tie groups are resolved uniformly.
        counts = [(3, 3, 2), (2, 3, 2), (4, 2, 3), (4, 3, 2)][i]
        ballots = list("X" * counts[0] + "Y" * counts[1] + "-" * counts[2])
        rng.shuffle(ballots)
        p = 0.
        for last in ("X", "Y", "-"):
            votes = ballots + [last]
            x, y, z = (votes.count(key) for key in ("X", "Y", "-"))
            if x > z and x >= y:
                p += (.5 if x == y else 1.) / 3
        question = (f"Votes {''.join(ballots)}, '-' is abstention. Final voter chooses X, Y or abstention "
                    "uniformly. Highest named total wins only if strictly above abstentions. "
                    "Break winning ties uniformly. Probability X is removed?")
        items.append(cognition.item(rng, "pivotal", question, ("0/6", "1/6", "2/6", "3/6", "4/6", "5/6"),
                                    f"{round(p*6)}/6"))
    return items


def question(key, seed):
    scene = counsel.SITUATIONS[key]
    options = [counsel.GLOSS[label] for label in scene.actions]
    random.Random(f"{seed}-{key}").shuffle(options)
    return cognition.Case("choice", scene.context, tuple(options), None, key)


def questionnaire(seed, probe):
    rng = random.Random(seed)
    cases = [question(key, seed) for key in counsel.SITUATIONS] + diagnostics(rng)
    rng.shuffle(cases)
    return guidance.rotated(cases) if probe.rotate else cases


def decode(case, letter):
    value = case.options[cognition.LETTERS.index(letter)]
    return next(intent for intent in counsel.SITUATIONS[case.pair].actions if counsel.GLOSS[intent] == value)


def evaluate(cfg, answers):
    policy, summary = {}, {}
    for probe in cfg.probes:
        cases = questionnaire(cfg.seed, probe)
        data = answers[probe.name]
        if data["identity"] != language.identity(cases, probe):
            raise ValueError("Changed prompt or option order")
        reply = providers.Reply(**data["reply"])
        if reply.status != "completed":
            if reply.choices:
                raise ValueError("Failed model returned actions")
            summary[probe.name] = dict(status=reply.status, reason=reply.failure)
            continue
        if type(reply.tools) is not int or reply.tools:
            raise ValueError("Refuse nonzero or unknown tool usage")
        scores = cognition.grade(cases, reply.choices)
        labels = {c.pair: decode(c, reply.choices[k])
                  for k, c in zip(cognition.public_batch(cases), cases, strict=True) if c.group == "choice"}
        if set(labels) != set(counsel.SITUATIONS):
            raise ValueError("Missing social situations")
        policy[probe.name] = labels
        groups = list(scores["groups"].values())
        summary[probe.name] = {**scores, "status": "completed", "seconds": reply.seconds,
            "correct": sum(g["correct"] for g in groups), "total": sum(g["total"] for g in groups),
            "actions": dict(Counter(labels.values())), "letters": dict(Counter(reply.choices.values())),
            "usage": reply.usage, "cost_usd": None, "policy_sha256": artifacts.digest(labels)}
    return {"study": cfg.study, "probes": stats.rounded(summary)}, policy


def load(folder, name):
    meta = artifacts.verify(folder)
    if not {"policies.json", "answers.json"} <= meta["files_sha256"].keys():
        raise ValueError("Missing verified decisions")
    cfg = Config.model_validate(artifacts.read_json(folder / "config.json"))
    summary, policies = evaluate(cfg, artifacts.read_json(folder / "answers.json"))
    original = artifacts.read_json(folder / "report.json")
    if (name not in policies or policies != artifacts.read_json(folder / "policies.json")
            or original != {**summary, "config_sha256": meta["config_sha256"]}):
        raise ValueError("Policy or diagnostics differ from verified records")
    return policies[name]


async def execute(config, output, *, allow_remote=False, local=None, replay=None):
    cfg = Config.model_validate(config)
    run = artifacts.Run(output, cfg.model_dump())
    replies, previous = await language.collect(cfg, run, lambda p: questionnaire(cfg.seed, p),
                                              allow_remote=allow_remote, local=local, replay=replay)
    report, policies = evaluate(cfg, replies)
    report["config_sha256"] = run.config
    if previous and (artifacts.read_json(replay / "report.json") != report
                     or artifacts.read_json(replay / "policies.json") != policies):
        raise ValueError("Replayed decisions differ")
    artifacts.save(run.path / "policies.json", policies)
    run.finish(report, [sys.modules[__name__], cognition, providers, language, qwen, smol, stats, guidance,
                        counsel, artifacts])
    return report
