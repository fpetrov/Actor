"""Keep one agreed neighbour nearby using only local, current observations."""
import asyncio

import pytest
from pydantic import ValidationError

from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import companion, social, strategy
from actor_vigil.skills import Walk
from test_vigil_social import KIT, participant, said, scene, update
from vigil_cases import acknowledge, connection, observe


REQUEST = said(2, "stay", target=1, age=1.)
ACCEPT = said(1, "along", target=2)


def pair(*lines, gap=90, seq=1, people=None, phase="night", **kwargs):
    return scene(*(lines or (REQUEST, ACCEPT)), people=people if people is not None else [participant(2, 100+gap)],
                 seq=seq, phase=phase, **kwargs)


def listener():
    return social.Perspective(conduct="companion", clock=lambda: 1.)


def tasks(frame):
    return {g.name for g in social.Company(convene=True)(frame).goals}


@pytest.mark.parametrize("phase", ["day", "night"])
def test_own_confirmation_binds_just_the_volunteer_until_deadline(phase):
    view = pair(phase=phase)
    p = listener()
    frame = update(p, view)
    assert tasks(frame) == {"accompany"} and frame.facts["escort"] == 2
    task, = social.Company()(frame).goals
    assert task.watch_prerequisite and task.feasible(frame)
    assert task.recipe.steps[0].action.arguments == dict(place="person", target=2, within=32., companion_receipt=2)
    assert p.book.allies == {2}
    p.clock = lambda: 13.
    expired = update(p, view)
    assert not expired.facts["companion_receipt"] and not task.feasible(expired)
    assert "accompany" not in tasks(expired)
    assert social.wake(frame) != social.wake(expired)
    for me in (2, 3):
        witness = update(listener(), pair(phase=phase, me=me, people=[participant(1, 220)]))
        assert not witness.facts["escort"] and "accompany" not in tasks(witness)


def test_near_partner_looks_out_then_regroups_without_a_bandage():
    p = listener()
    near = update(p, pair(gap=48))
    assert social.Company()(near).wait_reason == "lookout"
    assert near.facts["together"] and not tasks(near)
    away = update(p, pair(gap=49, seq=2))
    assert social.wake(near) != social.wake(away)
    assert tasks(away) == {"accompany"}
    assert "accompany" not in tasks(update(p, pair(gap=145, seq=3)))


@pytest.mark.parametrize("lines", [
    (REQUEST,), (ACCEPT,), (ACCEPT, REQUEST),
    ({**REQUEST, "target": 3}, ACCEPT), (REQUEST, {**ACCEPT, "target": 3}),
    ({**REQUEST, "age": 13.01}, ACCEPT), ({**REQUEST, "age": 12.1}, {**ACCEPT, "age": 12.}),
    (REQUEST, said(2, "invite_watch", target=1), ACCEPT),
    (REQUEST, {**ACCEPT, "words": "«Идём вместе»"}),
])
def test_missing_changed_or_old_agreement_cannot_direct_a_trip(lines):
    view = pair(*lines, gap=110, inventory=[KIT])
    assert companion.acceptance(view, 2) is None
    frame = update(listener(), view)
    assert not frame.facts["escort"] and "accompany" not in tasks(frame)


@pytest.mark.parametrize("opts", [
    dict(role="vampire"), dict(people=[]), dict(people=[participant(2, 190, flying=True)]),
    dict(people=[participant(2, 190, wounded=True)]), dict(wounded=True), dict(bleeding=True),
    dict(people=[participant(2, 200), participant(10000, 120)]),
])
def test_no_unsafe_or_unseen_destination(opts):
    frame = update(listener(), pair(**opts))
    assert "accompany" not in tasks(frame)


def test_no_lookout_delay_for_a_patient_alarm_or_an_identified_threat():
    p = listener()
    v = pair(people=[participant(3, 115, wounded=True), participant(2)], inventory=[KIT])
    assert tasks(update(p, v)) >= {"approach"} or "rescue" in tasks(p.frame)
    for cue in (said(3, "danger"), said(2, "", mode="sight_marked"), said(3, "alarm", mode="call")):
        assert "accompany" not in tasks(update(listener(), pair(REQUEST, ACCEPT, cue)))
    partial = pair()
    partial.nearby.partial = True
    assert not update(listener(), partial).facts["companion_receipt"]


@pytest.mark.parametrize("opts", [dict(place="point", x=1., y=1.), dict(place="shop"),
                                  dict(place="person", target=2, follow_wound=True)])
def test_navigation_guard_cannot_be_combined_with_another_goal(opts):
    with pytest.raises(ValidationError):
        Walk(**opts, companion_receipt=2)


def test_guard_never_crosses_owners_receipts_or_a_local_deadline():
    now = 1.
    view = pair()
    leg = companion.Follow(view, 2, 2, lambda: now)
    assert leg(view)
    for other in (pair(me=2), pair(day=2), pair(phase="day"), pair(REQUEST, ACCEPT, said(3, "danger")),
                  pair(people=[]), pair(gap=149), pair(wounded=True)):
        assert not leg(other)
    now = 13.
    assert not leg(view)


@pytest.mark.parametrize("outcome", ["lost", "arrival", "alert", "wound", "rejected"])
async def test_installed_profile_starts_and_stops_navigation(registry, tmp_path, outcome):
    from test_vigil_social_brain import book, start
    path = tmp_path / "pair.json"
    path.write_bytes(strategy.build(mode="rules", conduct="companion").encode())
    guest = await connection(registry)
    try:
        async def sample(mode):
            rows = [REQUEST, ACCEPT]
            if mode == "alert":
                rows.append(said(3, "alarm", mode="call"))
            earshot = book(*(dict(r, number=i, day=1) for i, r in enumerate(rows, 1)))
            people = [] if mode == "lost" else [participant(2, 119 if mode == "arrival" else 193)]
            if mode == "wound":
                people.append(participant(3, 105, wounded=True))
            await observe(guest, "night", can_move=True, earshot=earshot, nearby={"people": people})
        await sample("ready")
        brain, ctx = await start(guest, company_profile=path)
        command = await brain.decide(ctx)
        assert command.skill_id == "vigil.navigate" and command.arguments["companion_receipt"] == 2
        scheduler = SkillScheduler(guest, SkillRegistry.discover())
        if outcome == "rejected":
            result = await scheduler.run(command.skill_id, dict(command.arguments, companion_receipt=1))
            assert result.reason == "agreement_missing" and result.commands_sent == 0
        else:
            async with asyncio.timeout(2):
                pending = asyncio.create_task(scheduler.run(command.skill_id, command.arguments))
                assert (await acknowledge(guest)).destination.x == 193
                await sample(outcome)
                assert (await acknowledge(guest)).stop
                result = await pending
                assert result.commands_sent == 2
                if outcome == "arrival":
                    assert result.status == "succeeded"
                else:
                    assert result.reason == "destination_changed"
        await brain.close()
    finally:
        guest.close()


def test_contact_integrates_only_fresh_revisions_and_keeps_missing_time_separate():
    from actor_research.contact import Contact

    log = Contact(pair(gap=48), 2, 0.)
    log.sample(pair(gap=99), .3)  # Duplicate revision cannot reset the integration cap.
    log.sample(pair(gap=99, seq=2), 1.)
    log.sample(pair(people=[], seq=3), 1.3)
    log.sample(pair(gap=3, seq=4), 1.7)
    log.sample(pair(gap=2, seq=5), 12.1)
    summary = log.finish(13.)
    assert summary == dict(samples=4, initial="near", final="near", near=1., apart=.3,
                           unseen=.4, excluded=10.3, reunions=1)
    assert log.finish(15.) == summary


def test_contact_fails_closed_on_wrong_source_and_partial_windows():
    from actor_research.contact import Contact

    with pytest.raises(ValueError, match="agreed"):
        Contact(pair(ACCEPT), 2, 0.)
    log = Contact(pair(seq=3), 2, 1.)
    for view, when in ((pair(), 2.), (pair(seq=4, day=2), 2.), (pair(seq=4, me=3), 2.),
                       (pair(seq=4), .8), (pair(seq=4), float("nan"))):
        with pytest.raises(ValueError):
            log.sample(view, when)
    with pytest.raises(ValueError):
        log.finish(12.9)
