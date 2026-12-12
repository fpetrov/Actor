"""Locate investigation bottlenecks and replay evidence at each civilian ballot."""
from __future__ import annotations

import argparse
from collections import Counter
import math
from pathlib import Path
import sys

from actor_research import artifacts, conversations, perspectives, stats
from actor_vigil import handbook, social_memory, supplies

import vigil_audit
import vigil_debrief
import vigil_matrix

BASE = Path(__file__).resolve().parents[1]
FINDINGS = {"sight_marked", "sight_clear"}
MONEY = ("mirrors", "mirror_coins", "mirror_attempts", "mirror_before_vote")
STAGES = ("no_attempt", "no_mirror", "no_use", "no_identity", "no_ballot", "timely")
TRADES = tuple("trade_" + t.id for t in handbook.handbook().trades)
COLUMNS = (*MONEY, *STAGES, "queried", "cards", "interrupted", "interrupted_seconds", "stranded_coins",
           *TRADES, "component_cards", "direct_purchases_attempted", "cancel_to_vote",
           "ballots", *(f"{kind}_{k}" for kind in ("private", "testimony")
                       for k in ("seen", "changed", "lost", "gained", "error", "without")))


def compare(p, roster, culprit, vote, memory):
    before = [e for e in p["events"] if e["revision"] <= vote["revision"]]
    estimate = perspectives.inference(p["ref"], roster, before, memory)
    counts = Counter(ballots=1)
    for label, exclude in (
        ("private", lambda e: e["voice"] in FINDINGS),
        ("testimony", lambda e: e["intent"] in ("mirror", "alibi") and not e["echo"]),
    ):
        kept = [e for e in before if not exclude(e)]
        if len(kept) == len(before):
            continue
        alt = perspectives.inference(p["ref"], roster, kept, memory)
        counts[label + "_seen"] += 1
        counts[label + "_changed"] += alt.suspect != estimate.suspect
        counts[label + "_lost"] += estimate.suspect == culprit != alt.suspect
        counts[label + "_gained"] += alt.suspect == culprit != estimate.suspect
        counts[label + "_error"] += estimate.brier(culprit)
        counts[label + "_without"] += alt.brier(culprit)
    return counts


def progress(p, culprit):
    economy = conversations.investigations(p, culprit)
    attempts = [a for a in p["actions"] if a["goal"] == "procure"]
    counts = Counter(mirror_attempts=len(attempts), **{k: economy[k] for k in MONEY if k != "mirror_attempts"})
    if not p["profile"].get("quotes"):
        if attempts:
            raise ValueError("Procurement without a quote")
        return counts
    counts["queried"] += 1
    for a in p["actions"]:
        if a["goal"] == "order" and (a["incident"] or "").startswith("card."):
            counts["cards"] += 1
            if not a["ok"]:
                counts["interrupted"] += 1
                counts["interrupted_seconds"] += a["seconds"]
    if not counts["mirrors"]:
        counts["stranded_coins"] += counts["mirror_coins"]
    # Furthest owner outcome across the watch. No imputation of the cause of a missing receipt.
    stage = next(k for k, present in zip(STAGES, (
        not attempts, not counts["mirrors"], not economy["mirror_checks"],
        not (economy["mirror_marks"] + economy["mirror_clear"]), not counts["mirror_before_vote"], True,
    ), strict=True) if present)
    counts[stage] += 1
    return counts


def opportunities(p, seat):
    """Exploratory breakdown. The frozen runner saves participants in lobby assignment order."""
    book = handbook.handbook()
    trade = book.trades[seat % 6]
    recipe, = (o for op, _, o in book.source("MirrorCharm") if op == "make")
    components = {p.item for p in recipe.ingredients}
    counts = Counter()
    if not p["profile"].get("quotes"):
        return counts
    counts["trade_" + trade.id] += 1
    for i, a in enumerate(p["actions"]):
        if a["goal"] == "order" and a["ok"] and (a["incident"] or "").startswith("card."):
            _, _, offer = a["incident"].split(".")
            counts["component_cards"] += book.order(seat % 6, int(offer)).reward in components
        if a["goal"] == "procure":
            op, row = supplies.deal(a["deal"])
            counts["direct_purchases_attempted"] += op == "buy" and row.item == "MirrorCharm"
            if not a["ok"] and a["reason"] == "cancelled" and i + 1 < len(p["actions"]):
                after = p["actions"][i + 1]
                counts["cancel_to_vote"] += after["goal"] == "vote" and after["day"] == a["day"]
    return counts


def collect(_seed, _name, people, config):
    if any(p["evicted"] for p in people):
        raise ValueError("Incomplete personal history")
    culprit, = (p["ref"] for p in people if p["summary"]["role"] != "villager")
    roster = sorted(p["ref"] for p in people)
    result = Counter({k: 0 for k in COLUMNS})
    for seat, p in enumerate(people):
        perspectives.verify_replay(p, roster, config["memory"])
        result.update(progress(p, culprit))
        result.update(opportunities(p, seat))
        if p["ref"] != culprit:
            for a in p["actions"]:
                if a["goal"] == "vote" and a["ok"]:
                    result.update(compare(p, roster, culprit, a, config["memory"]))
    return dict(result)


def aggregate(plan, blocks, cells):
    if set(blocks) != set(plan.arms) or set(cells) != set(blocks):
        raise ValueError("Different investigation arms")
    totals = {}
    for arm, rows in blocks.items():
        if set(rows) != {str(s) for s in plan.seeds} or set(rows) != set(cells[arm]):
            raise ValueError("Missing investigations")
        total = Counter()
        for seed, row in rows.items():
            if (set(row) != set(COLUMNS) or any(type(x) not in (float, int) or not math.isfinite(x)
                    or not 0 <= x <= 10000 or type(x) is float and not k.endswith(("_seconds", "_error", "_without"))
                    for k, x in row.items()) or any(cells[arm][seed][k] != row[k] for k in MONEY)
                    or not sum(row[k] for k in STAGES) == row["queried"] <= plan.seats - 1
                    or sum(row[k] for k in TRADES) != row["queried"]
                    or row["component_cards"] > row["cards"] - row["interrupted"]
                    or max(row["direct_purchases_attempted"], row["cancel_to_vote"]) > row["mirror_attempts"]
                    or row["interrupted"] > row["cards"] or row["stranded_coins"] > row["mirror_coins"]
                    or row["timely"] > row["mirror_before_vote"]):
                raise ValueError("Different funding or delivery outcome")
            for label in ("private_", "testimony_"):
                if not (row[label+"lost"] + row[label+"gained"] <= row[label+"changed"]
                        <= row[label+"seen"] <= row["ballots"]):
                    raise ValueError("Inconsistent suspicion totals")
            total.update(row)
        totals[arm] = dict(total)
    return stats.rounded(totals)


def run(scores, logs, output, root=None, replay=None):
    plan = vigil_matrix.Panel.model_validate(artifacts.read_json(BASE / "experiments/vigil-social/inquiry.json"))

    def fingerprint(path):
        return artifacts.verify(path).get("source_manifest_sha256") or artifacts.checksum(path / "manifest.json")

    cfg = dict(study="vigil.findings.v1", scores=fingerprint(scores), logs=fingerprint(logs))
    if replay:
        if "blocks.json" not in artifacts.verify(replay)["files_sha256"] or cfg != artifacts.read_json(replay / "config.json"):
            raise ValueError("Different sources")
        blocks = artifacts.read_json(replay / "blocks.json")
    else:
        vigil_audit.audited_panel(root, scores, logs, plan)
        _, data = vigil_debrief.blocks(root, scores, collect)
        blocks = {name: {str(s): row for s, row in rows.items()} for name, rows in data.items()}
    cells = artifacts.read_json(scores / "cells.json", 8_000_000)["values"]
    totals = aggregate(plan, blocks, cells)
    out = artifacts.Run(output, cfg)
    artifacts.save(output / "blocks.json", blocks)
    out.finish(dict(config_sha256=out.config, arms=totals),
               [sys.modules[__name__], perspectives, conversations, social_memory, handbook, supplies,
                vigil_matrix, vigil_debrief,
                vigil_audit, artifacts, stats])
    artifacts.verify(output)
    if replay:
        artifacts.match(replay, output, include=("blocks.json",))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--root", type=Path)
    mode.add_argument("--replay", type=Path)
    for name in ("scores", "logs", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    run(**vars(parser.parse_args()))
