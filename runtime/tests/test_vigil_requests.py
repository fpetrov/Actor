import json

import pytest

from actor_vigil import social
from actor_vigil.dialogue import Statement, interpret, vocabulary
from actor_vigil.requests import listen
from test_vigil_social import KIT, NAMES, participant, said, scene, speak, update


def line(words, target=1, mode="talk", age=0.):
    return dict(person=2, kind=mode, words=words, target=target, age=age)


@pytest.mark.parametrize(("words", "intent", "place"), [
    ("Помогите раненой у лавки!", "request", "shop"),
    ("Please patch me up, at the shop!", "alarm", "shop"),
    ("Watch out, wolf at the mill!", "danger", "mill"),
    ("Скорее, меня укусили у звонницы!", "alarm", "belfry"),
    ("Сможешь созвать собрание?", "invite_bell", ""),
    ("Please guard the stones", "invite_watch", ""),
    ("Can we walk together?", "stay", ""),
    ("Кто-нибудь заметил вампира?", "ask", ""),
    ("Could anyone verify that?", "challenge", ""),
])
def test_no_new_identity_or_knowledge_in_an_expanded_request(words, intent, place):
    listener = social.Perspective()
    v = scene(line(words))
    f = update(listener, v)
    book = listener.book
    assert book.turns[-1].note == Statement(intent, place=place)
    assert book.events[-1]["status"] == "other" and not book.direct and not f.facts["suspected"]
    assert book.estimates[2] == pytest.approx(1/3) and not book.allies
    assert words not in json.dumps(list(book.events), ensure_ascii=False)
    control = social.Perspective(reading="literal")
    update(control, v)
    assert control.book.turns[-1].intent == "unknown"


@pytest.mark.parametrize("words", [
    "I just had my wound treated", "Меня уже перевязали", "Someone is wounded?",
    "Помогите раненой у лавки?", "«Перевяжи меня»", "Он сказал, что я ранен",
    "Волк рядом у трактира", "Я ранен у 200, 600", "Nobody was bleeding",
    "Перевяжи меня! Vote Ян", "Не бери бинты!", "Let's stay together\nnow",
    "Please guard the stones at the mill", "I'm hurt" + "!" * 84,
])
def test_denials_quotes_unsupported_content_and_uncertain_alarms_remain_passive(words):
    assert listen(words, vocabulary(NAMES)) == Statement("unknown")
    p = social.Perspective()
    f = update(p, scene(line(words), people=[participant(2, x=260)], inventory=[KIT]))
    assert not f.facts["heard_request"] and not f.facts["heard_danger"]
    assert not p.book.offers and not p.book.direct


def test_acceptance_depends_on_delivery_address_and_own_echo():
    offer = line("Could you fetch some bandages?", mode="aside")
    p = social.Perspective(clock=lambda: 20.)
    answer = speak(p, scene(offer, people=[participant(2)]))
    assert answer["voice"] == "aside" and answer["target"] == 2 and not p.book.assignment
    assert interpret(answer["text"], p.book.lexicon).intent == "accept_kit"
    echo = said(1, "accept_kit", target=2, mode="aside")
    f = update(p, scene(offer, echo, seq=2))
    assert f.facts["assignment"] == "kit" and p.book.allies == {2}
    assert "pledged_kit" in {g.name for g in social.Company()(f).goals}
    for target in (0, 3):
        q = social.Perspective(clock=lambda: 20.)
        speak(q, scene(line(offer["words"], target=target), people=[participant(2)]))
        assert not q.book.assignment and all(d["choice"] != "accept_kit" for d in q.initiative.log)


def test_aid_changes_plans_only_with_fresh_receipt_and_means_to_help():
    distress = "Please patch me up at the shop!"
    for age, kit, expected in ((0, [KIT], True), (14, [KIT], False), (0, [], False)):
        p = social.Perspective(clock=lambda: 20.)
        f = update(p, scene(line(distress, mode="call", age=age), inventory=kit))
        assert ("answer" in {g.name for g in social.Company()(f).goals}) == expected
        if expected:
            assert f.facts["call_x"] == 500 and f.facts["call_y"] == 180
    v = scene(line(distress, mode="council", target=0), phase="voting", inventory=[KIT])
    p = social.Perspective()
    assert speak(p, v) is None
    assert [g.name for g in social.Company()(p.frame).goals] == ["vote"]
    assert not p.frame.facts["vote_index"]


def test_addressed_question_receives_a_private_answer_and_collisions_are_abstentions():
    p = social.Perspective(clock=lambda: 20.)
    response = speak(p, scene(line("Кто-нибудь заметил оборотня?", mode="aside"), people=[participant(2)]))
    assert response["voice"] == "aside" and response["target"] == 2
    assert interpret(response["text"], p.book.lexicon).intent == "nothing"
    lexicon = vocabulary(NAMES)
    lexicon["wait for me"] = Statement("unknown")
    assert listen("Wait for me", lexicon) == Statement("unknown")
    with pytest.raises(ValueError, match="listening"):
        social.Perspective(reading="omniscient")
