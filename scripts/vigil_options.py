"""Reconcile Python's indexed market actions against independent Unity trades."""
from __future__ import annotations

import argparse
import vigil_catalogue
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from actor_research import artifacts
from actor_vigil import actions, handbook, pb, play, supplies

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "Agents Arena/Assets/FordFlat"
OPERATIONS = {"buy": pb.ACTION_KIND_BUY, "make": pb.ACTION_KIND_MAKE}
STATES = 512


def inventory(state):
    """Synthetic pockets only. Keep each item's original slot and the equipped stack."""
    if (set(state) != {"coins", "selected", "buy", "make", "items", "counts"}
            or any(type(state[k]) is not int for k in ("coins", "selected", "buy", "make"))
            or not 0 <= state["coins"] <= 999 or not 0 <= state["selected"] <= 5
            or any(type(state[k]) is not list or len(state[k]) != 5 for k in ("items", "counts"))):
        raise ValueError("Expected one purse and five synthetic pockets")
    pockets = []
    for slot, (name, n) in enumerate(zip(state["items"], state["counts"], strict=True), 1):
        if type(name) is not str or type(n) is not int or not 0 <= n <= 100:
            raise ValueError("Invalid item")
        if n:
            p = pb.Pocket(slot=slot, item=name, count=n)
            if not supplies.valid_stack(p):
                raise ValueError("Invalid stack")
            pockets.append(p)
        elif name != "None" or slot == state["selected"]:
            raise ValueError("Empty pocket cannot contain an item or be equipped")
    return pockets


def scene(state, op, number):
    stamp = pb.Stamp(round=1, day=1, phase="day", revision=number)
    watch = pb.WatchObservation(stamp=stamp, coins=state["coins"], selected=state["selected"],
                                available=[OPERATIONS[op]], inventory=inventory(state))
    return play.View(number, watch, pb.WorkObservation(stamp=stamp), pb.NearbyObservation(stamp=stamp),
                     pb.CouncilObservation(stamp=stamp))


def grade(data):
    if (set(data) != {"version", "seed", "states", "sha256"} or type(data["version"]) is not int
            or data["version"] != 1 or data["seed"] != 2239 or type(data["states"]) is not list
            or len(data["states"]) != STATES or not re.fullmatch("[0-9a-f]{64}", data["sha256"])):
        raise ValueError("Unexpected market exercise")
    result = {name: Counter() for name in OPERATIONS}
    b = handbook.handbook()
    digest = sha256()
    patterns = set()
    for row, state in enumerate(data["states"], 1):
        for op, stock in (("buy", b.shop), ("make", b.recipes)):
            v = scene(state, op, row)
            bag = supplies.Bag.read(v.watch)
            patterns.add((bag, state["coins"]))
            mask = actions.indexed_choices(v)
            if (state[op] != sum(1 << i for i in mask[op]) or any(indices for key, indices in mask.items() if key != op)):
                raise ValueError(f"Market action mismatch at {op} row {row}")
            for i, offer in enumerate(stock):
                legal = i in mask[op]
                paid = state["coins"] >= offer.coins
                stocked = all(bag.total(p.item) >= p.count for p in offer.ingredients)
                full = all(n for _, n in bag.slots)
                result[op].update(trials=1, accepted=int(legal), accepted_full=int(legal and full),
                                  money_only_errors=int(paid != legal),
                                  ignoring_space_errors=int((paid and stocked) != legal))
                coins = state["coins"] - (offer.coins if legal else 0)
                after = bag.trade(offer) if legal else bag
                if after is None:
                    raise ValueError("Accepted an impossible exchange")
                slots = "".join(f"/{item or 'None'}={n}" for item, n in after.slots)
                digest.update(f"{coins}/{after.selected}{slots}\n".encode("ascii"))
    if digest.hexdigest() != data["sha256"]:
        raise ValueError("A purse, item, count, ordering or selection differs from Unity")
    return {"cases": STATES, "unique": len(patterns), "transitions": digest.hexdigest(), "operations": result}


def execute(output, receipt, rules_version=3):
    if receipt.stat().st_size > 512_000:
        raise ValueError("Oversize Unity receipt")
    data = json.loads(receipt.read_text(encoding="utf-8-sig"))
    result = grade(data)
    cfg = {"study": "vigil.market.parity.v1", "unity": "6000.6.4f1", "fixture_seed": data["seed"],
           "catalogue": artifacts.digest(vigil_catalogue.catalogue(handbook.handbook(), rules_version)),
           "receipt": artifacts.digest(data), "source": {name: artifacts.checksum(SOURCE / name) for name in
               ("FordSatchel.cs", "FordVillageMarket.cs", "VigilMarketParity.cs")}}
    run = artifacts.Run(output, cfg)
    artifacts.save(output / "offers.json", data)
    run.finish({"config_sha256": run.config, **result}, [sys.modules[__name__], artifacts, actions,
                                                       handbook, play, supplies, vigil_catalogue])
    artifacts.verify(output)
    print(result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--receipt", type=Path, required=True)
    p.add_argument("--rules-version", type=int, choices=(2, 3), default=3)
    p.add_argument("--output", type=Path, required=True)
    execute(**vars(p.parse_args()))
