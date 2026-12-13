"""Movement, quiet speech and listening are three separate operations."""
from types import SimpleNamespace

import pytest

from actor_research import visits as analysis
from actor_vigil import skills, social, visits
from test_vigil_social import participant, said, scene, speak, update


def open_day(*people, role="vampire", start=.5, coins=5, runes=3, rows=(), **kwargs):
    v = scene(*rows, role=role, runes=runes, start=start, people=people, **kwargs)
    v.watch.coins = coins
    return v


def decide(v, mode="visit"):
    p = social.Perspective(conduct=mode, clock=lambda: 20.)
    f = update(p, v)
    return p, f, social.Company(convene=True)(f).goals


@pytest.mark.parametrize("role", ["vampire", "werewolf"])
@pytest.mark.parametrize("mode", visits.MODES)
@pytest.mark.parametrize("clock", [.32, .34, .49, .56, .59, .62, .68])
def test_schedule_looks_for_contact_only_in_the_assigned_window(role, mode, clock):
    p, f, goals = decide(open_day(participant(2, 241), role=role, start=clock), mode)
    expect = mode in visits.WALK and .33 <= clock < visits.end(mode in visits.LATE)
    assert (f.facts.get("visit_target") == 2) == expect
    assert [g.name for g in goals] == (["visit"] if expect else [])
    if expect:
        step, = goals[0].recipe.steps
        assert step.action.name == "vigil.navigate"
        args = skills.Walk.model_validate(step.action.arguments)
        assert args.place == "person" and args.target == 2 and args.visit_late == (mode in visits.LATE)
        assert args.visit_after == 0
    assert not p.initiative.log


@pytest.mark.parametrize("mode", visits.MODES)
def test_extension_is_independent_of_movement(mode):
    p, _, goals = decide(open_day(participant(2), start=.58), mode)
    assert not goals
    # A new quiet opportunity requires a fresh eligibility check.
    line = speak(p, open_day(participant(2), start=.58, seq=2), 30.)
    if mode not in visits.LATE:
        assert not line
    else:
        assert line["voice"] == "aside" and line["target"] == 2
        assert p.initiative.log[-1]["cover_tick"] in (579999, 580000)


def test_no_job_displacement_or_extra_perception():
    p, f, goals = decide(open_day(participant(2, 241), coins=3))
    assert [g.name for g in goals] == ["cover"]
    assert f.facts["visit_target"] == 2
    v = open_day(seq=2)
    assert update(p, v).facts["visit_target"] == visits.BELL
    v.work.ClearField("belfry")
    assert not decide(v)[2]
    v.work.belfry.x = v.watch.position.x
    v.work.belfry.y = v.watch.position.y
    assert not decide(v)[2]


@pytest.mark.parametrize("kwargs", [
    dict(runes=2), dict(role="villager", runes=0), dict(wounded=True), dict(bleeding=True),
    dict(out=True), dict(changing=True), dict(flight_remaining=.5), dict(transformed=True),
    dict(phase="night"), dict(phase="discussion"), dict(day=2),
    dict(rows=(said(2, "report", 1),)), dict(rows=(said(1, "report", 3),)),
])
def test_only_for_a_mobile_marked_traveller_who_has_no_cover_story(kwargs):
    v = open_day(participant(2, 180), **kwargs)
    assert "visit_target" not in decide(v)[1].facts


def test_avoid_visiting_a_witness_so_the_approach_cannot_become_a_replay():
    p = social.Perspective(conduct="visit", clock=lambda: 20.)
    update(p, open_day(participant(2), runes=2))
    v = open_day(participant(2, 179), participant(3, 265), seq=2)
    assert update(p, v).facts["visit_target"] == 3
    assert p.initiative.audience.near_collection == {2}
    update(p, open_day(participant(3), seq=3))
    assert speak(p, open_day(participant(3), seq=4), 21.)["voice"] == "aside"
    assert "visit_target" not in update(p, open_day(participant(3, 200), seq=5)).facts


@pytest.mark.parametrize("args", [
    dict(place="shop", visit_after=0), dict(place="person", target=3, visit_after=-1),
    dict(place="belfry", visit_after=True), dict(place="belfry", visit_late=True),
    dict(place="person", target=3, visit_after=1, follow_wound=True),
    dict(place="person", target=3, visit_after=1, companion_receipt=1),
    dict(place="belfry", visit_after=1, standby_after=1),
])
def test_guard_does_not_replace_earlier_paths(args):
    with pytest.raises(ValueError):
        skills.Walk(**args)


def test_a_new_receipt_or_disappearance_stops_navigation():
    v = open_day(participant(2, 180))
    def permits(target=2, owner=1, w=visits.Window(0, False)):
        return visits.possible(v, owner, target, w)
    assert permits() and permits(visits.BELL)
    assert not permits(1) and not permits(3) and not permits(2, owner=2)
    v.nearby.people[0].wounded = True
    assert not permits() and not permits(visits.BELL)
    v.nearby.people[0].wounded = False
    v.watch.earshot.recent.add(number=1, day=1)
    assert not permits()
    assert permits(w=visits.Window(1, False))
    v.watch.clock = .58
    assert not permits(w=visits.Window(1, False)) and permits(w=visits.Window(1, True))
    v.watch.clock = .63
    assert not permits(w=visits.Window(1, True))


async def test_installed_walk_uses_the_same_expiry(monkeypatch):
    actual = []
    class TestPlayer:
        def __init__(self, ctx):
            self.start = open_day(participant(2, 200))

        async def walk(self, args, *, guard, seconds):
            actual.append((args.target, seconds))
            assert guard(self.start) and not guard(open_day())
            assert not guard(open_day(participant(2, 200), start=.58))
            return self.start

    monkeypatch.setattr(skills, "Player", TestPlayer)
    result = await skills.VigilSkill.execute(SimpleNamespace(), None,
                     skills.Walk(place="person", target=2, visit_after=0))
    assert result.effect == "arrived" and actual == [(2, 8.)]


def sample():
    people = [dict(ref=i, evicted=0, visits="visit_late", care="visit_late", field_choices=dict(stages={}),
                   events=[], speech=[], actions=[]) for i in range(1, 5)]
    author, listener, subject, observer = people
    author["summary"] = dict(rests=[dict(purpose="nightfall", seconds=10.),
                                     dict(purpose="lookout", seconds=5.), dict(purpose="council", seconds=50.)])
    author["field_choices"]["stages"]["day_ready"] = dict(seconds=7.5)
    author["actions"] = [dict(goal="visit", day=1, phase="day", runes=3, destination=2, visit_tick=452123,
                              seconds=2.5, ok=True)]
    author["speech"] = [dict(topic="covert", status="succeeded", phase="day", day=1, choice="report",
                             voice="whisper", target=2, subject=3, cover_tick=560000)]
    receipt = dict(voice="whisper", target=2, subject=3, day=1, phase="day", source=1, revision=9,
                   intent="report", echo=False, suspect_before=0, suspect_after=3)
    listener["events"] = [receipt]
    observer["events"] = [receipt.copy()]
    listener["actions"] = [dict(goal="vote", phase="voting", day=1, revision=20, ok=True, target=3)]
    return people


def test_receipt_vote_and_treatment_are_distinct():
    p = sample()
    assert analysis.counts(p, 1) == dict(trips=1, toward_person=1, toward_bell=0, trips_arrived=1,
        trip_s=2.5, rune_idle_s=7.5, marked_field_wait_s=15., quiet_delivered=1, quiet_overheard=1,
        quiet_suspected=1, quiet_ballots=1, quiet_blamed=1, quiet_unconfirmed=0, quiet_late=1)
    p[1]["actions"][0]["target"] = 4
    new = analysis.counts(p, 1)
    assert new["quiet_suspected"] and new["quiet_ballots"] and not new["quiet_blamed"]
    p[1]["events"][0]["subject"] = 4
    lost = analysis.counts(p, 1)
    assert lost["quiet_overheard"] and not lost["quiet_delivered"] and not lost["quiet_ballots"]
    p[0]["speech"][0]["status"] = "timed_out"
    assert analysis.counts(p, 1)["quiet_unconfirmed"] == 1


@pytest.mark.parametrize("change", [
    lambda p: p[0]["actions"][0].update(destination=1), lambda p: p[0]["actions"][0].update(runes=2),
    lambda p: p[0]["actions"][0].update(visit_tick=620000), lambda p: p[0]["speech"][0].update(cover_tick=620000),
    lambda p: p[1].update(evicted=1), lambda p: p[1].pop("visits"),
    lambda p: p[1]["events"].extend(p[1]["events"]), lambda p: p[1]["actions"][0].update(revision=9),
    lambda p: p[0]["speech"].extend(p[0]["speech"]), lambda p: p[0]["speech"][0].update(subject=1),
    lambda p: p[0]["speech"].append(dict(p[0]["speech"][0], topic="testimony")),
    lambda p: [q.update(care="stay", visits="stay") for q in p],
    lambda p: [q.update(care="visit", visits="visit") for q in p],
    lambda p: p[0]["field_choices"]["stages"]["day_ready"].update(seconds=18),
    lambda p: p[2]["actions"].extend(p[0]["actions"]),
    lambda p: [r.update(voice="aside") for r in [p[0]["speech"][0], p[3]["events"][0]]],
])
def test_incompatible_or_ambiguous_observations(change):
    p = sample()
    change(p)
    with pytest.raises(ValueError):
        analysis.counts(p, 1)
