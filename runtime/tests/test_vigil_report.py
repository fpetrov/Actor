"""Postgame aggregation treats an actorctl child and local participants identically."""
from collections import Counter
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path


def test_count_every_approved_field_once_and_exclude_private_text():
    spec = spec_from_file_location("guest_room", Path(__file__).resolve().parents[2] / "scripts/vigil_room.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    summary = dict(terminal=0, decisions=0, reasons=Counter(), skills=Counter(), non_success=Counter())
    for count in (1, 2, 3):
        module.include_participant(summary, {
            "participation": {"decisions": count, "authoritative_terminal": True, "reason": "watch_result"},
            "episodes": [{"skills": [{"skill_id": "vigil.monitor", "status": "failed", "reason": "timeout",
                                      "output": "private"}] * count}],
        })
    assert summary == {"terminal": 3, "decisions": 6, "reasons": {"watch_result": 3},
                       "skills": {"vigil.monitor": 6}, "non_success": {"timeout": 6}}
    assert "private" not in json.dumps(summary)
