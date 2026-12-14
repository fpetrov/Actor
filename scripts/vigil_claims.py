"""Can a voter use sources, independent of the kind of accusation and its order?"""
from __future__ import annotations

import argparse
from pathlib import Path
import struct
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
# exp() is supplied by the platform's libm. The public 320-step fit moved
# by up to four binary64 steps under one-step perturbations of exp().
MAX_REFIT_ULPS = 8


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


def _models(data):
    if type(data) is not dict:
        raise ValueError("Expected a witness model table")
    return {name: conditional.Model.restore(packet) for name, packet in data.items()}


def _refit_distance(stored, fitted):
    """Compare validated logit tables. Never use this allowance for a vote or a file hash."""
    if stored.keys() != fitted.keys():
        raise ValueError("Witness models did not reproduce")
    largest = 0
    for name, model in stored.items():
        other = fitted[name]
        if model.columns != other.columns:
            raise ValueError("Witness columns did not reproduce")
        for x, y in zip(model.weights, other.weights, strict=True):
            if type(x) is not float or type(y) is not float:
                raise ValueError("Expected floating-point witness coefficients")
            if x == y:
                continue
            # Same-sign finite binary64 encodings are monotone, even across
            # powers of two. A structural zero must remain exactly zero.
            if x == 0 or y == 0 or (x < 0) != (y < 0):
                raise ValueError("Witness coefficient sign or zero did not reproduce")
            a, b = struct.unpack(">QQ", struct.pack(">dd", x, y))
            largest = max(largest, abs(a - b))
            if largest > MAX_REFIT_ULPS:
                raise ValueError(f"Witness model did not reproduce at {name} ({largest} ULP)")
    return largest


def _checked_fit(path, meta, cfg):
    if not {"patterns.json", "weights.json"} <= meta["files_sha256"].keys():
        raise ValueError("Expected a model with anonymous training counts")
    report, data = fit(cfg, artifacts.read_json(path / "patterns.json"))
    expected = dict(config_sha256=meta["config_sha256"], **report)
    if artifacts.canonical(expected) != artifacts.canonical(artifacts.read_json(path / "report.json")):
        raise ValueError("Witness report did not reproduce from the public observations")
    stored = _models(artifacts.read_json(path / "weights.json"))
    _refit_distance(stored, _models(data["weights.json"]))
    return stored, report, data


def load(path):
    meta = artifacts.verify(path)
    # Keep the exact archived policy for use in games and strategy exports.
    stored, _, _ = _checked_fit(path, meta, artifacts.read_json(path / "config.json"))
    return stored


def match_fit(reference, replay):
    """Return the exact file count and separately identify any numerical refit."""
    count = artifacts.match(reference, replay, include=("patterns.json",))
    hashes = [artifacts.verify(p)["files_sha256"].get("weights.json") for p in (reference, replay)]
    if None in hashes:
        raise ValueError("Missing witness weights")
    if hashes[0] == hashes[1]:
        return count + 1
    distance = _refit_distance(*(_models(artifacts.read_json(p / "weights.json"))
                                 for p in (reference, replay)))
    if not distance:
        raise ValueError("Unexpected change to witness weight encoding")
    print(f"Witness weights matched numerically, maximum difference {distance} ULP", flush=True)
    return count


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
    conditions = plan(panel)
    audit = vigil_audit.audited_panel(root, scores, logs, conditions)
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
        _, report, files = _checked_fit(path, meta, cfg)
    else:
        if "blocks.json" not in meta["files_sha256"]:
            raise ValueError("Missing paired observations")
        report, files = evaluate(cfg, artifacts.read_json(path / "blocks.json", 8_000_000))
    if artifacts.read_json(path / "report.json", 8_000_000) != stats.rounded(
            dict(config_sha256=meta["config_sha256"], **report)):
        raise ValueError("Unexpected witness score")
    save(output, cfg, report, files)
    if cfg["study"] == FIT:
        match_fit(path, output)
    else:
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
