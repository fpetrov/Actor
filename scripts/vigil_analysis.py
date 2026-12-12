"""One provenance check for a secondary analysis, both from private games and public blocks."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from actor_research import artifacts
import verify_research
import vigil_audit
import vigil_debrief
import vigil_matrix

BASE = Path(__file__).resolve().parents[1]


def analyze(panel, scores, logs, output, *, root, replay, study, modules):
    """Use only the named plan and its corresponding audited logs in either mode."""
    if (root is None) == (replay is None):
        raise ValueError("Supply private trajectories or public blocks")
    cfg = study.design(panel)
    plan = vigil_matrix.Panel.model_validate(artifacts.read_json(BASE / f"experiments/vigil-social/{panel}.json"))
    scored, checked = artifacts.verify(scores), artifacts.verify(logs)
    raw = artifacts.read_json(scores / "config.json")["panel"]
    if plan != vigil_matrix.Panel.model_validate(raw):
        raise ValueError("Different panel")
    verify_research.check_logs(artifacts.read_json(logs / "config.json"), artifacts.read_json(logs / "report.json"),
                               scored, raw)
    cfg.update(scores=scored.get("source_manifest_sha256") or artifacts.checksum(scores / "manifest.json"),
               logs=checked.get("source_manifest_sha256") or artifacts.checksum(logs / "manifest.json"))
    if replay is not None:
        if ("blocks.json" not in artifacts.verify(replay)["files_sha256"]
                or artifacts.digest(cfg) != artifacts.digest(artifacts.read_json(replay / "config.json"))):
            raise ValueError("Different sources")
        blocks = artifacts.read_json(replay / "blocks.json", 3_000_000)
    else:
        vigil_audit.audited_panel(root, scores, logs, plan)
        _, data = vigil_debrief.blocks(root, scores, study.collect)
        blocks = {arm: {str(s): row for s, row in cells.items()} for arm, cells in data.items()}
    report = study.calculate(panel, plan, blocks, artifacts.read_json(scores / "cells.json", 8_000_000)["values"],
                             artifacts.read_json(scores / "report.json", 8_000_000)["totals"])
    out = artifacts.Run(output, cfg)
    artifacts.save(output / "blocks.json", blocks)
    out.finish(dict(config_sha256=out.config, **report), [sys.modules[__name__], study, artifacts, *modules,
               vigil_audit, vigil_debrief, vigil_matrix, verify_research])
    artifacts.verify(output)
    if replay is not None:
        artifacts.match(replay, output, include=("blocks.json",))


def main(study, *, default=None):
    parser = argparse.ArgumentParser(description=study.__doc__)
    parser.add_argument("--panel", choices=study.PANELS, default=default, required=default is None)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--root", type=Path)
    source.add_argument("--replay", type=Path)
    for name in ("scores", "logs", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    study.run(**vars(parser.parse_args()))
