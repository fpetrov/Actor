import pytest

from actor_vigil import social
from actor_vigil.audience import forecast
from actor_vigil.dialogue import Statement, interpret
from actor_vigil.social_memory import Receipt
from test_vigil_social import NAMES, participant, said, scene, speak, update


def watching(**args):
    return social.Perspective(conduct="audience", clock=lambda: 20., **args)


def test_counterfactual_claim_distinguishes_source_repetition_from_new_support():
    second = Receipt(1, 1, 0., "whisper", 3, 2, Statement("report", 4))
    first = forecast(NAMES, 2, [], "evidence", 1, 4)
    result = forecast(NAMES, 2, [second], "evidence", 1, 4)
    assert result.before == pytest.approx(first.after)
    assert not first.new_support and result.new_support and result.gain > first.gain
    assert forecast(NAMES, 2, [second], "evidence", 3, 4).gain == 0
    assert forecast(NAMES, 2, [second], "direct", 1, 4).gain == 0
    with pytest.raises(ValueError, match="three"):
        forecast(NAMES, 2, [], "evidence", 2, 4)
    with pytest.raises(ValueError, match="ordered"):
        forecast(NAMES, 2, [second, second], "evidence", 1, 4)


@pytest.mark.parametrize(("mode", "source", "target"), [
    ("sight_rune", 2, 0), ("aside", 3, 1), ("talk", 3, 0), ("hidden", 3, 2)])
def test_hypothetical_listener_cannot_receive_a_private_sight_or_an_unconfirmed_line(mode, source, target):
    receipt = Receipt(3, 1, 0., mode, source, target, Statement("report", 4))
    with pytest.raises(ValueError, match="shared"):
        forecast(NAMES, 2, [receipt], "evidence", 1, 4)


def test_listener_model_sees_own_words_and_known_deliveries_not_other_peoples_sights():
    p = watching()
    rows = (said(4, "", mode="sight_rune"), said(3, "report", 4, mode="whisper", target=2),
            said(4, "deny", mode="aside", target=1), said(1, "ask", mode="talk", target=2))
    update(p, scene(*rows))
    b = p.book
    assert [r.number for r in b.shared(2)] == [2]
    assert [r.number for r in b.shared(3)] == [2]
    assert [r.number for r in b.shared(4)] == [3]
    with pytest.raises(ValueError):
        b.shared(1)
    audience = p.initiative.audience
    assert audience.gain(2, 4) > 1 and audience.gain(3, 4) == 0
    assert audience.gain(2, 4) > 1 and audience.metrics["forecasts"] == 1
    assert b.suspect() == 4 and b.last == len(rows) and len(b.events) == len(rows)
    update(p, scene(*rows, said(1, "report", 4, target=2), seq=2))
    assert audience.gain(2, 4) == 0 and b.last == len(rows)+1


def test_reach_multiple_new_listeners_unless_the_suspect_can_hear():
    ordinary = [participant(3, x=101), participant(2, x=115)]
    rows = (said(4, "", mode="sight_rune"),)
    speakers = [watching() for _ in range(3)]
    full = speak(speakers[0], scene(*rows, people=ordinary))
    assert full["voice"] == "whisper"
    tight = speak(speakers[1], scene(*rows, people=[*ordinary, participant(4)]))
    assert tight["voice"] == "aside" and tight["target"] != 4
    crowd = [participant(3, addressable=["talk"]), participant(4, addressable=["talk"])]
    assert speak(speakers[2], scene(*rows, people=crowd, start=.5, voices=["talk"])) is None
    assert not speakers[2].initiative.log


def test_question_can_only_narrow_the_potential_audience():
    rows = (said(4, "", mode="sight_attack"), said(3, "ask", mode="aside", target=1))
    crew = [participant(2), participant(3, x=120)]
    answer = speak(watching(), scene(*rows, people=crew))
    assert (answer["target"], answer["voice"]) == (3, "aside")
    crew[1] = participant(3, x=140, addressable=["talk", "whisper"])
    assert speak(watching(), scene(*rows, people=crew, start=.5)) is None


def test_prior_testimony_can_make_a_second_witness_more_useful_despite_distance():
    rows = (said(4, "", mode="sight_change"), said(3, "change", 4, target=2))
    p = watching()
    reply = speak(p, scene(*rows, people=[participant(3), participant(2, x=140)]))
    assert reply["target"] == 2 and interpret(reply["text"], p.book.lexicon) == Statement("change", 4)
    assert p.book.exposed(2, Statement("change", 4))
    assert p.initiative.audience.gain(2, 4) > 1


def test_marked_traveller_avoids_a_possible_witness_and_keeps_one_story_until_council():
    p = watching()
    update(p, scene(role="vampire", people=[participant(2)], start=.34))
    update(p, scene(role="vampire", runes=1, start=.35, seq=2))
    possible = p.initiative.audience.near_collection
    assert possible == {2} and not p.book.accusers(1)
    talk = speak(p, scene(role="vampire", runes=2, start=.43, seq=3, people=[participant(2)]))
    assert talk is None
    # A passer-by after the collection did not see it as far as we know.
    p.clock = lambda: 25.
    speech = speak(p, scene(role="vampire", runes=2, start=.49, seq=4, people=[participant(3)]), 25.)
    assert speech["target"] == 3 and speech["voice"] == "aside"
    target = interpret(speech["text"], p.book.lexicon).subject
    assert target in (2, 4) and not p.book.declared
    echo = said(1, "report", target, 3, "aside", age=5.)
    council = scene(echo, role="vampire", phase="discussion", phase_seconds_left=15, seq=5)
    public = speak(p, council, 35.)
    assert p.book.declared == target and p.initiative.cover == target
    assert interpret(public["text"], p.book.lexicon).subject == target


def test_false_report_is_unavailable_to_an_ordinary_player():
    p = watching()
    update(p, scene(start=.34))
    a = p.initiative.audience
    assert a.private_bluff({2: participant(2)}, [2]) is None
    with pytest.raises(ValueError, match="marked"):
        a.best_cover([2, 3, 4], set())
