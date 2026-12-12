"""Measure independent single and four-row Qwen letter readouts offline."""
from __future__ import annotations

import argparse
from importlib.metadata import version
import math
from pathlib import Path
from statistics import fmean, median
import sys
import time

from actor_autonomy import inference
from actor_research import artifacts, cognition, live, prefix, projection, providers, qwen, stats, strategy
from actor_vigil import counsel
import vigil_local
import vigil_margin
import vigil_prefix

STYLE = "evidence"
METHODS = ("original", "public", "single", "joint")
WILLIAMS = (0, 1, 3, 2)


def design():
    for block in range(16):
        rotation = block % 4
        tasks = vigil_local.CASES[rotation:] + vigil_local.CASES[:rotation]
        for i in WILLIAMS:
            yield block, METHODS[(i + rotation + block // 4) % 4], tasks


def groups(repeat):
    # One public filler sentinel. Stride 83 changes both neighbours
    # and position for every input in the second traversal.
    for offset in range(0, 328, 4):
        yield tuple((k * 83 + 1) % 328 if repeat else k for k in range(offset, offset + 4))


def guarded(method, device):
    return method in ("single", "joint", "repeat") or method == "public" and device == "mps"


def config(device, torch, transformers):
    if device not in ("cpu", "mps"):
        raise ValueError("Unsupported device")
    return dict(study="vigil.local.projection.v1", device=device, threads=2,
                torch=torch, transformers=transformers, revision=qwen.REVISION, style=STYLE,
                instruction=providers.instruction(STYLE), deadline=vigil_prefix.LIMIT,
                width=projection.WIDTH, rows=projection.ROWS, margin=projection.MARGIN,
                guarded=[k for k in METHODS if guarded(k, device)],
                inputs=artifacts.digest([x.present() for x in vigil_margin.inputs()]),
                schedule=artifacts.digest(list(design())), permutations=artifacts.digest(
                    [list(groups(repeat)) for repeat in (False, True)]))


def offered(tasks):
    return [live.question(vigil_local.cue(name), vigil_prefix.SEED) for name in tasks]


class Trial:
    def __init__(self, engine):
        self.engine = engine
        self.public = prefix.Reuse(engine)
        self.readout = projection.Projection(engine)

    def record(self, method, case, result):
        values, n = result
        row = {"raw": values, "tokens": n}
        if guarded(method, self.engine.device) and projection.needs_recheck(values):
            checked, count = self.readout.guard(case, STYLE, values, n)
            if count != 2 * n:
                raise ValueError("Uncharged repeat")
            row["full"] = checked
        return row

    def one(self, method, case):
        scorer = {"original": self.engine.logits, "public": self.public.logits,
                  "single": self.readout.single}[method]
        return self.record(method, case, scorer(case, STYLE))

    def joint(self, cases):
        return [self.record("joint", c, r) for c, r in zip(cases, self.readout.joint(cases, STYLE), strict=True)]

    def burst(self, method, tasks):
        cases = offered(tasks)
        start = time.perf_counter()
        if method == "joint":
            rows = self.joint(cases)
            releases = [time.perf_counter() - start] * 4
        else:
            rows, releases = [], []
            for case in cases:
                rows.append(self.one(method, case))
                releases.append(time.perf_counter() - start)
        return dict(method=method, tasks=list(tasks), rows=rows, release=releases)

    def audit(self):
        cases = vigil_margin.inputs()
        rows = [{} for _ in cases]
        for i, case in enumerate(cases):
            for name in METHODS[:-1]:
                rows[i][name] = self.one(name, case)
            if i % 40 == 39:
                print("Single", i + 1, flush=True)
        cases.append(cases[0])
        padding = []
        for name in ("joint", "repeat"):
            for indices in groups(name == "repeat"):
                results = self.joint([cases[i] for i in indices])
                for i, measurement in zip(indices, results, strict=True):
                    if i == len(rows):
                        padding.append(measurement)
                    else:
                        rows[i][name] = measurement
            print("Scored", name, flush=True)
        return rows, padding


def measure(path, device):
    trial = Trial(providers.LocalChoice(path, device=device, threads=2))
    header = int(trial.engine.encode(STYLE).shape[1])
    warmups = [trial.burst(method, vigil_local.CASES) for method in METHODS]
    runs = []
    for block, method, tasks in design():
        runs.append(dict(block=block, **trial.burst(method, tasks)))
        if len(runs) % 16 == 0:
            print("Timed", len(runs), flush=True)
    audit, padding = trial.audit()
    return dict(header=header, warmups=warmups, runs=runs, audit=audit, padding=padding)


def vector(values, case):
    if (type(values) is not list or len(values) != len(case.options)
            or any(type(x) not in (int, float) or not math.isfinite(x) for x in values)):
        raise ValueError("Incomplete or non-finite letter scores")
    return values


def check(row, case, method, device):
    raw = vector(row["raw"], case)
    repeat = guarded(method, device) and projection.needs_recheck(raw)
    if (type(row["tokens"]) is not int or not 1 <= row["tokens"] <= projection.WIDTH
            or set(row) != ({"raw", "tokens", "full"} if repeat else {"raw", "tokens"})):
        raise ValueError("Wrong row budget or recheck")
    return vigil_prefix.label(vector(row.get("full", raw), case))


def delta(a, b):
    return max(abs(x - y) for x, y in zip(a["raw"], b["raw"], strict=True))


def account(rows):
    return {"tokens": sum(r["tokens"] * (1 + int("full" in r)) for r in rows),
            "rechecks": sum("full" in r for r in rows)}


def compare(data, device):
    cases = vigil_margin.inputs()
    audit = data["audit"]
    changed = dict.fromkeys((*METHODS, "repeat"), 0)
    raw_changed = changed.copy()
    max_delta = changed.copy()
    switched = guarded_switched = 0
    for case, group in zip(cases, audit, strict=True):
        ref = group["original"]
        if set(group) != changed.keys() or any(part["tokens"] != ref["tokens"] for part in group.values()):
            raise ValueError("Missing projection or mismatched prompt lengths")
        labels = {k: check(row, case, k, device) for k, row in group.items()}
        for k, row in group.items():
            changed[k] += labels[k] != labels["original"]
            raw_changed[k] += vigil_prefix.label(row["raw"]) != labels["original"]
            max_delta[k] = max(max_delta[k], delta(row, ref))
        switched += vigil_prefix.label(group["joint"]["raw"]) != vigil_prefix.label(group["repeat"]["raw"])
        guarded_switched += labels["joint"] != labels["repeat"]
    for k, row in zip(("joint", "repeat"), data["padding"], strict=True):
        if (check(row, cases[0], k, device) != vigil_prefix.label(audit[0][k].get("full", audit[0][k]["raw"]))
                or row["tokens"] != audit[0][k]["tokens"]):
            raise ValueError("Changed filler response")
    costs = {k: account([g[k] for g in audit]) for k in changed}
    for k in ("joint", "repeat"):
        costs[k]["padding"] = sum(projection.WIDTH - g[k]["tokens"] for g in audit)
    costs["filler"] = dict(**account(data["padding"]),
                           padding=sum(projection.WIDTH - r["tokens"] for r in data["padding"]))
    return dict(count=len(cases), raw_changed=raw_changed, changed=changed, max_delta=max_delta,
                neighbour_delta=max(delta(g["joint"], g["repeat"]) for g in audit),
                neighbour_raw_swaps=switched, neighbour_swaps=guarded_switched, costs=costs)


def inspect(group, tasks, method, device, reference):
    times = group["release"]
    if (group["method"] != method or group["tasks"] != list(tasks) or len(times) != 4
            or any(type(t) not in (int, float) or not 0 < t <= 240 for t in times)
            or times != sorted(times) or method == "joint" and len(set(times)) != 1):
        raise ValueError("Inconsistent release times or scheduling order")
    changed = 0
    for case, row in zip(offered(tasks), group["rows"], strict=True):
        letter = check(row, case, method, device)
        if row["tokens"] != reference[case]["tokens"]:
            raise ValueError("Mismatched timed prompt")
        changed += letter != vigil_prefix.label(reference[case]["raw"])
    return changed


def summary(data, device):
    audit = compare(data, device)
    reference = {c: d["original"] for c, d in zip(vigil_margin.inputs(), data["audit"], strict=True)}
    header = data["header"]
    if type(header) is not int or not 0 < header < min(r["tokens"] for r in reference.values()):
        raise ValueError("Unexpected header length")
    changes = {name: inspect(group, vigil_local.CASES, name, device, reference)
               for name, group in zip(METHODS, data["warmups"], strict=True)}
    series = {name: {} for name in METHODS}
    for (block, method, tasks), group in zip(design(), data["runs"], strict=True):
        if type(group["block"]) is not int or group["block"] != block:
            raise ValueError("Changed time block")
        changes[method] += inspect(group, tasks, method, device, reference)
        series[method][block] = group
    results = {}
    last = {}
    first = {}
    for method, runs in series.items():
        last[method] = {k: r["release"][-1] for k, r in runs.items()}
        first[method] = {k: r["release"][0] for k, r in runs.items()}
        releases = [t for r in runs.values() for t in r["release"]]
        rows = [row for r in runs.values() for row in r["rows"]]
        same = not changes[method] and not audit["changed"][method]
        if method == "joint":
            same = same and not (audit["changed"]["repeat"] or audit["neighbour_swaps"]
                                 or audit["neighbour_raw_swaps"])
        results[method] = dict(
            **account(rows), cached=header * len(rows) if method == "public" else 0,
            padding=sum(projection.WIDTH - r["tokens"] for r in rows) if method == "joint" else 0,
            first_s=median(first[method].values()), last_s=median(last[method].values()),
            median_s=median(releases), p95_s=stats.quantile(releases, .95),
            on_time=sum(t <= vigil_prefix.LIMIT for t in releases), total=len(releases),
            by_position=[sum(r["release"][j] <= vigil_prefix.LIMIT for r in runs.values()) for j in range(4)],
            timed_changes=changes[method], compatible=same)
    eligible = [k for k in METHODS[:2] if results[k]["compatible"]]
    if not eligible:
        raise ValueError("Unstable serial reference")
    ref = min(eligible, key=lambda k: fmean(last[k].values()))
    for k in METHODS[2:]:
        record = results[k]
        record["first_delta_s"] = stats.paired(first[k], first[ref])
        record["last_delta_s"] = stats.paired(last[k], last[ref])
        record["candidate"] = (record["compatible"] and record["on_time"] >= results[ref]["on_time"]
                               and record["last_delta_s"]["ci95"][1] < 0)
    return stats.rounded(dict(challenge=audit, control=ref, methods=results))


def execute(output, *, local=None, device=None, replay=None):
    if replay is not None:
        if local is not None or device is not None:
            raise ValueError("Replay requires only the saved responses")
        artifacts.verify(replay)
        plan = artifacts.read_json(replay / "config.json")
        device = plan["device"]
        if plan != config(device, plan["torch"], plan["transformers"]):
            raise ValueError("Changed projection inputs")
    else:
        if local is None:
            raise ValueError("Local weights required")
        plan = config(device, version("torch"), version("transformers"))
    run = artifacts.Run(output, plan)
    data = artifacts.read_json(replay / "rows.json", 4_000_000) if replay else measure(local, device)
    report = dict(config_sha256=run.config, **summary(data, device))
    if replay and report != artifacts.read_json(replay / "report.json"):
        raise ValueError("Projection report changed")
    artifacts.save(output / "rows.json", data)
    run.finish(report, [sys.modules[__name__], vigil_prefix, vigil_margin, vigil_local, prefix, projection,
                        inference, providers, qwen, strategy, live, counsel, artifacts, cognition, stats])
    artifacts.verify(output)
    print("Control", report["control"], "candidates", [k for k in METHODS[2:] if report["methods"][k]["candidate"]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--local", type=Path)
    mode.add_argument("--replay", type=Path)
    parser.add_argument("--device", choices=("cpu", "mps"))
    parser.add_argument("--output", type=Path, required=True)
    execute(**vars(parser.parse_args()))
