"""Verify disjoint native studies and compare by setup, not by pooled player wins."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
from statistics import fmean
import sys

from actor_autonomy import learning
from actor_research import artifacts, stats
from actor_vigil import training
import vigil_study


def measures(match, records):
    """Group a whole match before comparing policies on the same seed."""
    players = match["participants"]
    village = [p for p in players if p["role"] == "villager"]
    marked = [p for p in players if p["role"] != "villager"]
    if (len(marked) != 1 or not village or not match["completed"] or len(players) != len(records)
            or match["winner"] not in {"village", "monster"} or marked[0]["role"] not in {"werewolf", "vampire"}
            or any(p["result"] != match["winner"] or p["exit"] != "terminated" for p in players)):
        raise ValueError("Only comparable full watches can be paired")
    opportunities = guided = changes = 0
    for participant, raw in zip(players, records, strict=True):
        rows, labels = training.restore(raw)
        team = training.TEAMS[participant["role"]]
        if (len(rows) != participant["jobs"] or not rows or rows[-1].status != "terminated"
                or participant["won"] is not (team == match["winner"])
                or type(participant["survived"]) is not bool
                or rows[-1].outcome != (1 if team == match["winner"] else -1)
                or any(row.key.split(":")[1] != team for row in rows)):
            raise ValueError("Unlinked team, outcomes or private traces")
        for label in labels:
            if len(label.legal) > 1:
                opportunities += 1
                guided += label.source == "local"
                changes += label.action != label.legal[0]

    def mean(key, group=players):
        return fmean(p[key] for p in group)
    effects = Counter()
    stops = Counter()
    for p in players:
        effects.update(p["effects"])
        stops.update(p["stops"])
    # A planned pause for a council, recovery or nightfall need not be idle
    # time. Preserve each class separately in the aggregate report.
    def waits(person, *reasons):
        return sum(person["waits"].get(reason, 0.) for reason in reasons)

    return {
        "village_won": int(match["winner"] == "village"),
        "villager_survival": mean("survived", village), "marked_survival": mean("survived", marked),
        "confirmed_per_min": mean("confirmed_per_min"), "confirmed": sum(p["confirmed"] for p in players),
        "operations": sum(p["operations"] for p in players), "interrupts": sum(p["interrupted"] for p in players),
        "waiting_seconds": mean("waiting_s"), "working_seconds": mean("active_s"),
        "waiting_villager": mean("waiting_s", village),
        "waiting_available_villager": fmean(max(0., r["waiting_s"] - r["waits"].get("recovery", 0.))
                                             for r in village),
        "watch_seconds_villager": fmean(waits(r, "lookout", "watch", "no_kit") for r in village),
        "council_seconds_villager": fmean(waits(r, "council", "ceremony") for r in village),
        "working_share": sum(r["active_s"] for r in players) / sum(r["seconds"] for r in players),
        "overhead_seconds": mean("overhead_s"), "opportunities": opportunities,
        "guided": guided, "overrides": changes, "recovered": effects["rescue"] + effects["recover"],
        "rescues": effects["rescue"], "shelters": effects["shelter"],
        "orders": effects["order"], "runes": effects["attune"], "attacks": effects["lunge"],
        "jobs": sum(r["jobs"] for r in players), "observed_timeout": stops["observation_timeout"],
    }


def check(folder):
    meta = artifacts.verify(folder)
    files = meta["files_sha256"]
    config = artifacts.read_json(folder / "config.json")
    if config["study"] != "vigil.director.v1" or not config["seeds"] or len(set(config["seeds"])) != len(config["seeds"]):
        raise ValueError("Expected a seeded native tactical experiment")
    games, rows, roles, examples = [], {}, {}, []
    for seed in config["seeds"]:
        names = f"match-{seed}.json", f"private-{seed}.json"
        if not set(names) <= files.keys():
            raise ValueError("Missing native record")
        game, data = (artifacts.read_json(folder / n, limit=8_000_000) for n in names)
        if game["seed"] != seed or len(game["participants"]) != config["seats"]:
            raise ValueError("Wrong seed or seat count")
        games.append(game)
        rows[seed] = measures(game, data)
        roles[seed] = game["fingerprint"]
        if config["policy"] == "train":
            examples.extend(training.restore(trace) for trace in data)
    if examples:
        if "policy.json" not in files:
            raise ValueError("Missing checksummed training policy")
        expected = {"study": "vigil.training.v1", "seeds": config["seeds"],
                    "policy": training.Tactics().fit(examples).export()}
        if artifacts.read_json(folder / "policy.json", limit=8_000_000) != expected:
            raise ValueError("Fitted table differs from recorded training decisions")
    grade = vigil_study.summarize(games)
    saved = artifacts.read_json(folder / "report.json")
    if not all(saved[k] == v for k, v in grade.items()):
        raise ValueError("Results differ from native records")
    return config, roles, rows, grade, artifacts.checksum(folder / "manifest.json")


def delta(rows, reference):
    compared = {}
    for metric in ("village_won", "villager_survival", "waiting_available_villager", "confirmed_per_min",
                   "recovered", "orders", "overrides", "attacks", "rescues", "shelters", "interrupts",
                   "watch_seconds_villager", "council_seconds_villager", "working_share", "observed_timeout"):
        def blocks(group):
            return {k: v[metric] for k, v in group.items()}
        compared[metric] = stats.paired(blocks(rows), blocks(reference))
    return compared


def common_source(folders):
    sources = [artifacts.verify(f)["source_sha256"] for f in folders]
    if not sources[0] or any(code != sources[0] for code in sources[1:]):
        raise ValueError("Native studies used different sources")
    return sources[0]


def routes(baseline, arms, output):
    if len(arms) != 1:
        raise ValueError("Expected a single renewal arm")
    sources = common_source([baseline, *arms])
    fixed, setups, first, summary, digest = check(baseline)
    renew, identity, second, report, signature = check(arms[0])
    if (fixed.get("keeper") is not True or "renew_routes" in fixed or fixed["policy"] != "rules"
            or fixed["model_sha256"] is not None or not fixed.get("assembly_sha256")
            or renew != {**fixed, "renew_routes": True} or identity != setups):
        raise ValueError("Expected paired Keeper watches differing only in route renewal")
    config = {"study": "vigil.routes.v1", "fixed": fixed, "renew": renew}
    result = {
        "fixed": {"summary": summary, "mean": means(first)},
        "renew": {"summary": report, "mean": means(second), "vs_fixed": delta(second, first)},
    }
    return publish(output, config, setups, sources, {"fixed": digest, "renew": signature},
                   {"fixed": first, "renew": second}, result)


def means(rows):
    return {k: fmean(s[k] for s in rows.values()) for k in next(iter(rows.values()))}


def execute(train, baseline, arms, output):
    sources = common_source([train, baseline, *arms])
    t, _, _, _, _ = check(train)
    base, setups, reference, _, _ = check(baseline)
    if (t["policy"] != "train" or base["policy"] != "rules" or not arms
            or any(c.get(k) for c in [t, base] for k in ("keeper", "renew_routes", "model_sha256"))):
        raise ValueError("Training and rules are required before comparing other arms")
    weights = train / "policy.json"
    vigil_study.load_model(weights, base["seeds"])
    policy_sha = artifacts.checksum(weights)
    keys = ("player_sha256", "seats", "seconds", "convene")
    if (any(t[k] != base[k] for k in keys) or set(t["seeds"]) & set(base["seeds"])
            or t.get("assembly_sha256") != base.get("assembly_sha256")):
        raise ValueError("Mismatched native settings or evaluation leakage")
    config = {"study": "vigil.comparison.v1", "training": t, "reference": base, "policy_sha256": policy_sha}
    participations, rows, manifests = {}, {}, {}
    for folder in [baseline, *arms]:
        c, identity, scores, results, checksum = check(folder)
        name = ("renew_" if c.get("renew_routes") else "") + ("keeper_" if c.get("keeper") else "") + c["policy"]
        expected = policy_sha if c["policy"] in {"q", "hybrid", "clone"} else None
        if (name in rows or identity != setups or any(c[k] != base[k] for k in keys)
                or c.get("assembly_sha256") != base.get("assembly_sha256")
                or c["model_sha256"] != expected or c["policy"] not in {"q", "hybrid", "clone", "rules"}):
            raise ValueError("Unpaired setups, duplicate arm or wrong fitted model")
        rows[name] = scores
        manifests[name] = checksum
        participations[name] = {"summary": results, "mean": means(scores), "vs_rules": delta(scores, reference)}
    return publish(output, config, setups, sources, manifests, rows, participations,
                   training=artifacts.checksum(train / "manifest.json"))


def publish(output, config, setups, sources, manifests, rows, participations, **extra):
    run = artifacts.Run(output, config)
    artifacts.save(run.path / "source-hashes.json", {"setups": setups, "manifests": manifests,
                   "sources": sources, **extra})
    artifacts.save(run.path / "blocks.json", stats.rounded(rows))
    report = stats.rounded({"study": config["study"], "config_sha256": run.config, "arms": participations})
    run.finish(report, [sys.modules[__name__], artifacts, stats, training, learning, vigil_study])
    artifacts.verify(output)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--train", type=Path)
    mode.add_argument("--routes", action="store_true", help="compare fixed and renewable Keeper routes")
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--arms", required=True, type=Path, nargs="+")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.routes:
        routes(args.baseline, args.arms, args.output)
    else:
        execute(args.train, args.baseline, args.arms, args.output)
