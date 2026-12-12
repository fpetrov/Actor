from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import test_vigil_frames as controls
import vigil_readability as check


def test_count_receipts_even_if_never_shown_and_distinguish_fragmented_reading():
    plan = {"bursts": [{"lines": ["Кто?", "Где?", "Да."]}, {"lines": ["Я" * 80]}]}
    record = dict(received=4, appearances=[0, 2, 1, 1], continuous_s=[0, 2, 3.85, 7.29],
                  on_screen_s=[0, 4, 3.85, 7.29], first_display_s=[None, .2, 0., .1],
                  gap_p95_ms=10., over_25_fraction=0., label_mean_us=14., label_p95_us=20.)
    row = check.reading(record, plan)
    assert row["missing"] == row["interrupted"] == 1
    assert row["short_continuous"] == 2 and row["short_total"] == 1
    assert row["longest_wait_s"] == .2
    assert check.interval("🎲" * 30) == check.interval("Я" * 60)
    record["continuous_s"].pop()
    with pytest.raises(ValueError):
        check.reading(record, plan)


def test_comparison_requires_two_complete_builds_with_matching_display_and_seeds(tmp_path):
    cfg, records = controls.fixture()
    controls.paints.save(tmp_path / "orig", cfg, records)
    a = check.verified(tmp_path / "orig")
    with pytest.raises(ValueError):
        check.combine(a, a)
    cfg["build"]["assembly"] = "c" * 64
    controls.paints.save(tmp_path / "new", cfg, records)
    b = check.verified(tmp_path / "new")
    result = check.combine(a, b)
    contrasts = result["after_minus_before"]
    assert contrasts["short_continuous"]["blocks"] == 4
    assert "longest_wait_s" not in contrasts
    b[2][next(iter(b[2]))] = ("other",)
    with pytest.raises(ValueError):
        check.combine(a, b)
