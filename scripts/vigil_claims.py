"""Can a voter use sources, independent of the kind of accusation and its order?"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from actor_autonomy import conditional
from actor_research import artifacts, perspectives, stats, witnesses
from actor_vigil import claims, dialogue, events, social_memory
import verify_research
import vigil_audit
import vigil_debrief
import vigil_matrix

PLANS = Path(__file__).resolve().parents[1] / "experiments/vigil-social"
DESIGN = PLANS / "claims.json"
FIT = "vigil.claims.fit.v1"
TEST = "vigil.claims.test.v1"
MODULES = (verify_research, vigil_audit, vigil_debrief, vigil_matrix, witnesses, claims, conditional, artifacts, stats,
           perspectives, dialogue, events, social_memory)
NAMES = ("channels", "agents", "coordination", "timing")


def reference(path):
    manifest = artifacts.verify(path)
    return manifest.get("source_manifest_sha256") or artifacts.checksum(path / "manifest.json")


def plan(name):
    if name not in NAMES:
        raise ValueError("Use a registered witness comparison")
    return vigil_matrix.Panel.model_validate(artifacts.read_json(PLANS / f"{name}.json"))


def registered(config):
    design = artifacts.read_json(DESIGN)
    if (config.get("design") != design or config.get("panel") not in NAMES
            or config.get("study") not in (FIT, TEST)):
        raise ValueError("Different witness protocol")
    panel = plan(config["panel"])
    training = plan(design["fit_panel"])
    if (panel.seats != 4 or config["seeds"] != panel.seeds
            or config["arms"] != sorted(panel.arms)
            or config["study"] == FIT and config["panel"] != design["fit_panel"]
            or config["study"] == TEST and set(panel.seeds) & set(training.seeds)):
        raise ValueError("Training and evaluation require disjoint registered panels")
    return panel


def save(path, config, report, data):
    run = artifacts.Run(path, config)
    for key, value in data.items():
        artifacts.save(path / key, value)
    run.finish(stats.rounded(dict(config_sha256=run.config, **report)), [sys.modules[__name__], *MODULES])
    artifacts.verify(path)
    print(config["panel"], report["included"], "eligible ballots", flush=True)


def fit(config, histogram):
    panel = registered(config)
    if config["study"] != FIT or len(panel.seeds) * len(panel.arms) != histogram["rooms"]:
        raise ValueError("Expected a complete training cohort")
    models = witnesses.fit(config["design"], histogram)
    pooled = witnesses.decode(histogram)
    n = sum(row.count for row in pooled)
    report = dict(rooms=histogram["rooms"], ballots=histogram["ballots"], included=n,
                  excluded=histogram["ballots"] - n, patterns=len(histogram["patterns"]),
                  support=witnesses.support(pooled),
                  distinct_inputs=len({item.rows for item in pooled}),
                  columns={k: list(m.columns) for k, m in models.items()})
    return report, {"patterns.json": histogram, "weights.json": {k: m.export() for k, m in models.items()}}


def load(path):
    meta = artifacts.verify(path)
    if not {"patterns.json", "weights.json"} <= meta["files_sha256"].keys():
        raise ValueError("Expected a model with anonymous training counts")
    cfg = artifacts.read_json(path / "config.json")
    report, data = fit(cfg, artifacts.read_json(path / "patterns.json"))
    weights = artifacts.read_json(path / "weights.json")
    if (data["weights.json"] != weights
            or dict(config_sha256=meta["config_sha256"], **report) != artifacts.read_json(path / "report.json")):
        raise ValueError("Witness model did not reproduce from the public observations")
    return {k: conditional.Model.restore(v) for k, v in weights.items()}


def evaluate(config, data):
    panel = registered(config)
    if config["study"] != TEST or data.keys() != {"all", *panel.arms}:
        raise ValueError("Unexpected evaluation arms")
    results = {}
    for arm, blocks in data.items():
        if blocks.keys() != {str(k) for k in panel.seeds}:
            raise ValueError("Incomplete panel blocks")
        for block in blocks.values():
            n = block["included"]
            modes = {*config["design"]["models"], "uniform", "evidence", "recent", "story_neutral", "full_neutral"}
            if (block["rooms"] != (len(panel.arms) if arm == "all" else 1)
                    or block["excluded"] + n != block["ballots"] or n < 0
                    or sum(block["actual"].values()) != n or block["models"].keys() != (modes if n else set())):
                raise ValueError("Missing or inconsistent eligible ballot counts")
            for row in block["models"].values():
                if (not 0 <= row["brier"] <= 2 * n
                        or sum(row.get(k, 0) for k in ("correct", "mistaken", "abstained")) != n):
                    raise ValueError("Invalid shadow vote totals")
        results[arm] = witnesses.summarize({int(k): v for k, v in blocks.items()})
    for seed, expected in data["all"].items():
        parts = [data[a][seed] for a in panel.arms]
        for group in ("actual", "support"):
            for key in set().union(*(p[group] for p in parts), expected[group]):
                if expected[group].get(key, 0) != sum(p[group].get(key, 0) for p in parts):
                    raise ValueError("Arm-level claim exposure mismatch")
        for model, totals in expected["models"].items():
            for key in ("brier", "mistaken", "abstained", "correct"):
                value = sum(p["models"].get(model, {}).get(key, 0) for p in parts)
                if abs(value - totals.get(key, 0)) > .51e-6 * (len(parts) + 1):
                    raise ValueError("Arm-level shadow votes disagree")
    for key in ("rooms", "ballots", "included", "excluded"):
        if results["all"][key] != sum(results[k][key] for k in panel.arms):
            raise ValueError("Mismatched comparison totals")
    return dict(included=results["all"]["included"], comparisons=results), {"blocks.json": data}


def execute(panel, root, scores, logs, output, trained=None):
    source = artifacts.verify(scores)
    settings = artifacts.read_json(scores / "config.json")
    conditions = plan(panel)
    if vigil_matrix.Panel.model_validate(settings["panel"]) != conditions:
        raise ValueError("Use a complete registered panel")
    audit = reference(logs)
    report = artifacts.read_json(logs / "report.json")
    verify_research.check_logs(artifacts.read_json(logs / "config.json"), report, source, settings["panel"])
    if vigil_audit.inspect(vigil_audit.panel_rooms(root, scores, settings)) != report:
        raise ValueError("Process logs differ from the recorded audit")
    design = artifacts.read_json(DESIGN)
    config = dict(study=TEST if trained else FIT, design=design, panel=panel,
                  seeds=conditions.seeds, arms=sorted(conditions.arms), scores=reference(scores), logs=audit)
    registered(config)
    if trained:
        models = load(trained)
        config["training"] = reference(trained)
    # The scorer always revisits the original per-owner histories and verifies
    # every game against its bound private log digest before using a label.
    checked, rooms = vigil_debrief.samples(root, scores, witnesses.collect)
    if checked != conditions:
        raise ValueError("Unexpected measured conditions")
    if not trained:
        data = witnesses.histogram([rooms[name][s] for s, name in conditions.order()])
        report, files = fit(config, data)
    else:
        def series(arms):
            return {str(s): stats.rounded(witnesses.score([rooms[a][s] for a in arms],
                                                          models, design["threshold"]))
                    for s in conditions.seeds}
        rows = {a: series([a]) for a in conditions.arms}
        rows["all"] = series(conditions.arms)
        report, files = evaluate(config, rows)
    save(output, config, report, files)


def replay(path, output):
    meta = artifacts.verify(path)
    cfg = artifacts.read_json(path / "config.json")
    if cfg["study"] == FIT:
        load(path)
        report, files = fit(cfg, artifacts.read_json(path / "patterns.json"))
    else:
        if "blocks.json" not in meta["files_sha256"]:
            raise ValueError("Missing paired observations")
        report, files = evaluate(cfg, artifacts.read_json(path / "blocks.json", 8_000_000))
    if artifacts.read_json(path / "report.json", 8_000_000) != stats.rounded(
            dict(config_sha256=meta["config_sha256"], **report)):
        raise ValueError("Unexpected witness score")
    save(output, cfg, report, files)
    artifacts.match(path, output, include=files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_subparsers(required=True)
    study = action.add_parser("measure")
    study.add_argument("--panel", choices=NAMES, required=True)
    for key in ("root", "scores", "logs", "output"):
        study.add_argument("--" + key, type=Path, required=True)
    study.add_argument("--trained", type=Path)
    study.set_defaults(run=execute)
    back = action.add_parser("replay")
    back.add_argument("--path", type=Path, required=True)
    back.add_argument("--output", type=Path, required=True)
    back.set_defaults(run=replay)
    options = vars(parser.parse_args())
    options.pop("run")(**options)
