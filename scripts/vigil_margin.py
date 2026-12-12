"""Second Metal test. Rerun ambiguous labels in full and count both passes."""
from __future__ import annotations

import argparse
import asyncio
from importlib.metadata import version
from pathlib import Path
import sys

from actor_autonomy.inference import Cue
from actor_research import artifacts, cognition, live, prefix, providers, qwen, stats, strategy
from actor_vigil import counsel
import vigil_local
import vigil_prefix as design


EXTRA = ("10011011", "00011010", "11111001", "01000101")
MARGIN = .25


class Recheck(prefix.Reuse):
    def __init__(self, base):
        super().__init__(base)
        self.rechecks = 0

    def evaluate(self, case, style, cycle):
        values, n = super().evaluate(case, style, cycle)
        ordered = sorted(values, reverse=True)
        if ordered[0] - ordered[1] > MARGIN:
            return values, n
        # For averaging, repeat all rotations when the mean is ambiguous.
        # The first pass has already been metered by Reuse.
        scores, repeated = self.engine.evaluate(case, style, cycle)
        if repeated != n:
            raise ValueError("Mismatched full calculation")
        self.rechecks += 1
        return scores, n + repeated


def inputs():
    first = design.cases()
    extra = [live.question(Cue(name, scene.actions,
             {k: x == "1" for k, x in zip(vigil_local.FLAGS, bits, strict=True)}), design.SEED)
             for bits in EXTRA for name, scene in counsel.SITUATIONS.items()]
    if len(first) != 187 or len(extra) != 140 or set(first).intersection(extra) or len(set(extra)) != len(extra):
        raise ValueError("Overlapping or changed challenge prompts")
    return first + extra


async def measure(local):
    base = providers.LocalChoice(local, device="mps")
    guard = Recheck(base)
    pair = {"original": base, "public": guard}
    cold = {name: await vigil_local.group(engine, cycle=False) for name, engine in pair.items()}
    rows = []
    for name, cycle, rotation in design.order():
        prior = guard.rechecks
        group = await vigil_local.group(pair[name], cycle=cycle, order=rotation)
        rows.append(dict(method=name, cycle=cycle, rotation=rotation, rechecks=guard.rechecks - prior, **group))
        if len(rows) % 8 == 0:
            print("Timed", len(rows), flush=True)
    checks = []
    for i, case in enumerate(inputs()):
        prior = guard.rechecks
        values = {k: pair[k].evaluate(case, "evidence", False) for k in design.METHODS[::1 if i % 2 else -1]}
        a, tokens = values["original"]
        b, used = values["public"]
        checks.append(dict(original=design.label(a), guarded=design.label(b), input=tokens, charged=used,
                           rechecks=guard.rechecks-prior))
    for i, case in reversed(list(enumerate(inputs()))[-35:]):
        repeated, _ = guard.evaluate(case, "evidence", False)
        checks[i]["repeat"] = design.label(repeated)
    return stats.rounded(dict(rows=rows, checks=checks, cold=cold))


def summary(data):
    checks, rows = data["checks"], data["rows"]
    if [(r["method"], r["cycle"], r["rotation"]) for r in rows] != list(design.order()):
        raise ValueError("Mismatched burst order")
    for row in rows:
        design.check_group(row, row["method"] == "public")
    for method in design.METHODS:
        design.check_group(data["cold"][method], method == "public")
    for i, (case, check) in enumerate(zip(inputs(), checks, strict=True)):
        letters = tuple(cognition.LETTERS[:len(case.options)])
        if (check["original"] not in letters or check["guarded"] not in letters
                or type(check["rechecks"]) is not int or check["rechecks"] not in (0, 1)
                or not 1 <= check["input"] <= 1024 or check["charged"] != check["input"] * (1 + check["rechecks"])
                or ("repeat" in check) != (i >= len(checks) - 35)
                or "repeat" in check and check["repeat"] not in letters):
            raise ValueError("Unaccounted verification pass")
    changed = [i for i, r in enumerate(checks) if r["guarded"] != r["original"]]
    repeated = [i for i, r in enumerate(checks) if r.get("repeat", r["guarded"]) != r["guarded"]]
    results = {}
    for cycle, mode in ((False, "direct"), (True, "cycle")):
        standard, guarded = ([r for r in rows if r["cycle"] == cycle and r["method"] == m]
                             for m in design.METHODS)
        same = rechecks = 0
        for a, b in zip(standard, guarded, strict=True):
            x, y = (r["usage"]["input_tokens"] for r in (a, b))
            if (a["rechecks"] or type(b["rechecks"]) is not int or not 0 <= b["rechecks"] <= 4
                    or not x <= y <= 2*x or (x == y) != (b["rechecks"] == 0)):
                raise ValueError("Incorrect burst cost")
            same += sum(a["answers"][k] == b["answers"][k] for k in vigil_local.CASES)
            rechecks += b["rechecks"]
        results[mode] = dict(same=same, rechecks=rechecks, original=design.timing(standard),
                             guarded=design.timing(guarded))
    compatible = not changed and not repeated and all(r["same"] == 64 for r in results.values())
    gains = [r["guarded"]["on_time"] - r["original"]["on_time"] for r in results.values()]
    return stats.rounded(dict(
        bursts=results, verified=len(checks), held_out=140, changed=changed, unstable=repeated,
        rechecks=sum(r["rechecks"] for r in checks), original=sum(r["input"] for r in checks),
        charged=sum(r["charged"] for r in checks), compatible=compatible,
        candidate=compatible and min(gains) >= 0 and max(gains) > 0))


def config(torch, transformers):
    return dict(design.config("mps", torch, transformers), study="vigil.local.margin.v1", margin=MARGIN,
                extra=list(EXTRA), prompts=artifacts.digest([c.present() for c in inputs()]))


async def execute(output, local=None, replay=None):
    if (local is None) == (replay is None):
        raise ValueError("Choose local weights or recorded responses")
    if replay:
        manifest = artifacts.verify(replay)
        plan = artifacts.read_json(replay / "config.json")
        if "rows.json" not in manifest["files_sha256"] or plan != config(plan["torch"], plan["transformers"]):
            raise ValueError("Unknown margin plan")
    else:
        plan = config(version("torch"), version("transformers"))
    run = artifacts.Run(output, plan)
    data = artifacts.read_json(replay / "rows.json") if replay else await measure(local)
    report = dict(config_sha256=run.config, **summary(data))
    if replay and report != artifacts.read_json(replay / "report.json"):
        raise ValueError("Margin calculation changed")
    artifacts.save(output / "rows.json", data)
    run.finish(report, [sys.modules[__name__], design, vigil_local, prefix, providers, qwen, strategy,
                        live, counsel, artifacts, cognition, stats])
    artifacts.verify(output)
    print(report["candidate"], report["changed"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--local", type=Path)
    mode.add_argument("--replay", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    asyncio.run(execute(**vars(parser.parse_args())))
