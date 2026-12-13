"""What happened to first-night walks towards wounded people after the vote?"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

from actor_research import artifacts as files
import vigil_audit
import vigil_debrief
import vigil_results

STUDY = "vigil.retreat.v1"
PANELS = ("agents", "care", "channels", "coordination", "inquiry", "live", "professions",
          "reword", "routes", "timing", "transfer", "witness")
WIDTH = 36
AGES = ("early", "middle", "late", "outside")
NEXT = ("same_walk", "same_aid", "other_walk", "other_aid", "missing")
FIELDS = {"starts", "cancelled", "turned", "sheltered", "warnings", "listeners", "recent", "recent_turn",
          "changed", "changed_cancel", "changed_turn", "changed_known", "same_incident", "same_person",
          "immediate", "cancelled_us", *NEXT, *AGES, *(a + "_turn" for a in AGES)}


def age(revision, first):
    if first is None or revision < first:
        return "outside"
    return AGES[min(3, (revision-first) // WIDTH)]


def measure(people):
    """Count each approach and follow the selected patient only within the same observer."""
    c = Counter()
    roster = {p["ref"] for p in people}
    for p in people:
        if p["summary"]["role"] != "villager":
            continue
        at, = [a["revision"] for a in p["actions"] if a["day"] == 1 and a["goal"] == "vote" and a["ok"]]
        receipts = [r for r in p["events"] if r["revision"] > at]
        first = next((r["revision"] for r in receipts if r["suspect_after"] != r["suspect_before"]), None)
        warnings = [e["revision"] for e in receipts if e["source"] in roster and e["source"] != p["ref"]
                    and e["voice"] == "call" and e["intent"] == "danger" and e["day"] == 1 and e["phase"] == "night"]
        c["warnings"] += len(warnings)
        c["listeners"] += bool(warnings)
        rows = [a for a in p["actions"] if a["revision"] > at]
        if any(a["revision"] > b["revision"] for a, b in zip(rows, rows[1:])):
            raise ValueError("Unordered decisions")
        after = next((i for i, a in enumerate(rows) if first is not None and a["revision"] > first), None)
        for i, a in enumerate(rows):
            if a["goal"] != "approach":
                continue
            ref, wound = a["patient"], a.get("incident")
            if (a["day"] != 1 or a["phase"] != "night" or type(ref) is not int or ref <= 0 or ref == p["ref"]
                    or wound and not wound.startswith(f"patient.{ref}.")):
                raise ValueError("Expected a first-night approach to a visible patient")
            c["starts"] += 1
            when = age(a["revision"], warnings[0] if warnings else None)
            recent = any(0 <= a["revision"] - r < WIDTH for r in warnings)
            c[when] += 1
            c["recent"] += recent
            c["changed"] += i == after
            if a["reason"] != "cancelled":
                continue
            c["cancelled"] += 1
            rest = rows[i+1:]
            following = rest[0] if rest else None
            turn = bool(following and following["goal"] == "shelter")
            if i == after:
                c["changed_cancel"] += 1
                c["changed_turn"] += turn
                c["changed_known"] += bool(wound)
                def success(job):
                    return (job["goal"] == "rescue" and job["patient"] == ref and job["ok"]
                            and (not wound or wound == job.get("incident")))
                c["immediate"] += bool(following and success(following))
                c["same_incident" if wound else "same_person"] += any(map(success, rest))
            if not turn:
                continue
            c["turned"] += 1
            c["cancelled_us"] += round(1_000_000 * a["seconds"])
            c["sheltered"] += following["ok"]
            c[when + "_turn"] += 1
            c["recent_turn"] += recent
            nxt = next((r for r in rest[1:] if r["goal"] in ("approach", "rescue")), None)
            if nxt:
                c[("same_" if nxt["patient"] == ref else "other_")
                  + ("walk" if nxt["goal"] == "approach" else "aid")] += 1
            else:
                c["missing"] += 1
    return dict(+c)


def validate(row, late):
    if (not set(row) <= FIELDS or any(type(v) is not int or not 0 < v <= 10**10 for v in row.values())):
        raise ValueError("Unexpected retrospective fields")
    c = Counter(row)
    n, turns, m = c["starts"], c["turned"], c["changed_cancel"]
    if (not c["sheltered"] <= turns <= c["cancelled"] <= n <= 256*3
            or c["cancelled_us"] > 360_000_000 * turns or c["listeners"] > min(c["warnings"], 3)
            or c["warnings"] > 4096*3 or bool(c["listeners"]) != bool(c["warnings"])
            or not c["listeners"] and c["early"] + c["middle"] + c["late"] + c["recent"]
            or sum(c[k] for k in NEXT) != turns or sum(c[k] for k in AGES) != n
            or any(c[k + "_turn"] > c[k] for k in AGES)
            or sum(c[k + "_turn"] for k in AGES) != turns
            or not c["early_turn"] <= c["recent_turn"] <= turns or not c["early"] <= c["recent"] <= n
            or not c["early"] - c["early_turn"] <= c["recent"] - c["recent_turn"] <= n - turns):
        raise ValueError("Inconsistent walk or warning counts")
    if (c["changed"] != late["words"]["approach"] + late["sights"]["approach"]
            or not c["changed_turn"] <= min(m, turns) or m > min(c["changed"], c["cancelled"])
            or c["changed"] > min(n, 3) or m - c["changed_turn"] > c["cancelled"] - turns
            or c["same_incident"] > c["changed_known"] or c["same_person"] > m - c["changed_known"]
            or c["immediate"] > min(m-c["changed_turn"], c["same_incident"] + c["same_person"])):
        raise ValueError("Changed belief and subsequent aid counts disagree")


def inputs(root, names):
    def source(name):
        folder = root / name
        return files.verify(folder).get("source_manifest_sha256") or files.checksum(folder / "manifest.json")
    return dict(study=STUDY, revisions=WIDTH, panels={k: dict(scores=source(vigil_results.archive_name(k)),
        logs=source(names[k]["logs"]), later=source("vigil-later-" + k)) for k in PANELS})


def report(root, blocks):
    if set(blocks) != set(PANELS):
        raise ValueError("Require all discovery panels")
    overall, panels = Counter(), {}
    for name, groups in blocks.items():
        late = files.read_json(root / ("vigil-later-" + name) / "blocks.json")
        if set(late) != set(groups):
            raise ValueError("Missing treatment")
        counts = Counter()
        for arm, rooms in groups.items():
            if set(rooms) != set(late[arm]):
                raise ValueError("Missing start")
            for seed, row in rooms.items():
                validate(row, late[arm][seed])
                counts.update(row)
        panels[name] = dict(counts)
        overall.update(counts)
    return dict(overall=dict(overall), panels=panels)


def run(output, panel=None, replay=None):
    docs = vigil_results.DOCS
    root = docs / "results"
    names = files.read_json(docs / "evidence.json")["panels"]
    cfg = inputs(root, names)
    if replay:
        if ("blocks.json" not in files.verify(replay)["files_sha256"]
                or cfg != files.read_json(replay / "config.json")):
            raise ValueError("Different study or parents")
        blocks = files.read_json(replay / "blocks.json")
    else:
        if len(panel) != len(PANELS) or set(dict(panel)) != set(PANELS):
            raise ValueError("Supply one private root per panel")
        blocks = {}
        for key, path in panel:
            scores = root / vigil_results.archive_name(key)
            plan = vigil_results.Panel.model_validate(files.read_json(scores / "config.json")["panel"])
            audit = vigil_audit.audited_panel(Path(path), scores, root / names[key]["logs"], plan)
            if audit != cfg["panels"][key]["logs"]:
                raise ValueError("Different native audit")
            _, rows = vigil_debrief.blocks(Path(path), scores, lambda _s, _n, people, _c: measure(people))
            blocks[key] = {a: {str(s): row for s, row in group.items()} for a, group in rows.items()}
    summary = report(root, blocks)
    result = files.Run(output, cfg)
    files.save(output / "blocks.json", blocks)
    result.finish(dict(config_sha256=result.config, **summary),
                  [sys.modules[__name__], vigil_audit, vigil_debrief, vigil_results, files])
    files.verify(output)
    if replay:
        files.match(replay, output, include=("blocks.json",))
    print(summary["overall"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--panel", nargs=2, action="append", metavar=("NAME", "PRIVATE_ROOT"))
    src.add_argument("--replay", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    run(**vars(parser.parse_args()))
