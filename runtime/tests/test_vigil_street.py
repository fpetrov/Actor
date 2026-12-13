"""A name can select a respondent without changing who heard the voice."""
import pytest

from actor_vigil import companion, dialogue
from actor_vigil.street import invitation
from test_vigil_neighbours import ask, local, participant_brain
from test_vigil_social import NAMES, participant, said, scene, speak, update


@pytest.mark.parametrize("text,expected", [
    ("Народ, кто со мной?", "along"), ("Кто пойдёт со мной?", "along"),
    ("Го со мной", "along"), ("Лев, давай за мной", "along"), ("Слушай, давай походим вместе", "along"),
    ("Ребят, а что делаем?", "about_watch"), ("Лев, куда бежишь?", "about_watch"),
    ("Идём вместе?", "along"), ("Лев, давай к мельнице", "accept_meet"),
    ("Привет, пойдём вместе?", "along"), ("Кто-нибудь, давайте к мельнице", "accept_meet"),
    ("Ребята, можете купить бинт?", "accept_kit"), ("Кто-нибудь купит бинт?", "accept_kit"),
    ("Сможешь, пожалуйста, купить бинт?", "accept_kit"), ("Кто сходит за бинтом?", "accept_kit"),
    ("Кто может созвать сход?", "accept_bell"), ("Лев, можешь зайти за бинтом?", "accept_kit"),
    ("Ты куда?", "about_watch"), ("Есть минутка?", "hello"), ("Давайте вместе", "along"),
    ("Guys, can we walk together?", "along"), ("Лев, can we walk together?", "along"),
])
def test_genuine_invitation_is_a_choice_and_never_an_assignment(text, expected):
    p = participant_brain()
    v = local(ask(text))
    if expected == "accept_meet":
        v.watch.position.x, v.watch.position.y = 1010, 740
        v.nearby.people[0].at.x, v.nearby.people[0].at.y = 1040, 740
    reply = speak(p, v)
    assert reply and reply["target"] == 2 and reply["voice"] == "talk"
    assert dialogue.interpret(reply["text"], p.book.lexicon).intent == expected
    assert not p.book.assignment and not p.book.direct and not p.book.allies


@pytest.mark.parametrize("text,expected", [
    ("Кто-нибудь может проверить алтари?", "invite_watch"),
    ("Народ, проверьте руны", "invite_watch"),
    ("Кто выполнит заказ?", "invite_order"),
    ("Друзья, соберёмся у колокола", "invite_meet"),
])
def test_group_phrases_can_only_request_known_local_actions(text, expected):
    note, called = invitation(text, dialogue.vocabulary(NAMES), 0, 2)
    assert not called and not note.subject and note.intent == expected


@pytest.mark.parametrize("name,me", [("Андрей", 3), ("Ян", 4)])
@pytest.mark.parametrize("mode", ["talk", "whisper"])
def test_only_the_named_neighbour_can_accept_despite_being_last_in_line(name, me, mode):
    q = ask(f"{name}, пойдём вместе?", mode=mode)
    echo = said(me, "along", target=2, mode=mode)
    for listener in (1, me):
        p = participant_brain()
        people = [participant(i, 106) for i in NAMES if i != listener]
        v = scene(q, me=listener, people=people, start=.51)
        reply = speak(p, v)
        turn, = p.book.turns
        assert turn.called == me and turn.target == 0 and turn.subject == 0
        assert p.book.events[-1]["target"] == 0 and not p.book.direct
        assert bool(reply) == (me == listener)
        assert bool(p.book.pending_offers) == (me == listener)
        if reply:
            assert reply["target"] == 2 and reply["voice"] == mode
        both = scene(q, echo, me=listener, seq=2, people=people, start=.51)
        f = update(p, both)
        assert bool(f.facts.get("companion_receipt")) == (me == listener)
        assert bool(companion.acceptance(both, 2)) == (me == listener)
        assert not p.book.direct


@pytest.mark.parametrize("text", [
    "Не хотите идти вместе?", "Ребята, не идите за мной", "Я сказал «Лев, купи бинт»", "Лев, «Пойдём вместе»",
    "Кто не может проверить алтари?", "Кто-нибудь купит бинт и проголосует за Яна?",
    "Кто может проголосовать за Яна?", "Привет, бери руну", "Лев, я видел Яна у рун",
    "Лев, пройди к 100 300", "Лев, я не хочу ходить вместе", "Лев, я беру заказ", "Купит бинт?",
    "Лев, пойдем\nвместе", "Лев, я оборотень", "Лев, кто-то ранен?", "Лев, давай к мельнице или в лавку",
])
def test_a_name_or_group_prefix_cannot_turn_other_content_into_a_commitment(text):
    assert invitation(text, dialogue.vocabulary(NAMES), 0, 2) is None


def test_refuse_colliding_handles_incompatible_targets_self_calls_and_non_local_channels():
    for names, message, target, sender in [({1:"ЛЕВ", 2:"Лев"}, "Лев, пойдем вместе", 0, 3),
                                           (NAMES, "Лев, пойдем вместе", 3, 2),
                                           (NAMES, "Настя, пойдем вместе", 0, 2)]:
        note, called = invitation(message, dialogue.vocabulary(names), target, sender)
        assert note.intent == "unknown" and not called
    for mode in ("council", "call"):
        p = participant_brain()
        v = local(ask("Лев, пойдём вместе?", mode=mode))
        update(p, v)
        assert not p.book.turns[-1].called and not p.book.pending_offers


def test_numeric_disambiguator_must_be_present_exactly_as_displayed():
    words = dialogue.vocabulary({1: "Ян · 1", 2: "Ян · 2"})
    assert invitation("Ян, пойдём вместе?", words, 0, 3) is None
    note, ref = invitation("Ян · 2, пойдём вместе?", words, 0, 3)
    assert note.intent == "stay" and ref == 2


def test_named_public_parting_releases_only_that_partners_open_walk():
    rows = (ask("Лев, пойдём вместе?", age=3), said(1, "along", target=2, age=2))
    for name, remains in [("Лев", False), ("Андрей", True)]:
        p = participant_brain()
        v = local(*rows, ask(f"{name}, разойдёмся"))
        f = update(p, v)
        assert bool(f.facts.get("companion_receipt")) == remains
        assert bool(companion.acceptance(v, 2)) == remains


@pytest.mark.parametrize("text,kind", [
    ("Всем привет! Что думаете?", "room_opinion"), ("Есть какие-нибудь мысли?", "room_opinion"),
    ("Давайте обсудим, кто что видел", "open_floor"), ("А чё думаете?", "room_opinion"),
    ("Почему молчите все?", "break_silence"),
])
def test_discussion_variations_do_not_invent_a_suspect(text, kind):
    assert dialogue.interpret(text, dialogue.vocabulary(NAMES)) == dialogue.Statement(kind)


@pytest.mark.parametrize("case", [
    "distant", "absent", "stale", "overheard", "other_name", "call", "partial", "transformed", "ended",
    "retracted", "volunteer", "own_reply", "negative", "other_voice", "anonymous", "invisible",
])
def test_no_old_private_or_third_party_task_is_exposed_as_an_invitation(case):
    from actor_vigil.guidance import Question, rule_card

    q = ask(age=3.)
    tail = []
    if case == "stale":
        q["age"] = 6.1
    elif case == "overheard":
        q["target"] = 3
    elif case == "other_name":
        q["words"] = "Андрей, пойдём вместе?"
    elif case == "call":
        q["kind"] = "call"
    elif case == "retracted":
        tail.append(ask("Разойдёмся"))
    elif case == "volunteer":
        tail.append(said(3, "along", target=2))
    elif case == "own_reply":
        tail.append(said(1, "decline", target=2))
    elif case == "negative":
        q["words"] = "Не вздумай идти за мной!"
    elif case == "anonymous":
        q["person"] = 10000
    v = local(q, *tail, phase="ended" if case == "ended" else "day")
    if case == "distant":
        v.nearby.people[0].addressable[:] = ["call"]
    elif case == "absent":
        v.watch.ClearField("earshot")
    elif case == "partial":
        v.nearby.partial = True
    elif case == "transformed":
        v.watch.transformed = True
    elif case == "other_voice":
        v.watch.earshot.channels[:] = ["whisper"]
    elif case == "invisible":
        del v.nearby.people[:]
    assert rule_card(Question(topic="street"), v)["current"] is None


def test_voice_cooldown_is_separate_from_what_was_heard_and_does_not_widen_a_whisper():
    from actor_vigil.guidance import Question, rule_card

    v = local(ask("Сходи за бинтом", target=1, mode="whisper"), gap=24)
    v.watch.earshot.available[:] = ["talk"]
    current = rule_card(Question(topic="street"), v)["current"]
    assert current["request"] == "invite_kit" and current["voice"] == "whisper"
    assert not current["voiceAvailable"]
