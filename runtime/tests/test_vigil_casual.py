"""Informal questions in the square and at the fire still have a bounded audience."""
import pytest

from actor_vigil import discussion, requests, social
from actor_vigil.dialogue import Statement, vocabulary
from test_vigil_social import NAMES, council_at, inquiry, participant, scene, speak


def next_turn(me, text, *, street=False, target=0):
    p = social.Perspective(clock=lambda: 20.)
    q = inquiry(text, person=4, kind="talk" if street else "council", age=1.9, target=target)
    v = (scene(q, me=me, people=[participant(4, 112)]) if street else council_at(32, q, me=me))
    spoken = speak(p, v)
    assert not p.book.direct and not p.book.suspect() and not p.book.assignment and not p.book.contested
    if spoken:
        assert spoken.get("target", 0) == (4 if street else 0)
        assert p.initiative.log[-1]["reply"] == 1
        return p.initiative.log[-1]["choice"]


@pytest.mark.parametrize("line", [
    "Есть идеи?", "Ребята, есть какие-нибудь идеи?", "Ваши мысли?", "Есть у кого предположения?",
    "Как думаете?", "А ты что думаешь?", "Ну что думаешь?", "А что ты думаешь?", "А ты что скажешь?",
    "Ваши версии?", "Кто виноват?",
])
def test_informal_opinion_prompt_does_not_single_out_a_suspect(line):
    assert requests.listen(line, vocabulary(NAMES)) == Statement("room_opinion")
    assert [next_turn(me, line) for me in (1, 2, 3)] == ["uncertain", None, None]


@pytest.mark.parametrize("line", [
    "Вы чего молчите?", "Все чего молчат?", "Вы чё все молчите?", "Все тут?", "Ребят, вы тут?",
    "Ау, есть кто?", "Кто-нибудь тут есть?",
])
def test_question_about_silence_is_a_prompt_for_one_answer(line):
    assert requests.listen(line, vocabulary(NAMES)) == Statement("break_silence")
    assert [next_turn(me, line) for me in (1, 2, 3)] == ["listening", None, None]


@pytest.mark.parametrize("line", [
    "Лев, а ты что думаешь?", "Лев, как думаешь?", "Лев, ты что скажешь?",
    "Лев, какие у тебя версии?", "Лев, есть идеи?",
])
def test_inviting_someone_by_name_leaves_their_neighbours_out(line):
    assert requests.listen(line, vocabulary(NAMES)) == Statement("ask_opinion", 1)
    assert [next_turn(me, line) for me in (1, 2, 3)] == ["caution", None, None]
    assert [next_turn(me, line, street=True) for me in (1, 2, 3)] == ["uncertain", None, None]
    # Mismatched game address and vocative. The selected listener can ask for clarification.
    assert [next_turn(me, line, street=True, target=2) for me in (1, 2, 3)] == [None, "repeat", None]


@pytest.mark.parametrize("line", ["Прив!", "Здарова", "Ребята, что нового?", "Что у тебя нового?", "Что нового"])
def test_casual_street_question_or_greeting(line):
    assert next_turn(1, line, street=True) == ("hello" if "нового" not in line else "about_watch")


@pytest.mark.parametrize("line", [
    "Вы чего молчите? Пошли за мной", "Не говори, кто виноват", "Лев, а ты что думаешь? Казним Яна",
    "Кто виноват? Ян?", "Я бы спросил, есть идеи?", "Лев, как думаешь, кто у алтаря?",
    "Ребята, есть идеи насчёт Льва?", "Лев или Настя, как думаешь?", "У Яна есть идеи",
])
def test_only_complete_prompts_and_unambiguous_names(line):
    note = requests.listen(line, vocabulary(NAMES))
    assert note == Statement("unknown")
    assert note.intent not in discussion.INVITATIONS
    assert not any(next_turn(me, line) for me in (1, 2, 3))

def test_an_unrelated_introduction_can_resume_without_reserving_a_quiet_neighbour():
    from actor_vigil import neighbours
    row = inquiry("Лев, а ты что думаешь?", person=4, kind="talk", age=1.9)
    p = social.Perspective(clock=lambda: 20.)
    assert not speak(p, scene(row, me=3, people=[participant(4, 112)]))
    assert neighbours.engaged(p.book, 4, 20.)
    assert neighbours.engaged(p.book, 1, 20.)
    assert not neighbours.engaged(p.book, 2, 20.)
    assert not neighbours.engaged(p.book, 4, 21.)
    assert not p.book.assignment
    p.clock = lambda: 21.
    reply = speak(p, scene({**row, "age": 2.9}, me=3, seq=2, people=[participant(4, 112)]), now=21.)
    assert reply["target"] == 4 and p.initiative.log[-1]["topic"] == "introduction"
