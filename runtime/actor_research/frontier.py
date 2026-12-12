"""Can cooperative curiosity cover the decisive replies missed by uniform collection?"""
from __future__ import annotations

from collections import defaultdict
from importlib.metadata import version
import random
import sys
import time
from typing import Literal

from pydantic import Field

import actor_pettingzoo
from actor_autonomy import bounds, director, explore, jobs, learning, port, recipes, stream
from . import artifacts, board, cells, duel, stats


ARMS = ("uniform", "local", "return")


class Config(duel.Config):
    study: Literal["frontier.v1"]
    checkpoints: list[int] = Field(min_length=1, max_length=8)


def explorer(archive, arm, plan):
    """One read-only plan for both seats, selected before the first move."""
    if arm not in ARMS or arm != "return" and plan:
        raise ValueError("Only the return arm can prescribe a prefix")

    def choose(state):
        if arm == "uniform":
            return board.moves(state)
        code = board.encode(state)
        ply = 9 - len(board.moves(state))
        if ply < len(plan):
            return code.expand((plan[ply].check(code.key, code.legal),))
        return code.expand(archive.untried(code.key, code.legal)) or board.moves(state)

    return choose


def prepare(records):
    graph = bounds.ReplyBounds(records)
    q = duel.table().fit(records, passes=9)
    learned = duel.Policy(q, guard=graph)
    frozen = cells.CellTable.distill(records, learned)
    return graph, cells.CellTable.restore(frozen.export())


async def collect(make, cfg, fit, arm, sink):
    archive = explore.Frontier(depth=9, limit=4096)
    rng = random.Random(f"return.v1/{fit}")
    unique, curve = {}, {}
    attempts = moves = prefix = 0
    for checkpoint in cfg.checkpoints:
        if archive.complete:
            curve[checkpoint] = snapshot
            continue
        while attempts < checkpoint and not archive.complete:
            seed = fit + attempts
            plan = archive.plan(rng) if arm == "return" else ()
            policy = explorer(archive, arm, plan)
            game = await duel.play(make, seed, (policy, policy))
            records = list(duel.samples(game))
            if (len(plan) > len(records) or any((target.key, target.action) != (e.key, e.action)
                                                 for target, e in zip(plan, records))):
                raise ValueError("The prescribed return did not occur")
            discovered = archive.record(records)
            if arm == "return" and discovered < 1:
                raise ValueError("Failed to discover an action")
            unique.update({(r.key, r.action): r for r in records})
            moves += len(game)
            prefix += max(0, len(plan)-1)
            attempts += 1
            sink.write(artifacts.canonical(dict(duel.trace(game), fit=fit, arm=arm, seed=seed,
                                                plan=len(plan), discoveries=discovered)) + "\n")
        # All repeated edges have identical targets, verified by the archive.
        # A single observation is sufficient in this deterministic experiment.
        graph, frozen = prepare(tuple(unique.values()))
        diagnostics = board.verify_bounds(graph)
        if graph.observed != archive.observed or graph.states != archive.states:
            raise ValueError("Training archive and fitted model disagree")
        snapshot = {"games": attempts, "moves": moves, "prefix": prefix, "complete": archive.complete,
                    "states": archive.states, "edges": archive.observed, "intervals": diagnostics,
                    "audit": board.audit(frozen), "policy_sha256": artifacts.digest(frozen.export())}
        curve[checkpoint] = snapshot
    return frozen, curve


async def execute(config, output):
    cfg = Config.model_validate(config)
    if len(cfg.train_starts) * (3 * cfg.checkpoints[-1] + 18 * cfg.test_count) > 100_000:
        raise ValueError("Collection exceeds study budget")
    try:
        from pettingzoo.classic import tictactoe_v3
        from pettingzoo.classic.tictactoe import tictactoe
    except ImportError as error:
        raise RuntimeError("Install runtime[pettingzoo] for this study") from error
    run = artifacts.Run(output, cfg.model_dump())
    start = time.perf_counter()
    versions = {k: version(k) for k in ("pettingzoo", "gymnasium", "pygame-ce", "numpy", "pydantic")}
    fits, records = {}, defaultdict(lambda: defaultdict(list))
    total, tested = 0, 0
    make = tictactoe_v3.env
    with (run.path / "training.jsonl").open("x") as train, (run.path / "matches.jsonl").open("x") as out:
        for fit in cfg.train_starts:
            fits[fit] = {}
            for arm in ARMS:
                policy, curve = await collect(make, cfg, fit, arm, train)
                fits[fit][arm] = curve
                summary = curve[cfg.checkpoints[-1]]
                total += summary["games"]
                print("Collected", fit, arm, summary["games"], summary["edges"], flush=True)
                if fit == cfg.train_starts[0] and arm == "return":
                    path = run.path / "moves.json"
                    artifacts.save(path, policy.export())
                    policy = cells.CellTable.restore(artifacts.read_json(path))
                    if artifacts.digest(policy.export()) != summary["policy_sha256"]:
                        raise ValueError("Persisted move table differs from training")
                for opponent, strategy in duel.OPPONENTS.items():
                    for seed in range(cfg.test_start, cfg.test_start + cfg.test_count):
                        for seat in (0, 1):
                            players = (strategy, policy) if seat else (policy, strategy)
                            row = duel.trace(await duel.play(make, seed, players))
                            score = duel.replay(row, opponent, seat)
                            tested += 1
                            records[opponent][arm].append((fit, seed, seat, score))
                            out.write(artifacts.canonical(dict(row, seed=seed, fit=fit, seat=seat,
                                                               opponent=opponent, policy=arm)) + "\n")
    scores = {}
    for opponent, group in records.items():
        scores[opponent] = {}
        reference = stats.blocks((s, v) for _, s, _, v in group["uniform"])
        for arm, played in group.items():
            item = duel.describe(played, reference, cfg.draws)
            item["vs_uniform"] = item.pop("vs_rival")
            scores[opponent][arm] = item
    report = {"study": cfg.study, "config_sha256": run.config, "versions": versions, "fits": fits,
              "training_games": total, "evaluation_games": tested, "held_out": scores}
    run.finish(stats.rounded(report), [sys.modules[__name__], duel, cells, board, stats, artifacts,
                                      actor_pettingzoo, tictactoe, explore, learning, bounds, director, jobs,
                                      port, recipes, stream], timing={"seconds": time.perf_counter() - start})
    return report
