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


@pytest.mark.parametrize("players", [4, 8])
@pytest.mark.parametrize("case", turns.FOLLOW_UPS)
def test_the_same_traveller_can_take_a_second_turn_after_a_typing_pause(players, case):
    _, reply, _, expected = turns.FOLLOW_UPS[case]
    result = turns.follow_up(players, case)
    assert result["matched"] and not result["still_waiting"]
    assert result["intents"] == [reply] + ([expected] if expected else [])
    if reply == "hello":
        assert result["chat_wait_ticks"] == 14
    if expected:
        assert result["same_speaker"]


def test_study_ignores_machine_timings_when_replaying(tmp_path):
    from actor_research import artifacts

    result = turns.run(1)
    for i in range(2):
        turns.study(tmp_path / str(i), dict(result, timings={"warm": i}, repeats=i+1))
    assert artifacts.match(tmp_path / "0", tmp_path / "1")
    assert (tmp_path / "0/profile.json").read_bytes() != (tmp_path / "1/profile.json").read_bytes()
    for key in ("cases", "follow_ups"):
        with pytest.raises(ValueError, match="Incomplete"):
            turns.study(tmp_path / "empty", {**result, key: {}})
    assert not (tmp_path / "empty").exists()
