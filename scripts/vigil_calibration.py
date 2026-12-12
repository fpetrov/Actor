"""Check position correction on public menus and fresh generated Vigil diagnostics."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
import random
import sys
import time

from actor_research import artifacts, calibration, cognition, guidance, positions, providers, qwen, smol, stats, strategy
from actor_vigil import counsel

SEEDS = tuple(range(2100, 2108))
SPECS = {name + "_" + style: (spec, style) for name, spec in (("qwen", qwen), ("smol", smol))
         for style in ("evidence", "brief")}
BLANKS = ("N/A", "...", "(unknown)")


@dataclass(frozen=True)
class Blank:
    """Only the negative control can contain deliberately identical options."""
    text: str
    width: int

    @property
    def options(self):
        return (self.text,) * self.width

    def present(self):
        return self.text + " " + " ".join(f"{letter}) {self.text}" for letter in cognition.LETTERS[:self.width])


def stories(n):
    stops = ("mill", "market", "pier", "waterfall", "inn", "bridge")[:n]
    race = ("Leo", "Eli", "Rosa", "Noa", "Jan", "May")[:n]
    return (cognition.Case("prior", "A courier travels from the market to the mill. Which stop was first?", stops, None),
            cognition.Case("prior", "Leo finishes the race before everyone else. Who wins?", race, None))


def tests():
    return ([strategy.question(key, positions.SEED) for key in counsel.SITUATIONS]
            + [case for seed in SEEDS for case in strategy.diagnostics(random.Random(seed))])


def orbit(case):
    for _ in case.options:
        yield case
        case = guidance.rotated([case])[0]


def prompts():
    for n in calibration.WIDTHS:
        for text in BLANKS:
            yield Blank(text, n)
        for story in stories(n):
            yield from orbit(story)
    for case in tests():
        yield from orbit(case)


def plan(torch, transformers):
    cases = tests()
    return dict(study="vigil.letter-priors.v1", device="cpu", threads=2, torch=torch, transformers=transformers,
                seeds=list(SEEDS), settings={k: dict(repository=m.REPO, revision=m.REVISION,
                    instruction=providers.instruction(style)) for k, (m, style) in SPECS.items()},
                prompts=artifacts.digest([c.present() for c in prompts()]),
                targets=artifacts.digest([c.target for c in cases]), methods=list(calibration.METHODS))


def measure(path):
    pool = providers.LocalModels(path, {m.REPO for m, _ in SPECS.values()})
    data = {}
    for key, (spec, style) in SPECS.items():
        rows = []
        model = pool.select(spec.REPO)
        begin = time.perf_counter()
        for case in prompts():
            scores, tokens = model.logits(case, style)
            rows.append([tokens, calibration.centre(scores)])
        data[key] = dict(rows=rows, seconds=time.perf_counter() - begin)
        print(key, len(rows), round(data[key]["seconds"], 3), flush=True)
        del model
    pool.release()
    return stats.rounded(data, digits=9)


def grade(data):
    if set(data) != {"rows", "seconds"} or type(data["seconds"]) not in (float, int) or not 0 < data["seconds"] < 7200:
        raise ValueError("Unexpected timing or measurement")
    samples = data["rows"]
    if len(samples) != sum(1 for _ in prompts()):
        raise ValueError("Missing or duplicate model forward")
    stream = iter(samples)
    tokens = dict(blank=0, prior=0, evaluation=0)

    def read(kind, n):
        length, vector = next(stream)
        if type(length) is not int or not 1 <= length <= 1024:
            raise ValueError("Invalid input token count")
        calibration.check(vector, n)
        tokens[kind] += length
        return vector

    offsets = {}
    for n in calibration.WIDTHS:
        offsets[n] = (calibration.baseline([read("blank", n) for _ in BLANKS], n),
                      calibration.baseline([read("prior", n) for _ in range(n * len(stories(n)))], n))

    cases = tests()
    choices = []
    for item in cases:
        n = len(item.options)
        rows = [read("evaluation", n) for _ in range(n)]
        choices.append(calibration.decisions(item.options, rows, *offsets[n]))
    results = {m: calibration.metrics(cases, [answers[m] for answers in choices]) for m in calibration.METHODS}
    return dict(forwards=len(samples), seconds=data["seconds"], input_tokens=tokens, methods=results,
                eligible=[m for m in ("blank", "prior") if calibration.clears(results[m], results["direct"])])


def execute(output, *, local=None, replay=None):
    if replay is not None and local is None:
        source = artifacts.verify(replay)
        cfg = artifacts.read_json(replay / "config.json")
        if "rows.json" not in source["files_sha256"] or cfg != plan(cfg["torch"], cfg["transformers"]):
            raise ValueError("Different calibration protocol")
    elif local is not None and replay is None:
        cfg = plan(version("torch"), version("transformers"))
    else:
        raise ValueError("Choose verified weights or offline replay")
    run = artifacts.Run(output, cfg)
    data = artifacts.read_json(replay / "rows.json", 4_000_000) if replay else measure(local)
    if data.keys() != SPECS.keys():
        raise ValueError("Missing or extra condition")
    report = stats.rounded(dict(config_sha256=run.config, arms={k: grade(data[k]) for k in SPECS}))
    if replay and report != artifacts.read_json(replay / "report.json"):
        raise ValueError("Inconsistent diagnostics")
    artifacts.save(output / "rows.json", data)
    run.finish(report, [sys.modules[__name__], artifacts, calibration, cognition, guidance, positions, providers,
                        qwen, smol, stats, strategy, counsel])
    artifacts.verify(output)
    print({k: v["eligible"] for k, v in report["arms"].items()})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--local", type=Path)
    mode.add_argument("--replay", type=Path)
    p.add_argument("--output", type=Path, required=True)
    execute(**vars(p.parse_args()))
