import pytest

from actor_vigil import pb, social, triage
from actor_vigil.dialogue import interpret
from test_vigil_social import KIT, participant, said, scene, speak, update


def willing(kind="total", **options):
    return social.Perspective(conduct=kind, clock=lambda: 10., **options)


def night(*heard, members=(), seq=1, **extra):
    return scene(*heard, phase="night", people=members, seq=seq, **{"inventory": [KIT], **extra})


def observe(p, v):
    f = update(p, v)
    a = social.Company()(f)
    return f, {g.name: g for g in a.goals}, a


def hurt(i=3, x=165):
    return participant(i, x=x, wounded=True)


def peer(x=160, **kwargs):
    return participant(2, x=x, **{"in_hand": "Bandage", **kwargs})


@pytest.mark.parametrize("mode", ("total", "greedy", "pledges"))
def test_two_people_need_help_and_a_visible_volunteer_can_reach_the_first(mode):
    p = willing(mode)
    # My nearest casualty is also my helper's nearest by a wide margin.
    f, goals, _ = observe(p, night(members=[peer(), hurt(), hurt(4, 15)]))
    assert f.facts["redirected"] and f.facts["patient"] == 4
    assert f.facts["wound"] == "patient.4.1" and f.facts["patient_range"] == 85
    assert goals["approach"].recipe.steps[0].action.arguments["target"] == 4
    assert goals["approach"].incident == "patient.4.1"
    assert social.urgency(f) == 88
    f, goals, _ = observe(p, night(members=[hurt(), hurt(4, 15)], seq=2))
    assert not f.facts["redirected"] and f.facts["patient"] == 3
    assert goals["approach"].recipe.steps[0].action.arguments["target"] == 3


@pytest.mark.parametrize("mode", ("standard", "signal"))
def test_an_independent_civilian_does_not_delegate_to_a_neighbour(mode):
    f, goals, _ = observe(willing(mode), night(members=[peer(), hurt(), hurt(4, 15)]))
    assert f.facts["patient"] == 3 and "approach" in goals


def test_stalled_help_is_reclaimed_then_reopened_for_a_different_injury():
    p = willing()
    members = [peer(), hurt()]
    f, goals, a = observe(p, night(members=members))
    assert f.facts["assisting"] == 2 and a.wait_reason == "backup" and not goals
    assert social.urgency(f) == 0
    p.clock = lambda: 11.3
    g, goals, _ = observe(p, night(members=members, seq=2))
    assert g.facts["expired_offer"] and not g.facts["assisting"]
    assert "approach" in goals and social.wake(f) != social.wake(g) and social.urgency(g) == 88
    p.clock = lambda: 12.5
    assert "approach" in observe(p, night(members=members, seq=3))[1]
    observe(p, night(members=[peer(), participant(3)], seq=4))
    h, _, _ = observe(p, night(members=members, seq=5))
    assert h.facts["assisting"] == 2 and h.facts["wound"] == "patient.3.2"


def test_progress_has_a_hard_deadline_and_cannot_be_extended_by_oscillation():
    p = triage.Care("total")
    assert p.standby(1, "a", 120, 0.)
    assert p.standby(1, "a", 100, 1.)
    assert p.standby(1, "a", 85, 2.)
    assert not p.standby(1, "a", 77, 2.5)
    assert p.standby(1, "b", 100, 3.)
    assert p.standby(1, "b", 110, 4.)
    assert not p.standby(1, "b", 100, 4.3)


@pytest.mark.parametrize("flags", [dict(in_hand=""), dict(bleeding=True), dict(flying=True), dict(restrained=True)])
def test_private_supplies_and_an_incapacitated_peer_are_not_reservations(flags):
    f, goals, _ = observe(willing(), night(members=[peer(**flags), hurt()]))
    assert f.facts["other_helpers"] == 0 and "approach" in goals


def test_one_ready_call_only_affects_its_real_audience_for_a_short_time():
    ready = said(2, "attend")
    for mode, age, visible, result in (("total", 1., True, False), ("pledges", 5., True, False),
                                       ("pledges", 1., False, False), ("pledges", 1., True, True)):
        group = ([peer(in_hand="")] if visible else []) + [hurt()]
        f, goals, _ = observe(willing(mode), night({**ready, "age": age}, members=group))
        assert bool(f.facts["assisting"]) == result and f.facts["spoken_helper"] == result
        assert ("approach" in goals) != result
    f, goals, _ = observe(willing("pledges"), night(ready, said(2, "", mode="sight_marked"),
                                                  members=[peer(), hurt()]))
    assert not f.facts["assisting"] and "approach" in goals


def test_never_defer_an_immediate_recovery_or_on_missing_supplies():
    v = night(members=[peer(113), hurt(x=119)])
    v.watch.available.append(pb.ACTION_KIND_RESCUE)
    f, goals, _ = observe(willing(), v)
    assert not f.facts["assisting"] and f.facts["local_aid"]
    assert "rescue" in goals and social.urgency(f) == 97
    for flags in (dict(inventory=[]), dict(role="werewolf"), dict(wounded=True), dict(bleeding=True)):
        f, goals, _ = observe(willing(), night(members=[peer(), hurt()], **flags))
        assert "aid_policy" not in f.facts and "ready_kit" not in goals


def test_visual_signal_is_an_ordinary_select_call_and_is_not_repeated():
    v = night()
    v.watch.available.append(pb.ACTION_KIND_SELECT)
    f, jobs, _ = observe(willing("signal"), v)
    request = jobs["ready_kit"].recipe.steps[0].action
    assert request.name == "vigil.interact"
    assert dict(request.arguments) == dict(operation="select", item="Bandage", slot=1)
    v.watch.selected = 1
    assert "ready_kit" not in observe(willing("total"), v)[1]


def test_volunteering_needs_a_patient_a_witness_and_a_bandage_and_discloses_no_identity():
    for flags, enabled in ((dict(members=[participant(2), hurt()]), True),
                           (dict(members=[participant(2), hurt()], inventory=[]), False),
                           (dict(members=[hurt()]), False),
                           (dict(members=[participant(2, bleeding=True), hurt()]), False),
                           (dict(members=[participant(2)]), False)):
        p = willing("pledges")
        line = speak(p, night(**flags), now=10.)
        note = interpret(line["text"], p.book.lexicon) if line else None
        assert bool(note and note.intent == "attend") == enabled
        if enabled:
            assert not note.subject and not note.concern and line["voice"] == "talk"


@pytest.mark.parametrize("mode", ["standard", "signal", "greedy", "total", "pledges"])
def test_a_temporary_appearance_cannot_become_a_patient_or_a_return_destination(mode):
    from actor_vigil.play import BEAST
    from actor_vigil.skills import Rescue, ready_in
    mind = willing(mode)
    first = night(members=[hurt(BEAST, 170)])
    current, goals, _ = observe(mind, first)
    assert current.facts["patient"] == 0 and not ready_in(Rescue, first)
    assert first.person(BEAST).wounded and not goals.keys() & {"approach", "rescue"}
    mind.clock = lambda: 11.
    after, goals, _ = observe(mind, night(seq=2))
    assert not after.facts["return_id"] and "return" not in goals
    assert not mind.profile["injuries_seen"] and BEAST not in mind.wounds


@pytest.mark.parametrize("mode", ["standard", "signal", "greedy", "total", "pledges"])
def test_named_patient_is_still_found_without_an_ambiguous_hotkey(mode):
    from actor_vigil.play import BEAST
    mind = willing(mode)
    mixed = night(members=[hurt(BEAST, 104), hurt(3, 112)])
    mixed.watch.available.append(pb.ACTION_KIND_RESCUE)
    frame, goals, _ = observe(mind, mixed)
    assert frame.facts["wound"] == "patient.3.1" and frame.facts["patient"] == 3
    assert frame.facts["patients"] == 2 and not frame.facts["local_aid"]
    assert goals["rescue"].recipe.steps[0].action.arguments["target"] == 3
    assert mind.profile["injuries_seen"] == 1 and BEAST not in mind.wounds
    after, _, _ = observe(mind, night(members=[peer(), hurt(3), hurt(BEAST, 15)], seq=2))
    assert after.facts["patient"] == 3 and not after.facts.get("redirected")
