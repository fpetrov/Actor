"""Balanced public reasoning checks, matched on the entire choice menu."""
from __future__ import annotations

import argparse
from collections import defaultdict
from importlib.metadata import version
from itertools import combinations, permutations, product
from pathlib import Path
import random
import sys

from actor_research import artifacts, balanced, cognition, continuations, providers, qwen, smol, stats, strategy
import vigil_continuations as implementation

SEEDS = tuple(range(2210, 2218))
RATES = ((.3, .8), (.15, .85), (.25, .9), (.35, .7))
ARMS = ("direct", *continuations.METHODS, "neutral", "first", "shortest")


def menu(rng, group, cases):
    pairs = list(cases)
    if len({q for q, _ in pairs}) != len(pairs):
        raise ValueError("Repeated condition")
    labels = [answer for q, answer in pairs]
    rng.shuffle(labels)
    rng.shuffle(pairs)
    return [cognition.Case(group, q, tuple(labels), labels.index(answer)) for q, answer in pairs]


def ballot_sets():
    by_outcome = defaultdict(list)
    for x, y, z in product(range(1, 10), repeat=3):
        if not 7 <= x+y+z <= 10:
            continue
        successes = sum((1 if a == b else 2) for a, b, c in (
            (x+1, y, z), (x, y+1, z), (x, y, z+1)) if a > c and a >= b)
        by_outcome[successes].append((x, y, z))
    return by_outcome


def ballot(rng):
    possibilities = ballot_sets()
    for answer in rng.sample(sorted(possibilities), 4):
        x, y, z = rng.choice(possibilities[answer])
        votes = list('X'*x + 'Y'*y + '-'*z)
        rng.shuffle(votes)
        yield (f"Votes {''.join(votes)}, '-' means abstention. Final voter chooses X, Y or abstention "
               "uniformly. A named candidate with the most votes is removed only if strictly above "
               "abstentions. Break winning ties uniformly. Probability X is removed?", f"{answer}/6")


def posterior_sets(rates, who):
    by_outcome = defaultdict(list)
    lines = [(a, b, decision) for a, b in permutations("ABC", 2) for decision in (False, True)]
    for triple in combinations(lines, 3):
        if len({r[:2] for r in triple}) != 3:
            continue
        value = round(100 * strategy.posterior(triple, rates)[who])
        if 10 <= value <= 99:
            by_outcome[value].append(triple)
    return by_outcome


def likelihood(rng, rates):
    who = rng.choice("ABC")
    possibilities = posterior_sets(rates, who)
    # Two digits throughout. Each menu contains one answer from each range.
    for lo, hi in ((10, 19), (20, 39), (40, 59), (60, 99)):
        answer = rng.choice(sorted(k for k in possibilities if lo <= k <= hi))
        evidence = list(rng.choice(possibilities[answer]))
        evidence.append(rng.choice(evidence))
        rng.shuffle(evidence)
        story = ", ".join(f"{a} says {b} {'is' if verdict else 'is not'} guilty" for a, b, verdict in evidence)
        yield ("One culprit uniform among A,B,C. Each distinct binary statement is independently "
               f"correct given roles with probability {rates[0]} for the culprit, {rates[1]} otherwise. "
               f"Replays carry no new evidence. {story}. Posterior percent for {who} being guilty, "
               "rounded to the nearest integer?", str(answer))


def social(rng):
    speaker, listener, walker, observer = rng.sample(("Ada", "Bao", "Cy", "Dee", "Eve", "Fox"), 4)
    places = rng.sample(("shop", "well", "mill", "square", "bridge", "market"), 3)
    old, new, third = places
    initial = f"Everyone first plans to meet at the {old}."
    rule = (f"{walker} is 34 away from {speaker} in clear sight. A whisper reaches 48. "
            f"An aside reaches only {listener}. There are no other updates.")
    def story(a, b):
        return (f"{initial} {speaker} tells {listener} of a change to the {new} by {a}, "
                f"then a change to the {third} by {b}. {rule}")
    awareness = [(story(a, b) + f" Where will {walker} expect the meeting?", answer)
                 for a, b, answer in (("aside", "aside", old), ("whisper", "aside", new),
                                      ("aside", "whisper", third))]
    attribution = [(story(mode, "aside") + f" {walker} heads to the {new}. Everyone follows their "
                    f"latest plan. {observer} knows what each person could hear and all plans. "
                    f"Would {observer} find this surprising?", answer)
                   for mode, answer in (("aside", "yes"), ("whisper", "no"))]
    return menu(rng, "awareness", awareness), menu(rng, "attribution", attribution)


def tasks():
    groups = []
    for i, seed in enumerate(SEEDS):
        rng = random.Random(seed)
        groups.extend(social(rng))
        groups.append(menu(rng, "pivotal", ballot(rng)))
        groups.append(menu(rng, "likelihood", likelihood(rng, RATES[i % len(RATES)])))
    return groups


def config(torch, transformers):
    groups = tasks()
    return dict(study="vigil.balanced-menus.v1", torch=torch, transformers=transformers, device="cpu", threads=2,
                seeds=list(SEEDS), arms=list(ARMS), instruction=continuations.INSTRUCTION,
                hints=implementation.HINTS, neutral=implementation.NEUTRAL, direct=providers.instruction("evidence"),
                models={k: dict(repository=m.REPO, revision=m.REVISION) for k, m in implementation.MODELS.items()},
                prompts=artifacts.digest([[c.present() for c in g] for g in groups]),
                targets=artifacts.digest([[c.target for c in g] for g in groups]))


def collect(local):
    models = providers.LocalModels(local, {m.REPO for m in implementation.MODELS.values()})
    data = {}
    try:
        groups = tasks()
        for k, m in implementation.MODELS.items():
            engine = models.select(m.REPO)
            data[k] = [[implementation.measure(engine, c, False) for c in group] for group in groups]
            print(k, len(groups), flush=True)
            del engine
    finally:
        models.release()
    return data


def selections(case, row):
    n = len(case.options)
    if (type(row["direct"]) is not int or not 0 <= row["direct"] < n
            or type(row["direct_tokens"]) is not int or not 0 < row["direct_tokens"] <= 1024):
        raise ValueError("Unexpected direct response")
    implementation.positive(row["direct_s"], 120)
    for key in ("conditional", "neutral"):
        length = row[key]["prefix"]
        implementation.positive(row[key]["seconds"], 120)
        if type(length) is not int or not 0 < length <= 1024 - continuations.MAX_OPTION:
            raise ValueError("Invalid prefix length")
    neutral = row["neutral"]["scores"]
    picks = continuations.choices(case.options, row["lengths"], row["conditional"]["scores"], neutral)
    picks.update(first=0, direct=row["direct"],
                 neutral=min(range(n), key=lambda i: (-neutral[i], case.options[i])),
                 shortest=min(range(n), key=lambda i: (row["lengths"][i], case.options[i])))
    return picks


def report(records):
    comparisons = defaultdict(lambda: defaultdict(list))
    usage = dict(direct_tokens=0, direct_s=0., processed=0, seconds=0.)
    for group, rows in zip(tasks(), records, strict=True):
        first = group[0]
        if any(c.options != first.options or c.group != first.group for c in group):
            raise ValueError("Unmatched alternatives")
        block = balanced.Block(first.options, tuple(c.target for c in group))
        actions = [selections(c, r) for c, r in zip(group, rows, strict=True)]
        for row in rows:
            if row["lengths"] != rows[0]["lengths"] or row["neutral"]["scores"] != rows[0]["neutral"]["scores"]:
                raise ValueError("A neutral control changed with the question")
            usage["direct_tokens"] += row["direct_tokens"]
            usage["direct_s"] += row["direct_s"]
            for key in ("conditional", "neutral"):
                usage["processed"] += continuations.usage(row[key]["prefix"], row["lengths"])["processed"]
                usage["seconds"] += row[key]["seconds"]
        for name in ARMS:
            sample = block, tuple(x[name] for x in actions)
            for section in ("all", first.group):
                comparisons[section][name].append(sample)
    outcome = {key: {k: balanced.evaluate(g) for k, g in methods.items()} for key, methods in comparisons.items()}
    if any(outcome["all"][k]["varied"] or outcome["all"][k]["surplus"] for k in ("neutral", "shortest", "first")):
        raise ValueError("A menu-only rule got an unearned advantage")
    return dict(scores=outcome, usage=usage)


def execute(output, *, local=None, replay=None):
    if replay is not None and local is None:
        archive = artifacts.verify(replay)
        cfg = artifacts.read_json(replay / "config.json")
        if "rows.json" not in archive["files_sha256"] or cfg != config(cfg["torch"], cfg["transformers"]):
            raise ValueError("Incompatible balanced menu trial")
    elif local is not None and replay is None:
        cfg = config(version("torch"), version("transformers"))
    else:
        raise ValueError("Use local weights or a verified replay")
    run = artifacts.Run(output, cfg)
    data = artifacts.read_json(replay / "rows.json", 4_000_000) if replay else collect(local)
    if set(data) != set(implementation.MODELS):
        raise ValueError("Different families")
    result = stats.rounded(dict(config_sha256=run.config, models={k: report(v) for k, v in data.items()}))
    if replay and result != artifacts.read_json(replay / "report.json"):
        raise ValueError("Inconsistent balanced scores")
    artifacts.save(output / "rows.json", data)
    run.finish(result, [sys.modules[__name__], artifacts, balanced, cognition, continuations, providers, qwen,
                        smol, stats, strategy, implementation])
    artifacts.verify(output)
    for name, row in result["models"].items():
        print(name, {k: v["correct"] for k, v in row["scores"]["all"].items()})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--local", type=Path)
    mode.add_argument("--replay", type=Path)
    p.add_argument("--output", type=Path, required=True)
    execute(**vars(p.parse_args()))
