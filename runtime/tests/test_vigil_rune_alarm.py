"""Fresh owner evidence may trigger a local warning. It is not village-wide knowledge."""
import pytest

from actor_vigil import social, strategy
from actor_vigil.dialogue import Statement, interpret
from test_vigil_social import participant, said, scene, speak, update


def witness():
    p = strategy.varied(3)[0].open()
    p.clock = lambda: 20.
    return p


SIGHT = said(3, "", mode="sight_rune", age=.85)
ACTOR = participant(3, 109)
TRAVELLER = participant(2, 285, addressable=["call"])


@pytest.mark.parametrize("others,mode", [([], "call"), ([TRAVELLER], "call"),
    ([participant(2, 117)], "talk"), ([participant(2), TRAVELLER | {"ref": 4}], "call")])
def test_fresh_witness_speaks_in_the_least_loud_useful_voice_and_repeats_at_council(others, mode):
    p = witness()
    people = [ACTOR, *others]
    line = speak(p, scene(SIGHT, people=people, start=.5))
    assert line and line["voice"] == mode and not line.get("target")
    assert interpret(line["text"], p.book.lexicon) == Statement("report", 3)
    assert p.initiative.log[-1]["topic"] == "rune_alarm"
    assert p.initiative.log[-1]["trigger"] == 1
    echo = said(1, "report", 3, mode=mode)
    update(p, scene(SIGHT, echo, people=people, seq=2))
    p.clock = lambda: 28.
    assert not any(c.topic in ("rune_alarm", "testimony")
                   for c in p.initiative.outside(p.frame, p.view, 28.))
    answer = speak(p, scene(SIGHT, echo, phase="discussion", seq=3, phase_seconds_left=52, phase_duration_seconds=60), now=28)
    assert answer and answer["voice"] == "council" and interpret(
        answer["text"], p.book.lexicon) == Statement("report", 3)


@pytest.mark.parametrize("rows,people,voices,role", [
    ([dict(SIGHT, age=5.5)], [ACTOR], ["talk", "call"], "villager"),
    ([SIGHT], [TRAVELLER], ["call"], "villager"),
    ([SIGHT], [ACTOR, TRAVELLER], ["whisper"], "villager"),
    ([SIGHT], [ACTOR], ["talk", "call"], "vampire"),
    ([said(0, "", mode="sight_beast")], [ACTOR], ["talk", "call"], "villager"),
    ([said(4, "report", 3, mode="aside", target=1)], [ACTOR], ["talk", "call"], "villager"),
    ([], [ACTOR, TRAVELLER], ["talk", "call"], "villager"),
    ([SIGHT], [], ["talk", "call"], "villager"),
])
def test_rune_presence_indirect_knowledge_anonymity_and_old_sights_do_not_trigger_alarms(rows, people, voices, role):
    p = witness()
    v = scene(*rows, people=people, voices=voices, role=role, start=.5)
    v.nearby.sites.add(kind="rune", at=v.watch.position)
    speak(p, v)
    assert all(choice["topic"] != "rune_alarm" for choice in p.initiative.log)


def test_direct_question_takes_precedence_and_a_private_answer_stays_private():
    p = witness()
    question = said(2, "ask", mode="aside", target=1)
    answer = speak(p, scene(SIGHT, question, people=[ACTOR, participant(2, 110)], start=.5))
    assert answer and answer["voice"] == "aside" and answer["target"] == 2
    assert interpret(answer["text"], p.book.lexicon) == Statement("report", 3)


def test_an_optional_refusal_has_no_public_or_private_echo():
    p = social.Perspective(clock=lambda: 20., select=lambda _f, _c: "silence")
    view = scene(SIGHT, people=[ACTOR, TRAVELLER], start=.50)
    assert not speak(p, view)
    assert not speak(p, view, now=21.)
    assert [c["topic"] for c in p.initiative.log] == ["rune_alarm"]
    assert not p.book.declared and not p.book.sent


def test_witness_pauses_to_speak_and_yields_to_a_second_public_witness_only():
    fresh = dict(SIGHT, age=.07)
    p = witness()
    assert not speak(p, scene(fresh, start=.5, people=[ACTOR, TRAVELLER]))
    assert not p.initiative.log
    p.clock = lambda: 21.
    echo = said(2, "report", 3, mode="call", age=.3)
    assert not speak(p, scene(SIGHT, echo, start=.5, people=[ACTOR, TRAVELLER], seq=2), now=21.)
    assert not p.book.sent and p.book.direct == {3: "sight_rune"}
    q = witness()
    private = said(2, "report", 3, mode="aside", target=1)
    speech = speak(q, scene(SIGHT, private, start=.5, people=[ACTOR, TRAVELLER]))
    assert speech and speech["voice"] == "call"
