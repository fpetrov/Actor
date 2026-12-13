"""A traveller can describe a stop in their own day, never another actor's route."""
import pytest

from actor_vigil import dialogue as d, strategy
from actor_vigil.whereabouts import LastStop
from test_vigil_social import NAMES, council_at, participant, said, scene, speak, update


def at(x, y=180, **options):
    v = scene(**options)
    v.watch.position.x = x
    v.watch.position.y = y
    return v


def guest(txt, *, voice="council", speaker=4, recipient=0, age=3.):
    return dict(kind=voice, person=speaker, target=recipient, age=age, words=txt)


def visitor(visited=True, *, me=1, role="villager"):
    p = strategy.varied(3)[me-1].open()
    for i, x in enumerate([353, 380, 410, 440, 465, 487, 498, 498]):
        p.clock = lambda: 10. + i*.15
        update(p, at(x if visited else 498, seq=i+1, me=me, role=role))
    p.clock = lambda: 32.
    assert p.book.stop.place == ("shop" if visited else "")
    return p


def statement(p, v):
    line = speak(p, v, 32.)
    assert line
    note = d.interpret(line["text"], p.book.lexicon)
    assert not note.concern and not note.first_hand and not note.subject
    return note, line


@pytest.mark.parametrize("voice", ["talk", "whisper", "aside"])
@pytest.mark.parametrize("target,words", [(0, "Кто где был?"), (1, "Ты где был?"), (0, "Лев, где ты был?")])
def test_street_replies_stay_with_one_sender_on_the_same_channel(voice, target, words):
    p = visitor()
    v = scene(guest(words, voice=voice, recipient=target), people=[participant(4)], seq=10)
    if voice == "aside" and not target:
        assert not speak(p, v, 32.)
    else:
        note, line = statement(p, v)
        assert note == d.Statement("last_stop", place="shop")
        assert line["voice"] == voice and line["target"] == 4 and p.initiative.log[-1]["reply"] == 1
        assert not p.book.assignment


@pytest.mark.parametrize("words", ["Кто где был?", "Кто где был перед сходом?", "Где вы были?",
                                   "Где пропадал?", "Лев, куда ходил?", "Where did you go?",
                                   "Where was everyone?", "Лев, где ты был?", "Лев, where were you?"])
@pytest.mark.parametrize("role", ["villager", "werewolf", "vampire"])
def test_respond_only_about_the_owners_stop_and_do_not_change_the_vote(words, role):
    p = visitor(role=role)
    previous = p.book.suspect()
    note, line = statement(p, council_at(32, guest(words), seq=10, role=role))
    assert note == d.Statement("last_stop", place="shop")
    assert "у лавки" in line["text"] and "target" not in line and line["voice"] == "council"
    assert p.book.suspect() == previous and not p.book.direct
    assert "silence" in p.initiative.log[-1]["options"]


def test_second_volunteer_does_not_echo_the_first_or_ignore_an_address():
    p = visitor(me=2)
    q = guest("Кто где был?")
    early = council_at(32, guest("Кто где был?", age=1.6), seq=10, me=2)
    assert not speak(p, early, 32.)
    response = said(1, "last_stop", mode="council", place="mill", age=.7)
    assert not speak(p, council_at(30, q, response, seq=11, me=2), 34.)
    p = visitor(me=2)
    assert not speak(p, council_at(32, guest("Лев, где ты был?"), seq=10, me=2), 32.)
    note, _ = statement(p, council_at(32, guest("Настя, где ты была?"), seq=11, me=2, offset=1))
    assert note.place == "shop"


def test_no_answer_to_a_group_without_a_stop_but_can_admit_uncertainty_when_named():
    p = visitor(False)
    assert not speak(p, council_at(32, guest("Кто где был?"), seq=10), 32.)
    p = visitor(False)
    note, _ = statement(p, council_at(32, guest("Лев, где ты был?"), seq=10))
    assert note == d.Statement("no_stop")
    p = visitor(False)
    whisper = said(3, "last_stop", target=1, mode="aside", age=6, place="shop")
    note, _ = statement(p, council_at(32, whisper, guest("Лев, где ты был?"), seq=10))
    assert note == d.Statement("no_stop") and not p.book.stop.place
    assert not p.book.cleared and not p.book.allies


@pytest.mark.parametrize("text", ["Кто где был вчера?", "Где была Настя?", "Он спросил, где ты был?",
                                  "Лев, ты был у мельницы?", "Не скажу, где был", "Где ты сейчас?",
                                  "Если я спрошу, где ты был?", "Кто где был? Идём вместе!",
                                  "Лев, где был Андрей?", "Where was she?", "«Где вы были?»"])
def test_whereabouts_cannot_be_extracted_from_an_opaque_statement(text):
    assert d.interpret(text, d.vocabulary(NAMES)).intent == "unknown"


def test_refuse_to_name_an_unobserved_landmark():
    for place in ("", "rune", "workshop", "my_account"):
        with pytest.raises(ValueError):
            d.Proposal(d.Statement("last_stop", place=place), "council").speak(NAMES, 2, 1)


@pytest.mark.parametrize("interrupt", ["warp", "gap", "miss", "night", "discussion", "wounded", "flight"])
def test_placement_and_missing_observations_are_not_visits(interrupt):
    stop = LastStop()
    for i, x in enumerate((390, 420, 450, 474, 485, 497, 495, 495)):
        v = at(x)
        if interrupt == "warp":
            v.watch.position.x = 85 if i < 3 else 501
        if interrupt == "miss" and i >= 3:
            v.work.ClearField("shop")
        if interrupt in ("night", "discussion") and i == 3:
            v.watch.stamp.phase = interrupt
        if interrupt == "wounded" and i == 3:
            v.watch.wounded = True
        if interrupt == "flight" and i == 3:
            v.watch.flight_remaining = 1.
        stop.observe(v, i*.15 + (1 if interrupt == "gap" and i >= 3 else 0))
    assert not stop.place


def test_second_approach_changes_the_answer_but_next_day_discards_it():
    p = visitor()
    for i in range(12):
        p.clock = lambda: 12. + i*.2
        update(p, at(max(300, 498-21*i), 150, seq=10+i))
    assert p.book.stop.place == "belfry"
    update(p, scene(day=2, seq=23))
    assert not p.book.stop.place
    assert not p.book.cleared and not p.book.direct


@pytest.mark.parametrize("word", ["Ты видел кто брал руну?", "Видела, кто взял руну?",
                                  "Кто-нибудь видел, кто взял руну?", "Кто брал эту руну?"])
def test_more_rune_questions_belong_to_request_reading_without_claims(word):
    from actor_vigil.requests import listen
    lexicon = d.vocabulary(NAMES)
    assert d.interpret(word, lexicon) == d.Statement("unknown")
    assert listen(word, lexicon) == d.Statement("ask")
    assert listen('Он спросил «' + word + '»', lexicon) == d.Statement("unknown")
