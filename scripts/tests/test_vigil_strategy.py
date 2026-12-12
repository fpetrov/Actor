"""The offline file is regenerable and the native checker counts each seat once."""
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import vigil_room
import vigil_strategy

from actor_vigil import strategy


def test_regenerate_ensemble_and_filter_unexpected_inputs(tmp_path):
    example = ROOT / "examples/vigil/ensemble.json"
    records = ROOT / "docs/research/results/counsel-v1"
    path = tmp_path / "file.json"
    args = ["--mode", "ensemble", "--decisions", str(records), "--output", str(path)]
    vigil_strategy.main(args)
    assert path.read_bytes() == example.read_bytes()
    assert strategy.load(path).open().select is not None
    assert set(json.loads(path.read_bytes())["settings"]["teachers"]) == set(vigil_strategy.TEACHERS)
    with pytest.raises(FileExistsError):
        vigil_strategy.main(args)
    for mode in ("q", "rules", "hybrid"):
        with pytest.raises(ValueError):
            vigil_strategy.compile_profile(mode, decisions=records)
    with pytest.raises(ValueError):
        vigil_strategy.compile_profile("ensemble", decisions=records, teachers=["qwen", "qwen"])


def test_total_proposals_follow_cumulative_seat_counters():
    from collections import Counter
    report = dict(terminal=0, decisions=0, reasons=Counter())
    life = {"authoritative_terminal": True, "decisions": 3, "reason": "watch_ended"}
    episodes = [dict(brain=dict(strategy_sha256="d"*64, watch_sources=dict(ensemble=i, q=1, text="hidden")))
                for i in (1, 2, 2)]
    for _ in range(2):
        vigil_room.include_participant(report, {"participation": life, "episodes": episodes})
    assert report["strategies"] == {"d"*64: 2}
    assert report["proposals"] == {"q": 2, "ensemble": 4}
    episodes[-1]["brain"]["strategy_sha256"] = "a"*64
    with pytest.raises(ValueError, match="multiple"):
        vigil_room.include_participant(report, {"participation": life, "episodes": episodes})
