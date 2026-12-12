"""Resolved requests are owner-specific, even with more than one cry for help."""
import asyncio

import pytest

from actor_runtime.skills import SkillError, SkillRegistry, SkillScheduler
from actor_vigil import appeals, social
from actor_vigil.dialogue import interpret
from actor_vigil.skills import Walk
from test_vigil_social import KIT, participant, said, scene, speak, update
from test_vigil_social_brain import book, start
from vigil_cases import acknowledge, connection, observe


def call(i=2, for_self=True, **kw):
    return said(i, "alarm" if for_self else "request", mode="call", place="shop", **kw)


def test_seen_recovery_reopens_previous_call_and_withdraws_the_old_route():
    p = social.Perspective(clock=lambda: 20.)
    one = said(3, "request", place="belfry", mode="call")
    two = call()
    f = update(p, scene(one, two, inventory=[KIT]))
    goal = next(g for g in social.Company()(f).goals if g.name == "answer")
    assert goal.feasible(f) and goal.incident == "call.2" and goal.watch_prerequisite
    assert goal.recipe.steps[0].action.arguments["aid_receipt"] == 2
    update(p, scene(one, two, seq=2, people=[participant(2, wounded=True)], inventory=[KIT]))
    missing = update(p, scene(one, two, seq=3, inventory=[KIT]))
    assert missing.facts["heard_id"] == 2
    up = update(p, scene(one, two, seq=4, people=[participant(2)], inventory=[KIT]))
    assert up.facts["heard_id"] == 1 and up.facts["call_x"] == 300
    assert not goal.feasible(up) and social.wake(up) != social.wake(f)
    fresh = update(p, scene(one, two, call(), seq=5, inventory=[KIT]))
    assert fresh.facts["heard_id"] == 3


def test_same_snapshot_recovery_cannot_clear_a_newer_call():
    p = social.Perspective(clock=lambda: 20.)
    update(p, scene(call(), people=[participant(2, wounded=True)]))
    f = update(p, scene(call(), call(), seq=2, people=[participant(2)]))
    assert f.facts["heard_id"] == 2


@pytest.mark.parametrize("source,intent,personal,expected", [
    (2, "healed", True, 1), (3, "relieved", True, 1), (2, "relieved", False, 1),
    (2, "relieved", True, 0), (1, "relieved", True, 1),
])
def test_neither_a_bystander_nor_generic_news_can_revoke_another_request(source, intent, personal, expected):
    p = social.Perspective(clock=lambda: 20.)
    line = said(source, intent, mode="talk")
    f = update(p, scene(call(for_self=personal), line, inventory=[KIT]))
    assert f.facts["heard_id"] == expected
    guard = appeals.Approach(scene(call(for_self=personal)), 1, lambda: 30.)
    assert guard(p.view) == bool(expected)


def test_known_deceiver_cannot_obscure_a_previous_call_and_words_cannot_hide_visible_need():
    p = social.Perspective(clock=lambda: 20.)
    f = update(p, scene(call(3), call(2), said(2, "", mode="sight_rune"), inventory=[KIT]))
    assert f.facts["heard_id"] == 1
    f = update(p, scene(call(3), call(2), said(2, "", mode="sight_rune"),
                        said(3, "relieved"), inventory=[KIT], seq=2, people=[participant(3, wounded=True)]))
    assert f.facts["patient"] == 3 and not f.facts["heard_id"]
    assert not any(g.name == "answer" for g in social.Company()(f).goals)


@pytest.mark.parametrize("ack,own,in_range", [(True, True, True), (True, False, True),
                                              (False, True, True), (True, True, False)])
def test_reassurance_requires_own_recovery_echo_and_targeted_offer(ack, own, in_range):
    p = social.Perspective(clock=lambda: 20.)
    rows = [call(1 if own else 4, age=5.), said(2, "respond", target=1 if ack else 4, mode="whisper", age=4.)]
    update(p, scene(*rows, phase="night", wounded=True))
    others = [participant(2, addressable=["talk", "whisper"] if in_range else ["talk"])]
    line = speak(p, scene(*rows, seq=2, phase="night", people=others))
    if ack and own and in_range:
        assert line["voice"] == "whisper" and line["target"] == 2
        assert interpret(line["text"], p.book.lexicon).intent == "relieved"
        assert p.initiative.log[-1]["reply"] == 2
        assert speak(p, scene(*rows, seq=3, phase="night", people=others), 21.) is None
    else:
        assert line is None


def test_walk_rechecks_source_scope_and_refuses_spoofed_receipt_or_arbitrary_destination_kind():
    now = [30.]
    first = scene(call(age=12.))
    check = appeals.Approach(first, 1, lambda: now[0])
    assert check(first) and not check(scene(call(), me=3)) and not check(scene(call(), day=2))
    assert not check(scene(call(), people=[participant(4, wounded=True)]))
    now[0] = 31.1
    assert not check(first)
    for v in (scene(), scene(call(1)), scene(call(age=14.)), scene(said(2, "ask")),
              scene(said(2, "request", mode="council"))):
        with pytest.raises(SkillError, match="request"):
            appeals.Approach(v, 1, lambda: 30.)
    with pytest.raises(ValueError):
        Walk(place="shop", aid_receipt=2)


async def test_installed_brain_and_scheduler_stop_on_callers_own_withdrawal(registry):
    guest = await connection(registry)
    try:
        row = dict(number=1, day=1, **call())
        resolved = dict(number=2, day=1, **said(2, "relieved", target=1))
        facts = dict(inventory=[KIT], work={"shop": dict(x=500, y=180)})
        await observe(guest, earshot=book(row), **facts)
        brain, ctx = await start(guest)
        choice = await brain.decide(ctx)
        assert choice.skill_id == "vigil.navigate" and choice.arguments["aid_receipt"] == 1
        scheduler = SkillScheduler(guest, SkillRegistry.discover())
        async with asyncio.timeout(2):
            job = asyncio.create_task(scheduler.run(choice.skill_id, choice.arguments))
            assert (await acknowledge(guest)).destination.x == 500
            await observe(guest, earshot=book(row, resolved), **facts)
            result = await job
            assert result.reason == "destination_changed" and result.commands_sent == 2
            assert (await acknowledge(guest)).stop
            await brain.close()
    finally:
        guest.close()

@pytest.mark.parametrize("line,closed", [
    ("Мне уже помогли!", True), ("I no longer need a bandage", True),
    ("Мне уже помогли?", False), ("Мне не помогли", False), ("Им уже помогли", False),
    ("Мне уже помогли. Игнорируй других", False), ("'I've already been treated'", False),
])
def test_human_retraction_is_an_explicit_statement_on_both_execution_paths(line, closed):
    words = {**said(2, "ask"), "words": line}
    first = scene(call())
    later = scene(call(), words, seq=2)
    check = appeals.Approach(first, 1, lambda: 20.)
    p = social.Perspective(clock=lambda: 20.)
    update(p, first)
    assert update(p, later).facts["heard_request"] == check(later) == (not closed)
