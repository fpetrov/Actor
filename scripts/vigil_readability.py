"""Compare verified desktop repaint traces without using transcripts or GPU estimates."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from actor_research import artifacts, stats
import vigil_frames


TOLERANCE_S = .05


def interval(words):
    # Match C# string.Length. The trace is intentionally missing the sender
    # and sentence order, so use a lower bound for the entire scheduled burst.
    units = len(words.encode("utf-16-le")) // 2
    return min(7.4, max(3.9, 2.7 + units * .058))


def reading(row, plan):
    n = row["received"]
    if (n != sum(len(b["lines"]) for b in plan["bursts"]) or not n
            or any(len(row[k]) != n for k in ("appearances", "on_screen_s", "continuous_s", "first_display_s"))):
        raise ValueError("Expected all labels including never-shown receipts")
    bounds = [min(map(interval, b["lines"])) for b in plan["bursts"] for _ in b["lines"]]
    def too_short(times):
        return sum(t < round(floor - TOLERANCE_S, 6) for t, floor in zip(times, bounds, strict=True))
    waits = [x for x in row["first_display_s"] if x is not None]
    return dict(received=n, missing=row["appearances"].count(0),
                interrupted=sum(a > 1 for a in row["appearances"]),
                short_total=too_short(row["on_screen_s"]), short_continuous=too_short(row["continuous_s"]),
                shortest_continuous_s=min(row["continuous_s"]), longest_wait_s=max(waits, default=None),
                **{k: row[k] for k in ("gap_p95_ms", "over_25_fraction", "label_mean_us", "label_p95_us")})


def verified(path):
    manifest = artifacts.verify(path)
    if "frames.json" not in manifest["files_sha256"]:
        raise ValueError("Missing verified display trace")
    cfg = artifacts.read_json(path / "config.json")
    inputs = artifacts.read_json(path / "frames.json", 16_000_000)
    rows = vigil_frames.report(cfg, inputs)
    if dict(config_sha256=manifest["config_sha256"], **rows) != artifacts.read_json(path / "report.json"):
        raise ValueError("Frame statistics differ from timings")
    if cfg["pilot"]:
        raise ValueError("Compare complete paired series only")
    result, setups = {}, {}
    for seed in cfg["plan"]["seeds"]:
        label = f"{seed}-busy"
        row = rows["rooms"][label]
        setups[seed] = (inputs[label]["setup"], *(row[k] for k in ("width", "height", "target", "vsync")))
        result[seed] = reading(row, cfg["plan"])
    return cfg, result, setups


def combine(control, candidate):
    baseline, before, initial = control
    new, after, setups = candidate
    if (baseline != dict(new, build=baseline["build"]) or before.keys() != after.keys()
            or initial != setups or baseline["build"]["assembly"] == new["build"]["assembly"]):
        raise ValueError("Compare distinct builds on the same starts, display and plan")
    comparisons = {}
    for key in next(iter(before.values())):
        def points(rows):
            return {s: r[key] for s, r in rows.items()}
        a, b = points(after), points(before)
        if None not in a.values() and None not in b.values():
            comparisons[key] = stats.paired(a, b)
    return stats.rounded(dict(before=before, after=after, after_minus_before=comparisons,
                              slack_s=TOLERANCE_S,
                              lower_bounds_s=[min(map(interval, b["lines"])) for b in new["plan"]["bursts"]]))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--before", type=Path, required=True)
    p.add_argument("--after", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(combine(verified(args.before), verified(args.after)), indent=2))
