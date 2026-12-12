"""Budgeted strategy, demonstration and critic probes with deterministic replay."""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict
from importlib.metadata import version
import sys
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from actor_autonomy import learning
from actor_codex import adapter
from . import artifacts, cognition, competition, guidance, providers, qwen, racing, relay, smol, stats


class Probe(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    name: str = Field(pattern="^[a-z][a-z_0-9]{0,36}$")
    model: str = Field(pattern=r"^(gpt-[0-9][a-z0-9.-]{0,32}|Qwen/Qwen3-0\.6B|HuggingFaceTB/SmolLM2-360M-Instruct)$")
    effort: Literal["low", "medium", "high", "xhigh"] | None = None
    style: Literal["brief", "evidence"] = "evidence"
    memory: Literal["log", "ledger", "recent"] = "log"
    rotate: bool = False
    cycle: bool = Field(default=False, exclude_if=lambda v: not v)

    @property
    def local(self):
        return self.model in providers.SNAPSHOTS

    @model_validator(mode="after")
    def valid(self) -> Self:
        if (self.effort is None) != self.local or self.cycle and not self.local:
            raise ValueError("Declare effort only on reasoning probes")
        return self


class Config(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    study: Literal["language.v1"]
    seed: int = Field(ge=0, le=2**52)
    train: competition.Block
    validation: competition.Block
    test: competition.Block
    probes: list[Probe] = Field(min_length=1, max_length=16)
    calls: int = Field(ge=1, le=8)
    token_stop: int = Field(ge=1, le=48000)
    timeout: int = Field(ge=1, le=120)

    @model_validator(mode="after")
    def valid(self) -> Self:
        t, v, e = [set(b.seeds) for b in (self.train, self.validation, self.test)]
        if (len({p.name for p in self.probes}) != len(self.probes)
                or t & v or v & e or e & t or len(v) > 96 or len(e) > 192 or not 32 <= len(t) <= 640):
            raise ValueError("Require distinct probes and bounded, disjoint map splits")
        return self


def questionnaire(cfg, guide, probe):
    questions = cognition.battery(cfg.seed, memory=probe.memory) + guide.tasks
    return guidance.rotated(questions) if probe.rotate else questions


def identity(cases, probe):
    return artifacts.digest([probe.model_dump(), providers.instruction(probe.style),
                             cognition.public_batch(cases), cognition.schema(cases)])


def evaluate(cfg, guide, model, replies, stream):
    """Replay choices without a provider. Labels never flow into the Q-values."""
    arms = {k: guidance.strategy(k, model) for k in guidance.STRATEGIES}
    diagnostics = {}
    ideal = learning.Imitation()
    for f in guide.frames:
        ideal.teach(learning.Demonstration(racing.key(f), f.legal, racing.bid(f), "rule"))
    arms["teacher"] = guidance.distilled("teacher", ideal, model)
    for probe in cfg.probes:
        cases = questionnaire(cfg, guide, probe)
        row = replies[probe.name]
        if row["identity"] != identity(cases, probe):
            raise ValueError("Input, option order or probe changed since recording")
        reply = providers.Reply(**row["reply"])
        if reply.status != "completed":
            if reply.choices:
                raise ValueError("Failed probe cannot provide training labels")
            diagnostics[probe.name] = {"status": reply.status, "reason": reply.failure}
            continue
        if type(reply.tools) is not int or reply.tools:
            raise ValueError("Only tool-free decisions are comparable")
        grade = cognition.grade(cases, reply.choices)
        selected, labels = guide.decode(cases, reply.choices)
        groups = [grade["groups"][g] for g in cognition.ABILITIES]
        d = "distill_" + probe.name
        arms[d] = guidance.distilled(d, labels, model)
        grade.update({
            "status": reply.status, "selected": {**selected, "distill": d},
            "correct": sum(g["correct"] for g in groups), "total": sum(g["total"] for g in groups),
            "missing": sum(g["missing_evidence"] for g in groups),
            "letters": dict(Counter(reply.choices.values())), "seconds": reply.seconds,
            "usage": reply.usage, "cost_usd": None,
        })
        diagnostics[probe.name] = grade

    rows = {}
    for name, arm in arms.items():
        rows[name] = [competition.match(s, side, "normal", arm, "bid")
                      for s in cfg.test.seeds for side in (0, 1)]
        for r in rows[name]:
            stream.write(artifacts.canonical(r) + "\n")
    results, scores = competition.summarize(rows)
    for name in results:
        results[name]["difference_vs_q"] = stats.paired(scores[name], scores["option_q"])
        if name.startswith("distill_") or name == "teacher":
            # In these arms only upper-level teacher lookups contribute to the counters.
            results[name]["teacher_coverage"] = results[name].pop("learned_coverage")
    return stats.rounded({"study": cfg.study, "train_sha256": artifacts.digest(model.export()),
                          "validation": guide.validation, "probes": diagnostics, "races": results})


async def collect(cfg, run, questions, *, allow_remote=False, local=None, replay=None):
    """Record letter choices or load verified records for offline regrading."""
    if replay is not None and (allow_remote or local is not None):
        raise ValueError("Replay is entirely offline")
    previous = None
    if replay is not None:
        previous = artifacts.verify(replay)
        if (previous["config_sha256"] != run.config
                or not {"answers.json", "sources.json"} <= previous["files_sha256"].keys()):
            raise ValueError("Replay the original configuration")
        replies = artifacts.read_json(replay / "answers.json")
        environment = artifacts.read_json(replay / "sources.json")
    else:
        active = allow_remote and any(not p.local for p in cfg.probes)
        remote = await providers.discover() if active else {}
        budget = providers.Budget(cfg.calls, cfg.token_stop, cfg.timeout)
        environment = {"listed": {p.model: remote.get(p.model) for p in cfg.probes if active and not p.local}}
        if active:
            environment["codex_sdk"] = version("openai-codex")
        models = {p.model: providers.SNAPSHOTS[p.model].REVISION for p in cfg.probes if p.local}
        pool = providers.LocalModels(local, models) if models and local is not None else None
        if pool:
            environment.update(local=next(iter(models.values())) if len(models) == 1 else models,
                               torch=version("torch"), transformers=version("transformers"))
        replies = {}
        for p in cfg.probes:
            tasks = questions(p)
            reply = providers.Reply("disabled", 0.)
            if p.local and pool:
                reply = pool.select(p.model).answer(tasks, p.style, cycle=p.cycle)
            elif not p.local and active:
                reply = await budget.ask(remote, p.model, p.effort, tasks, p.style)
            replies[p.name] = {"identity": identity(tasks, p), "reply": asdict(reply)}
            artifacts.save(run.path / ("record-" + p.name + ".json"), replies[p.name])
            print(p.name, reply.status, reply.failure or "", reply.usage.get("total_tokens"),
                  f"{reply.seconds:.2f}s", flush=True)
        environment["remote"] = asdict(budget)
    artifacts.save(run.path / "sources.json", environment)
    artifacts.save(run.path / "answers.json", replies)
    return replies, previous


async def execute(config, output, *, allow_remote=False, local=None, replay=None):
    cfg = Config.model_validate(config)
    if replay is not None and (allow_remote or local is not None):
        raise ValueError("Replay is entirely offline")
    run = artifacts.Run(output, cfg.model_dump())
    _, _, model, counts = racing.learn_offline(cfg.train.seeds)
    guide = guidance.Guide.create(cfg, model)
    replies, previous = await collect(cfg, run, lambda p: questionnaire(cfg, guide, p),
                                      allow_remote=allow_remote, local=local, replay=replay)
    with run.records("matches.jsonl") as stream:
        report = evaluate(cfg, guide, model, replies, stream)
    report.update({"config_sha256": run.config, "training": counts})
    if replay is not None:
        expected = previous.get("omitted_sha256", {}) | previous["files_sha256"]
        if (artifacts.read_json(replay / "report.json") != report
                or artifacts.checksum(run.path / "matches.jsonl") != expected["matches.jsonl"]):
            raise ValueError("Replayed scores or matches differ from the initial results")
    run.finish(report, [sys.modules[__name__], guidance, providers, qwen, smol, cognition, racing,
                        learning, relay, stats, artifacts, competition, adapter])
    return report
