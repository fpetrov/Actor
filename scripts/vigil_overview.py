"""Count complete Vigil comparisons without showing scores while data are being collected."""
from __future__ import annotations

import argparse
from collections import Counter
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


def overview(active):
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
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--active", action="append", nargs=2, metavar=("PANEL", "FOLDER"), default=[],
                        help="Also regrade an unpublished capture. Repeat for distinct panels.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        active = {name: Path(folder) for name, folder in args.active}
        if len(active) != len(args.active):
            raise ValueError("Repeated panel")
        data = overview(active)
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
    return int(data["totals"]["errors"] > 0)


if __name__ == "__main__":
    sys.exit(main())
