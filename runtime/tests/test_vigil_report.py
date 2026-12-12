"""Postgame aggregation treats an actorctl child and local participants identically."""
from collections import Counter
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys

import pytest


@pytest.fixture
def guest_room(monkeypatch):
    spec = spec_from_file_location("guest_room", Path(__file__).resolve().parents[2] / "scripts/vigil_room.py")
    module = module_from_spec(spec)
    # Dataclasses resolve deferred annotations in the module being imported.
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module


def test_count_every_approved_field_once_and_exclude_private_text(guest_room):
    summary = dict(terminal=0, decisions=0, reasons=Counter(), skills=Counter(), non_success=Counter())
    for count in (1, 2, 3):
        guest_room.include_participant(summary, {
            "participation": {"decisions": count, "authoritative_terminal": True, "reason": "watch_result"},
            "episodes": [{"skills": [{"skill_id": "vigil.monitor", "status": "failed", "reason": "timeout",
                                      "output": "private"}] * count}],
        })
    assert summary == {"terminal": 3, "decisions": 6, "reasons": {"watch_result": 3},
                       "skills": {"vigil.monitor": 6}, "non_success": {"timeout": 6}}
    assert "private" not in json.dumps(summary)


@pytest.mark.parametrize("fault", ["worker-3.log", "seat-1.log", "joined/client.log"])
def test_native_failures_block_study_without_exposing_output(guest_room, tmp_path, fault):
    (tmp_path / "joined").mkdir()
    for name in ("worker-3.log", "seat-1.log", "joined/client.log"):
        (tmp_path / name).write_bytes(b"VIGIL_STUDY seeded-v1\n")
    assert guest_room.check_native_logs(tmp_path, 2, True) == tmp_path / "worker-3.log"
    (tmp_path / fault).write_text("valid\nNullReferenceException: private user detail", encoding="utf-8")
    with pytest.raises(RuntimeError, match="at line 2") as caught:
        guest_room.check_native_logs(tmp_path, 2, True)
    assert "private" not in str(caught.value)
