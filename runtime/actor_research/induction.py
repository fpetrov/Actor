"""Discover and retest delivery procedures by running ordinary Actor operations."""
from __future__ import annotations

from statistics import fmean
import sys
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

from actor_autonomy import Check, Invoke, JobQueue, Operation, jobs, library, port, recipes
from . import artifacts, competition, racing, relay, stats


class Config(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    study: Literal["relay.skills.v1"]
    demonstration: competition.Block
    validation: competition.Block
    test: competition.Block

    @model_validator(mode="after")
    def valid(self) -> Self:
        used = set()
        for block in (self.demonstration, self.validation, self.test):
            if not 12 <= block.count <= 512 or used.intersection(block.seeds):
                raise ValueError("Use distinct, bounded blocks of 12–512 maps")
            used.update(block.seeds)
        return self


def vocabulary(good):
    if good not in relay.GOODS:
        raise ValueError("Unknown delivery target")
    return library.Vocabulary(
        game=relay.VERSION, name="supply." + good,
        actions=tuple(Invoke(name=op) for op in ("take." + good, *relay.PATHS, "collect", "deliver")),
        prerequisite=(Check(fact="stage", value="home"), Check(fact="delivered", value=0),
                      Check(fact="need." + good, test="ge", value=1)),
        goal=(Check(fact="delivered", test="ge", value=1),),
        stages=tuple(Check(fact="stage", value=s) for s in ("outbound", "inbound", "store", "gate")),
        features=tuple(Check(fact="storm", value=c) for c in (True, False)))


def fresh(seed, condition="normal"):
    return relay.RelayPort(relay.Relay(relay.Map(seed, forecast=condition), coordination=(True, True)), 0,
                           {1: racing.bid, 2: racing.weather, 3: racing.weather})


async def demonstrate(good, teacher, seed):
    trace = library.Recorder(fresh(seed))
    for n in range(5):
        state = trace.read()
        op = "take." + good if not n else teacher(state)
        ack = await trace.dispatch(Operation(op), state, lambda _: None)
        if not ack.confirmed:
            break
    return str(seed), trace.moves


async def execute(config, output):
    cfg = Config.model_validate(config)
    run = artifacts.Run(output, cfg.model_dump())
    path = run.path / "library.sqlite"
    db = library.Library(path)
    report = {"study": cfg.study, "config_sha256": run.config, "skills": {}}
    with (run.path / "reuse.jsonl").open("x") as log:
        for good in relay.GOODS:
            spec = vocabulary(good)
            versions = {}
            tested = {}
            for teacher in (racing.greedy, racing.weather):
                examples = [await demonstrate(good, teacher, s) for s in cfg.demonstration.seeds]
                learned = library.induce(spec, examples)
                trials = [await library.trial(spec, learned, str(s), fresh(s)) for s in cfg.validation.seeds]
                key = db.promote(spec, learned, trials)
                versions[key] = teacher.__name__
                tested[teacher.__name__] = {
                    "version": key, "successful": sum(t.success for t in trials), "total": len(trials),
                    "steps": len(learned.recipe(spec).steps),
                    "mean_ticks_success": fmean(t.ticks for t in trials if t.success)}
            del examples
            # Another instance reloads the learned programs. No demonstrations,
            # teacher or direct policy calls are supplied to this courier.
            other = library.Library(path)
            selected = other.find(spec, fresh(cfg.test.start))[0].version
            reuse = {}
            for condition in ("normal", "reversed", "calm"):
                rows = []
                for seed in cfg.test.seeds:
                    for candidate in other.find(spec, fresh(seed, condition)):
                        env = fresh(seed, condition)
                        async with JobQueue(env) as queue:
                            outcome = await queue.submit(candidate.recipe).wait()
                        row = {"seed": seed, "condition": condition, "good": good,
                               "source": versions[candidate.version], "selected": candidate.version == selected,
                               "completed": outcome.reason == "goal_confirmed", "calls": outcome.calls,
                               "ticks": env.read().sequence}
                        log.write(artifacts.canonical(row) + "\n")
                        rows.append(row)
                reuse[condition] = {}
                for source in versions.values():
                    subset = [r for r in rows if r["source"] == source]
                    reuse[condition][source] = {
                        "trials": len(subset), "successful": sum(r["completed"] for r in subset),
                        "mean_calls": fmean(r["calls"] for r in subset),
                        "mean_ticks": fmean(r["ticks"] for r in subset)}
            report["skills"][good] = {"validation": tested, "selected": versions[selected], "reuse": reuse}
    report = stats.rounded(report)
    run.finish(report, [sys.modules[__name__], library, port, recipes, jobs, racing, relay,
                        competition, artifacts, stats])
    return report
