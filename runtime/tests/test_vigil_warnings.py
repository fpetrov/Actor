"""One warning can defer the start of a walk, never immediate care or an active walk."""
import pytest

from actor_vigil import pb, social, strategy
from actor_vigil.play import BEAST
from test_vigil_social import KIT, participant, said, scene, update


def warning(who=2, channel="call", age=0., intent="danger"):
    return said(who, intent, mode=channel, age=age)


def night(*rows, patient=3, x=230., visible=(), seq=1, **kwargs):
    people = [*visible, *([participant(patient, x=x, wounded=True)] if patient else ())]
    return scene(*rows, seq=seq, people=people, **{"phase": "night", "inventory": [KIT], **kwargs})


def goals(frame):
    return {goal.name for goal in social.Company()(frame).goals}


@pytest.mark.parametrize("mode,first,last", [("heed", 0, 3), ("delayed", 6, 9)])
def test_single_interval_half_open_even_without_a_new_snapshot(mode, first, last):
    t = [100.]
    p = social.Perspective(clock=lambda: t[0], conduct=mode)
    view = night(warning())
    previous = None
    for age in (0., 2.99, 3., 5.99, 6., 8.99, 9., 12.):
        t[0] = 100. + age
        f = update(p, view)
        held = first <= age < last
        assert f.facts["warning_hold"] is held
        assert ("approach" in goals(f)) is not held
        assert (social.Company()(f).wait_reason == "warning") == held
        assert social.urgency(f) == (0 if held else 88)
        if previous and previous.facts["warning_hold"] != held:
            assert social.wake(previous) != social.wake(f)
        previous = f
    row, = p.warning.rows
    assert row["number"] == row["revision"] == 1
    assert row["first_ms"] == first*1000 and last*1000-11 <= row["last_ms"] < last*1000


def test_warning_does_not_preempt_an_existing_approach_or_raise_its_priority():
    t = [5.]
    p = social.Perspective(clock=lambda: t[0], conduct="heed")
    initial = update(p, night())
    walk, = [g for g in social.Company()(initial).goals if g.name == "approach"]
    assert not walk.watch_prerequisite and walk.priority == social.urgency(initial) == 88
    paused = update(p, night(warning(), seq=2))
    assert not goals(paused) and social.urgency(paused) < walk.priority
    t[0] += 3
    assert social.urgency(update(p, night(warning(), seq=3))) == walk.priority


@pytest.mark.parametrize("row", [
    warning(1), warning(5), warning(channel="talk"), warning(channel="aside"),
    warning(channel="whisper"), warning(channel="council"), warning(intent="alarm"),
    warning(intent="request"), warning(age=3.), warning(age=80.),
])
def test_only_a_fresh_public_call_from_a_different_traveller_can_hold_a_walk(row):
    p = social.Perspective(clock=lambda: 10., conduct="heed")
    f = update(p, night(row))
    assert not f.facts["warning_hold"] and "approach" in goals(f)


@pytest.mark.parametrize("mode", ["notice", "standard", "heed", "delayed"])
def test_first_warning_only_role_and_belief_do_not_change(mode):
    p = social.Perspective(clock=lambda: 10., conduct=mode)
    base = update(p, night(warning(age=10), warning(4)))
    assert "approach" in goals(base)
    assert not p.book.suspect() and not p.book.contested
    if p.warning:
        assert len(p.warning.rows) == 1 and p.warning.number == 1
    assert strategy.build(mode="rules", conduct=mode).open().conduct == mode


def test_gather_once_even_if_the_patient_appears_later_and_reset_on_the_next_day():
    now = [10.]
    p = social.Perspective(clock=lambda: now[0], conduct="heed")
    assert not update(p, night(warning(age=1), patient=0)).facts["warning_hold"]
    now[0] = 11.
    assert update(p, night(warning(), seq=2)).facts["warning_hold"]
    now[0] = 12.
    assert "approach" in goals(update(p, night(warning(), warning(4), seq=3)))
    now[0] = 13.
    assert "approach" in goals(update(p, night(day=2, seq=4)))
    assert update(p, night(warning(), offset=2, seq=5, day=2)).facts["warning_hold"]
    assert [(r["day"], r["number"]) for r in p.warning.rows] == [(1, 1), (2, 3)]


def test_hearing_outside_the_night_does_not_reserve_the_next_interval():
    p = social.Perspective(clock=lambda: 10., conduct="heed")
    update(p, night(warning(), phase="day"))
    assert "approach" in goals(update(p, night(warning(), seq=2)))
    assert update(p, night(warning(), warning(4), seq=3)).facts["warning_hold"]
    assert p.warning.number == 2


@pytest.mark.parametrize("options", [
    dict(role="werewolf"), dict(role="vampire"), dict(wounded=True), dict(out=True),
    dict(changing=True), dict(bleeding=True), dict(inventory=[]), dict(patient=0),
])
def test_warning_does_not_delay_other_activities(options):
    p = social.Perspective(clock=lambda: 20., conduct="heed")
    assert not update(p, night(warning(), **options)).facts["warning_hold"]


def test_direct_aid_becomes_urgent_and_a_refuge_remains_available():
    p = social.Perspective(clock=lambda: 20., conduct="heed")
    risk = update(p, night(warning(), visible=[participant(BEAST, x=45)]))
    assert "shelter" in goals(risk) and "approach" not in goals(risk)
    assert social.urgency(risk) == 93
    direct = night(warning(), x=120, seq=2)
    direct.watch.available.append(pb.ACTION_KIND_RESCUE)
    close = update(p, direct)
    assert "rescue" in goals(close) and not close.facts["warning_hold"] and social.urgency(close) == 97
    assert "rescue" in goals(update(p, night(warning(), x=123, seq=3)))
