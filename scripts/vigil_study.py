"""Local, seeded native Vigil studies. Each client runs an independent owner policy."""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from pathlib import Path
from statistics import fmean
import sys
import time

from actor_autonomy import director, jobs, learning
from actor_research import artifacts, stats
from actor_vigil import duties, keeper, training
from vigil_learning import ready
import vigil_room as local


def participant_summary(agent, tape, elapsed, final):
    a = agent.activity
    return stats.rounded({
        "role": final.facts["role"], "result": a.outcome, "exit": a.reason,
        "won": None if not a.outcome else tape.team == a.outcome,
        "survived": not final.facts["out"] if a.outcome else None,
        "seconds": elapsed, "active_s": a.acting, "waiting_s": a.waiting, "overhead_s": a.overhead,
        "jobs": a.jobs, "operations": a.operations, "confirmed": a.confirmed,
        "confirmed_per_min": 60 * a.confirmed / max(.001, elapsed),
        "interrupted": a.preemptions, "invalidated": a.invalidations,
        "stops": dict(a.stops), "waits": dict(a.waits),
        "pause_causes": a.pause_causes, "retired_goals": a.retired_goals, "longest_rest": a.longest_rest,
        "rests": a.rest_summary(),
        "selected": dict(a.selected), "planner": dict(a.planner), "effects": dict(tape.effects),
    })


def setup(sessions):
    # Evaluator only. No per-player data from this record goes into a controller.
    board = []
    for seat in sessions:
        w, ws = local.state(seat), local.work(seat)
        env = duties.read(seat)
        board.append([w.trade, w.role, ws.order.offer, ws.order.stage, w.coins,
                      len(w.inventory), env.facts["near.rune"]])
    if sum(x[1] in ("werewolf", "vampire") for x in board) != 1:
        raise RuntimeError("Invalid initial role count")
    return artifacts.digest(board)


async def participant(session, policy, mode, seconds, stream=0, *, convene=False, field_care=False, renew_routes=False):
    start = time.monotonic()
    tape = training.Tape(duties.read(session))
    select = policy.selector(mode if mode != "train" else "rules", seed=stream,
                             epsilon=.6 if mode == "train" else 0.)
    if field_care:
        agent, outlook = keeper.controller(session, convene=convene, select=select, record=tape,
                                           renew_routes=renew_routes)
    else:
        agent = duties.director(session, convene=convene, select=select, record=tape)
    await agent.run(seconds=seconds, limit=256)
    final = agent.env.read()
    rows, labels = tape.close(final)
    report = participant_summary(agent, tape, time.monotonic() - start, final)
    if field_care:
        report["outlook"] = stats.rounded(dict(outlook.profile))
    return report, training.records(rows, labels)


def summarize(matches):
    players = [row for match in matches for row in match["participants"]]
    def group(rows):
        effects, sources, stops, waits = Counter(), Counter(), Counter(), Counter()
        for row in rows:
            effects.update(row["effects"])
            sources.update(row["selected"])
            stops.update(row["stops"])
            waits.update(row["waits"])
        observed = [row for row in rows if row["won"] is not None]
        pauses = {}
        if rows and all("pause_causes" in row for row in rows):
            for key in ("pause_causes", "retired_goals"):
                pauses[key] = Counter()
                for row in rows:
                    pauses[key].update(row[key])
            pauses["longest_rest"] = max(row["longest_rest"] for row in rows)
        return {
            **pauses,
            "seats": len(rows), "observed": len(observed),
            "won": sum(row["won"] for row in observed), "survived": sum(row["survived"] for row in observed),
            "effects": effects, "selected": sources, "stops": stops, "waits": waits,
            "total": {k: sum(r[k] for r in rows) for k in ("operations", "confirmed", "jobs", "interrupted")},
            "mean": {k: fmean(r[k] for r in rows) for k in
                     ("seconds", "active_s", "waiting_s", "overhead_s", "confirmed_per_min")}}
    return stats.rounded({
        "matches": len(matches), "completed": sum(m["completed"] for m in matches),
        "results": Counter(m["winner"] or "unobserved" for m in matches),
        "all": group(players),
        "roles": {role: group([p for p in players if p["role"] == role]) for role in sorted({r["role"] for r in players})},
    })


def load_model(path, seeds):
    raw = artifacts.read_json(path, limit=8_000_000)
    if raw.get("study") != "vigil.training.v1" or not raw.get("seeds") or set(seeds).intersection(raw["seeds"]):
        raise ValueError("Use an independent Vigil policy and held-out setup seeds")
    return training.Tactics.load(raw["policy"])


def identify(player):
    # Unity's standalone executable is often identical after a script change.
    player = player.resolve(strict=True)
    assembly = player.parents[1] / "Resources/Data/Managed/Assembly-CSharp.dll"
    if not assembly.is_file():
        assembly = player.parent / (player.stem + "_Data") / "Managed/Assembly-CSharp.dll"
    return {"executable": artifacts.checksum(player), "assembly": artifacts.checksum(assembly)}


async def study(args):
    if (not 1 <= len(args.seeds) <= 32 or len(args.seeds) != len(set(args.seeds))
            or any(not 0 <= s < 2**31 for s in args.seeds) or not 1 <= args.seconds <= 900):
        raise ValueError("Choose 1–32 distinct seeds and a per-match bound of 1–900 s")
    if bool(args.model) != (args.policy in {"q", "clone", "hybrid"}):
        raise ValueError("Supply a model exactly when using a learned policy")
    policy = load_model(args.model, args.seeds) if args.model else training.Tactics()
    build = identify(args.player)
    config = {"study": "vigil.director.v1", "seeds": args.seeds, "seats": args.seats,
              "policy": args.policy, "convene": args.convene, "seconds": args.seconds,
              "model_sha256": artifacts.checksum(args.model) if args.model else None,
              "player_sha256": build["executable"], "assembly_sha256": build["assembly"]}
    if args.keeper:
        config["keeper"] = True
    if args.renew_routes:
        if not args.keeper:
            raise ValueError("Route renewal is an ablation of the Keeper policy")
        config["renew_routes"] = True
    run = artifacts.Run(args.output, config)
    matches, games = [], []
    for index, seed in enumerate(args.seeds):
        if args.policy == "setup":
            checks = []
            for n in range(2):
                async with local.room(args.player, run.path / f"setup-{seed}-{n}", seats=args.seats,
                                      seed=seed) as sessions:
                    await ready(sessions, tuple(i % 6 for i in range(args.seats)))
                    checks.append(setup(sessions))
            if checks[0] != checks[1]:
                raise RuntimeError("Repeated setup changed role, trade, initial order or rune range")
            matches.append({"seed": seed, "fingerprint": checks[0]})
            print("Repeated", seed, "matched", flush=True)
            continue
        async with local.room(args.player, run.path / f"room-{seed}", seats=args.seats, seed=seed) as sessions:
            await ready(sessions, tuple(i % 6 for i in range(args.seats)))
            fingerprint = setup(sessions)
            # Never use the authority seed as a policy feature or random seed.
            played = await asyncio.gather(*(participant(s, policy, args.policy, args.seconds,
                stream=92107 + index * 8 + i, convene=args.convene, field_care=args.keeper, renew_routes=args.renew_routes)
                for i, s in enumerate(sessions)))
        participants = [a for a, _ in played]
        results = {a["result"] for a in participants}
        if len(results - {None}) > 1:
            raise RuntimeError("Contradictory terminal observations")
        observed = len(results) == 1 and None not in results
        match = {"seed": seed, "fingerprint": fingerprint, "completed": observed,
                 "winner": next(iter(results)) if observed else None, "participants": participants}
        traces = [r for _, r in played]
        artifacts.save(run.path / f"match-{seed}.json", match)
        artifacts.save(run.path / f"private-{seed}.json", traces)
        if observed and args.policy == "train":
            games.extend(training.restore(r) for r in traces)
        matches.append(match)
        print("Watch", seed, match["winner"], summarize([match])["all"]["total"], flush=True)
    report = {"study": config["study"], "config_sha256": run.config}
    if args.policy == "setup":
        report["setups"] = matches
    else:
        report.update(summarize(matches))
        if args.policy == "train" and games:
            weights = policy.fit(games).export()
            artifacts.save(run.path / "policy.json", {"study": "vigil.training.v1",
                           "seeds": [m["seed"] for m in matches if m["completed"]], "policy": weights})
            report.update({"learner_seats": len(games), "updates": weights["q"]["updates"],
                           "supervision": sum(weights["clone"]["sources"].values())})
    run.finish(report, [sys.modules[__name__], local, duties, training, keeper, learning, director, jobs, artifacts, stats])
    artifacts.verify(run.path)
    if args.policy != "setup" and report["completed"] != len(matches):
        raise SystemExit("Incomplete watches retained with no inferred winner")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seats", type=int, choices=range(2, 9), default=4)
    parser.add_argument("--seeds", type=int, nargs="+", required=True)
    parser.add_argument("--policy", choices=("setup", "rules", "train", "clone", "q", "hybrid"), default="rules")
    parser.add_argument("--convene", action="store_true")
    parser.add_argument("--keeper", action="store_true", help="enable incident-scoped care, resupply and scouting")
    parser.add_argument("--renew-routes", action="store_true", help="re-evaluate interrupted movement-only jobs")
    parser.add_argument("--seconds", type=int, default=280)
    parser.add_argument("--model", type=Path)
    asyncio.run(study(parser.parse_args()))
