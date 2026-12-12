"""Verify trade shortfalls and single-pocket alternatives against Unity Play Mode."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

from actor_research import artifacts
from actor_vigil import handbook, supplies

import vigil_options

SOURCE = vigil_options.ROOT / "docs/research/results/vigil-options"


def reconcile(data, receipt):
    if (set(receipt) != {"version", "seed", "bags", "attempts", "sha256"}
            or any(type(receipt[k]) is not int for k in ("version", "seed", "bags", "attempts"))
            or receipt["version"] != 1 or receipt["seed"] != data["seed"] or receipt["bags"] != len(data["states"])):
        raise ValueError("Different market exercise")
    book = handbook.handbook()
    digest, attempts = sha256(), 0
    totals = {"buy": Counter(), "make": Counter()}
    for i, row in enumerate(data["states"], 1):
        bag = supplies.Bag.read(vigil_options.scene(row, "buy", i).watch)
        for op, offers in (("buy", book.shop), ("make", book.recipes)):
            for j, offer in enumerate(offers):
                gap = supplies.diagnose(bag, offer, row["coins"])
                if gap.feasible != bool(row[op] & (1 << j)):
                    raise ValueError(f"Wrong initial diagnosis in {op} row {i}")
                mask = sum(1 << (slot - 1) for slot in gap.select)
                trials = sum(bool(n) for _, n in bag.slots) if gap.fits is False else 0
                digest.update(f"{gap.coins}/{int(not gap.ingredients)}/{int(gap.fits is True)}/{mask}\n".encode("ascii"))
                attempts += 2 + trials
                totals[op].update(
                    offers=1, accepted=int(gap.feasible), materials_short=int(bool(gap.ingredients)),
                    money_alone=int(gap.fits is True and gap.coins > 0),
                    space_alone=int(gap.fits is False and not gap.coins),
                    money_and_space=int(gap.fits is False and gap.coins > 0),
                    selections_tried=trials, selections_succeeded=len(gap.select),
                    one_selection=int(bool(gap.select) and not gap.coins),
                    selection_and_money=int(bool(gap.select) and gap.coins > 0))
    if attempts != receipt["attempts"] or digest.hexdigest() != receipt["sha256"]:
        raise ValueError("A funding or pocket counterfactual disagrees with Unity")
    return dict(attempts=attempts, outcomes=digest.hexdigest(), operations=totals)


def execute(receipt, output):
    artifacts.verify(SOURCE)
    data = artifacts.read_json(SOURCE / "offers.json")
    if receipt.stat().st_size > 1024:
        raise ValueError("Oversize receipt")
    checks = json.loads(receipt.read_text(encoding="utf-8-sig"))
    result = reconcile(data, checks)
    cfg = {"study": "vigil.repair.v1", "offers": artifacts.checksum(SOURCE / "offers.json"),
           "receipt": artifacts.digest(checks), "unity": "6000.6.4f1",
           "source": {name: artifacts.checksum(vigil_options.SOURCE / name) for name in
                     ("FordSatchel.cs", "FordVillageMarket.cs", "VigilMarketParity.cs", "VigilTradeProof.cs")}}
    run = artifacts.Run(output, cfg)
    artifacts.save(output / "advice.json", checks)
    run.finish({"config_sha256": run.config, **result}, [sys.modules[__name__], artifacts, vigil_options,
                                                        handbook, supplies])
    artifacts.verify(output)
    print(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    execute(**vars(parser.parse_args()))
