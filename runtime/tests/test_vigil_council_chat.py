import asyncio

import pytest

from actor_vigil import social
from actor_vigil.council_model import CouncilModel
from actor_vigil.play import BEAST
from test_vigil_social import participant, scene, speak, update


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
    words = council(line(3, "У мельницы ночью ранили Яна.", 4.))["text"]
    assert words == "Андрей, кто был рядом в момент ранения?"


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
        claim = line(3, "У мельницы ночью появился зверь.", 4.)
        assert council(claim) is None
        await asyncio.wait_for(started.wait(), timeout=1.)
        earlier = seat.initiative.chat.pending.task
        newer = line(2, "Я тоже видела зверя у мельницы, он выбежал из леса.", .1)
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


def test_a_daytime_encounter_on_its_own_is_no_lead(player):
    seat, council = player
    seat.book.encounters.add((1, "day", 4))
    assert council(elapsed=18) is None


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
        assert council(elapsed=12) is None
        await asyncio.sleep(0)
        opening = council(elapsed=14)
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


def test_mentions_of_the_same_landmark_do_not_imply_a_conflict(player):
    _, council = player
    assert council(line(2, "До звона — у мельницы.", 12.),
                   line(3, "Я забирал муку у мельницы.", 9.),
                   line(4, "Пока не знаю.", 7.), elapsed=43) is None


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


def test_agent_uses_the_previous_nights_encounter_with_the_beast(player):
    seat, council = player
    update(seat, scene(seq=2, phase="night", people=(
        participant(4, x=118), participant(BEAST, x=152, addressable=()),
    )))
    result = council(day=2, elapsed=19)
    assert result and "Ян," in result["text"] and "звер" in result["text"]


def test_an_ordinary_landmark_is_no_reason_to_interrupt_a_quiet_table(player):
    seat, council = player
    seat.book.stop.place = "mill"
    assert council(elapsed=25) is None


def test_night_question_is_answered_from_the_night_rather_than_from_a_day_stop(player):
    seat, council = player
    update(seat, scene(seq=2, phase="night", people=(
        participant(2, x=118), participant(BEAST, x=152, addressable=()),
    )))
    seat.book.stops.append("mill")
    result = council(line(2, "Лев, где ты был ночью, когда появился зверь?"), day=2, elapsed=19)
    assert result and "звер" in result["text"] and "Настя" in result["text"]
    assert "мельниц" not in result["text"]


def test_model_cannot_replace_a_question_about_the_beast_with_a_landmark_question(player):
    seat, council = player
    update(seat, scene(seq=2, phase="night", people=(
        participant(4, x=118), participant(BEAST, x=152, addressable=()),
    )))
    seen = []

    class Model:
        failed = False

        async def ask(self, context, deadline):
            seen.extend(context["личная память"])
            return "Ян, ты видел кого-нибудь у звонницы перед звоном?"

    async def check():
        seat.initiative.chat.model = Model()
        assert council(day=2, elapsed=19) is None
        await asyncio.sleep(0)
        message = council(day=2, elapsed=21)["text"]
        assert "звер" in message and "звонниц" not in message
        assert any("звер" in fact and "Ян" in fact for fact in seen)

    asyncio.run(check())


def test_first_council_starts_and_continues_after_a_real_reply(player):
    seat, council = player
    seen = []
    opening = "Ян, пойдёшь ночью со мной к алтарю?"
    answer = "Да, у меня есть повязка. Буду ждать у лавки."
    followup = "Ян, тогда встречаемся у лавки до темноты, чтобы успеть к алтарю."

    class Model:
        failed = False

        async def ask(self, context, deadline):
            seen.append(context)
            return opening if len(seen) == 1 else followup

    async def check():
        seat.initiative.chat.model = Model()
        assert council(elapsed=10) is None
        await asyncio.sleep(0)
        assert council(elapsed=12)["text"] == opening
        assert council(line(1, opening, 3.), line(4, answer, 1.), elapsed=14) is None
        await asyncio.sleep(0)
        assert council(line(1, opening, 5.), line(4, answer, 3.), elapsed=16)["text"] == followup
        assert seen[1]["публичный разговор"] == [["Лев", opening], ["Ян", answer]]
        assert seen[1]["реплика"] == ["Ян", answer]
        echo = line(1, followup, 1.)
        assert council(line(1, opening, 7.), line(4, answer, 5.), echo, elapsed=18) is None

    asyncio.run(check())


def test_opening_asks_for_cooperation_instead_of_a_daytime_roll_call(player):
    seat, council = player

    class Model:
        failed = False

        async def ask(self, context, deadline):
            return "Ночью стоит проверить мельницу. Ян, ты там сегодня был?"

    async def check():
        seat.initiative.chat.model = Model()
        assert council(elapsed=10) is None
        await asyncio.sleep(0)
        assert council(elapsed=12) is None
        seat.initiative.chat.close()

    asyncio.run(check())


@pytest.mark.parametrize("reply", [
    "Да, Ян, пойдём вдвоём. Ян, где встречаемся?",
    "Держусь, Ян. Где и когда будем?",
])
def test_named_agent_can_accept_the_invitation_and_ask_a_question_back(player, reply):
    seat, council = player

    class Model:
        failed = False

        async def ask(self, context, deadline):
            assert "совместное дело" in context["задача"]
            return reply

    async def check():
        seat.initiative.chat.model = Model()
        invitation = line(4, "Лев, пойдём ночью вместе?")
        assert council(invitation, elapsed=10) is None
        await asyncio.sleep(0)
        assert council(invitation, elapsed=12)["text"] == reply
        seat.initiative.chat.close()

    asyncio.run(check())


def test_second_local_seat_waits_for_a_shared_model_instead_of_spamming_fallback(player):
    seat, council = player
    model = CouncilModel("python", "weights")
    started = asyncio.Event()
    finish = asyncio.Event()
    seen = []

    async def ask(context, deadline):
        seen.append(context["имя"])
        started.set()
        await finish.wait()
        return "Нет улик. Пока мне некого подозревать."

    async def check():
        model.ask = ask
        seat.initiative.chat.model = model
        other = social.Perspective(clock=lambda: 12.)
        direct = line(4, "Кто у нас под подозрением?", 4.)
        assert council(direct, elapsed=18) is None
        await asyncio.wait_for(started.wait(), 1.)
        update(other, scene(me=2))
        other.initiative.chat.model = model
        view = scene(direct, me=2, phase="discussion", seq=2,
                     phase_duration_seconds=120, phase_seconds_left=102)
        assert speak(other, view, 12.) is None
        assert other.initiative.chat.pending is None
        assert seen == ["Лев"]
        finish.set()
        await model.turn
        await asyncio.sleep(0)
        model.next_turn = 0.
        assert speak(other, view, 13.) is None
        assert other.initiative.chat.pending is not None
        await model.turn
        assert seen == ["Лев", "Настя"]
        other.initiative.chat.close()
        seat.initiative.chat.close()

    asyncio.run(check())


@pytest.mark.parametrize("text, allowed", [
    ("я видел, как зверь появился у звонницы.", True),
    ("я видел, как зверь выскочил из переулка у таверны.", False),
    ("да, ян, я перевязал тебе рану.", True),
    ("я перевязал андрею рану, не помню когда.", False),
    ("я перевязал янa.", False),
])
def test_first_person_claims_use_the_observed_place_and_patient(player, text, allowed):
    from actor_vigil.council_facts import line_matches_observations

    seat, _ = player
    seat.book.treatments.add((1, "night", 4))
    seat.book.sight_places[4, "sight_change"] = 1, "belfry"
    assert line_matches_observations(text, seat.book, planning=False, address=4, inventory=()) is allowed


def test_agreement_rejects_unavailable_equipment_and_invented_locations(player):
    from actor_vigil.council_facts import line_matches_observations

    seat, _ = player
    args = dict(planning=True, address=4, inventory=("Bandage",))
    assert line_matches_observations("встретимся у звонницы. я возьму повязку.", seat.book, **args)
    assert not line_matches_observations("встретимся у старой таверны в 22:00.", seat.book, **args)
    assert not line_matches_observations("возьми с собой связки.", seat.book, **args)
    assert not line_matches_observations("я возьму арбалет.", seat.book, **args)


def test_monster_can_publish_a_risky_bluff_about_an_isolated_encounter(monkeypatch):
    monkeypatch.setenv("VIGIL_COUNCIL_CHAT", "1")
    now = [1.]
    seat = social.Perspective(clock=lambda: now[0])
    opening = "Я видел, как Лев снял руну у алтаря."

    class Model:
        failed = False

        async def ask(self, context, deadline):
            assert context["роль"] == "монстр"
            assert context["возможная цель сомнения"] == "Лев"
            assert "стоит ли выигрыш риска" in context["тактика роли"]
            return opening

    async def check():
        update(seat, scene(me=4, role="werewolf"))
        update(seat, scene(me=4, role="werewolf", phase="night", seq=2, people=(participant(1, x=115),)))
        seat.initiative.chat.model = Model()
        now[0] = 8.
        view = scene(me=4, role="werewolf", phase="discussion", day=2, seq=3,
                     phase_duration_seconds=120, phase_seconds_left=98)
        assert speak(seat, view, now[0]) is None
        await asyncio.sleep(0)
        now[0] = 10.
        view = scene(me=4, role="werewolf", phase="discussion", day=2, seq=4,
                     phase_duration_seconds=120, phase_seconds_left=96)
        assert speak(seat, view, now[0])["text"] == opening

    asyncio.run(check())


def test_agent_confirms_after_silence_and_waits_during_a_direct_question(player):
    from actor_vigil import pb

    seat, council = player
    council(elapsed=10)
    chat = seat.initiative.chat
    early = scene(phase="discussion", phase_duration_seconds=120, phase_seconds_left=105)
    early.watch.available.append(pb.ACTION_KIND_READY_TO_VOTE)
    assert not chat.ready_to_vote(early, 30.)
    quiet = scene(phase="discussion", phase_duration_seconds=120, phase_seconds_left=70)
    quiet.watch.available.append(pb.ACTION_KIND_READY_TO_VOTE)
    assert chat.ready_to_vote(quiet, 30.)

    question = line(4, "Лев, ты видел зверя?", age=13.)
    discussion = scene(question, phase="discussion", seq=10, phase_duration_seconds=120, phase_seconds_left=70)
    discussion.watch.available.append(pb.ACTION_KIND_READY_TO_VOTE)
    update(seat, discussion)
    received = seat.book.turns[-1].when
    assert not chat.ready_to_vote(discussion, received + 14.)


def test_monster_can_start_a_bluff_without_an_accusation_against_them(monkeypatch):
    monkeypatch.setenv("VIGIL_COUNCIL_CHAT", "1")
    now = [1.]
    seat = social.Perspective(clock=lambda: now[0])
    proposed = "У лавки был Андрей. Я бы сначала проверил его версию."

    class Model:
        failed = False

        async def ask(self, context, deadline):
            assert "Тебя сейчас не обвиняют" in context["тактика роли"]
            assert context["возможная цель сомнения"] == "Андрей"
            return proposed

    async def check():
        update(seat, scene(me=4, role="vampire"))
        seat.initiative.chat.model = Model()
        now[0] = 10.
        state = scene(line(1, "Под подозрением — Андрей", 8.), me=4, role="vampire", phase="discussion",
                      seq=2, phase_duration_seconds=120, phase_seconds_left=98)
        assert speak(seat, state, now[0]) is None
        await asyncio.sleep(0)
        now[0] = 12.
        assert speak(seat, state, now[0])["text"] == proposed

    asyncio.run(check())


def test_agent_cannot_attribute_an_invented_statement_to_a_player(player):
    seat, _ = player
    view = scene(line(3, "Я был у мельницы."), seq=3, phase="discussion")
    update(seat, view)
    chat = seat.initiative.chat
    floor = chat._floor()
    assert chat._quotes_public_record("андрей говорил, что был у мельницы.", floor, None)
    assert not chat._quotes_public_record("андрей говорил, что был у инженера.", floor, None)
    assert not chat._quotes_public_record("андрей говорит, что был у инженера.", floor, None)
    assert chat._quotes_public_record("а я видел андрея у инженера.", floor, None)


@pytest.mark.parametrize("words", [
    "Ян, я видел, как ты снял руну.",
    "Ян, ты снял руну?",
    "Я видел, как Ян снял руну.",
])
def test_named_rune_accusation_gets_a_direct_defence(monkeypatch, words):
    monkeypatch.setenv("VIGIL_COUNCIL_CHAT", "1")
    seat = social.Perspective(clock=lambda: 20.)
    view = scene(line(1, words, age=1.), me=4, role="werewolf", phase="discussion",
                 phase_duration_seconds=120, phase_seconds_left=117)
    response = speak(seat, view)
    assert response["text"].startswith("Я руну не снимал.")
    assert not seat.book.direct


def test_defence_rejects_gemma_answer_that_only_asks_questions(monkeypatch):
    monkeypatch.setenv("VIGIL_COUNCIL_CHAT", "1")
    seat = social.Perspective(clock=lambda: 20.)
    accusation = line(1, "Ян, я видел, как ты снял руну.", age=1.)

    class Model:
        failed = False

        async def ask(self, context, deadline):
            assert "Тебя обвиняют лично" in context["задача"]
            assert context["реплика"] == ["Лев", accusation["words"]]
            assert "проверенный контекст" not in context
            return "Лев, уверен? Кто ещё это видел?"

    async def check():
        view = scene(accusation, me=4, role="werewolf", phase="discussion",
                     phase_duration_seconds=120, phase_seconds_left=115)
        update(seat, view)
        seat.initiative.chat.model = Model()
        assert speak(seat, view, now=20.) is None
        await asyncio.sleep(0)
        response = speak(seat, view, now=22.)
        assert response["text"].startswith("Я руну не снимал.")

        echo = line(4, response["text"], age=1.)
        view = scene(accusation, echo, me=4, role="werewolf", seq=2, phase="discussion",
                     phase_duration_seconds=120, phase_seconds_left=112)
        assert speak(seat, view, now=23.) is None
        assert seat.book.replied == {1}

    asyncio.run(check())


def test_other_players_check_different_parts_of_the_same_accusation(monkeypatch):
    monkeypatch.setenv("VIGIL_COUNCIL_CHAT", "1")
    accusation = line(1, "Ян, я видел, как ты снял руну.", age=6.)
    first = social.Perspective(clock=lambda: 20.)
    second = social.Perspective(clock=lambda: 20.)
    settings = dict(phase="discussion", phase_duration_seconds=120, phase_seconds_left=105)
    detail = speak(first, scene(accusation, me=2, **settings))
    assert detail["text"] == "Лев, у какого алтаря ты видел снятие руны?"
    witness = speak(second, scene(accusation, line(2, detail["text"], age=1.), me=3, **settings))
    assert witness["text"] == "Лев, кто ещё мог видеть этот момент?"
    assert not first.book.direct and not second.book.direct


@pytest.mark.parametrize("words", [
    "Ян, ты видел, кто снял руну?",
    "Ян, я не видел, как ты снял руну.",
    "Ян, я видел, как Лев снял руну.",
])
def test_an_address_is_not_an_accusation_on_its_own(monkeypatch, words):
    monkeypatch.setenv("VIGIL_COUNCIL_CHAT", "1")
    seat = social.Perspective(clock=lambda: 20.)
    view = scene(line(2, words, age=1.), me=4, role="werewolf", phase="discussion",
                 phase_duration_seconds=120, phase_seconds_left=117)
    update(seat, view)
    chat = seat.initiative.chat
    assert chat._unanswered_accusation(chat._floor(), 20.) is None


def test_hunt_names_with_seat_suffix_do_not_accuse_the_unsuffixed_player(monkeypatch):
    monkeypatch.setenv("VIGIL_COUNCIL_CHAT", "1")
    seat = social.Perspective(clock=lambda: 20.)
    view = scene(line(1, "Ян · 2, я видел, как ты снял руну.", age=1.), me=4, role="werewolf",
                 phase="discussion", phase_duration_seconds=120, phase_seconds_left=117)
    next(entry for entry in view.watch.earshot.participants if entry.ref == 3).name = "Ян · 2"
    next(entry for entry in view.council.seats if entry.person_ref == 3).name = "Ян · 2"
    update(seat, view)
    chat = seat.initiative.chat
    assert chat._accused(chat._floor()[0]) == 3
    assert chat._unanswered_accusation(chat._floor(), 20.) is None
