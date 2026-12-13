"""Repeat one opening decision in paired, time-limited native Vigil watches."""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from dataclasses import asdict
from pathlib import Path
import random
import re
import sys
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from actor_autonomy import trials
from actor_research import artifacts as files, morning
from actor_vigil import morning as tactics, social
import vigil_learning
import vigil_matrix
import vigil_room
import vigil_study

ACTIONS = tactics.ACTIONS
LIMIT = morning.END
SPEC = "vigil.morning.v1"


class Plan(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    study: Literal["vigil.morning.v1"]
    seats: Literal[4]
    channels: Literal["personal"]
    assignment_seed: vigil_matrix.Seed
    minimum_starts: int = Field(ge=2, le=48)
    margin_ticks: int = Field(ge=1, le=LIMIT)
    pilot: list[vigil_matrix.Seed] = Field(min_length=1, max_length=4)
    train: list[vigil_matrix.Seed] = Field(min_length=2, max_length=48)
    test: list[vigil_matrix.Seed] = Field(min_length=2, max_length=32)

    @model_validator(mode="after")
    def disjoint(self):
        seeds = self.train + self.test + self.pilot
        if len(set(seeds)) != len(seeds) or len(self.train) < self.minimum_starts:
            raise ValueError("Use disjoint starts and enough training starts")
        return self

    def assigned(self, seed, seat):
        values = list(ACTIONS)
        # Each position is uniform over the three actions. No dependence on
        # a role or matching process order. Never give the seed to a player.
        rng = random.Random(f"{self.assignment_seed}/{seed}/{seat}")
        rng.shuffle(values)
        return values

    def assignments(self, seed, index):
        return [self.assigned(seed, i)[index] for i in range(self.seats)]

    def cases(self, split):
        if split not in ("pilot", "train"):
            raise ValueError("Test starts are reserved for complete watches")
        for seed in getattr(self, split):
            for index in range(len(ACTIONS)):
                yield seed, index


def configuration(plan, player, split):
    return dict(study=SPEC, plan=plan.model_dump(), split=split, actions=list(ACTIONS), ticks=LIMIT,
                source=vigil_matrix.source(), runner=files.checksum(__file__), build=vigil_study.identify(player))


def compress(row):
    chars = ["-"] * (LIMIT + 1)
    for tick, mask in row["samples"]:
        chars[tick] = str(mask)
    return dict(role=row["role"], trade=row["trade"], chosen=row["chosen"], time="".join(chars))


def unpack(row):
    if (type(row) is not dict or set(row) != {"role", "trade", "chosen", "time"}
            or type(row["time"]) is not str or len(row["time"]) != LIMIT + 1
            or not re.fullmatch(r"[0-3-]+", row["time"])):
        raise ValueError("Unexpected morning series")
    return dict(role=row["role"], trade=row["trade"], chosen=row["chosen"],
                samples=[[t, int(bits)] for t, bits in enumerate(row["time"]) if bits != "-"])


def trade(seed, seat):
    return morning.trade(seed, seat)


async def collect(players, assigned):
    windows = [morning.Window(tactics.Opening.fixed(name)) for name in assigned]
    reached = [asyncio.Event() for _ in windows]

    async def play(session, window, event):
        def observe(frame, view):
            window.observe(frame, view)
            if window.closed:
                event.set()
        ctl = window.controller
        await social.participate(session, seconds=75, select=ctl.select, record=ctl.record, observe=observe)
        if not window.closed:
            raise RuntimeError("Morning ended before the target clock")

    async with asyncio.timeout(80), asyncio.TaskGroup() as group:
        tasks = [group.create_task(play(*entry)) for entry in zip(players, windows, reached, strict=True)]
        await asyncio.gather(*(e.wait() for e in reached))
        for task in tasks:
            task.cancel()
    return [compress(window.export()) for window in windows]


def native(folder, seats):
    vigil_room.check_native_logs(folder, seats, False)
    return files.digest([files.checksum(p) for p in vigil_room.native_process_logs(folder, seats, False)])


def digest(value):
    if type(value) is not str or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("Expected a SHA-256 digest")
    return value


def check_rows(rows, plan, seed, index):
    if type(rows) is not list or len(rows) != plan.seats:
        raise ValueError("Missing morning observer")
    seats = []
    for number, (entry, assigned) in enumerate(zip(rows, plan.assignments(seed, index), strict=True)):
        row = unpack(entry)
        stats = morning.score(row, tactics.Opening.fixed(assigned))
        if row["trade"] != trade(seed, number):
            raise ValueError("Unexpected profession")
        seats.append(dict(role=row["role"], trade=row["trade"], selected=row["chosen"], **stats))
    if sum(person["role"] == "villager" for person in seats) != plan.seats - 1:
        raise ValueError("Unexpected number of marked participants")
    return seats


def modules():
    return [sys.modules[__name__], trials, files, morning, tactics, social, vigil_learning,
            vigil_study, vigil_room, vigil_matrix]


def config_for(config, seed, index):
    return dict(plan_sha256=files.digest(config), seed=seed, index=index)


async def play_case(folder, player, config, plan, seed, index):
    run = files.Run(folder, config_for(config, seed, index))
    assigned = plan.assignments(seed, index)
    async with vigil_room.room(player, folder / "room", seats=plan.seats,
                               seed=seed, channels=plan.channels) as players:
        await vigil_learning.ready(players, [trade(seed, i) for i in range(plan.seats)])
        start = vigil_study.setup(players)
        rows = await collect(players, assigned)
    check_rows(rows, plan, seed, index)
    run.finish(dict(config_sha256=run.config, start=start, seats=rows,
                    logs=native(folder / "room", plan.seats)), modules())


def verify_case(folder, config, plan, seed, index):
    manifest = files.verify(folder)
    doc = files.read_json(folder / "report.json")
    expected = files.digest(config_for(config, seed, index))
    if (manifest["config_sha256"] != expected or doc["config_sha256"] != expected
            or set(doc) != {"config_sha256", "start", "logs", "seats"}
            or manifest["source_sha256"] != {m.__name__: files.checksum(m.__file__) for m in modules()}
            or doc["logs"] != native(folder / "room", plan.seats)):
        raise ValueError("Source, setting or native log changed")
    check_rows(doc["seats"], plan, seed, index)
    return dict(manifest=files.checksum(folder / "manifest.json"), start=digest(doc["start"]),
                logs=doc["logs"], seats=doc["seats"])


async def run(root, plan, player, split, shard, shards, limit):
    if not (0 <= shard < shards <= 4 and 1 <= limit <= 144):
        raise ValueError("Invalid run bounds")
    root.mkdir(exist_ok=True, mode=0o700, parents=True)
    config = configuration(plan, player, split)
    files.pin_plan(root / "plan.json", config)
    new, starts = 0, {}
    for k, (seed, index) in enumerate(plan.cases(split)):
        if k // len(ACTIONS) % shards != shard:
            continue
        folder = root / f"{seed}-{index}"
        if not folder.exists():
            if new >= limit:
                break
            print("Starting", seed, index, flush=True)
            await play_case(folder, player, config, plan, seed, index)
            new += 1
        doc = verify_case(folder, config, plan, seed, index)
        if starts.setdefault(seed, doc["start"]) != doc["start"]:
            raise ValueError("Opening fingerprint changed")
        print("Verified", seed, index, [row["chosen"] for row in doc["seats"]], flush=True)


def policy(rows, plan, pooled):
    estimates = trials.compare(rows, ACTIONS, minimum=plan.minimum_starts,
                               margin=plan.margin_ticks / LIMIT, pooled=pooled)
    return {name: asdict(value) for name, value in estimates.items()}


def fit(config, blocks):
    """Replay the balanced assignment and learning from public time masks."""
    if (config.get("study") != SPEC or config.get("actions") != list(ACTIONS)
            or config.get("ticks") != LIMIT):
        raise ValueError("Unexpected morning study or reward units")
    plan = Plan.model_validate(config["plan"])
    split = config["split"]
    cases = list(plan.cases(split))
    if set(blocks) != {f"{s}-{i}" for s, i in cases}:
        raise ValueError("Incomplete or expanded morning study")
    manifests = set()
    starts = {}
    data = {}
    totals = Counter()
    sums = {a: Counter() for a in ACTIONS}
    for seed, index in cases:
        doc = blocks[f"{seed}-{index}"]
        if (set(doc) != {"manifest", "logs", "start", "seats"} or digest(doc["manifest"]) in manifests
                or digest(doc["start"]) != starts.setdefault(seed, doc["start"])):
            raise ValueError("Repeated record or different starting conditions")
        manifests.add(doc["manifest"])
        digest(doc["logs"])
        seats = check_rows(doc["seats"], plan, seed, index)
        for i, row in enumerate(seats):
            role, attempts = data.setdefault((seed, i), (row["role"], {}))
            if row["role"] != role:
                raise ValueError("A seat changed allegiance across repeats")
            if role == "villager" and row["selected"] is not None:
                attempts[row["selected"]] = {k: row[k] for k in ("kit", "work", "ready")}
                totals["eligible"] += 1
    samples = []
    for (seed, slot), (role, attempts) in sorted(data.items()):
        if role != "villager":
            continue
        if not attempts:
            totals["never"] += 1
        elif set(attempts) != set(ACTIONS):
            totals["partial"] += 1
        else:
            totals["matched"] += 1
            for name, outcome in attempts.items():
                sums[name].update(outcome)
            samples.append(trials.Trial(f"start.{seed}", f"seat.{slot}", f"trade.{trade(seed, slot)}",
                {name: result["ready"] / LIMIT for name, result in attempts.items()}))
    if not samples:
        raise ValueError("No comparable interventions")
    report = dict(config_sha256=files.digest(config), blocks_sha256=files.digest(blocks),
                  rooms=len(cases), guests=plan.seats * len(cases), starts=len(starts),
                  totals=totals, ticks=sums)
    if split == "train":
        by_trade = policy(samples, plan, False)
        pooled = policy(samples, plan, True)
        actions = [by_trade.get(f"trade.{i}", {}).get("choice", ACTIONS[0]) for i in range(tactics.TRADES)]
        report.update(by_trade=by_trade, pooled=pooled["pooled"], choices=actions)
    return report


def score(root, plan, player, split, output):
    config = configuration(plan, player, split)
    files.check_plan(root / "plan.json", config)
    blocks = {f"{s}-{i}": verify_case(root / f"{s}-{i}", config, plan, s, i) for s, i in plan.cases(split)}
    report = fit(config, blocks)
    archive = files.Run(output, config)
    files.save(output / "blocks.json", blocks)
    archive.finish(report, modules())
    return verify(output)


def verify(output):
    meta = files.verify(output)
    config = files.read_json(output / "config.json")
    sources = meta["source_sha256"]
    if config["runner"] != sources.get("__main__", sources.get("vigil_morning")):
        raise ValueError("Unrecognized runner")
    report = fit(config, files.read_json(output / "blocks.json"))
    if files.canonical(report) != files.canonical(files.read_json(output / "report.json")):
        raise ValueError("Recomputed policy or analysis differs")
    return report


def transfer(folder, build):
    """Bind the full-length test to the checked fitted actions and reserved starts."""
    report = verify(folder)
    config = files.read_json(folder / "config.json")
    if config["split"] != "train" or config["build"] != build:
        raise ValueError("Require a training run on the same native build")
    plan = Plan.model_validate(config["plan"])
    fixed = {a: list(tactics.Opening.fixed(a).choices) for a in ACTIONS}
    selected = dict(fixed, repeat=fixed["order"])
    if report["choices"] not in fixed.values():
        selected["adaptive"] = report["choices"]
    arms = {name: dict(channels=plan.channels, first_jobs=policy) for name, policy in selected.items()}
    return vigil_matrix.Panel.model_validate(dict(study="vigil.panel.v1", seats=plan.seats,
        seconds=285, order_seed=plan.assignment_seed + 1, seeds=plan.test, reference="order",
        arms=arms, opening_fit=files.checksum(folder / "report.json"))).model_dump()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="op", required=True)
    transfer_parser = commands.add_parser("transfer")
    transfer_parser.add_argument("--fit", type=Path, required=True)
    transfer_parser.add_argument("--player", type=Path, required=True)
    transfer_parser.add_argument("--output", type=Path, required=True)
    for name in ("run", "score", "verify"):
        sub = commands.add_parser(name)
        if name != "verify":
            sub.add_argument("--plan", type=Path, default=Path("experiments/vigil-morning/plan.json"))
            sub.add_argument("--player", type=Path, required=True)
            sub.add_argument("--split", choices=("pilot", "train"), required=True)
            sub.add_argument("--root", type=Path, required=True)
        if name == "run":
            sub.add_argument("--shard", type=int, default=0)
            sub.add_argument("--shards", type=int, default=1)
            sub.add_argument("--limit", type=int, default=144)
        else:
            sub.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.op == "transfer":
        files.save(args.output, transfer(args.fit, vigil_study.identify(args.player)))
    elif args.op == "verify":
        print(verify(args.output))
    else:
        design = Plan.model_validate(files.read_json(args.plan))
        if args.op == "run":
            asyncio.run(run(args.root, design, args.player, args.split, args.shard, args.shards, args.limit))
        else:
            print(score(args.root, design, args.player, args.split, args.output))
