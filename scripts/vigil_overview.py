"""Count complete Vigil comparisons without showing scores while data are being collected."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path
import sys

from actor_research import artifacts as files
import verify_research
import vigil_progress
import vigil_results
from vigil_matrix import Panel


def schedules(directory):
    plans = {}
    for path in sorted(directory.glob("*.json")):
        if path.is_symlink():
            raise ValueError("Untrusted experiment path")
        raw = files.read_json(path)
        if raw.get("study") == "vigil.panel.v1":
            plans[path.stem] = Panel.model_validate(raw)
    return plans


def count(plans, archived, active):
    """Each scheduled room contributes at most once. Keep blocks separate from rooms."""
    if (not plans or len({files.digest(p.model_dump()) for p in plans.values()}) != len(plans)
            or not archived.keys() <= plans.keys() or not active.keys() <= plans.keys()
            or active.keys() & archived.keys()):
        raise ValueError("Expected unique unpublished panel names")
    result, totals = {}, Counter()
    for name, plan in plans.items():
        blocks = len(plan.seeds)
        rooms = blocks * len(plan.arms)
        row = dict(rooms=rooms, blocks=blocks, archived=0, checked=0, complete_blocks=0, unsealed=0, errors=0)
        if name in archived:
            if archived[name] != plan:
                raise ValueError("The archive does not use this schedule")
            row.update(archived=rooms, checked=rooms, complete_blocks=blocks)
        elif name in active:
            snap = vigil_progress.inspect(active[name], plan, 1)
            checks = snap["checks"]
            row.update(checked=checks.get("checked", 0), complete_blocks=snap["complete_blocks"],
                       unsealed=checks.get("unsealed", 0),
                       errors=sum(n for k, n in checks.items() if k not in ("pending", "checked", "unsealed")))
        row["pending"] = rooms - row["checked"] - row["unsealed"] - row["errors"]
        row["guests_checked"] = row["checked"] * plan.seats
        result[name] = row
        totals.update(row)
    return dict(study="vigil.overview.v1", panels=result, totals=dict(totals))


def installed(root, registry):
    """Compare verified, complete check groups against the current acceptance plan.

    Do not count runs in progress, or combine checks from different installations.
    Keep this opt-in so archived comparisons still work after the test plan changes.
    """
    from vigil_checks import GROUPS

    rows, totals = {}, Counter()
    entries = registry["archives"]
    family = "vigil-checks-"
    if {name for name in entries if name.startswith(family)} - {family + k for k in GROUPS}:
        raise ValueError("Unknown acceptance group")
    cohort, logs = {}, set()
    for group, plan in GROUPS.items():
        name = family + group
        cases = {k: asdict(c) for k, c in plan.items()}
        rooms, guests = len(cases), sum(c["seats"] for c in cases.values())
        present = name in entries
        if present:
            folder = root / name
            config = files.read_json(folder / "config.json")
            report = files.read_json(folder / "report.json")
            if (entries[name]["status"] != "field" or config["study"] != "vigil.checks.v1"
                    or config["group"] != group or files.digest(config["cases"]) != files.digest(cases)
                    or report["rooms"] != rooms or report["guests"] != guests
                    or report["checks"].keys() != cases.keys() or report["affected_rooms"]
                    or report["logs_sha256"] in logs):
                raise ValueError("Unexpected installed check or reused logs")
            logs.add(report["logs_sha256"])
            # Only some groups use the launcher or the local model.
            shared = {k: config[k] for k in ("build", "source", "runner", "seconds")}
            if group in ("play", "shared"):
                shared["table"] = config["table"]
            if group in ("local", "shared"):
                shared["weights"] = config["weights"]
            for key, value in shared.items():
                if not value or value != cohort.setdefault(key, value):
                    raise ValueError("Installed checks use different inputs")
        rows[group] = dict(rooms=rooms, guests=guests, archived=rooms if present else 0,
                           guests_archived=guests if present else 0)
        totals.update(rows[group])
    return dict(groups=rows, totals=dict(totals))


def practice(root, registry):
    """The home-game policy was revised after the installed-client study. Never pool the two."""
    from vigil_practice import CASES

    key = "vigil-practice"
    present = key in registry["archives"]
    rooms = len(CASES)
    if present:
        config = files.read_json(root / key / "config.json")
        if (registry["archives"][key]["status"] != "field" or config["study"] != "vigil.practice.v1"
                or files.digest(config["cases"]) != files.digest(CASES) or config["seats"] != 4):
            raise ValueError("Different home game plan")
    return dict(rooms=rooms, guests=rooms * 4, archived=rooms if present else 0,
                guests_archived=rooms * 4 if present else 0)


def overview(active, *, with_checks=False):
    plans = schedules(vigil_results.PLANS)
    docs = vigil_results.DOCS
    audited = verify_research.verify(docs)
    registry = files.read_json(docs / "evidence.json")
    archived = {}
    for name in registry["panels"]:
        folder = docs / "results" / vigil_results.archive_name(name)
        archived[name] = Panel.model_validate(files.read_json(folder / "config.json")["panel"])
    summary = count(plans, archived, active)
    if summary["totals"]["archived"] != audited["games"]:
        raise ValueError("The research index changed during verification")
    if with_checks:
        summary.update(study="vigil.overview.v3", acceptance=installed(docs / "results", registry),
                       practice=practice(docs / "results", registry))
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--active", action="append", nargs=2, metavar=("PANEL", "FOLDER"), default=[],
                        help="Also regrade an unpublished capture. Repeat for distinct panels.")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--with-checks", action="store_true",
                        help="Separately count installed-client checks and home game encounters.")
    parser.add_argument("--require-complete", action="store_true",
                        help="Require archival of all comparisons and installed-client checks. Implies --with-checks.")
    args = parser.parse_args(argv)
    try:
        active = {name: Path(folder) for name, folder in args.active}
        if len(active) != len(args.active):
            raise ValueError("Repeated panel")
        data = overview(active, with_checks=args.with_checks or args.require_complete)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, RuntimeError, ArithmeticError):
        print("Cannot verify schedules, publication index or active panels. "
              "Check each folder separately with vigil_progress.py.", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(data, sort_keys=True))
    else:
        print("Series              Archived   Checked / planned   Full starts   Unsealed   Errors")
        for name, d in [*data["panels"].items(), ("Total", data["totals"])]:
            print(f"{name:<18} {d['archived']:9} {d['checked']:9} / {d['rooms']:<7}"
                  f" {d['complete_blocks']:6} / {d['blocks']:<5} {d['unsealed']:7} {d['errors']:8}")
        print("Scheduled comparisons only. Training, pilots and offline replays excluded. "
              "Uninspected rooms remain pending.")
        if "acceptance" in data:
            checks = data["acceptance"]
            print("\nInstalled client      Cases archived / planned     Guest seats archived / planned")
            for name, d in [*checks["groups"].items(), ("Total", checks["totals"])]:
                print(f"{name:<20} {d['archived']:14} / {d['rooms']:<8}"
                      f" {d['guests_archived']:25} / {d['guests']}")
            home = data["practice"]
            print(f"\nHome game checks     {home['archived']:14} / {home['rooms']:<8}"
                  f" {home['guests_archived']:25} / {home['guests']}")
    if args.require_complete:
        for counts in (data["totals"], data["acceptance"]["totals"], data["practice"]):
            if counts["archived"] != counts["rooms"]:
                return 1
    return int(data["totals"]["errors"] > 0)


if __name__ == "__main__":
    sys.exit(main())
