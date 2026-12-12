"""Time and check local reuse of an instruction that contains no player data."""
from __future__ import annotations

import argparse
import asyncio
from importlib.metadata import version
from pathlib import Path
import sys

from actor_autonomy import inference
from actor_research import artifacts, cognition, live, prefix, providers, qwen, smol, stats, strategy
from actor_vigil import counsel
import vigil_local

FLAGS = ("10000000", "00111001", "11000110", "01100011")
SEED = 3371
ORDER = (0, 1, 1, 0, 1, 0, 0, 1) * 2
METHODS = ("original", "public")
LIMIT = .9
REFERENCE = Path(__file__).resolve().parents[1] / "docs/research/results/counsel-v1"


def cases():
    artifacts.verify(REFERENCE)
    config = strategy.Config.model_validate(artifacts.read_json(REFERENCE / "config.json"))
    probe = next(p for p in config.probes if p.name == "qwen")
    battery = list(strategy.questionnaire(config.seed, probe))
    for flags in FLAGS:
        facts = {k: c == "1" for k, c in zip(vigil_local.FLAGS, flags, strict=True)}
        for task, scene in counsel.SITUATIONS.items():
            cue = inference.Cue(task, scene.actions, facts)
            battery.append(live.question(cue, SEED))
    return battery


def config(device, torch, transformers, repository=qwen.REPO, style="evidence"):
    if device not in ("cpu", "mps") or repository not in providers.SNAPSHOTS or style not in providers.SYSTEM:
        raise ValueError("Unknown local comparison")
    # Keep the original Qwen evidence protocol byte-for-byte replayable.
    fields = {} if (repository, style) == (qwen.REPO, "evidence") else dict(repository=repository, style=style)
    return dict(study="vigil.local.prefix.v1", order=list(ORDER), device=device,
                revision=providers.SNAPSHOTS[repository].REVISION, torch=torch, transformers=transformers,
                flags=list(FLAGS), seed=SEED, deadline=LIMIT, threads=2,
                instruction=providers.instruction(style), **fields,
                prompts=artifacts.digest([c.present() for c in cases()]))


def label(scores):
    return cognition.LETTERS[max(range(len(scores)), key=scores.__getitem__)]


def compare(engines, style="evidence"):
    result = []
    questions = cases()
    # Alternate the order, then re-ask a subset after intervening turns.
    for i, case in enumerate(questions):
        scored = {}
        for name in METHODS[::1 if i % 2 == 0 else -1]:
            scored[name] = engines[name].logits(case, style)
        a, n = scored["original"]
        b, other = scored["public"]
        if n != other:
            raise ValueError("Different prompt lengths")
        best = sorted(a, reverse=True)
        result.append(dict(original=label(a), public=label(b), tokens=n,
                           max_delta=max(abs(x - y) for x, y in zip(a, b, strict=True)),
                           margin=best[0] - best[1]))
    for i in reversed(range(len(questions) - len(counsel.SITUATIONS), len(questions))):
        repeated, n = engines["public"].logits(questions[i], style)
        result[i]["repeat"] = label(repeated)
    return result


def order():
    for cycle in (False, True):
        for i, first in enumerate(ORDER):
            for index in (first, 1-first):
                yield METHODS[index], cycle, i % 4


async def measure(path, device, repository, style):
    engine = providers.LocalChoice(path, device=device, repository=repository)
    engines = dict(original=engine, public=prefix.Reuse(engine))
    cold = {}
    for name in METHODS:
        cold[name] = await vigil_local.group(engines[name], cycle=False, style=style)
    rows = []
    for name, cycle, rotation in order():
        burst = await vigil_local.group(engines[name], cycle=cycle, order=rotation, style=style)
        rows.append(dict(method=name, cycle=cycle, rotation=rotation, **burst))
        if len(rows) % 8 == 0:
            print("Timed", len(rows), "groups", flush=True)
    return stats.rounded(dict(cold=cold, rows=rows, checks=compare(engines, style)))


def timing(groups):
    positions = [g["response"] for g in groups]
    values = [x for group in positions for x in group]
    return dict(p50=stats.quantile(values, .5), p95=stats.quantile(values, .95),
                on_time=sum(x <= LIMIT for x in values), total=len(values),
                by_position=[sum(times[i] <= LIMIT for times in positions) for i in range(4)],
                tokens=sum(g["usage"]["input_tokens"] for g in groups),
                reused=sum(g["usage"]["cached_input_tokens"] for g in groups))


def check_group(row, expect_cache):
    counts = row["usage"]
    if (len(row["response"]) != 4 or any(not 0 < t <= row["elapsed"] <= 240 for t in row["response"])
            or set(row["answers"]) != set(vigil_local.CASES)
            or any(v not in vigil_local.cue(k).options for k, v in row["answers"].items())
            or counts["total_tokens"] != counts["input_tokens"] or counts["output_tokens"]
            or counts["scheduled"] != 4 or counts["computed"] != 4 or counts["peak"] != 4
            or not 0 <= counts["cached_input_tokens"] < counts["input_tokens"] <= 24576
            or bool(counts["cached_input_tokens"]) != expect_cache):
        raise ValueError("Inconsistent burst")


def summarize(data):
    rows = data["rows"]
    if [(r["method"], r["cycle"], r["rotation"]) for r in rows] != list(order()):
        raise ValueError("Expected matched ordering")
    results = {}
    for row in rows:
        check_group(row, row["method"] == "public")
    for name in METHODS:
        check_group(data["cold"][name], name == "public")
    for cycle, mode in ((False, "direct"), (True, "cycle")):
        groups = {m: [r for r in rows if r["method"] == m and r["cycle"] == cycle] for m in METHODS}
        result = {m: timing(g) for m, g in groups.items()}
        equal = 0
        for a, b in zip(*groups.values(), strict=True):
            if a["usage"]["input_tokens"] != b["usage"]["input_tokens"]:
                raise ValueError("Different input budgets")
            equal += sum(a["answers"][k] == b["answers"][k] for k in vigil_local.CASES)
        results[mode] = dict(same=equal, **result)
    checks = data["checks"]
    for i, (case, row) in enumerate(zip(cases(), checks, strict=True)):
        letters = tuple(cognition.LETTERS[:len(case.options)])
        if (any(row[m] not in letters for m in METHODS) or not 1 <= row["tokens"] <= 1024
                or not 0 <= row["max_delta"] < 1e6 or not 0 <= row["margin"] < 1e6
                or ("repeat" in row) != (i >= len(checks) - len(counsel.SITUATIONS))
                or "repeat" in row and row["repeat"] not in letters):
            raise ValueError("Invalid equivalence check")
    changed = [i for i, r in enumerate(checks) if r["original"] != r["public"]]
    repeat = [i for i, r in enumerate(checks) if r["public"] != r.get("repeat", r["public"])]
    # Confidence in a faster queue alone cannot compensate for a changed action.
    compatible = not changed and not repeat and all(v["same"] == v["original"]["total"] for v in results.values())
    useful = any(v["public"]["on_time"] > v["original"]["on_time"] for v in results.values())
    no_losses = all(v["public"]["on_time"] >= v["original"]["on_time"] for v in results.values())
    return stats.rounded(dict(bursts=results, checked=len(checks), changed=changed, repeated=len(counsel.SITUATIONS),
                              unstable=repeat, max_delta=max(r["max_delta"] for r in checks),
                              compatible=compatible, candidate=compatible and useful and no_losses))


async def execute(output, *, local=None, device=None, replay=None, repository=None, style=None):
    if replay is not None:
        manifest = artifacts.verify(replay)
        plan = artifacts.read_json(replay / "config.json")
        if (local or device or repository or style or "rows.json" not in manifest["files_sha256"]
                or plan != config(plan["device"], plan["torch"], plan["transformers"],
                                  plan.get("repository", qwen.REPO), plan.get("style", "evidence"))):
            raise ValueError("Different prefix experiment")
    elif local and device in ("cpu", "mps"):
        repository, style = repository or qwen.REPO, style or "evidence"
        plan = config(device, version("torch"), version("transformers"), repository, style)
    else:
        raise ValueError("Choose replay or a device and verified weights")
    run = artifacts.Run(output, plan)
    samples = artifacts.read_json(replay / "rows.json") if replay else await measure(local, device, repository, style)
    report = dict(config_sha256=run.config, **summarize(samples))
    if replay and report != artifacts.read_json(replay / "report.json"):
        raise ValueError("Changed delivery or model equivalence")
    artifacts.save(output / "rows.json", samples)
    run.finish(report, [sys.modules[__name__], vigil_local, prefix, providers, qwen, smol, strategy,
                        inference, live, counsel, artifacts, cognition, stats])
    artifacts.verify(output)
    print(report["compatible"], report["candidate"], len(report["changed"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--local", type=Path)
    mode.add_argument("--replay", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", choices=("cpu", "mps"))
    parser.add_argument("--repository", choices=tuple(providers.SNAPSHOTS))
    parser.add_argument("--style", choices=tuple(providers.SYSTEM))
    asyncio.run(execute(**vars(parser.parse_args())))
