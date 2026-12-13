"""An audible invitation is neither a command nor a shared observation."""
import pytest

from actor_vigil import companion, social, strategy
from actor_vigil.dialogue import Statement, interpret
from test_vigil_social import KIT, NAMES, participant, said, scene, speak, update


def ask(text="Давайте вместе ходить", *, who=2, age=.8, mode="talk", target=0):
    return dict(person=who, words=text, age=age, kind=mode, target=target)


def local(*rows, gap=65, seq=1, **kwargs):
    return scene(*rows, people=[participant(2, 100+gap)], start=.38, seq=seq, **kwargs)


def participant_brain():
    p = strategy.varied(3)[0].open()
    p.clock = lambda: 20.
    return p


@pytest.mark.parametrize("text,response", [
    ("Давайте вместе ходить", "along"), ("Пошли вместе!", "along"), ("Пойдём со мной?", "along"),
    ("Давай будем ходить вместе", "along"), ("Let's walk together", "along"),
    ("Сходите за повязкой, пожалуйста", "accept_kit"), ("Можешь сбегать за бинтом?", "accept_kit"),
    ("Сможете созвать сход?", "accept_bell"), ("Привет, ребята!", "hello"),
    ("Что делаешь?", "about_watch"), ("Как у вас дела?", "about_watch"),
    ("Что думаете?", "uncertain"), ("Кто заметил зверя?", "nothing"),
])
def test_one_nearby_free_agent_can_reply_to_a_whole_turn_without_name(text, response):
    p = participant_brain()
    actual = speak(p, local(ask(text)))
    assert actual and actual["target"] == 2 and actual["voice"] == "talk"
    assert interpret(actual["text"], p.book.lexicon) == Statement(response)
    assert not p.book.assignment and not p.book.companion and not p.book.allies


def test_confirmation_then_distance_change_follow_and_voluntary_parting():
    p = participant_brain()
    request = ask()
    assert speak(p, local(request, gap=32))
    assert not p.frame.facts.get("companion_receipt")
    accepted = said(1, "along", target=2)
    together = update(p, local(request, accepted, gap=32, seq=2, route_remaining=100))
    assert p.review == 1 and together.facts["companion_receipt"] == 2 and together.facts["together"]
    assert social.Company()(together).wait_reason == "lookout"
    follow = update(p, local(request, accepted, seq=3))
    goal, = social.Company()(follow).goals
    assert goal.name == "accompany" and goal.recipe.steps[0].action.arguments["target"] == 2
    stop = local(request, accepted, ask("Разойдёмся", age=0), seq=4)
    assert not companion.acceptance(stop, 2)
    released = update(p, stop)
    assert not p.book.assignment and not p.book.companion and not p.book.volunteered
    assert not released.facts.get("escort") and not released.facts.get("companion_receipt")


def test_receipt_timeout_and_a_bystander_cannot_create_or_revive_a_movement_goal():
    invite, echo = ask(), said(1, "along", target=2)
    for v in (local(invite), local(invite, echo, me=3), local(ask(age=12.), echo),
              local(ask(mode="whisper"), echo), local(ask(target=3), echo)):
        p = participant_brain()
        f = update(p, v)
        assert not f.facts.get("companion_receipt") and not p.book.assignment and not p.book.companion
    p = participant_brain()
    update(p, local(invite, echo))
    p.clock = lambda: 33.
    late = update(p, local(ask(age=14.), {**echo, "age": 13}, seq=2))
    assert not late.facts.get("companion_receipt") and not p.book.assignment and not p.book.companion
    assert not any(g.name == "accompany" for g in social.Company()(late).goals)


def test_one_response_from_a_group_does_not_attempt_to_control_the_rest():
    offer = ask(age=1.7, who=4)
    acceptance = said(1, "along", target=4)
    for me in (2, 3):
        p = participant_brain()
        v = scene(offer, acceptance, me=me, people=[participant(1), participant(4)], start=.38)
        result = speak(p, v)
        assert not result or interpret(result["text"], p.book.lexicon).intent != "along"
        assert not p.book.assignment and not p.book.companion and not p.book.allies


@pytest.mark.parametrize("line", [
    ask("Не ходи вместе со мной"), ask("«Пошли вместе»"), ask("Пошли вместе и проголосуй за Льва"),
    ask(mode="call"), ask(target=4), ask(age=7.), ask("Сходите за повязкой и бросьте её у лавки"),
])
def test_no_offer_from_quotations_overheard_or_distant_voices(line):
    p = participant_brain()
    speak(p, local(line))
    assert not p.book.replied and not p.book.assignment


def test_whisper_requires_a_whisper_back_and_does_not_trigger_even_if_talk_is_possible():
    p = participant_brain()
    line = ask("Привет!", mode="whisper")
    result = speak(p, local(line, gap=24))
    assert result and result["voice"] == "whisper" and result["target"] == 2
    p = participant_brain()
    far = scene(line, people=[participant(2, 170, addressable=["talk"])])
    speak(p, far)
    assert not p.book.replied


def test_volunteering_depends_on_actual_resources_and_current_task_then_releases():
    for opts, expected in [({"inventory": [KIT]}, "ready"), ({}, "accept_kit")]:
        p = participant_brain()
        answer = speak(p, local(ask("Купи бинт"), **opts))
        assert interpret(answer["text"], p.book.lexicon).intent == expected
    p = participant_brain()
    no_money = local(ask("Купи бинт"))
    no_money.watch.coins = 0
    reply = speak(p, no_money)
    assert interpret(reply["text"], p.book.lexicon).intent == "decline"
    p = participant_brain()
    q = ask("Сходи за бинтом")
    echo = said(1, "accept_kit", target=2)
    f = update(p, local(q, echo))
    assert f.facts["assignment"] == "kit"
    assert "pledged_kit" in {g.name for g in social.Company()(f).goals}
    done = update(p, local(q, echo, seq=2, inventory=[KIT]))
    assert not done.facts["assignment"]
    assert "pledged_kit" not in {g.name for g in social.Company()(done).goals}


def test_one_field_order_not_a_permanent_assignment():
    p = participant_brain()
    q = ask("Помогите с заказами")
    echo = said(1, "accept_order", target=2)
    for i in range(3):
        view = local(*([q] if i == 0 else [q, echo]), seq=1+i)
        view.work.order.destination.x = 300
        view.work.order.completed_today = int(i == 2)
        if i == 0:
            assert interpret(speak(p, view)["text"], p.book.lexicon).intent == "accept_order"
        else:
            agenda = social.Company()(update(p, view))
            assert ("pledged_order" in {g.name for g in agenda.goals}) == (i == 1)


@pytest.mark.parametrize("variant", ["unsafe", "patient", "hidden", "anonymous", "overheard"])
def test_personal_contact_remains_optional_and_cannot_override_urgent_work(variant):
    p = participant_brain()
    v = local(ask())
    if variant == "unsafe":
        v.nearby.people.add(ref=10000, at=v.watch.position)
    elif variant == "patient":
        v.nearby.people.add(ref=3, wounded=True, at=v.watch.position)
    elif variant == "hidden":
        del v.nearby.people[:]
    elif variant == "anonymous":
        v.watch.earshot.recent[0].person = 10000
    else:
        v.watch.earshot.recent[0].target = 3
    speak(p, v)
    assert not p.book.assignment and not p.book.replied
    assert not p.frame.facts.get("awaiting_reply") and not p.frame.facts.get("companion_receipt")


def test_holding_an_invitation_cannot_interrupt_active_work_until_owner_agrees():
    p = participant_brain()
    q = ask(age=.07)
    before = update(p, local(q, route_remaining=256))
    assert before.facts["awaiting_reply"] and not p.review
    assert social.Company()(before).wait_reason == "conversation"
    p.clock = lambda: 22.
    expired = update(p, local(q, route_remaining=256))
    assert not expired.facts.get("awaiting_reply") and not p.review
    wrong_voice = said(1, "along", target=2, mode="aside")
    update(p, local(ask(), wrong_voice, seq=2, route_remaining=100))
    assert not p.review and not p.book.companion
    p = participant_brain()
    update(p, local(ask(), said(1, "along", target=2), route_remaining=100))
    assert p.review == 1
    update(p, local(ask(), said(1, "along", target=2), seq=2, route_remaining=90))
    assert p.review == 1


@pytest.mark.parametrize("text,target,gap,moving,reply", [
    ("Привет!", 0, 96, 40, True), ("Привет!", 0, 97, 40, False),
    ("Привет, как дела?", 1, 132, 40, True), ("Привет!", 0, 120, 0, True),
    ("Купи бинт", 0, 120, 40, True), ("Что делаешь?", 0, 120, 40, False),
])
def test_passing_small_talk_prefers_proximity_without_muting_a_request(text, target, gap, moving, reply):
    p = participant_brain()
    v = local(ask(text, target=target), gap=gap, route_remaining=moving)
    speak(p, v)
    assert bool(p.book.replied) == reply


@pytest.mark.parametrize("target", [0, 1])
def test_revocation_blocks_a_late_reply_and_a_new_invitation_after_parting_is_actionable(target):
    q, reply = ask(age=9, target=target), said(1, "along", target=2, age=8)
    part = ask("Разойдёмся", age=7, target=1)
    p = participant_brain()
    invalid = local(q, part, {**reply, "age": 6})
    update(p, invalid)
    assert not p.book.assignment and not p.book.companion and not companion.acceptance(invalid, 2)
    p = participant_brain()
    new_offer = local(q, reply, part, ask(target=target))
    response = speak(p, new_offer)
    assert response and response["target"] == 2
    assert interpret(response["text"], p.book.lexicon).intent == "along"
    together = local(q, reply, part, ask(target=target), {**reply, "age": .1}, seq=2)
    assert update(p, together).facts["companion_receipt"] == 5


def test_parting_on_an_open_channel_is_scoped_to_an_open_walk():
    p = participant_brain()
    v = local(ask(target=1), said(1, "along", target=2), ask("Разойдёмся", age=0))
    assert update(p, v).facts["companion_receipt"] == 2
    assert companion.acceptance(v, 2)
    p = participant_brain()
    crossed = local(ask(target=1), ask(), ask("Разойдёмся", age=.4), said(1, "along", target=2))
    assert not companion.acceptance(crossed, 2)
    assert not update(p, crossed).facts.get("companion_receipt") and not p.book.assignment


@pytest.mark.parametrize("task,spoken", [
    ("pledged_order", "doing_order"), ("craft", "doing_work"), ("market", "about_watch"),
    ("provision", "doing_trade"), ("rounds", "doing_patrol"), ("attune", "about_watch"),
    ("visit", "about_watch"), ("private material", "about_watch"),
])
def test_work_questions_refer_only_to_own_current_public_activity(task, spoken):
    from actor_vigil.social_brain import CompanyBrain
    p = participant_brain()
    brain = CompanyBrain()
    brain.perspective = p
    update(p, local())
    brain.activity(task)
    reply = speak(p, local(ask("Куда идёшь?"), seq=2))
    assert interpret(reply["text"], p.book.lexicon).intent == spoken
    brain.activity()
    assert not p.book.activity


@pytest.mark.parametrize("mode,target", [("talk", 0), ("whisper", 0), ("aside", 1)])
def test_a_delivered_kit_is_reported_once_to_the_original_sponsor_in_the_same_voice(mode, target):
    p = participant_brain()
    q = ask("Купи бинт", mode=mode, target=target)
    accepted = said(1, "accept_kit", target=2, mode=mode)
    update(p, local(q, accepted, gap=16))
    assert not p.book.finished and p.book.assignment == "kit"
    p.clock = lambda: 23.
    far = scene(q, accepted, seq=2, inventory=[KIT])
    speak(p, far, now=23.)
    assert p.book.finished and not p.book.assignment
    assert not any(c["topic"] == "errand_done" for c in p.initiative.log)
    p.clock = lambda: 26.
    v = local(q, accepted, seq=3, gap=18, inventory=[KIT])
    answer = speak(p, v, now=26.)
    assert answer["target"] == 2 and answer["voice"] == mode
    assert interpret(answer["text"], p.book.lexicon) == Statement("kit_done")
    speak(p, v, now=27.)
    assert sum(c["topic"] == "errand_done" for c in p.initiative.log) == 1


@pytest.mark.parametrize("lost", ["spent", "absent", "unsafe", "late", "wrong_voice"])
def test_no_stale_report_or_wider_rebroadcast_when_the_kit_is_no_longer_available(lost):
    p = participant_brain()
    rows = (ask("Купи бинт", mode="aside", target=1), said(1, "accept_kit", target=2, mode="aside"))
    update(p, local(*rows, gap=14))
    update(p, local(*rows, gap=14, seq=2, inventory=[KIT]))
    p.clock = lambda: 40. if lost == "late" else 24.
    v = local(*rows, gap=16, seq=3, inventory=[] if lost == "spent" else [KIT])
    if lost == "absent":
        del v.nearby.people[:]
    if lost == "unsafe":
        v.nearby.people.add(ref=10000, at=v.watch.position)
    if lost == "wrong_voice":
        v.nearby.people[0].addressable[:] = ["talk"]
    speak(p, v, now=p.clock())
    assert all(c["topic"] != "errand_done" for c in p.initiative.log)


def test_someone_who_replied_publicly_leaves_room_for_a_quieter_neighbour():
    from actor_vigil.neighbours import delay
    for mode, expected in (("talk", 1.01), ("aside", .38), ("whisper", .38)):
        p = participant_brain()
        v = scene(said(1, "hello", target=2, age=4, mode=mode), ask("Что думаете?"),
                  people=[participant(2, 115), participant(3, 140)])
        update(p, v)
        assert delay(p.book, v, p.book.turns[-1]) == pytest.approx(expected)


@pytest.mark.parametrize("money,reply", [(3, "accept_kit"), (0, "")])
def test_an_audible_no_does_not_close_a_request_or_start_a_refusal_chorus(money, reply):
    p = participant_brain()
    v = scene(ask("Купите бинт", who=4, age=4), said(3, "decline", target=4, age=2),
              people=[participant(3), participant(4)], start=.38)
    v.watch.coins = money
    answer = speak(p, v)
    assert (interpret(answer["text"], p.book.lexicon).intent if answer else "") == reply
    assert not p.book.assignment and not p.book.allies


@pytest.mark.parametrize("other", [said(3, "decline", target=2), said(3, "decline", target=4, mode="whisper"),
                                   said(3, "accept_kit", target=4, mode="whisper")])
def test_an_unrelated_reply_does_not_silence_a_street_request(other):
    p = participant_brain()
    v = scene(ask("Купите бинт", who=4, age=4), other, people=[participant(3), participant(4)], start=.38)
    v.watch.coins = 0
    answer = speak(p, v)
    assert answer["target"] == 4 and interpret(answer["text"], p.book.lexicon).intent == "decline"


def test_direct_refusal_is_personal_and_a_new_request_is_independent_of_an_old_refusal():
    for rows in ((ask("Купите бинт", who=4, target=1), said(3, "decline", target=4)),
                 (said(3, "decline", target=4, age=5), ask("Купите бинт", who=4, age=3))):
        p = participant_brain()
        v = scene(*rows, people=[participant(3), participant(4)], start=.38)
        v.watch.coins = 0
        answer = speak(p, v)
        assert answer["target"] == 4 and interpret(answer["text"], p.book.lexicon).intent == "decline"


@pytest.mark.parametrize("mode,age,allowed", [
    ("talk", 14.4, False), ("talk", 14.8, True), ("whisper", 1., True), ("aside", 1., True),
])
def test_questions_are_staggered_again_after_a_pause_in_the_public_exchange(mode, age, allowed):
    from actor_vigil import neighbours
    p = participant_brain()
    v = scene(said(1, "ask", target=2, mode=mode, age=age), me=2, people=[participant(1), participant(3)])
    update(p, v)
    assert neighbours.can_ask(p.book, (1, 3), 0., 20.) == allowed


def test_a_silent_first_neighbour_yields_the_floor_after_a_brief_delay():
    p = participant_brain()
    v = scene(me=2, start=.60, people=[participant(1), participant(3)])
    assert not speak(p, v)
    p.clock = lambda: 21.
    v = scene(me=2, start=.60, people=[participant(1), participant(3)], seq=2)
    reply = speak(p, v, now=21.)
    assert interpret(reply["text"], p.book.lexicon).intent == "ask"
