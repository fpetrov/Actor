"""Retrospective delay analysis of the first two complete social panels."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import math
import sys

from actor_research import artifacts, care
import vigil_audit
import vigil_debrief
import vigil_results

STUDY = "vigil.aid_waits.v1"
PANELS = ("channels", "agents")
RADII = (0, 2, 4, 8, 12, care.WINDOW)
OUTCOMES = ("confirmed", "timeout", "other")


def compare(people):
    """Use the same authority's revision sequence. Never align private wound numbers."""
    rows = []
    counts = Counter()
    for person in people:
        if person["summary"]["role"] != "villager":
            continue
        actions = person["actions"]
        for i, row in enumerate(actions):
            if row["goal"] not in ("return", "rescue"):
                continue
            t = row["seconds"]
            if (type(row["ok"]) is not bool or row["ok"] != (row["reason"] == "completed")
                    or type(t) not in (float, int) or not math.isfinite(t) or not 0 <= t <= 285):
                raise ValueError("Invalid outcome or duration")
            where = row["day"], row["phase"]
            if row["goal"] == "return":
                counts["returns"] += 1
                counts["arrived"] += row["ok"]
                nxt = actions[i+1] if i+1 < len(actions) else None
                if (nxt and where == (nxt["day"], nxt["phase"])
                        and nxt["goal"] in ("approach", "rescue")):
                    counts["followed_by_care"] += 1
                continue
            if (type(row["revision"]) is not int or row["revision"] < 1 or type(row["patient"]) is not int
                    or row["patient"] <= 0 or row["patient"] == person["ref"]):
                raise ValueError("Missing patient or authority revision")
            rows.append((person["ref"], (*where, row["patient"]), row))

    for owner, key, row in rows:
        kind = "confirmed" if row["ok"] else "timeout" if row["reason"] == "observation_timeout" else "other"
        counts[kind] += 1
        counts[kind + "_us"] += round(row["seconds"] * 1_000_000)
        gap = min((abs(a["revision"] - row["revision"]) for ref, k, a in rows
                   if ref != owner and k == key and a["ok"]), default=math.inf)
        for radius in RADII:
            if gap <= radius:
                counts[f"{kind}_within_{radius}"] += 1
    return dict(+counts)


def totals(records, cells):
    sums = Counter()
    if set(records) != set(cells) or not records:
        raise ValueError("Incomplete study")
    allowed = {"returns", "arrived", "followed_by_care"}
    for kind in OUTCOMES:
        allowed.update((kind, kind + "_us", *(f"{kind}_within_{r}" for r in RADII)))
    for arm, group in records.items():
        if set(group) != set(cells[arm]) or not group:
            raise ValueError("Incomplete arm")
        for seed, raw in group.items():
            row = Counter(raw)
            if (not set(row) <= allowed or any(type(v) is not int or v < 1 for v in row.values())
                    or row["confirmed"] != cells[arm][seed]["rescues"]
                    or max(row["arrived"], row["followed_by_care"]) > row["returns"]
                    or row["returns"] + sum(row[k] for k in OUTCOMES) > 3 * 256):
                raise ValueError("Invalid rescue or return count")
            for kind in OUTCOMES:
                nested = [row[f"{kind}_within_{r}"] for r in RADII] + [row[kind]]
                if nested != sorted(nested) or row[kind + "_us"] > row[kind] * 285_000_000:
                    raise ValueError("Inconsistent revision window or accumulated delay")
            sums.update(row)
    return dict(sums)


def inputs(results, names):
    def source(name):
        folder = results / name
        return artifacts.verify(folder).get("source_manifest_sha256") or artifacts.checksum(folder / "manifest.json")
    return dict(study=STUDY, windows=list(RADII),
                panels={k: dict(scores=source(vigil_results.archive_name(k)), logs=source(names[k]["logs"]))
                        for k in PANELS})


def report(results, records):
    if set(records) != set(PANELS):
        raise ValueError("Expected both frozen panels")
    out = {}
    for k in PANELS:
        scores = results / vigil_results.archive_name(k)
        cells = artifacts.read_json(scores / "cells.json", 8_000_000)["values"]
        out[k] = totals(records[k], cells)
    return out


def run(channels, agents, output, docs):
    results = docs / "results"
    names = artifacts.read_json(docs / "evidence.json")["panels"]
    cfg = inputs(results, names)
    blocks = {}
    for k, root in zip(PANELS, (channels, agents), strict=True):
        scores = results / vigil_results.archive_name(k)
        plan = vigil_results.Panel.model_validate(artifacts.read_json(vigil_results.PLANS / f"{k}.json"))
        audit = vigil_audit.audited_panel(root, scores, results / names[k]["logs"], plan)
        if audit != cfg["panels"][k]["logs"]:
            raise ValueError("Changed audit")
        _, rows = vigil_debrief.blocks(root, scores, lambda _s, _n, people, _c: compare(people))
        blocks[k] = {a: {str(s): r for s, r in group.items()} for a, group in rows.items()}
    summary = report(results, blocks)
    out = artifacts.Run(output, cfg)
    artifacts.save(output / "blocks.json", blocks)
    out.finish(dict(config_sha256=out.config, panels=summary),
               [sys.modules[__name__], vigil_audit, vigil_debrief, vigil_results, artifacts, care])
    artifacts.verify(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--docs", type=Path, default=vigil_results.DOCS)
    for arg in (*PANELS, "output"):
        p.add_argument("--" + arg, type=Path, required=True)
    run(**vars(p.parse_args()))
