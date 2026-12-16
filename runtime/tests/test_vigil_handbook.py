import json
from pathlib import Path
import runpy

import pytest
from pydantic import ValidationError

from actor_vigil.handbook import Handbook, handbook


def test_catalog_has_all_game_indices_and_materials():
    book = handbook()
    assert (book.initialCoins, book.pockets, book.dailyOrders) == (3, 5, 2)
    assert (book.walkSpeed, book.changedSpeed, book.roostReach) == (78., 94., 33.)
    assert [trade.id for trade in book.trades] == [
        "Lamplighter", "Baker", "Herbalist", "Miller", "BellKeeper", "Carpenter"]
    assert (len(book.items), len(book.shop), len(book.recipes), len(book.roosts)) == (16, 15, 8, 5)
    steps = 0
    for i, trade in enumerate(book.trades):
        assert len(trade.orders) == 8
        for j, order in enumerate(trade.orders):
            for k, step in enumerate(order.steps):
                current = book.card(i, j, k)
                assert current["remaining"][0]["instruction"] == step.instruction
                assert len(current["remaining"]) == len(order.steps) - k
                assert len(json.dumps(current, ensure_ascii=False).encode()) < 1600
                steps += 1
    assert steps == 151
    assert [op for op, index, data in book.source("Bandage")] == ["buy", "make"]
    assert book.source("Flour") == ()  # Field order, mill or salvage only.


@pytest.mark.parametrize("indices", [(-1, 0, 0), (0, -1, 0), (0, 0, -1), (6, 1, 2), (3, 8, 0), (3, 0, 4)])
def test_invalid_indices_cannot_retrieve_an_unrelated_card(indices):
    with pytest.raises(ValueError):
        handbook().card(*indices)


def test_reject_inconsistent_rules_and_new_fields():
    raw = handbook().model_dump(mode="json")
    raw["shop"][0]["item"] = "unknown"
    with pytest.raises(ValidationError, match="Unknown market item"):
        Handbook.model_validate_json(json.dumps(raw))
    with pytest.raises(ValidationError, match="extra_forbidden"):
        Handbook.model_validate_json(json.dumps({**raw, "hidden": 4}))
    with pytest.raises(ValidationError):
        handbook().trades[0].orders[0].coins = 100


def test_unity_receipt_must_match_packaged_rules(tmp_path):
    verify = runpy.run_path(str(Path(__file__).parents[2] / "scripts" / "verify-vigil.py"))["check_handbook"]
    assert not verify(tmp_path)
    receipt = tmp_path / "rules.json"
    receipt.write_text(handbook().model_dump_json())
    assert verify(tmp_path)
    receipt.write_text(handbook().model_copy(update={"initialCoins": 99}).model_dump_json())
    assert not verify(tmp_path)


def test_public_clock_spans_midnight_and_matches_first_watch_windows():
    b = handbook()
    c = b.clock
    assert b.version == 3 and c.daySeconds == 240
    assert b.watchWorkGoal == 3
    assert b.seconds_to(c.start, b.bellStart) == pytest.approx(119.808)
    assert b.seconds_to(c.start, b.bellEnd) == pytest.approx(151.008)
    assert b.seconds_to(c.start, b.bellStart) + c.until_dawn(b.bellStart) == pytest.approx(271.008)
    assert c.until_dawn(c.afterCouncil) == pytest.approx(103.2)
    assert c.until_dawn(0.) == c.until_dawn(1.) == 60
    assert c.until_dawn(c.dawn) == 0
    assert (b.discussionSeconds, b.votingSeconds) == (120, 18)
    assert c.ringingSeconds + b.discussionSeconds + b.votingSeconds + c.verdictSeconds == 147
    assert c.minimumVoteSeconds == 2 and c.bellReach == 32


def test_speech_contract_matches_input_bounds_and_does_not_widen_asides():
    from actor_vigil.actions import Utterance
    from actor_vigil.handbook import VOICE_RANGE

    speech = handbook().speech
    assert (speech.localLetters, speech.meetingLetters) == (80, 90)
    assert VOICE_RANGE == {"talk": 144, "whisper": 48, "call": 256, "aside": 26}
    assert {v.id for v in speech.voices if v.canTurn} == {"talk", "call"}
    assert {v.id for v in speech.voices if v.addressedOnly} == {"aside"}
    for mode, n in (("talk", 80), ("council", 90)):
        assert Utterance(voice=mode, text="Ш" * n).text == "Ш" * n
        with pytest.raises(ValidationError):
            Utterance(voice=mode, text="Ш" * (n+1))


@pytest.mark.parametrize("patch", [
    {"clock": {"night": .3}}, {"clock": {"patrolDusk": .9}}, {"clock": {"minimumVoteSeconds": 19}},
    {"speech": {"meetingSeconds": 6}}, {"speech": {"localLetters": 91}},
    {"voice": {"id": "aside"}}, {"voice": {"addressedOnly": True}}, {"voice": {"pixels": -1}},
])
def test_reject_inconsistent_phase_or_voice_contract(patch):
    raw = handbook().model_dump(mode="json")
    for group, values in patch.items():
        entry = raw["speech"]["voices"][0] if group == "voice" else raw[group]
        entry.update(values)
    with pytest.raises(ValidationError):
        Handbook.model_validate_json(json.dumps(raw))


def test_guidance_and_flight_use_scene_values_instead_of_parallel_timers(monkeypatch):
    from actor_vigil import guidance, travel, pb
    from actor_vigil.play import View

    raw = handbook().model_dump(mode="json")
    raw["clock"].update(daySeconds=120., dawn=.2, night=.78)
    raw["speech"]["voices"][0].update(pixels=123., seconds=4.)
    b = Handbook.model_validate_json(json.dumps(raw))
    for module in (travel, guidance):
        monkeypatch.setattr(module, "handbook", lambda: b)
    w = pb.WatchObservation(stamp=pb.Stamp(phase="night"), clock=.76,
                            role="vampire", transformed=True, can_move=True)
    v = View(1, w, pb.WorkObservation(), pb.NearbyObservation(), pb.CouncilObservation())
    assert not travel.eligible(v)
    w.clock = .95
    timeline = guidance.rule_card(guidance.Question(topic="timeline"), v)
    assert travel.eligible(v)
    assert timeline["secondsUntilDawn"] == round(travel.remaining(w), 2) == 30
    speech = guidance.rule_card(guidance.Question(topic="speech"), v)
    assert speech["pixels"]["talk"] == 123 and speech["seconds"]["talk"] == 4
