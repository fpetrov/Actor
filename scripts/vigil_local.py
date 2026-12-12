"""Measure cold and warm single-worker backlogs and check CPU/Metal label drift offline."""
from __future__ import annotations

import argparse
import asyncio
from importlib.metadata import version
from pathlib import Path
import sys
import time

from actor_autonomy import inference
from actor_research import artifacts, cognition, live, providers, qwen, stats, strategy
from actor_vigil import counsel

CASES = ("supplies", "watch", "scout", "kit")
FLAGS = ("field", "marked", "work", "aid", "partners", "sight", "suspicion", "conflict")


def cue(key):
    return inference.Cue(key, counsel.SITUATIONS[key].actions, {k: k == "field" for k in FLAGS})


async def group(engine, *, cycle, order=0, style="evidence"):
    worker = live.LocalWorker(engine, cycle=cycle, calls=4, capacity=4, style=style)
    tasks = CASES[order:] + CASES[:order]
    before = time.perf_counter()
    try:
        result = await asyncio.gather(*(worker(cue(k)) for k in tasks))
    finally:
        await worker.close()
    if worker.profile["computed"] != len(tasks) or len(worker.times) != len(tasks):
        raise RuntimeError("Unaccounted local forwards")
    return {"elapsed": time.perf_counter() - before, "response": worker.times,
            "answers": dict(zip(tasks, result, strict=True)), "usage": dict(worker.profile)}


async def profile(path, device, records, output):
    original = artifacts.verify(records)
    cfg = strategy.Config.model_validate(artifacts.read_json(records / "config.json"))
    probe = next(p for p in cfg.probes if p.name == "qwen")
    if not probe.local or probe.cycle or probe.rotate:
        raise ValueError("Use the direct Qwen control")
    reference = strategy.load(records, "qwen")
    raw = artifacts.read_json(records / "answers.json")[probe.name]["reply"]
    run = artifacts.Run(output, {
        "study": "vigil.local.v1", "device": device, "precision": "fp16" if device == "mps" else "fp32",
        "threads": 2, "turns": 4, "deadline": .90, "revision": qwen.REVISION,
        "strategy": original["config_sha256"], "answers": original["files_sha256"]["answers.json"],
        "torch": version("torch"), "transformers": version("transformers")})
    start = time.perf_counter()
    engine = providers.LocalChoice(path, device=device)
    report = {"load": time.perf_counter() - start, "cold": await group(engine, cycle=False)}
    for cycle in (False, True):
        runs = [await group(engine, cycle=cycle, order=i) for i in range(4)]
        response = [t for r in runs for t in r["response"]]
        report["cycle" if cycle else "direct"] = dict(
            p50=stats.quantile(response, .50), p95=stats.quantile(response, .95),
            before_deadline=sum(v <= .9 for v in response), total=len(response), runs=runs,
            consistent=all(r["answers"] == runs[0]["answers"] for r in runs))
    cases = strategy.questionnaire(cfg.seed, probe)
    reply = await asyncio.to_thread(engine.answer, cases, probe.style)
    score = cognition.grade(cases, reply.choices)
    labels = {c.pair: strategy.decode(c, reply.choices[k]) for k, c in
              zip(cognition.public_batch(cases), cases, strict=True) if c.group == "choice"}
    report["diagnostics"] = dict(grade=score["groups"], seconds=reply.seconds,
        same_total=sum(v == raw["choices"][k] for k, v in reply.choices.items()),
        same_strategies=sum(reference[k] == v for k, v in labels.items()), usage=reply.usage)
    if device == "mps":
        report["metal_bytes_at_end"] = engine.torch.mps.current_allocated_memory()
    report["config_sha256"] = run.config
    run.finish(stats.rounded(report), [sys.modules[__name__], live, providers, strategy, inference, counsel,
                                       artifacts, stats, qwen, cognition])
    artifacts.verify(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", required=True, type=Path)
    parser.add_argument("--decisions", required=True, type=Path)
    parser.add_argument("--device", choices=("cpu", "mps"), default="cpu")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    asyncio.run(profile(args.local, args.device, args.decisions, args.output))
