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


@pytest.mark.parametrize("voice,first_allowed", [
    ("talk", 13), ("call", 25), ("aside", 13), ("whisper", 10), ("council", 8),
])
def test_person_stays_visible_while_address_options_are_temporarily_hidden(voice, first_allowed):
    kind = "quiet" if voice == "council" else "walk"
    names = {i: text for i, text in enumerate(turns.NAMES[:4], 1)}
    history = [(2, dict(person=2, kind=voice, words="Привет", target=0))]
    def view(me, tick):
        return turns.scene(4, kind, me, tick+2, history, names, client_timing=True)
    busy = view(2, first_allowed-1)
    ready = view(2, first_allowed)
    assert busy.watch.earshot.cooldown > 0 and not busy.watch.earshot.available and not busy.watch.available
    assert not ready.watch.earshot.cooldown and ready.watch.available
    assert not view(1, 0).watch.earshot.cooldown
    if voice != "council":
        assert len(busy.nearby.people) == 3 and not any(p.addressable for p in busy.nearby.people)
        assert all("talk" in p.addressable for p in ready.nearby.people)
        assert "talk" in view(1, 0).watch.earshot.available


def test_cooldown_can_hide_the_second_turn_but_cannot_release_the_chat_early(tmp_path):
    from actor_research import artifacts

    result = turns.run(1, client_timing=True)
    pairs = result["follow_ups"]
    assert len(pairs) == 32 and sum(d["during_cooldown"] for d in pairs.values()) == 10
    for key, outcome in pairs.items():
        _, case, timing = key.split("-")
        _, reply, follow, _ = turns.FOLLOW_UPS[case]
        assert outcome["matched"] and not outcome["still_waiting"]
        assert outcome["chat_wait_ticks"] == (outcome["typing_ticks"] if reply == "hello" else 0)
        assert outcome["during_cooldown"] == (timing == "early")
        if follow:
            assert outcome["same_speaker"] and 0 <= outcome["response_ticks"] < 10
        else:
            assert outcome["typing_ticks"] == 24 and outcome["response_ticks"] is None
    assert sum(d["matched"] for d in result["cases"].values()) == 26
    turns.study(tmp_path / "study", result)
    artifacts.verify(tmp_path / "study")
    config = artifacts.read_json(tmp_path / "study/config.json")
    assert config["study"] == "vigil.turns.v2" and config["delays"] == turns.DELAYS
    assert config["first_legal_tick"] == 13 and config["silence_ticks"] == 25
