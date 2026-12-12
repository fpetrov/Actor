"""Score Vigil actions as continuations. Only public synthetic situations enter the model."""
from __future__ import annotations

import argparse
from collections import Counter
from importlib.metadata import version
from pathlib import Path
import random
from statistics import fmean
import sys
import time

from actor_research import artifacts, cognition, continuations, positions, providers, qwen, smol, stats, strategy
from actor_vigil import counsel

SEEDS = tuple(range(2200, 2208))
MODELS = {"qwen": qwen, "smol": smol}
HINTS = {"awareness": "Answer with the place only.", "attribution": "Answer yes or no.",
         "pivotal": "Answer in sixths as a fraction.", "likelihood": "Return the integer percent only.",
         "choice": "Choose your next action in a few words."}
NEUTRAL = "A game question."
REFERENCE = "direct"
DEADLINE = .9
TOLERANCE = .002


def contrast(seed):
    """Pairs differ only in a task-relevant cue. Keep the option order fixed within pairs."""
    rng = random.Random(seed + 100_000)
    name = rng.choice(("Ada", "Bao", "Cy", "Dee", "Eve", "Fox"))
    a, b = rng.randint(3, 7), rng.randint(0, 2)
    problems = {
        "promise": ("accept_kit", "decline", f"{name} asks you to buy a bandage for three coins. "
                    "You must agree if and only if you can pay now. You have {} coins.", str(a), str(b)),
        "voice": ("summon", "request", f"{name} offered first aid. People are waiting for instructions. "
                  "A call reaches 256 units in clear sight. Call the volunteer if in range, otherwise "
                  f"ask anyone for help. {name} is {{}} units away in clear sight.",
                  str(rng.randint(20, 230)), str(rng.randint(280, 500))),
        "testimony": ("report", "relay", "Use eyewitness testimony only if you saw the event yourself. "
                      "Otherwise pass the information on as hearsay. You {} the rune theft.",
                      "personally witnessed", f"heard from {name} about"),
        "ballot": ("accused", "alternative", f"Only one culprit. {name} accuses both X and Y. "
                   "Ignore rumours and vote for the person you saw take a rune. You saw {} take it.", "X", "Y"),
    }
    for group, (yes, no, question, pos, neg) in problems.items():
        labels = (counsel.GLOSS[yes], counsel.GLOSS[no])
        if rng.choice((True, False)):
            labels = labels[::-1]
        for cue, correct in ((pos, yes), (neg, no)):
            yield cognition.Case(group, question.format(cue), labels, labels.index(counsel.GLOSS[correct]),
                                 f"{seed}.{group}")


def cases():
    return ([strategy.question(key, positions.SEED) for key in counsel.SITUATIONS]
            + [c for seed in SEEDS for c in strategy.diagnostics(random.Random(seed))]
            + [c for seed in SEEDS for c in contrast(seed)])


def hint(case):
    return HINTS.get(case.group, HINTS["choice"])


def protocol(torch, transformers):
    tasks = cases()
    return dict(study="vigil.continuations.v1", device="cpu", threads=2, torch=torch, transformers=transformers,
                models={k: dict(repository=m.REPO, revision=m.REVISION) for k, m in MODELS.items()},
                instruction=continuations.INSTRUCTION, direct=providers.instruction("evidence"),
                neutral=NEUTRAL, hints=HINTS, seeds=list(SEEDS), methods=list(continuations.METHODS),
                prompts=artifacts.digest([c.present() for c in tasks]),
                targets=artifacts.digest([c.target for c in tasks]),
                checks=checkpoints(tasks), deadline_s=DEADLINE, tolerance=TOLERANCE)


def checkpoints(tasks):
    """One of each distinct question family plus the shortest and longest action menus."""
    first = {}
    for i, case in enumerate(tasks):
        first.setdefault(case.group, i)
    return sorted(set(first.values()) | {min(range(len(tasks)), key=lambda i: len(tasks[i].options)),
                                         max(range(len(tasks)), key=lambda i: len(tasks[i].options))})


def measure(engine, case, check):
    start = time.perf_counter()
    direct, tokens = engine.logits(case, "evidence")
    row = dict(direct_s=time.perf_counter()-start, direct_tokens=tokens,
               direct=max(range(len(direct)), key=direct.__getitem__))
    for kind, question in (("conditional", case.question), ("neutral", NEUTRAL)):
        start = time.perf_counter()
        head, tails = continuations.encode(engine, question, hint(case), case.options)
        scores = continuations.score(engine, head, tails)
        row[kind] = dict(prefix=int(head.shape[1]), scores=scores, seconds=time.perf_counter()-start)
        sizes = list(map(len, tails))
        if row.setdefault("lengths", sizes) != sizes:
            raise ValueError("Inconsistent tokenization")
        if check:
            start = time.perf_counter()
            ref = continuations.independent(engine, head, tails)
            row[kind].update(reference=ref, reference_s=time.perf_counter()-start)
            verify_scores(scores, ref, len(case.options))
    return stats.rounded(row, digits=9)


def verify_scores(scores, reference, n):
    if (len(reference) != n or any(type(x) not in (int, float) or not -1e4 < x <= 1e-4 for x in reference)
            or max(abs(a-b) for a, b in zip(scores, reference, strict=True)) > TOLERANCE):
        raise ValueError("Cached calculation did not match independent forwards")


def collect(local):
    models = providers.LocalModels(local, {m.REPO for m in MODELS.values()})
    data = {}
    try:
        tasks = cases()
        checks = checkpoints(tasks)
        for k, m in MODELS.items():
            engine = models.select(m.REPO)
            # Verify all sentinel questions before the remaining measurements.
            answers = [None] * len(tasks)
            for i in checks + [j for j in range(len(tasks)) if j not in checks]:
                answers[i] = measure(engine, tasks[i], i in checks)
                if i == checks[-1]:
                    print(k, "independent checks passed", len(checks), flush=True)
            data[k] = answers
            print(k, len(answers), flush=True)
            del engine
    finally:
        models.release()
    return data


def positive(x, ceiling):
    if type(x) not in (float, int) or not 0 < x <= ceiling:
        raise ValueError("Missing or invalid timing")


def measure_results(data):
    tasks = cases()
    if type(data) is not list or len(tasks) != len(data):
        raise ValueError("Missing or repeated question")
    checks = checkpoints(tasks)
    names = (REFERENCE, *continuations.METHODS)
    answers = {k: [] for k in names}
    times = {k: [] for k in names}
    use = {k: Counter() for k in ("conditional", "neutral", "reference")}
    error = 0.
    for i, (row, case) in enumerate(zip(data, tasks, strict=True)):
        n = len(case.options)
        if (type(row["direct"]) is not int or not 0 <= row["direct"] < n
                or type(row["direct_tokens"]) is not int or not 0 < row["direct_tokens"] <= 1024):
            raise ValueError("Unexpected letter response")
        positive(row["direct_s"], 120.)
        answers[REFERENCE].append(row["direct"])
        times[REFERENCE].append(row["direct_s"])
        choose = continuations.choices(case.options, row["lengths"], row["conditional"]["scores"],
                                       row["neutral"]["scores"])
        for kind in ("conditional", "neutral"):
            sample = row[kind]
            if type(sample["prefix"]) is not int or not 1 <= sample["prefix"] <= 1024 - continuations.MAX_OPTION:
                raise ValueError("Overlong prefix")
            positive(sample["seconds"], 120.)
            tokens = continuations.usage(sample["prefix"], row["lengths"])
            use[kind].update(tokens)
            use[kind]["seconds"] += sample["seconds"]
            if ("reference" in sample) != (i in checks) or ("reference_s" in sample) != (i in checks):
                raise ValueError("Missing or unexpected uncached check")
            if i in checks:
                positive(sample["reference_s"], 120.)
                verify_scores(sample["scores"], sample["reference"], n)
                error = max(error, max(abs(a-b) for a, b in zip(sample["scores"], sample["reference"], strict=True)))
                use["reference"].update(candidates=n, processed=tokens["serial"], seconds=sample["reference_s"])
        if i in checks:
            full = continuations.choices(case.options, row["lengths"], row["conditional"]["reference"],
                                         row["neutral"]["reference"])
            if full != choose:
                raise ValueError("Different actions with uncached scores")
        for name, selected in choose.items():
            answers[name].append(selected)
            times[name].append(row["conditional"]["seconds"]
                               + (row["neutral"]["seconds"] if name.startswith("gain") else 0.))
    use[REFERENCE] = dict(processed=sum(r["direct_tokens"] for r in data), seconds=sum(times[REFERENCE]))
    scores = {k: grade(tasks, answers[k], times[k]) for k in names}
    return dict(usage=use, checks=len(checks), worst_absolute_error=error, methods=scores,
                eligible=[k for k in continuations.METHODS if clears(scores[k], scores[REFERENCE])])


def grade(tasks, selected, times):
    groups, pairs, policy, latency = {}, {}, {}, []
    chance = []
    for case, pick, seconds in zip(tasks, selected, times, strict=True):
        if case.group == "choice":
            policy[case.pair] = strategy.decode(case, cognition.LETTERS[pick])
            latency.append(seconds)
        elif case.group in HINTS:
            groups.setdefault(case.group, []).append(pick == case.target)
            chance.append(1 / len(case.options))
        else:
            pairs.setdefault(case.pair, []).append(pick == case.target)
    if (len(pairs) != 32 or any(len(pair) != 2 for pair in pairs.values()) or len(chance) != 96
            or set(policy) != set(counsel.SITUATIONS) or len(latency) != 35):
        raise ValueError("Missing contrasts, diagnostics or social situations")
    correct = sum(map(sum, groups.values()))
    return dict(groups={g: dict(n=len(values), correct=sum(values)) for g, values in groups.items()},
                correct=correct, accuracy=correct/len(chance), uniform=fmean(chance),
                paired=sum(map(all, pairs.values())), changed=sum(a == b for a, b in pairs.values()),
                contrasts={g: sum(all(v) for k, v in pairs.items() if k.endswith("." + g))
                           for g in sorted({k.split(".")[1] for k in pairs})},
                choices=policy, counts=dict(Counter(policy.values())), mean_s=fmean(latency),
                on_time=sum(t <= DEADLINE for t in latency))


def clears(report, direct):
    return (report["accuracy"] >= max(report["uniform"], direct["accuracy"]) + .05 - 1e-12
            and report["paired"] >= max(16, direct["paired"] + 4) and report["on_time"] >= 33)


def execute(output, *, local=None, replay=None):
    if replay is not None and local is None:
        archive = artifacts.verify(replay)
        cfg = artifacts.read_json(replay / "config.json")
        if "rows.json" not in archive["files_sha256"] or cfg != protocol(cfg["torch"], cfg["transformers"]):
            raise ValueError("Different continuation study")
    elif local is not None and replay is None:
        cfg = protocol(version("torch"), version("transformers"))
    else:
        raise ValueError("Choose local weights or verified replay")
    run = artifacts.Run(output, cfg)
    data = artifacts.read_json(replay / "rows.json", 4_000_000) if replay else collect(local)
    if set(data) != set(MODELS):
        raise ValueError("Missing or extra model")
    report = stats.rounded(dict(config_sha256=run.config, models={k: measure_results(data[k]) for k in MODELS}))
    if replay and report != artifacts.read_json(replay / "report.json"):
        raise ValueError("Inconsistent continuation results")
    artifacts.save(output / "rows.json", data)
    run.finish(report, [sys.modules[__name__], artifacts, cognition, continuations, positions, providers, qwen,
                        smol, stats, strategy, counsel])
    artifacts.verify(output)
    print({k: v["eligible"] for k, v in report["models"].items()})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--local", type=Path)
    mode.add_argument("--replay", type=Path)
    p.add_argument("--output", type=Path, required=True)
    execute(**vars(p.parse_args()))
