"""Recheck a complete Vigil cohort against its original private process logs.

The normal path binds every process to a scored panel. Use --history only
to diagnose pre-check cohorts. Historical counts never certify game outcomes.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import sys
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from actor_research import artifacts as files
import vigil_matrix
import vigil_room
import verify_research


def audited_panel(root, scores, logs, conditions):
    """Bind a secondary analysis to both the scored trajectories and the process logs."""
    source = files.verify(scores)
    settings = files.read_json(scores / "config.json")
    if vigil_matrix.Panel.model_validate(settings["panel"]) != conditions:
        raise ValueError("Use a complete registered panel")
    audit = files.verify(logs)
    report = files.read_json(logs / "report.json")
    verify_research.check_logs(files.read_json(logs / "config.json"), report, source, settings["panel"])
    if inspect(panel_rooms(root, scores, settings)) != report:
        raise ValueError("Process logs differ from the recorded audit")
    return audit.get("source_manifest_sha256") or files.checksum(logs / "manifest.json")


class Batch(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    folders: list[vigil_matrix.Name] = Field(min_length=1, max_length=32)
    cases: list[vigil_matrix.Name] | None = Field(default=None, min_length=1, max_length=144)
    seats: int = Field(default=4, ge=2, le=8)
    launcher: bool = False


class History(BaseModel):
    model_config = Batch.model_config
    study: Literal["vigil.history.v1"]
    groups: Annotated[dict[vigil_matrix.Name, Batch], Field(min_length=1, max_length=48)]


def history_rooms(root, history):
    for name, group in history.groups.items():
        for folder in group.folders:
            for case in group.cases or [""]:
                yield name, root / folder / case, group.seats, group.launcher, None, None


def panel_rooms(root, scores, config):
    panel = vigil_matrix.Panel.model_validate(config["panel"])
    saved = files.read_json(scores / "cells.json")["manifest_sha256"]
    if (files.read_json(root / "panel.json") != config or
            set(saved) != {f"{seed}-{name}" for seed, name in panel.order()}):
        raise ValueError("Native cohort differs from the scored panel")
    for seed, name in panel.order():
        cell = root / f"{seed}-{name}"
        if cell.is_symlink() or files.checksum(cell / "manifest.json") != saved[cell.name]:
            raise ValueError("The scored game is missing or changed")
        meta = files.verify(cell)
        expected = panel.settings(seed, name, config["build"], config.get("guides"))
        if files.read_json(cell / "config.json") != expected:
            raise ValueError("The game does not have the expected treatment")
        vigil_matrix.check_setup(cell, meta, expected, seed)
        yield name, cell / f"room-{seed}", panel.seats, False, expected["channels"], saved[cell.name]


def inspect(rooms):
    by_group = defaultdict(Counter)
    totals, seals, seen, logs = Counter(), [], set(), set()
    for group, folder, seats, launcher, channels, manifest in rooms:
        if folder.is_symlink() or folder.parent.is_symlink() or folder.resolve() in seen:
            raise ValueError("Expected separate physical room folders")
        seen.add(folder.resolve())
        paths = vigil_room.native_process_logs(folder, seats, launcher)
        for path in paths:
            stat = path.stat()
            identity = stat.st_dev, stat.st_ino
            if identity in logs:
                raise ValueError("A native process log was already used in this batch")
            logs.add(identity)
        if channels:
            lines = paths[0].read_bytes().splitlines()
            signs = [line for line in lines if line.startswith((b"VIGIL_STUDY ", b"VIGIL_CHANNELS "))]
            if sorted(signs) != [f"VIGIL_CHANNELS {vigil_room.CHANNELS[channels]}".encode(),
                                  b"VIGIL_STUDY seeded-v1"]:
                raise ValueError("Room lacks an unambiguous seed and channel acknowledgement")
        errors = [vigil_room.first_native_error(path) is not None for path in paths]
        row = dict(rooms=1, guests=seats, guest_errors=sum(errors[1:]), authority_errors=int(errors[0]),
                   affected_rooms=int(any(errors)))
        by_group[group].update(row)
        totals.update(row)
        # Keep only a single commitment to the ordered cohort. No individual
        # log hashes, room identifiers, names, lines or private paths leave it.
        seals.append([group, manifest, [files.checksum(path) for path in paths]])
    if not totals:
        raise ValueError("An empty cohort cannot establish validity")
    return dict(totals=dict(totals), groups={k: dict(v) for k, v in by_group.items()},
                logs_sha256=files.digest(seals))


def audit(root, output, *, history=None, scores=None):
    if (scores is None) == (history is None):
        raise ValueError("Use one inventory of expected games")
    if scores is not None:
        manifest = files.verify(scores)
        if "cells.json" not in manifest["files_sha256"]:
            raise ValueError("Score manifest does not bind the per-game counts")
        config = files.read_json(scores / "config.json")
        plan = dict(study="vigil.logs.v1", panel_sha256=files.digest(config),
                    cells_sha256=manifest["files_sha256"]["cells.json"])
        report = inspect(panel_rooms(root, scores, config))
        if report["totals"]["affected_rooms"]:
            raise ValueError("Native errors found in a scored panel")
    else:
        plan = files.read_json(history)
        report = inspect(history_rooms(root, History.model_validate(plan)))
    out = files.Run(output, plan)
    out.finish(report, [sys.modules[__name__], vigil_matrix, vigil_room, files])
    files.verify(output)
    return report["totals"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    inventory = parser.add_mutually_exclusive_group(required=True)
    inventory.add_argument("--scores", type=Path)
    inventory.add_argument("--history", type=Path)
    print(audit(**vars(parser.parse_args())))


if __name__ == "__main__":
    main()
