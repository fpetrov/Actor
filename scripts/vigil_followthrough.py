"""Relate a cancelled movement to the very next confirmed act in a complete watch."""
from __future__ import annotations

import argparse
from collections import Counter
from itertools import product
from pathlib import Path
import re
import sys

from actor_research import artifacts as files, conversations
import vigil_audit
import vigil_debrief
import vigil_matrix

STUDY = "vigil.routes.followthrough.v1"
KINDS = ("approach", "civilian_other", "pursue", "marked_other")
SUFFIXES = ("completed", "cancelled", "other")
STEPS = ("next_confirmed", "next_failed", "different", "unobserved")
LIMIT = 256 * 4


def checked_player(p):
    """The panel grade independently validates owner-local links to earlier jobs."""
    if p["summary"]["role"] not in ("villager", "vampire", "werewolf"):
        raise ValueError("Unrecognized role in the route study")
    civil = p["summary"]["role"] == "villager"
    conversations.renewals(p, Counter(), civil)
    data = Counter()
    actions = p["actions"]
    for i, a in enumerate(actions):
        primary = "approach" if civil else "pursue"
        if a["goal"] in ("approach", "pursue") and a["goal"] != primary:
            raise ValueError("Movement does not belong to this role")
        if a["goal"] == primary:
            kind = primary
        elif a["renews"] is not None:
            kind = "civilian_other" if civil else "marked_other"
        else:
            continue
        if type(a["ok"]) is not bool or a["ok"] != (a["reason"] == "completed"):
            raise ValueError("Inconsistent movement outcome")
        if kind == "approach" and (type(a["patient"]) is not int or a["patient"] <= 0 or not re.fullmatch(
                rf"patient\.{a['patient']}\.[1-9][0-9]*", a["incident"] or "")):
            raise ValueError("Approach must have a visible patient and a sighting number")
        link = "initial" if a["renews"] is None else "renewed"
        status = a["reason"] if a["reason"] in SUFFIXES else "other"
        prefix = f"{kind}.{link}.{status}"
        if kind != primary:
            data[prefix] += 1
            continue
        b = actions[i+1] if i+1 < len(actions) else None
        if b is None or b["segment"] != a["segment"]:
            next_step = "unobserved"
        else:
            if (b["revision"] < a["revision"] or b["day"] != a["day"] or b["phase"] != a["phase"]
                    or type(b["ok"]) is not bool or b["ok"] != (b["reason"] == "completed")):
                raise ValueError("Next act outside observation order or segment")
            aligns = (b["goal"] == "rescue" and b["patient"] == a["patient"]
                      and b["incident"] == a["incident"]) if civil else b["goal"] == "lunge"
            next_step = "different" if not aligns else "next_confirmed" if b["ok"] else "next_failed"
        data[prefix + "." + next_step] += 1
    return data


def allowed():
    keys = set()
    for kind, status in product(KINDS, SUFFIXES):
        if kind.endswith("_other"):
            keys.add(f"{kind}.renewed.{status}")
        else:
            for action, step in product(("initial", "renewed"), STEPS):
                keys.add(f"{kind}.{action}.{status}.{step}")
    return keys


def report(plan, blocks, cells):
    if set(blocks) != set(plan.arms) or set(cells) != set(plan.arms):
        raise ValueError("Expected the complete route panel")
    arms = {}
    known = allowed()
    for arm in blocks:
        rows = blocks[arm]
        if set(rows) != {str(s) for s in plan.seeds} or set(rows) != set(cells[arm]):
            raise ValueError("Missing route blocks")
        aggregate = Counter()
        for seed, row in rows.items():
            if (not set(row) <= known or any(type(n) is not int or n < 1 for n in row.values())
                    or sum(row.values()) > LIMIT):
                raise ValueError("Invalid movement counts")
            for team, kind in (("civilian", "approach"), ("marked", "pursue")):
                matches = {k: v for k, v in row.items()
                           if k.startswith((kind + ".renewed.", team + "_other.renewed."))}
                done = sum(v for k, v in matches.items() if k.split(".")[2] == "completed")
                scores = cells[arm][seed]
                if done != scores[team + "_finished"] or sum(matches.values()) != scores[team + "_retried"]:
                    raise ValueError("Renewal totals disagree with the original match")
            aggregate.update(row)
        arms[arm] = dict(aggregate)
    return dict(arms=arms)


def run(root, scores, logs, output):
    plan = vigil_matrix.Panel.model_validate(files.read_json(
        Path(__file__).resolve().parents[1] / "experiments/vigil-social/routes.json"))
    audit = vigil_audit.audited_panel(root, scores, logs, plan)

    def collect(seed, name, people, config):
        return dict(sum((checked_player(p) for p in people), Counter()))

    _, blocks = vigil_debrief.blocks(root, scores, collect)
    blocks = {k: {str(s): row for s, row in records.items()} for k, records in blocks.items()}
    cells = files.read_json(scores / "cells.json", 8_000_000)["values"]
    result = report(plan, blocks, cells)
    original = files.verify(scores).get("source_manifest_sha256") or files.checksum(scores / "manifest.json")
    out = files.Run(output, dict(study=STUDY, scores=original, logs=audit))
    files.save(output / "blocks.json", blocks)
    out.finish(dict(config_sha256=out.config, **result),
               [sys.modules[__name__], conversations, vigil_audit, vigil_debrief, vigil_matrix, files])
    files.verify(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "scores", "logs", "output"):
        p.add_argument("--" + key, type=Path, required=True)
    run(**vars(p.parse_args()))
