"""Does addressed conversation predict a peer's sealed ballot better than public discussion?"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import math
from pathlib import Path
import sys

from actor_research import ambiguity, artifacts as files, horizons, intentions, matched, perspectives, stats
from actor_vigil import audience, dialogue, events, expectation, social_memory
import verify_research
import vigil_audit
import vigil_debrief
import vigil_matrix

REPO = Path(__file__).resolve().parents[1]
PANELS = ("channels", "coordination", "timing")
DECLARATIONS = (*PANELS, "agents", "professions", "transfer")
FIELDS = {"pairs", "abstained"} | {
    model + "_" + k for model in horizons.MODELS for k in ("named", "abstained", "incorrect_name", "distance")
}
TOLERANCE = .000005


def correct(c, name):
    return c[name + "_named"] + c[name + "_abstained"]


def validate(raw):
    if "all" not in raw or not raw.keys() <= set(horizons.SUBSETS):
        raise ValueError("Unexpected forecast subsets")
    rows = {key: Counter(raw.get(key, {})) for key in horizons.SUBSETS}
    all_pairs = rows["all"]
    if all_pairs["pairs"] not in (0, 2, 6):
        raise ValueError("Expected pairs of at most three first-day voters")
    for group, row in rows.items():
        if (not row.keys() <= FIELDS or any(type(v) not in (int, float) or not 0 <= v <= 12
                or not math.isfinite(v) or type(v) is float and not k.endswith("_distance")
                or v > all_pairs[k] + TOLERANCE for k, v in row.items())):
            raise ValueError("Invalid or unrecognized public measurement")
        n, silent = row["pairs"], row["abstained"]
        if (not silent <= n or row["prior_abstained"] != silent or row["prior_named"]
                or row["prior_incorrect_name"] or group == "wrong_ballot" and silent
                or n - silent > all_pairs["pairs"] - all_pairs["abstained"]):
            raise ValueError("Inconsistent ballot denominator")
        for name in horizons.MODELS:
            if (row[name + "_distance"] > 2*n + TOLERANCE or row[name + "_named"] > n - silent
                    or row[name + "_abstained"] > silent
                    or correct(row, name) + row[name + "_incorrect_name"] > n):
                raise ValueError("Inconsistent forecast outcomes")
    if any(abs(sum(rows[s][k] for s in horizons.STAGES) - all_pairs[k]) > TOLERANCE for k in FIELDS):
        raise ValueError("Unaccounted private observations")
    if (rows["observer_only"]["pairs"] != rows["listener_only"]["pairs"]
            or any(rows[s]["pairs"] % 2 for s in ("both", "neither"))
            or rows["wrong_ballot"]["pairs"] % (2 if all_pairs["pairs"] == 6 else 1)):
        raise ValueError("Missing reciprocal forecasts")
    changed = rows["changed"]
    if (correct(changed, "shared") + correct(changed, "public") > changed["pairs"]
            or any(all_pairs["shared_" + k] - changed["shared_" + k] !=
                   all_pairs["public_" + k] - changed["public_" + k]
                   for k in ("abstained", "named", "incorrect_name"))):
        raise ValueError("Inconsistent differences from public discussion")
    return rows


def totals(raw):
    row = Counter(raw)
    n = row["pairs"]
    return dict(pairs=n, abstained=row["abstained"], models={
        model: dict(named=row[model + "_named"], abstained=row[model + "_abstained"],
                    incorrect_name=row[model + "_incorrect_name"], correct=correct(row, model),
                    mean_squared_distance=row[model + "_distance"] / n if n else None)
        for model in horizons.MODELS})


def aggregate(plan, blocks):
    if (plan.seats != 4 or set(blocks) != set(plan.arms)
            or any(set(cells) != {str(s) for s in plan.seeds} for cells in blocks.values())):
        raise ValueError("Require the full four-seat panel")
    overall, arms, gaps = defaultdict(Counter), defaultdict(Counter), Counter()
    for arm, cells in blocks.items():
        for seed, raw in cells.items():
            rows = validate(raw)
            c = rows["all"]
            if plan.arms[arm].channels == "meeting" and rows["changed"]["pairs"]:
                raise ValueError("Local forecast change in a meeting-only watch")
            for group, counts in rows.items():
                overall[group].update(counts)
            arms[arm].update(c)
            gaps[seed] += correct(c, "shared") - correct(c, "public")
    per_seed = len(plan.arms) * 6
    return stats.rounded(dict(possible=len(plan.seeds) * per_seed,
            primary=matched.contrast([gaps[str(s)] for s in plan.seeds], unit=per_seed),
            groups={k: totals(v) for k, v in overall.items()}, arms={k: totals(v) for k, v in arms.items()}))


def design(panel, declared=False, overlap=False):
    allowed = ambiguity.DESIGNS if overlap else DECLARATIONS if declared else PANELS
    if panel not in allowed or declared and overlap:
        raise ValueError("Require a panel specified in the forecast protocol")
    protocol = "vigil.intentions.v1" if declared else "vigil.horizons.v1"
    prospective = panel == "timing" or declared and panel in ("professions", "transfer")
    if overlap:
        protocol, prospective = "vigil.overlap.v1", panel == "transfer"
    return dict(study=protocol, panel=panel, prospective=prospective)


def summarize(panel, plan, blocks, declared=False, overlap=False):
    if overlap:
        return ambiguity.aggregate(panel, plan, blocks)
    return (intentions.aggregate if declared else aggregate)(plan, blocks)


def run(panel, output, root=None, replay=None, declared=False, overlap=False):
    config = design(panel, declared, overlap)
    plan = vigil_matrix.Panel.model_validate(files.read_json(REPO / f"experiments/vigil-social/{panel}.json"))
    folder = REPO / "docs/research/results"
    registry = files.read_json(folder.parent / "evidence.json")
    scores = folder / ("vigil-" + panel)
    logs = folder / registry["panels"][panel]["logs"]
    source, audit = files.verify(scores), files.verify(logs)
    settings = files.read_json(scores / "config.json")["panel"]
    if vigil_matrix.Panel.model_validate(settings) != plan:
        raise ValueError("Different forecast panel")
    verify_research.check_logs(files.read_json(logs / "config.json"), files.read_json(logs / "report.json"),
                               source, settings)
    config.update(scores=source["source_manifest_sha256"], logs=audit["source_manifest_sha256"])
    if replay:
        if ("blocks.json" not in files.verify(replay)["files_sha256"]
                or files.read_json(replay / "config.json") != config):
            raise ValueError("Different forecast sources")
        blocks = files.read_json(replay / "blocks.json", 3_000_000)
    else:
        vigil_audit.audited_panel(root, scores, logs, plan)
        if overlap:
            _, data = vigil_debrief.samples(root, scores, ambiguity.capture)
            blocks = ambiguity.extract(panel, plan, data)
        else:
            _, data = vigil_debrief.samples(root, scores, intentions.evaluate if declared else horizons.evaluate)
            blocks = stats.rounded(data)
    report = summarize(panel, plan, blocks, declared, overlap)
    out = files.Run(output, config)
    files.save(output / "blocks.json", blocks)
    out.finish(dict(config_sha256=out.config, **report),
               [sys.modules[__name__], horizons, files, matched, perspectives, stats, dialogue, events,
                social_memory, vigil_audit, vigil_matrix, vigil_debrief, verify_research,
                *((intentions, audience, expectation) if declared or overlap else ()),
                *((ambiguity,) if overlap else ())])
    files.verify(output)
    if replay:
        files.match(replay, output, include=("blocks.json",))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", choices=DECLARATIONS, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--declared", action="store_true", help="Compare signed statements for all voter pairs")
    mode.add_argument("--overlap", action="store_true", help="Compare identical inputs across matched policies")
    parser.add_argument("--output", type=Path, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--root", type=Path, help="Private panel matching the registered scores and process logs")
    source.add_argument("--replay", type=Path, help="Anonymous forecast blocks")
    run(**vars(parser.parse_args()))
