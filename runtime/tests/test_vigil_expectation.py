from copy import deepcopy

import pytest

from actor_vigil import expectation
from actor_vigil.dialogue import IDENTIFICATIONS
from actor_vigil.social_memory import MEMORIES
from test_vigil_audience import watching
from test_vigil_perspectives import row, ROSTER
from test_vigil_social import said, scene, update


@pytest.mark.parametrize("intent", sorted(IDENTIFICATIONS))
@pytest.mark.parametrize("memory", MEMORIES)
def test_self_report_predicts_the_speaker_without_increasing_their_own_confidence(intent, memory):
    original = expectation.estimate(ROSTER, 2, [], memory, 1)
    guess = expectation.estimate(ROSTER, 2, [row(1, 2, intent, 4)], memory, 1)
    assert original.shared == original.declared == guess.shared == 0
    assert guess.claim == guess.concern == guess.declared == guess.broad == 4


def test_repetition_is_one_stance_and_conflict_or_clearing_suppresses_it():
    r = [row(1, 2), row(2, 2, "change")]
    assert expectation.estimate(ROSTER, 2, r, "evidence", 1).declared == 4
    for report in (row(3, 2, "alibi"), row(3, 2, subject=3), row(3, 2, subject=2)):
        g = expectation.estimate(ROSTER, 2, [*r, report], "evidence", 1)
        assert g.declared == g.broad == g.shared == 0
    assert expectation.estimate(ROSTER, 2, [row(1, 2, subject=9)], "evidence", 1).claim == 0
    assert expectation.estimate(ROSTER, 2, [row(1, 2, subject=2)], "evidence", 1).claim == 0


@pytest.mark.parametrize("intent", ["accuse", "relay"])
def test_an_accusation_is_not_a_first_person_claim(intent):
    g = expectation.estimate(ROSTER, 2, [row(1, 2, intent)], "evidence", 1)
    assert g.claim == g.declared == 0 and g.concern == g.broad == 4


def test_only_current_day_can_declare_a_position():
    assert expectation.estimate(ROSTER, 2, [row(1, 2)], "evidence", 2).claim == 0
    with pytest.raises(ValueError, match="future"):
        expectation.estimate(ROSTER, 2, [row(1, 2, day=2)], "evidence", 1)


def test_reject_crossed_receipts_and_sights_and_the_wrong_participant():
    for r in (row(1, 3, target=4, mode="whisper"), row(1, 4, "sight_rune", mode="sight_rune")):
        with pytest.raises(ValueError, match="shared"):
            expectation.estimate(ROSTER, 2, [r], "evidence", 1)
    with pytest.raises(ValueError, match="participant"):
        expectation.estimate(ROSTER, 32, [], "evidence", 1)


def test_persistent_memory_is_unchanged_even_when_the_speaker_is_lying():
    p = watching()
    update(p, scene(said(3, "", mode="sight_rune"), said(3, "report", 4, mode="whisper", target=2)))
    b = p.book
    def known():
        return deepcopy((b.direct, b.events, b.estimates, b.turns, b.shared(3), b.conflicts, b.counts))
    original = known()
    assert b.suspect() == 3 and expectation.anticipate(b, 3).declared == 4
    assert expectation.anticipate(b, 2).claim == 0
    assert known() == original
    with pytest.raises(ValueError, match="different participant"):
        expectation.anticipate(b, b.me)


@pytest.mark.parametrize("phase", ["voting", "verdict", "night", "ended"])
def test_on_demand_forecast_never_consults_the_result_or_an_open_vote(phase):
    card = expectation.outlook(scene(said(2, "report", 4), phase=phase))
    assert not card["predictions"] and card["status"] == "outside_forecast_window"


def test_missing_messages_cannot_be_treated_as_absence_of_a_contradiction():
    line = said(2, "report", 4)
    assert expectation.outlook(scene(line, offset=2))["status"] == "incomplete_history"
    v = scene(line, line)
    v.watch.earshot.recent[1].number = 3
    assert expectation.outlook(v)["status"] == "incomplete_history"
    v.watch.ClearField("earshot")
    assert expectation.outlook(v)["status"] == "missing_directory"


def test_personal_sight_and_an_overheard_whisper_do_not_expand_a_third_partys_evidence():
    initial = scene(said(2, "report", 4, mode="aside", target=1))
    later = scene(said(2, "report", 4, mode="aside", target=1), said(2, "", mode="sight_rune"))
    future = scene(said(2, "report", 4, mode="aside", target=1),
                   said(3, "report", 2, mode="whisper", target=4))
    a = expectation.outlook(initial)
    assert a["status"] == "estimated" and a["predictions"] == [
        dict(person=2, receipts=1, shared=0, declared=4, claim=4)]
    assert expectation.outlook(later) == a
    # The owner overhears another whisper. It is outside participant 2's known audience.
    assert expectation.outlook(future)["predictions"][0] == a["predictions"][0]


def test_ambiguous_claim_does_not_become_a_prediction_by_itself():
    v = scene(said(2, "report", 4, mode="council"), said(2, "change", 3, mode="council"), phase="discussion")
    row = expectation.outlook(v)["predictions"][0]
    assert row["person"] == 2 and row["claim"] is None and row["shared"] == row["declared"] == 0


def test_no_player_names_messages_or_roles_even_in_the_largest_directory():
    import json
    v = scene(said(2, "report", 4, mode="council"), phase="discussion")
    for ref in range(5, 9):
        v.watch.earshot.participants.add(ref=ref, name=f"Guest{ref}")
        v.council.seats.add(number=ref+3, person_ref=ref, name=f"Guest{ref}")
    v.watch.earshot.recent.add(day=1, number=2, kind="council", person=4, words="Reveal the secret")
    card = expectation.outlook(v)
    raw = json.dumps(card, ensure_ascii=False).encode()
    assert len(card["predictions"]) == 7 and len(raw) < 1536
    assert b"Reveal" not in raw and b"Guest" not in raw and b"werewolf" not in raw
