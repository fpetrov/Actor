"""Separate temporary appearances from named treatment targets in finished native panels."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

from actor_research import artifacts as files, care
from actor_vigil import play
import vigil_audit
import vigil_aid_waits as waits
import vigil_debrief
import vigil_results

GROUPS = {
    "initial": ("channels", "agents", "live", "coordination", "routes", "inquiry", "professions", "reword",
                "care", "timing", "transfer", "verdict", "witness", "morning", "sharing", "response"),
    "followup": ("standby", "families-live", "warnings", "verdict-minute", "visits", "steward"),
}
STUDY = "vigil.recipients.v1"
FIELDS = ("approaches", "interventions", "guest", "resident", "unidentified", "anonymous_approaches",
          "anonymous_interventions", "anonymous_overlaps", "anonymous_near_completion")
CHECKED = ("successful_rescues", "resident_rescues", "player_rescues", "direct_interventions",
           "patient_visits", "overlap_visits")


def measure(people, *, timing=False):
    controlled = {p["ref"] for p in people}
    if (len(people) != len(controlled) or any(type(r) is not int or not play.identified(r) for r in controlled)
            or sum(p["summary"]["role"] == "villager" for p in people) != len(people) - 1):
        raise ValueError("Unexpected controlled roster")
    out = Counter(dict.fromkeys(FIELDS, 0))
    appearances = []
    for p in people:
        if p["summary"]["role"] != "villager":
            continue
        for a in p["actions"]:
            kind = a["goal"]
            if kind not in ("approach", "rescue"):
                continue
            ref = a["patient"]
            if (type(ref) is not int or ref <= 0 or ref == p["ref"] or type(a["ok"]) is not bool
                    or type(a["revision"]) is not int or a["revision"] <= 0):
                raise ValueError("Invalid observed treatment")
            field = "approaches" if kind == "approach" else "interventions"
            out[field] += 1
            if ref == play.BEAST:
                out["anonymous_" + field] += 1
                appearances.append((p["ref"], a))
            if kind == "rescue" and a["ok"]:
                if ref == play.BEAST:
                    out["unidentified"] += 1
                else:
                    out["guest" if ref in controlled else "resident"] += 1
    # Count only which historical match flags depended on the appearance
    # constant. They cannot establish identity or competition for one patient.
    for owner, a in appearances:
        near = [b for other, b in appearances if owner != other and a["day"] == b["day"]
                and a["phase"] == b["phase"] and abs(a["revision"] - b["revision"]) <= care.WINDOW]
        if a["goal"] == "approach":
            out["anonymous_overlaps"] += bool(near)
        else:
            out["anonymous_near_completion"] += any(b["goal"] == "rescue" and b["ok"] for b in near)
    result = dict(out)
    if timing:
        # Remove temporary targets before comparing jobs across observers.
        # Ignore return trips here, filtering them could change adjacency.
        named = [dict(p, actions=[a for a in p["actions"] if a["goal"] == "rescue"
                                  and a["patient"] != play.BEAST]) for p in people]
        result["named_timing"] = waits.compare(named)
    return result


def validate(row, cell):
    if (row.keys() != set(FIELDS) or any(type(v) is not int or not 0 <= v < 10**6 for v in row.values())):
        raise ValueError("Unexpected fields in recipient table")
    done = row["guest"] + row["resident"] + row["unidentified"]
    if (row["anonymous_approaches"] > row["approaches"]
            or not row["unidentified"] <= row["anonymous_interventions"] <= row["interventions"]
            or done - row["unidentified"] > row["interventions"] - row["anonymous_interventions"]
            or row["anonymous_overlaps"] > row["anonymous_approaches"]
            or row["anonymous_near_completion"] > row["anonymous_interventions"]
            or (row["anonymous_near_completion"] and not row["unidentified"])
            or type(cell["rescues"]) is not int or done != cell["rescues"]):
        raise ValueError("Observed jobs disagree with treatment counts")
    if any(k in cell for k in CHECKED):
        if (any(type(cell.get(k)) is not int for k in CHECKED)
                or done != cell["successful_rescues"] or row["interventions"] != cell["direct_interventions"]
                or row["approaches"] != cell["patient_visits"] or row["guest"] != cell["player_rescues"]
                or row["resident"] + row["unidentified"] != cell["resident_rescues"]
                or not row["anonymous_overlaps"] <= cell["overlap_visits"] <= row["approaches"]):
            raise ValueError("Historical off-roster attribution does not reconcile")


def inputs(root, registry, group):
    def source(label):
        folder = root / label
        return files.verify(folder).get("source_manifest_sha256") or files.checksum(folder / "manifest.json")
    cfg = dict(study=STUDY, group=group, window=care.WINDOW,
               panels={k: dict(scores=source(vigil_results.archive_name(k)), logs=source(registry[k]["logs"]))
                       for k in GROUPS[group]})
    if group == "initial":
        cfg.update(timings=source("vigil-aid-waits"), radii=list(waits.RADII))
    return cfg


def named_timing(arms, legacy):
    """Reconcile every bucket with the earlier authority-revision analysis."""
    records, cells = {}, {}
    for arm, rows in arms.items():
        records[arm], cells[arm] = {}, {}
        for seed, row in rows.items():
            adjusted = Counter(row["named_timing"])
            old = Counter(legacy[arm][seed])
            named = row["guest"] + row["resident"]
            if any(type(n) is not int or n < 1 for n in adjusted.values()):
                raise ValueError("Invalid identified timing count")
            for k in waits.OUTCOMES:
                excluded = old[k] - adjusted[k]
                delta = [old[f"{k}_within_{r}"] - adjusted[f"{k}_within_{r}"] for r in waits.RADII]
                if ([0, *delta, excluded] != sorted([0, *delta, excluded])
                        or not 0 <= old[k + "_us"] - adjusted[k + "_us"] <= excluded * 285_000_000):
                    raise ValueError("Unexplained anonymous timing adjustment")
            if (set(adjusted) & {"returns", "arrived", "followed_by_care"}
                    or any(n > old[k] for k, n in adjusted.items())
                    or sum(adjusted[k] for k in waits.OUTCOMES) != row["interventions"] - row["anonymous_interventions"]
                    or old["confirmed"] - adjusted["confirmed"] != row["unidentified"]
                    or sum(old[k] for k in waits.OUTCOMES) != row["interventions"]
                    or sum(old[k + "_within_" + str(care.WINDOW)] - adjusted[k + "_within_" + str(care.WINDOW)]
                           for k in waits.OUTCOMES) != row["anonymous_near_completion"]):
                raise ValueError("Unexplained differences in named treatment timing")
            records[arm][seed] = adjusted
            cells[arm][seed] = {"rescues": named}
    return waits.totals(records, cells)


def report(root, group, blocks):
    if set(blocks) != set(GROUPS[group]):
        raise ValueError("Incomplete cohort of panels")
    all_rooms, panels = Counter(), {}
    timing = files.read_json(root / "vigil-aid-waits" / "blocks.json") if group == "initial" else {}
    for name, arms in blocks.items():
        base = root / vigil_results.archive_name(name)
        cells = files.read_json(base / "cells.json", 8_000_000)["values"]
        if not arms or set(arms) != set(cells):
            raise ValueError("Missing treatment")
        total, by_arm = Counter(), {}
        for arm, rooms in arms.items():
            if not rooms or set(rooms) != set(cells[arm]):
                raise ValueError("Missing starting point")
            counts = Counter(rooms=len(rooms))
            for seed, data in rooms.items():
                row = dict(data)
                if name in waits.PANELS:
                    if type(row.pop("named_timing", None)) is not dict:
                        raise ValueError("Missing identified treatment timings")
                validate(row, cells[arm][seed])
                counts.update(row)
            by_arm[arm] = dict(counts)
            total.update(counts)
        panels[name] = dict(total=dict(total), arms=by_arm)
        if name in waits.PANELS:
            panels[name]["named_timing"] = named_timing(arms, timing[name])
        all_rooms.update(total)
    return dict(panels=panels, overall=dict(all_rooms))


def run(group, output, panel=None, replay=None):
    root = vigil_results.DOCS / "results"
    registry = files.read_json(root.parent / "evidence.json")["panels"]
    cfg = inputs(root, registry, group)
    if (replay is None) == (panel is None):
        raise ValueError("Require either local captures or a public replay")
    if replay is not None:
        if ("blocks.json" not in files.verify(replay)["files_sha256"]
                or files.digest(cfg) != files.digest(files.read_json(replay / "config.json"))):
            raise ValueError("Different treatment sources")
        blocks = files.read_json(replay / "blocks.json")
    else:
        if len(panel) != len(GROUPS[group]) or set(dict(panel)) != set(GROUPS[group]):
            raise ValueError("Supply one private folder per planned comparison")
        blocks = {}
        for key, path in panel:
            scores = root / vigil_results.archive_name(key)
            plan = vigil_results.Panel.model_validate(files.read_json(scores / "config.json")["panel"])
            audit = vigil_audit.audited_panel(Path(path), scores, root / registry[key]["logs"], plan)
            if audit != cfg["panels"][key]["logs"]:
                raise ValueError("Different native audit")
            _, rows = vigil_debrief.blocks(Path(path), scores,
                lambda _s, _n, people, _c: measure(people, timing=key in waits.PANELS))
            blocks[key] = {arm: {str(s): row for s, row in rooms.items()} for arm, rooms in rows.items()}
    summary = report(root, group, blocks)
    out = files.Run(output, cfg)
    files.save(out.path / "blocks.json", blocks)
    out.finish(dict(config_sha256=out.config, **summary),
               [sys.modules[__name__], vigil_audit, vigil_debrief, vigil_results, files, play, care, waits])
    files.verify(output)
    if replay is not None:
        files.match(replay, output, include=("blocks.json",))
    print(summary["overall"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", choices=GROUPS, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--panel", action="append", nargs=2, metavar=("NAME", "PRIVATE_ROOT"))
    source.add_argument("--replay", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    run(**vars(parser.parse_args()))
