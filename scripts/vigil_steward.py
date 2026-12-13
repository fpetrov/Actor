"""Refit first-day choices on the readiness of all three civilians, then reserve new rosters."""
from __future__ import annotations

import argparse
from pathlib import Path

from actor_autonomy import trials
from actor_research import artifacts
from actor_vigil import morning
import vigil_matrix
import vigil_morning
import vigil_study


TRAINING = "dd764dd7ccc2574e68141441c8d50b3ef13c27b41061caf2126c10c3fd417d75"
TARGET = {
    "assembly": "78d2ce6094ad53cfadddc35707b3a501f044450b91ac2c45bd2b3670e5333b4a",
    "executable": "2d11eec7e036fc552a6a69bdb902387a402d3ced657188e9c87a35fe6bb245da",
}
SEEDS = tuple(2901 + 6 * k + offset for k in range(8) for offset in (0, 2))


def observations(seed, runs):
    """Keep one trial per matched civilian. Do not condition the return on the other seats' choices."""
    if (len(runs) != len(morning.ACTIONS) or any(len(row) != 4 for row in runs)
            or any(sum(p["role"] == "villager" for p in row) != 3 for row in runs)):
        raise ValueError("Need three assignments with three civilians each")
    returns = [sum(p["ready"] for p in row if p["role"] == "villager") / (3 * vigil_morning.LIMIT)
               for row in runs]
    for seat, records in enumerate(zip(*runs, strict=True)):
        trade = vigil_morning.trade(seed, seat)
        if (len({p["role"] for p in records}) != 1 or any(p["trade"] != trade for p in records)):
            raise ValueError("Profession or role changed between assignments")
        if records[0]["role"] != "villager" or {p["selected"] for p in records} != set(morning.ACTIONS):
            continue
        rewards = {p["selected"]: v for p, v in zip(records, returns, strict=True)}
        yield trials.Trial(f"start.{seed}", f"seat.{seat}", f"trade.{trade}", rewards)


def fit(folder):
    report = vigil_morning.verify(folder)
    config = artifacts.read_json(folder / "config.json")
    if (config["split"] != "train" or artifacts.checksum(folder / "report.json") != TRAINING):
        raise ValueError("Require the original training triplets")
    plan = vigil_morning.Plan.model_validate(config["plan"])
    if set(SEEDS).intersection(plan.train + plan.pilot + plan.test):
        raise ValueError("Opening schedules overlap")
    blocks = artifacts.read_json(folder / "blocks.json")
    samples = []
    for seed in plan.train:
        runs = [vigil_morning.check_rows(blocks[f"{seed}-{i}"]["seats"], plan, seed, i)
                for i in range(len(morning.ACTIONS))]
        samples.extend(observations(seed, runs))
    if len(samples) != report["totals"]["matched"]:
        raise ValueError("Eligibility changed in the refit")
    estimates = vigil_morning.policy(samples, plan, False)
    choices = [estimates.get(f"trade.{i}", {}).get("choice", morning.ACTIONS[0]) for i in range(morning.TRADES)]
    return dict(study="vigil.steward.v1", training=TRAINING, denominator=3, matched=len(samples),
                margin_ticks=plan.margin_ticks, minimum_starts=plan.minimum_starts,
                personal=report["choices"], choices=choices, by_trade=estimates,
                pooled=vigil_morning.policy(samples, plan, True)["pooled"])


def transfer(folder, build):
    if build != TARGET:
        raise ValueError("The shared-reward transfer requires the designated one-minute client")
    report = fit(folder)
    if (report["personal"] != ["provision"] * 6 or report["choices"] != ["provision"] + ["order"] * 5):
        raise ValueError("The fixed schedule assumes two distinct fitted opening policies")
    choices = dict(order=["order"] * 6, provision=report["personal"], selective=report["choices"])
    arms = {k: dict(first_jobs=actions, channels="personal") for k, actions in choices.items()}
    return vigil_matrix.Panel.model_validate(dict(study="vigil.panel.v1", seats=4, seconds=360,
        seeds=list(SEEDS), order_seed=239989, reference="order", arms=arms,
        opening_fit=TRAINING, team_fit=artifacts.digest(report))).model_dump()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training", required=True, type=Path)
    parser.add_argument("--player", type=Path, help="With a player, write the test schedule instead of fit estimates")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    data = transfer(args.training, vigil_study.identify(args.player)) if args.player else fit(args.training)
    artifacts.save(args.output, data)
    print("Canonical SHA-256", artifacts.digest(data))
