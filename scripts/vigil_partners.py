"""Audit movement after promises to stay together, on seven closed Vigil panels."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

from actor_research import artifacts as files
import vigil_audit
import vigil_debrief
import vigil_results


STUDY = "vigil.partners.v1"
PANELS = ("channels", "agents", "live", "coordination", "routes", "inquiry", "reword")
NEXT = ("approach", "return", "answer", "shelter", "survey", "accompany", "other", "none")
KEYS = ("agreements", "villager", "to_villager", "night", "any_walk", "arrived", "after", "kept",
        *("next_" + k for k in NEXT))


def participant(player):
    """Inspect only an owner's successful spoken acceptance, own echo and later jobs."""
    c = Counter()
    actions = player["actions"]
    revision = 0
    for a in actions:
        if type(a["ok"]) is not bool or a["revision"] < revision:
            raise ValueError("Inconsistent owner action order")
        revision = a["revision"]
        if a["goal"] == "accompany":
            c["any_walk"] += 1
            c["arrived"] += a["ok"]
    seen = set()
    for u in player["speech"]:
        if u["status"] != "succeeded" or u["choice"] != "along":
            continue
        # Restrict this diagnostic to at most one agreement per player-day.
        day = u["day"]
        if day in seen:
            raise ValueError("More than one acceptance in a day")
        seen.add(day)
        peer = u["target"]
        events = [e for e in player["events"] if e["day"] == day]
        me = player["ref"]
        offer = next((e for e in events if e["number"] == u["reply"] and not e["echo"]
                      and e["intent"] == "stay" and e["source"] == peer and e["target"] == me
                      and e["revision"] <= u["revision"]), None)
        echo = next((e for e in events if e["number"] > u["reply"] and e["echo"]
                     and e["intent"] == "along" and e["source"] == me and e["target"] == peer
                     and e["revision"] >= u["revision"] and e["voice"] == u["voice"]), None)
        if me == peer or not offer or not echo:
            raise ValueError("Missing agreement at the volunteer")
        c["agreements"] += 1
        c["villager"] += player["summary"]["role"] == "villager"
        c["night"] += u["phase"] == "night"
        subsequent = [a for a in actions if a["day"] == day and a["revision"] >= echo["revision"]]
        first = subsequent[0]["goal"] if subsequent else "none"
        c["next_" + (first if first in NEXT else "other")] += 1
        walks = [a for a in subsequent if a["goal"] == "accompany"]
        c["after"] += bool(walks)
        c["kept"] += any(a["ok"] and a.get("escort") == peer for a in walks)
    return c


def measure(people):
    c = sum((participant(p) for p in people), Counter())
    villagers = {p["ref"] for p in people if p["summary"]["role"] == "villager"}
    c["to_villager"] = sum(u["target"] in villagers for p in people for u in p["speech"]
                           if u["status"] == "succeeded" and u["choice"] == "along")
    return {k: v for k, v in c.items() if v}


def inputs(results, registry):
    def source(archive):
        folder = results / archive
        return files.verify(folder).get("source_manifest_sha256") or files.checksum(folder / "manifest.json")

    return dict(study=STUDY, panels={name: dict(scores=source(vigil_results.archive_name(name)),
                logs=source(registry[name]["logs"]), beliefs=source(registry[name]["beliefs"])) for name in PANELS})


def totals(records, beliefs, scores):
    if not scores or set(records) != set(beliefs) or set(records) != set(scores):
        raise ValueError("Require all treatments")
    total = Counter()
    for arm, blocks in records.items():
        if not blocks or set(blocks) != set(beliefs[arm]):
            raise ValueError("Require every start")
        aggregate = Counter()
        for seed, raw in blocks.items():
            if not isinstance(raw, dict):
                raise ValueError("Invalid movement block")
            row = Counter(raw)
            n = row["agreements"]
            ref = beliefs[arm][seed]
            if (not set(raw) <= set(KEYS)
                    or any(type(v) is not int or not 0 < v <= 4 * 256 for v in row.values())
                    or n != ref.get("pledges_stay", 0) or row["kept"] != ref.get("fulfilled_stay", 0)
                    or max(row["night"], row["villager"], row["to_villager"]) > n
                    or sum(row["next_" + k] for k in NEXT) != n
                    or not row["next_accompany"] <= row["after"] <= n - row["next_none"]
                    or not row["kept"] <= row["after"] <= row["any_walk"]
                    or not row["kept"] <= row["arrived"] <= row["any_walk"]):
                raise ValueError("Inconsistent movement or commitment count")
            aggregate.update(row)
        if aggregate["arrived"] != scores[arm]["goals"].get("accompany", 0):
            raise ValueError("Confirmed movements differ from native scores")
        total.update(aggregate)
    return {k: total[k] for k in KEYS}


def report(results, registry, blocks):
    if set(blocks) != set(PANELS):
        raise ValueError("Missing panel in partner study")
    panels = {}
    overall = Counter()
    for k in PANELS:
        folder = results / vigil_results.archive_name(k)
        scores = files.read_json(folder / "report.json", 8_000_000)["totals"]
        beliefs = files.read_json(results / registry[k]["beliefs"] / "blocks.json", 8_000_000)
        panels[k] = totals(blocks[k], beliefs, scores)
        overall.update(panels[k])
    return dict(panels=panels, overall=dict(overall))


def run(output, panel=None, replay=None):
    docs = vigil_results.DOCS
    results = docs / "results"
    registry = files.read_json(docs / "evidence.json")["panels"]
    cfg = inputs(results, registry)
    if replay:
        if ("blocks.json" not in files.verify(replay)["files_sha256"]
                or cfg != files.read_json(replay / "config.json")):
            raise ValueError("Different comparison inputs")
        blocks = files.read_json(replay / "blocks.json")
    else:
        if len(panel) != len(PANELS) or set(dict(panel)) != set(PANELS):
            raise ValueError("Require one private root per original panel")
        blocks = {}
        for name, path in panel:
            root = Path(path)
            scores = results / vigil_results.archive_name(name)
            plan = vigil_results.Panel.model_validate(files.read_json(scores / "config.json")["panel"])
            audit = vigil_audit.audited_panel(root, scores, results / registry[name]["logs"], plan)
            if audit != cfg["panels"][name]["logs"]:
                raise ValueError("Unexpected log audit")
            _, values = vigil_debrief.blocks(root, scores, lambda _s, _n, people, _c: measure(people))
            blocks[name] = {a: {str(s): r for s, r in g.items()} for a, g in values.items()}
    summary = report(results, registry, blocks)
    out = files.Run(output, cfg)
    files.save(output / "blocks.json", blocks)
    out.finish(dict(config_sha256=out.config, **summary),
               [sys.modules[__name__], vigil_audit, vigil_debrief, vigil_results, files])
    files.verify(output)
    if replay:
        files.match(replay, output, include=("blocks.json",))
    print(summary["overall"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--replay", type=Path)
    src.add_argument("--panel", nargs=2, action="append", metavar=("NAME", "PRIVATE_ROOT"))
    p.add_argument("--output", type=Path, required=True)
    run(**vars(p.parse_args()))
