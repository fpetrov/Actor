"""Regrade the development games without merging them into the held-out panel."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

from actor_research import artifacts, conversations
from actor_vigil import supplies


# Input order is fixed. The two diagnostic repeats have the same ordered starts.
CASES = {
    "regular": (True, [1000, 1001, 1002], False),
    "unrung": (False, [1003, 1004], False),
    "retry_unrung": (False, [1004, 1002], True),
    "retry_regular": (True, [1004, 1002], True),
}


def progress(players):
    """Same definitions for old and new traces. Wallet and mirror changes only."""
    counts = Counter()
    for p in players:
        if not p["profile"].get("quotes"):
            continue
        counts["interested"] += 1
        actions = p["actions"]
        cards = [a for a in actions if a["goal"] == "order" and (a["incident"] or "").startswith("card.")]
        counts["orders_started"] += len(cards)
        counts["orders_completed"] += sum(a["ok"] for a in cards)
        attempts = [a for a in actions if a["goal"] == "procure"]
        if not attempts:
            if any(event["voice"] in {"sight_rune", "sight_change", "sight_attack"} for event in p["events"]):
                counts["no_visit_and_sighting"] += 1
            elif any(not a["ok"] for a in cards):
                counts["no_visit_and_interrupted_order"] += 1
            else:
                counts["no_visit_other"] += 1
        for a in attempts:
            _, offer = supplies.deal(a["deal"])
            counts["attempts"] += 1
            if a["ok"]:
                counts["acknowledged"] += 1
            elif a["spent"] == a["mirrors"] == 0:
                counts["no_net_change"] += 1
            elif (offer.item == "MirrorCharm" and a["mirrors"] == offer.quantity
                  and a["spent"] == offer.coins):
                counts["mirror_without_success"] += 1
                counts["cost_without_success"] += a["spent"]
            else:
                counts["other_change"] += 1
    return dict(counts)


def read(root, case, starts):
    plan, seeds, corrected = CASES[case]
    meta = artifacts.verify(root)
    cfg = artifacts.read_json(root / "config.json")
    if cfg != dict(study="vigil.social.v2", seats=4, seconds=285, channels="personal", silent=False,
                   memory="evidence", conduct="express", seeds=seeds, renew=True, convene=plan, build=cfg["build"]):
        raise ValueError("Unexpected diagnostic configuration")
    matches, records = [], {}
    for seed in seeds:
        names = f"private-{seed}.json", f"match-{seed}.json"
        if not set(names) <= meta["files_sha256"].keys():
            raise ValueError("Missing verified trajectory")
        players, match = (artifacts.read_json(root / n, 16_000_000) for n in names)
        grade = conversations.grade(players)
        if (len(players) != 4 or any(bool(p.get("stock_deltas")) != corrected for p in players)
                or match["seed"] != seed or match["winner"] != players[0]["summary"]["result"]
                or any(match[k] != v for k, v in grade.items())
                or starts.setdefault(seed, match["fingerprint"]) != match["fingerprint"]):
            raise ValueError("Setup, grade or source does not match")
        matches.append(match)
        records[str(seed)] = dict(progress=progress(players), result=match["winner"],
            measures={k: n for k, n in grade["counts"].items()
                      if k.startswith("mirror") or k in ("correct_ballots", "civilian_ballots", "rescues")})
    report = dict(study=cfg["study"], config_sha256=meta["config_sha256"], **conversations.summary(matches))
    if artifacts.read_json(root / "report.json") != report:
        raise ValueError("Summary differs from reproduced counts")
    return cfg["build"], records


def run(paths, output):
    starts, reports, hashes = {}, {}, {}
    build = None
    for name in CASES:
        actual, reports[name] = read(paths[name], name, starts)
        if build and actual != build:
            raise ValueError("Different game builds")
        build = actual
        hashes[name] = artifacts.checksum(paths[name] / "manifest.json")
    study = artifacts.Run(output, dict(study="vigil.development.receipts.v1",
                                      inputs=hashes, build=build, conditions=CASES))
    study.finish(dict(config_sha256=study.config, results=reports),
                 [sys.modules[__name__], artifacts, conversations, supplies])
    artifacts.verify(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for case in CASES:
        parser.add_argument("--" + case.replace("_", "-"), type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(vars(args), args.output)
