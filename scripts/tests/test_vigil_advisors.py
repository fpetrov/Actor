"""Offline verification of cold start summaries and terminal token accounting."""
from collections import Counter
from dataclasses import asdict
from pathlib import Path
import sys

import pytest

from actor_runtime.reactions import AdviceUsage

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vigil_advisors as timing
import vigil_room


def test_local_report_charges_each_side_call_once():
    report = dict(terminal=0, decisions=0, reasons=Counter())
    summary = {"authoritative_terminal": True, "decisions": 4, "reason": "watch_ended", "measured_tokens": 82}
    usage = AdviceUsage(requested=3, computed=3, accepted=2, abandoned=1, input_tokens=82)
    lane = dict(attempts=2, completed=2, commands=2, during_work=1, advice=asdict(usage))
    vigil_room.include_participant(report, {"participation": summary, "reactions": lane})
    assert report["advice"]["input_tokens"] == 82 and report["advised_players"] == 1
    summary.update(measured_tokens=0)
    with pytest.raises(ValueError, match="accounting"):
        vigil_room.include_participant(report, {"participation": summary, "reactions": lane})


def test_compare_pairs_by_order_and_exact_cost():
    rows = []
    for mode in timing.ORDER:
        rows.append(dict(mode=mode, device="cpu", latency_ms=[30, 40, 55, 70, 80, 925],
                    startup=dict(duration_ms=1234, gaps=dict(maximum_ms=150)),
                    choices=dict(gaps=dict(maximum_ms=20)),
                    answers=[[timing.wire.parse(line).options[0], 39] for line in timing.INPUTS]))
    r = timing.summary(rows)
    assert r["paired"] == r["equal"] == 24
    assert r["worker"]["under_900ms"] == 20 and r["worker"]["input_tokens"] == 24 * 39
    rows[-1]["answers"][1][1] += 1
    assert timing.summary(rows)["equal"] == 23
    rows[-1]["answers"][2][0] = "private"
    with pytest.raises(ValueError):
        timing.summary(rows)
    with pytest.raises(ValueError):
        timing.summary(rows[:-1])


def test_check_committed_measurements_and_their_cohort():
    root = Path(__file__).resolve().parents[2] / "docs/research/results/vigil-advisor-cost"
    meta = timing.artifacts.verify(root)
    rows = timing.artifacts.read_json(root / "profile.json")
    report = timing.artifacts.read_json(root / "report.json")
    assert report == dict(config_sha256=meta["config_sha256"], **timing.summary(rows))
