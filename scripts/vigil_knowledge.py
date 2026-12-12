"""Matched choices based on trades actually accepted or refused by the Unity market."""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass, replace
from importlib.metadata import version
import math
from pathlib import Path
import random
import sys
import time

from actor_research import artifacts, balanced, cognition, providers, qwen, smol, stats
from actor_vigil import actions, guidance, handbook, play, supplies
import vigil_options

SOURCE = Path(__file__).resolve().parents[1] / "docs/research/results/vigil-options"
FAMILIES = {"qwen": qwen, "smol": smol}
CONTEXTS = ("state", "catalogue", "card", "options")
PRODUCTS = ("Resin", "Cloth", "Copper", "Glass", "SilverDust", "Oil", "Bread", "Bandage")
SEED = 2240


@dataclass(frozen=True)
class Pair:
    group: str
    item: str
    left: int
    right: int
    op: str = "buy"


def fixtures(rows):
    """Match purse size and presence of the queried item for a full bag.
    In the recipe subset the first two pairs hold the entire inventory fixed.
    """
    b = handbook.handbook()
    rng = random.Random(SEED)
    for item in PRODUCTS:
        i, deal = next((i, x) for i, x in enumerate(b.shop) if x.item == item)
        price = deal.coins
        yield Pair("funds", item, price, price - 1)
        yes, no = [], []
        for j, r in enumerate(rows):
            if "None" in r["items"] or item not in r["items"] or r["coins"] < price:
                continue
            (yes if r["buy"] & (1 << i) else no).append(j)
        a, z = rng.choice([(a, z) for a in yes for z in no if rows[a]["coins"] == rows[z]["coins"]])
        yield Pair("stack", item, a, z)
        # Both trades fail. Freeing one slot or earning a coin solves only its own case.
        yield Pair("repair", item, price - 1, z)
    start = 19 + 2 * len(b.recipes)
    for j in (start, start + 2):
        yield Pair("recipe", "Bandage", j+1, j, "make")
    yes, no = [], []
    for j, r in enumerate(rows):
        if "None" in r["items"] or "Cloth" not in r["items"] or "Bandage" in r["items"] or r["coins"] < 1:
            continue
        (yes if r["make"] & 1 else no).append(j)
    for j in rng.sample(yes, 6):
        k = rng.choice([k for k in no if rows[k]["coins"] == rows[j]["coins"]])
        yield Pair("recipe", "Bandage", j, k, "make")


def line(offer):
    item = next(k for k in handbook.handbook().items if k.id == offer.item)
    materials = "".join(f" + {c.count} {c.item}" for c in offer.ingredients)
    return f"{offer.quantity} {item.id} for {offer.coins} coin{'s' if offer.coins != 1 else ''}{materials} (stack limit {item.stack})."


def question(context, pair, row, number):
    v = vigil_options.scene(row, pair.op, number + 1)
    b = handbook.handbook()
    stock = b.shop if pair.op == "buy" else b.recipes
    slot = next(i for i, offer in enumerate(stock) if offer.item == pair.item)
    bag = supplies.Bag.read(v.watch)
    inventory = ", ".join(f"{n} {name}" if name else "empty" for name, n in bag.slots)
    trade = f"{pair.op} {pair.item}"
    stem = (f"You are at the open counter to {trade}. Coins: {v.watch.coins}. "
            f"Five pockets in order: {inventory}. ")
    if pair.op == "make":
        stem += (f"Selected pocket (0 means none): {bag.selected}. "
                 "Use materials from selected pocket first, then in pocket order. ")
    stem += "All products must fit in matching stacks or empty pockets after payment. "
    if context == "catalogue":
        stem += " ".join(line(offer) for offer in stock) + " "
    elif context in ("card", "options"):
        stem += line(stock[slot]) + " "
    if context == "options":
        card = guidance.rule_card(guidance.Question(topic="options"), v)
        valid = ", ".join(card[pair.op]) or "none"
        stem += f"Complete list of products available to you now: {valid}. "
    allowed = bool(row[pair.op] & (1 << slot))
    if pair.group == "repair":
        if allowed:
            raise ValueError("The requested trade was already possible")
        return stem + "Which change alone makes this trade possible?", (
            "earn one coin" if row["coins"] < stock[slot].coins else "free one pocket")
    return stem + "Trade if possible now. Otherwise wait. Which action?", ("trade" if allowed else "wait")


def tasks():
    artifacts.verify(SOURCE)
    data = artifacts.read_json(SOURCE / "offers.json")
    if vigil_options.grade(data)["transitions"] != artifacts.read_json(SOURCE / "report.json")["transitions"]:
        raise ValueError("Changed market results")
    rows = data["states"]
    rng = random.Random(SEED + 1)
    tasks = {mode: [] for mode in CONTEXTS}
    for pair in fixtures(rows):
        labels = ["free one pocket", "earn one coin"] if pair.group == "repair" else ["trade", "wait"]
        numbers = [pair.left, pair.right]
        rng.shuffle(labels)
        rng.shuffle(numbers)
        for mode in tasks:
            block = []
            for j in numbers:
                text, answer = question(mode, pair, rows[j], j)
                block.append(cognition.Case(pair.group, text, tuple(labels), labels.index(answer)))
            balanced.Block(tuple(labels), tuple(c.target for c in block))
            tasks[mode].append(block)
    return tasks


def protocol(tasks, torch, transformers):
    flat = [c for groups in tasks.values() for g in groups for c in g]
    return dict(study="vigil.knowledge.v1", seed=SEED, device="cpu", threads=2, contexts=list(CONTEXTS),
                torch=torch, transformers=transformers, instruction=providers.instruction("evidence"),
                source=artifacts.checksum(SOURCE / "offers.json"), calls_per_model=2 * len(flat),
                models={k: dict(repository=m.REPO, revision=m.REVISION) for k, m in FAMILIES.items()},
                prompts=artifacts.digest([c.present() for c in flat]),
                targets=artifacts.digest([c.target for c in flat]))


def measure(engine, case):
    rows = []
    for options in (case.options, case.options[::-1]):
        start = time.perf_counter()
        logits, tokens = engine.logits(replace(case, options=options, target=None), "evidence")
        rows.append({"difference": logits[0]-logits[1], "tokens": tokens, "seconds": time.perf_counter()-start})
    return rows


def collect(tasks, local):
    models = providers.LocalModels(local, {m.REPO for m in FAMILIES.values()})
    data = {}
    try:
        for k, m in FAMILIES.items():
            engine = models.select(m.REPO)
            data[k] = {}
            for context, groups in tasks.items():
                data[k][context] = [[measure(engine, c) for c in pair] for pair in groups]
                print(k, context, len(groups), flush=True)
            del engine
    finally:
        models.release()
    return data


def summarize(groups, rows):
    samples = defaultdict(lambda: defaultdict(list))
    tokens = [0, 0]
    seconds = [0., 0.]
    for pair, answers in zip(groups, rows, strict=True):
        block = balanced.Block(pair[0].options, tuple(c.target for c in pair))
        direct, rotated, cycle = [], [], []
        for c, measurements in zip(pair, answers, strict=True):
            if c.options != block.options or len(measurements) != 2:
                raise ValueError("Unmatched prompt rotations")
            for i, r in enumerate(measurements):
                if (set(r) != {"difference", "tokens", "seconds"} or type(r["tokens"]) is not int
                        or not 1 <= r["tokens"] <= 1024 or type(r["seconds"]) not in (int, float)
                        or not 0 < r["seconds"] <= 120 or type(r["difference"]) not in (int, float)
                        or not math.isfinite(r["difference"])):
                    raise ValueError("Invalid logit or usage")
                seconds[i] += r["seconds"]
                tokens[i] += r["tokens"]
            a, b = (r["difference"] for r in measurements)
            direct.append(int(a < 0))
            rotated.append(int(b >= 0))
            cycle.append(int(a < b))
        sections = [pair[0].group, "all"]
        if pair[0].group != "repair":
            sections.append("eligibility")
        for key in sections:
            for name, choices in (("direct", direct), ("rotated", rotated), ("cycle", cycle)):
                samples[key][name].append((block, choices))
    scores = {}
    for key, methods in samples.items():
        scores[key] = {name: balanced.evaluate(sample) for name, sample in methods.items()}
        scores[key]["order_agreement"] = sum(x == y for (_, a), (_, b) in zip(
            methods["direct"], methods["rotated"], strict=True) for x, y in zip(a, b, strict=True))
    return {"direct_tokens": tokens[0], "cycle_tokens": sum(tokens), "direct_seconds": seconds[0],
            "cycle_seconds": sum(seconds), "scores": scores}


def execute(output, *, local=None, replay=None):
    prompts = tasks()
    if replay is not None and local is None:
        manifest = artifacts.verify(replay)
        cfg = artifacts.read_json(replay / "config.json")
        if "rows.json" not in manifest["files_sha256"] or cfg != protocol(prompts, cfg["torch"], cfg["transformers"]):
            raise ValueError("Incompatible knowledge replay")
    elif local is not None and replay is None:
        cfg = protocol(prompts, version("torch"), version("transformers"))
    else:
        raise ValueError("Use local weights or a verified replay")
    run = artifacts.Run(output, cfg)
    data = collect(prompts, local) if local else artifacts.read_json(replay / "rows.json")
    if set(data) != set(FAMILIES) or any(set(v) != set(CONTEXTS) for v in data.values()):
        raise ValueError("Different families or context conditions")
    results = {k: {name: summarize(prompts[name], rows) for name, rows in record.items()}
               for k, record in data.items()}
    report = stats.rounded(dict(config_sha256=run.config, models=results))
    if replay and report != artifacts.read_json(replay / "report.json"):
        raise ValueError("Replayed knowledge scores disagree")
    artifacts.save(output / "rows.json", data)
    run.finish(report, [sys.modules[__name__], artifacts, balanced, cognition, providers, qwen, smol,
                        stats, actions, guidance, handbook, play, supplies, vigil_options])
    artifacts.verify(output)
    for model, results in report["models"].items():
        for key, record in results.items():
            scores = record["scores"]["all"]
            print(model, key, [scores[n]["correct"] for n in ("direct", "rotated", "cycle")])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--local", type=Path)
    mode.add_argument("--replay", type=Path)
    p.add_argument("--output", type=Path, required=True)
    execute(**vars(p.parse_args()))
