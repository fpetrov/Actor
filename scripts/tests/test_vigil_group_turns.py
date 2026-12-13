"""Scripted conversations exercise each independent listener in turn."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_group_turns as turns


@pytest.mark.parametrize("players", [4, 8])
@pytest.mark.parametrize("case", turns.CASES)
def test_a_complete_street_or_council_exchange(players, case):
    timings = dict(first=[], warm=[])
    result = turns.exercise(players, case, timings)
    expected = turns.CASES[case][1]
    assert result["responses"] == ({expected: 1} if expected else {})
    assert result["matched"] == int(bool(expected))
    assert result["other_direct"] == {}
    assert result["other_heard"] == ({"ask": 1, "nothing": 1} if case == "idle" else {})
    assert len(timings["first"]) == players - 1 and len(timings["warm"]) == (players - 1) * 35
    if expected:
        assert 0 < result["first_s"] < 6
    else:
        assert result["first_s"] is None
