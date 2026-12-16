import asyncio

import pytest

from actor_vigil import social
from test_vigil_social import scene, speak, update


def line(ref, words, age=2., mode="council", target=0):
    return dict(person=ref, words=words, age=age, kind=mode, target=target)


@pytest.fixture
def player(monkeypatch):
    monkeypatch.setenv("VIGIL_COUNCIL_CHAT", "1")
    monkeypatch.delenv("VIGIL_CHAT_WEIGHTS", raising=False)
    now = [1.]
    seat = social.Perspective(clock=lambda: now[0])
    update(seat, scene())

    def council(*rows, elapsed=10, day=1, phase="discussion"):
        now[0] += 2.
        state = scene(*rows, seq=round(now[0]), day=day, phase=phase,
                      phase_duration_seconds=120, phase_seconds_left=120-elapsed)
        return speak(seat, state, now[0])

    return seat, council


def test_two_named_healers_use_only_a_confirmed_treatment(player):
    seat, council = player
    seat.book.treatments.add((1, "night", 4))
    request = line(4, "Лев и Андрей, подтвердите, что вы меня лечили?")
    assert council(request)["text"] == "Ян, да, я перевязал тебе рану."
    assert council(line(4, "Настя и Андрей, вы меня лечили?"), day=2, elapsed=1) is None


def test_two_separate_group_questions_survive_unrelated_public_lines(player):
    seat, council = player
    original = line(2, "Кто где был и что делал?", 4.)
    unrelated = line(3, "Я слышал шум.", .7)
    first = council(original, unrelated)["text"]
    echo = line(1, first, 1.5)
    assert council(original, unrelated, echo, elapsed=2) is None
    repeat = line(2, original["words"], 1)
    assert council(original, unrelated, echo, repeat)["text"] == first
    assert seat.book.replied == {1}


def test_asks_about_specific_public_claim_without_a_human_question(player):
    _, council = player
    words = council(line(3, "Меня сегодня можно было встретить у мельницы.", 4.))["text"]
    assert words == "Андрей, кто может подтвердить твою версию?"


def test_an_ordinary_mention_does_not_draft_a_reply(player):
    _, council = player
    assert council(line(2, "Лев взял руну, по-моему.", .1), elapsed=1) is None
    reply = council(line(2, "Настя, ты видела Льва у мельницы?"), elapsed=1)
    assert reply is None


def test_model_receives_only_public_speech_and_is_cancelled_when_council_closes(player):
    seat, council = player
    observed = []

    class Model:
        failed = False

        async def ask(self, context, deadline):
            observed.append(context)
            await asyncio.sleep(10)

    async def check():
        seat.initiative.chat.model = Model()
        last = line(2, "Лев, можешь перечислить, кому веришь?")
        assert council(line(3, "Это было у моста."),
                       line(2, "Тайная реплика.", mode="aside", target=1), last) is None
        await asyncio.sleep(0)
        assert observed[0]["публичный разговор"] == [["Андрей", "Это было у моста."], ["Настя", last["words"]]]
        assert seat.initiative.chat.pending
        council(phase="voting")
        assert seat.initiative.chat.pending is None
        await asyncio.sleep(0)

    asyncio.run(check())


def test_invalid_model_number_is_replaced_with_a_spoken_answer(player):
    seat, council = player

    class Model:
        failed = False

        async def ask(self, context, deadline):
            return "1"

    async def check():
        seat.initiative.chat.model = Model()
        last = line(2, "Лев, кому здесь можно доверять?")
        assert council(last) is None
        await asyncio.sleep(0)
        answer = council(last)
        assert answer["text"] == "По этому вопросу у меня нет надёжных наблюдений."

    asyncio.run(check())


def test_cover_holds_under_an_accusation_and_a_follow_up(monkeypatch):
    monkeypatch.setenv("VIGIL_COUNCIL_CHAT", "1")
    monkeypatch.delenv("VIGIL_CHAT_WEIGHTS", raising=False)
    now = [1.]
    seat = social.Perspective(clock=lambda: now[0])
    update(seat, scene(role="vampire"))
    seat.book.stop.place = "mill"
    accusation = line(2, "Под подозрением — Лев", 5.)
    now[0] = 12.
    first = speak(seat, scene(accusation, role="vampire", phase="discussion", seq=2,
                             phase_duration_seconds=120, phase_seconds_left=100), now[0])
    assert "у мельницы" in first["text"] and "где" in first["text"]
    now[0] = 18.
    echo = line(1, first["text"], 4.)
    follow = line(3, "Лев, кто может подтвердить твою версию?")
    next_reply = speak(seat, scene(accusation, echo, follow, role="vampire", phase="discussion", seq=3,
                                  phase_duration_seconds=120, phase_seconds_left=94), now[0])
    assert "у мельницы" in next_reply["text"]


@pytest.mark.parametrize("words", [
    "кто у нас там под подозрением",
    "А кого мы вообще подозреваем?",
    "Ребята, кто у нас под подозрением",
    "Лев, кого ты подозреваешь",
    "Меня ночью ранили. А кто у нас под подозрением?",
])
def test_suspicion_question_gets_answer_late_in_council(player, words):
    _, council = player
    reply = council(line(2, words), elapsed=85)
    assert reply is not None
    assert reply["voice"] == "council"


@pytest.mark.parametrize("words", ["Я понял, кого у нас подозревают", "Кто-то попал под подозрение."])
def test_suspicion_statement_does_not_require_an_answer(player, words):
    seat, council = player
    assert council(line(2, words), elapsed=85) is None
    assert seat.book.replied == set()


def test_slow_model_does_not_hold_the_floor_after_reply_deadline(player):
    seat, council = player

    class Model:
        failed = False

        async def ask(self, context, deadline):
            await asyncio.sleep(10)

    async def check():
        seat.initiative.chat.model = Model()
        asked = line(2, "Лев, кому здесь можно доверять?")
        assert council(asked, elapsed=109) is None
        await asyncio.sleep(0)
        assert council(asked, elapsed=111) is None
        answer = council(asked, elapsed=113)
        assert answer and answer["voice"] == "council"
        await asyncio.sleep(0)

    asyncio.run(check())


@pytest.mark.parametrize("words", ["а есть еще версии", "кого считаем вампиром?", "за кого голосуем"])
def test_colloquial_council_questions_get_a_reply(player, words):
    _, council = player
    reply = council(line(2, words), elapsed=91)
    assert reply and reply["voice"] == "council"


def test_agent_can_follow_up_an_unclassified_statement_when_the_floor_is_quiet(player):
    seat, council = player
    used = []

    class Model:
        failed = False

        async def ask(self, context, deadline):
            used.append(context["реплика"])
            return "Ян, там были следы вампира?"

    async def check():
        seat.initiative.chat.model = Model()
        point = line(4, "У реки после колокола мелькнула тень.", 2.4)
        assert council(point, elapsed=68) is None
        await asyncio.sleep(0)
        reply = council(point, elapsed=70)
        assert reply and reply["text"].endswith("?")
        assert used == [["Ян", point["words"]]]

    asyncio.run(check())


def test_a_witness_uses_their_observation_when_asked_for_versions(player):
    seat, council = player
    seat.book.direct[3] = "sight_rune"
    reply = council(line(2, "а есть еще версии"), elapsed=78)
    assert "Андрей" in reply["text"] and "рун" in reply["text"].lower()


def test_agent_asks_about_a_concrete_sighting_if_model_declines(player):
    seat, council = player

    class Model:
        failed = False

        async def ask(self, context, deadline):
            return "ПРОПУСК"

    async def check():
        seat.initiative.chat.model = Model()
        point = line(4, "У реки после колокола мелькнула тень.", 2.4)
        assert council(point, elapsed=68) is None
        await asyncio.sleep(0)
        assert council(point, elapsed=70)["text"] == "Ян, что именно удалось разглядеть?"

    asyncio.run(check())


def test_model_can_word_an_answer_using_a_known_location(player):
    seat, council = player
    seat.book.stop.place = "mill"
    seen = []

    class Model:
        failed = False

        async def ask(self, context, deadline):
            seen.append(context)
            return "У мельницы был. Ян, ты мимо проходил?"

    async def check():
        seat.initiative.chat.model = Model()
        request = line(2, "Лев, где ты был перед звоном?")
        assert council(request) is None
        await asyncio.sleep(0)
        response = council(request)
        assert response["text"] == "У мельницы был. Ян, ты мимо проходил?"
        context, = seen
        assert "мельниц" in context["проверенный контекст"]
        assert context["вопрос"] == ["Настя", request["words"]]
        assert "варианты" not in context

    asyncio.run(check())


def test_new_testimony_cancels_an_old_unsent_followup(player):
    seat, council = player
    started = asyncio.Event()

    class Model:
        failed = False

        async def ask(self, context, deadline):
            started.set()
            await asyncio.sleep(10)

    async def check():
        seat.initiative.chat.model = Model()
        claim = line(3, "Меня сегодня можно было встретить у мельницы.", 4.)
        assert council(claim) is None
        await started.wait()
        earlier = seat.initiative.chat.pending.task
        newer = line(2, "Я видела Андрея у мельницы.", .1)
        assert council(claim, newer) is None
        await asyncio.sleep(0)
        assert earlier.cancelled()

    asyncio.run(check())


def test_generated_reply_cannot_add_a_player_absent_from_the_room(player):
    seat, council = player

    class Model:
        failed = False

        async def ask(self, context, deadline):
            return "Марк был у лавки. Я там же."

    async def check():
        seat.initiative.chat.model = Model()
        asked = line(2, "Лев, кому здесь можно доверять?")
        assert council(asked) is None
        await asyncio.sleep(0)
        answer = council(asked)
        assert answer and "Марк" not in answer["text"]

    asyncio.run(check())


def test_quiet_council_does_not_start_with_an_unsolicited_route_report(player):
    seat, council = player
    seat.book.stop.place = "mill"
    assert council(elapsed=18) is None


def test_opening_question_can_follow_a_real_encounter(player):
    seat, council = player
    seat.book.stop.place = "mill"
    seat.book.encounters.add((1, "day", 4))
    assert council(elapsed=18)["text"] == "Ян, кто ещё был рядом, когда мы встретились?"


def test_first_hand_witness_can_start_a_council_with_their_report(player):
    seat, council = player
    seat.book.direct[4] = "sight_rune"
    seat.book.stop.place = "mill"

    class Model:
        failed = False

        async def ask(self, context, deadline):
            return "Я ходил к мельнице. Ян был у алтаря."

    async def check():
        seat.initiative.chat.model = Model()
        opening = council(elapsed=12)
        assert opening and "Ян" in opening["text"] and "рун" in opening["text"]
        assert "мельниц" not in opening["text"]

    asyncio.run(check())


def test_response_to_a_sighting_does_not_drift_to_an_unrelated_alibi(player):
    seat, council = player

    class Model:
        failed = False

        async def ask(self, context, deadline):
            return "Я к лавке не ходил. До звона там был Андрей."

    async def check():
        seat.initiative.chat.model = Model()
        point = line(4, "У реки после колокола мелькнула тень.", 2.4)
        assert council(point, elapsed=68) is None
        await asyncio.sleep(0)
        assert council(point, elapsed=70)["text"] == "Ян, что именно удалось разглядеть?"

    asyncio.run(check())


def test_group_answer_does_not_bounce_a_generic_question_to_the_whole_room(player):
    seat, council = player

    class Model:
        failed = False

        async def ask(self, context, deadline):
            return "Пока сомневаюсь. Кто ещё слышал об этом?"

    async def check():
        seat.initiative.chat.model = Model()
        asked = line(2, "Кого подозреваем и почему?")
        assert council(asked) is None
        await asyncio.sleep(0)
        assert council(asked)["text"] == "Пока сомневаюсь."

    asyncio.run(check())


@pytest.mark.parametrize("words", ["Лев а ты кого подозреваешь", "Лев, а ты с Яном ночью был", "У вас есть версии по Яну?"])
def test_natural_chat_questions_get_a_delivered_answer(player, words):
    _, council = player
    reply = council(line(2, words, 4.))
    assert reply and reply["voice"] == "council"


def test_a_named_question_overtakes_the_queue_of_group_questions(player):
    seat, council = player
    seat.book.treatments.add((1, "night", 4))
    backlog = line(3, "Кто где был и что делал?", 8.)
    direct = line(4, "Лев, подтверди, что ты меня лечил", 2.)
    assert council(backlog, direct)["text"] == "Ян, да, я перевязал тебе рану."


def test_agents_reopen_a_specific_lead_after_other_players_have_stopped_talking(player):
    seat, council = player
    # Receipt order deliberately has a later filler and the live loop has
    # already passed the four-second chance to react to the original line.
    claim = line(3, "У реки после колокола мелькнула тень.", 16.)
    filler = line(2, "Я ещё думаю.", 7.)
    seat.initiative.chat.voluntary = 4
    seat.initiative.chat.day = 1
    reply = council(claim, filler, elapsed=47)
    assert reply and "Андрей" in reply["text"] and reply["text"].endswith("?")


def test_agent_can_initiate_a_discussion_from_two_accounts_of_the_same_place(player):
    _, council = player
    reply = council(line(2, "До звона — у мельницы.", 12.),
                    line(3, "Я забирал муку у мельницы.", 9.),
                    line(4, "Пока не знаю.", 7.), elapsed=43)
    assert reply and "Настя" in reply["text"] and "Андрей" in reply["text"]


def test_quiet_table_can_get_a_real_investigation_question_without_human_input(player):
    seat, council = player
    seat.book.stop.place = "mill"
    request = council(elapsed=25)
    assert request and "у мельницы" in request["text"] and request["text"].endswith("?")
    assert not request["text"].startswith("Я ")


def test_agent_answers_a_question_about_their_own_meeting_with_the_speaker(player):
    seat, council = player
    seat.book.encounters.add((1, "day", 2))
    reply = council(line(2, "Лев, кто ещё был рядом, когда мы встретились?", 4.))
    assert reply and "пересеклись" in reply["text"]
    assert "не помню" in reply["text"]


def test_addressed_suspicion_question_does_not_get_an_unrelated_model_answer(player):
    seat, council = player

    class Model:
        failed = False

        async def ask(self, context, deadline):
            return "Я не знаю, кто ты. Но я знаю, что не поручусь за всё время."

    async def check():
        seat.initiative.chat.model = Model()
        asked = line(2, "Лев а ты кого подозреваешь")
        assert council(asked) is None
        await asyncio.sleep(0)
        assert council(asked)["text"] == "У меня пока нет имени. Хочу сверить маршруты."

    asyncio.run(check())


def test_group_model_request_is_cancelled_to_answer_a_named_healing_question(player):
    seat, council = player
    seat.book.treatments.add((1, "night", 4))

    class Model:
        failed = False

        async def ask(self, context, deadline):
            await asyncio.sleep(10)

    async def check():
        seat.initiative.chat.model = Model()
        group = line(3, "Кто где был и что делал?", 6.)
        assert council(group) is None
        task = seat.initiative.chat.pending.task
        await asyncio.sleep(0)
        direct = line(4, "Лев, подтверди, что ты меня лечил", 2.)
        assert council(group, direct)["text"] == "Ян, да, я перевязал тебе рану."
        await asyncio.sleep(0)
        assert task.cancelled()

    asyncio.run(check())
