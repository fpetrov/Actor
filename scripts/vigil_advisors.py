"""Compare cold startup and local choices on a thread and an isolated interpreter."""
from __future__ import annotations

import argparse
import asyncio
from importlib.metadata import version
import json
import math
from pathlib import Path
from statistics import median
import subprocess
import sys
import time

from actor_research import artifacts, live, providers, qwen, strategy
from actor_vigil import counsel, local_advisor, local_worker as wire

# The same six legal inputs are used in each fresh process. No game traces.
INPUTS = (b"supplies 10000000\n", b"cover_job 11000000\n", b"question 10111000\n",
          b"witness 00111110\n", b"challenge 00101000\n", b"caught 01101001\n")
ORDER = ("thread", "worker", "worker", "thread", "worker", "thread", "thread", "worker")
PULSE = .010


def stats(ms):
    return {"samples": len(ms), "median_ms": round(median(ms), 3),
            "p95_ms": round(sorted(ms)[math.ceil(.95 * len(ms))-1], 3),
            "maximum_ms": round(max(ms), 3), "above_50ms": sum(x > 50 for x in ms)}


async def timed(work):
    """Include both edges so a blocked event loop cannot omit the largest gap."""
    start = time.monotonic()
    beats = [start]
    async def pulse():
        while True:
            await asyncio.sleep(PULSE)
            beats.append(time.monotonic())
    tick = asyncio.create_task(pulse())
    try:
        await asyncio.sleep(0)
        result = await work()
        stop = time.monotonic()
    finally:
        tick.cancel()
        await asyncio.gather(tick, return_exceptions=True)
    gaps = [1000 * (b-a) for a, b in zip(beats, beats[1:] + [stop], strict=True)]
    return result, {"duration_ms": round((stop-start)*1000, 3), "gaps": stats(gaps)}


def load(path):
    import torch
    return providers.LocalChoice(path, threads=2, device="mps" if torch.backends.mps.is_available() else "cpu")


async def run(mode, path):
    advisor, engine = local_advisor.LocalAdvisor(path), None
    async def start():
        nonlocal engine
        if mode == "thread":
            engine = await asyncio.to_thread(load, path)
            return engine.device
        advisor.prepare(6 * wire.MAX_INPUT)
        await advisor._boot
        if not advisor.ready:
            raise RuntimeError("Isolated local model did not become ready")
        return advisor.device

    latencies, answers = [], []
    async def select():
        for line in INPUTS:
            cue = wire.parse(line)
            before = time.monotonic()
            if mode == "thread":
                action, tokens = wire.response(cue, await asyncio.to_thread(wire.score, engine, line))
            else:
                previous = advisor.usage()
                action = await advisor.ask(cue)
                tokens = advisor.usage().total_tokens - previous.total_tokens
            latencies.append(round(1000 * (time.monotonic() - before), 3))
            if action not in cue.options or not 1 <= tokens <= wire.MAX_INPUT:
                raise ValueError("Unscored cue")
            answers.append([action, tokens])
    try:
        device, startup = await timed(start)
        _, choices = await timed(select)
    finally:
        await advisor.close()
    if mode == "worker" and (advisor._child.returncode is None or advisor.usage().failures
                             or advisor.usage().requested != len(INPUTS)):
        raise RuntimeError("Isolated child or accounting is incomplete")
    return dict(mode=mode, device=device, answers=answers, latency_ms=latencies, startup=startup, choices=choices)


def summary(samples):
    if (tuple(item["mode"] for item in samples) != ORDER or len({s["device"] for s in samples}) != 1
            or any(len(s["latency_ms"]) != len(INPUTS) or len(s["answers"]) != len(INPUTS) for s in samples)):
        raise ValueError("Incomplete comparison")
    for sample in samples:
        for line, (action, tokens) in zip(INPUTS, sample["answers"], strict=True):
            if (action not in wire.parse(line).options or type(tokens) is not int
                    or not 1 <= tokens <= wire.MAX_INPUT):
                raise ValueError("Invalid choice or token count")
    result = {"device": samples[0]["device"]}
    for name in ("thread", "worker"):
        rows = [s for s in samples if s["mode"] == name]
        times = [x for r in rows for x in r["latency_ms"]]
        result[name] = {
            "startup": stats([r["startup"]["duration_ms"] for r in rows]),
            "startup_longest_gaps": stats([r["startup"]["gaps"]["maximum_ms"] for r in rows]),
            "inference_longest_gaps": stats([r["choices"]["gaps"]["maximum_ms"] for r in rows]),
            "latency": stats(times), "under_900ms": sum(x < 900 for x in times),
            "input_tokens": sum(n for s in rows for _, n in s["answers"])}
    result["paired"] = len(samples) // 2 * len(INPUTS)
    result["equal"] = sum(a == b for x, y in zip(samples[::2], samples[1::2], strict=True)
                          for a, b in zip(x["answers"], y["answers"], strict=True))
    return result


def experiment(path, output):
    run = artifacts.Run(output, dict(study="vigil.local.startup.v1", model=qwen.REVISION, order=ORDER,
        situations=[x.decode().strip() for x in INPUTS], seed=3371, pulse_s=PULSE,
        torch=version("torch"), transformers=version("transformers")))
    samples = []
    for mode in ORDER:
        raw = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "--single", mode,
                              "--model", str(path)], env=local_advisor.environment(), check=True,
                             capture_output=True, timeout=90)
        result = json.loads(raw.stdout)
        samples.append(result)
        print(mode, result["device"], result["startup"]["duration_ms"], flush=True)
    run.finish({"config_sha256": run.config, **summary(samples)},
        [sys.modules[__name__], local_advisor, wire, counsel, live, providers, strategy, qwen, artifacts],
        timing=samples)
    artifacts.verify(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--single", choices=("thread", "worker"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.single:
        print(json.dumps(asyncio.run(run(args.single, args.model))))
    elif args.output:
        experiment(local_advisor.folder(args.model), args.output)
    else:
        parser.error("Supply a new --output directory")
