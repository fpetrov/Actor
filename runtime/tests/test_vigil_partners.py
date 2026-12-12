import pytest

from actor_vigil import pb, social
from actor_vigil.dialogue import interpret
from test_vigil_social import KIT, participant, said, scene, speak, update


def arranged(kind="partners"):
    return social.Perspective(clock=lambda: 20., conduct=kind)


def fields(agent, v):
    f = update(agent, v)
    agenda = social.Company(convene=True)(f)
    return f, {g.name: g for g in agenda.goals}, agenda


@pytest.mark.parametrize("role", ("villager", "werewolf", "vampire"))
def test_job_assignment_does_not_disclose_allegiance(role):
    for me, job in ((1, "invite_watch"), (3, "invite_bell")):
        p = arranged()
        args = speak(p, scene(me=me, role=role, people=[participant(me+1)]))
        assert interpret(args["text"], p.book.lexicon).intent == job


def test_unobserved_or_incomplete_agreement_never_delegates_the_bell():
    offer = said(3, "invite_bell", target=2, mode="whisper", age=50.)
    answer = said(2, "accept_bell", target=3, mode="whisper", age=48.)
    for rows in [(), (answer,), (offer,), (offer, {**answer, "age": 35.}),
                 (offer, {**answer, "target": 4}), (offer, answer, said(2, "report", 1))]:
        f, jobs, _ = fields(arranged(), scene(*rows, start=.58))
        assert not f.facts["delegated"] and "assemble" in jobs
    observer = arranged()
    f, jobs, a = fields(observer, scene(offer, answer, start=.58))
    assert f.facts["delegated"] == 2 and not observer.book.allies and not observer.book.assignment
    assert "assemble" not in jobs and a.wait_reason == "delegate"
    late, jobs, _ = fields(observer, scene(offer, answer, start=.65, bell_open=True, seq=2))
    assert late.facts["bell_backup"] and not late.facts["delegated"] and "assemble" in jobs
    assert social.urgency(late) == 50 and social.urgency(late, convene=False) == 0
    assert social.wake(f) != social.wake(late)


def test_the_volunteer_keeps_their_duty_and_after_the_council_nobody_tries_to_ring_again():
    offer = said(1, "invite_bell", target=2, mode="aside", age=50.)
    answer = said(2, "accept_bell", target=1, mode="aside", age=48.)
    p = arranged()
    f, jobs, _ = fields(p, scene(offer, answer, me=2, start=.58))
    assert f.facts["assignment"] == "bell" and "keep_promise" in jobs and not f.facts["delegated"]
    vote = scene(offer, answer, me=2, phase="voting", seq=2)
    _, choices, _ = fields(p, vote)
    assert "vote" in choices
    after, jobs, _ = fields(p, scene(offer, answer, me=2, start=.65, seq=3))
    assert after.facts["met_today"] and not {"convene", "assemble", "keep_promise"}.intersection(jobs)
    next_day, jobs, _ = fields(p, scene(me=2, start=.57, day=2, seq=4))
    assert not next_day.facts["met_today"] and "assemble" in jobs and not p.book.volunteers


def test_a_scout_observes_for_three_seconds_or_until_new_evidence_arrives():
    rows = (said(1, "invite_watch", target=2), said(2, "accept_watch", target=1))
    def post(seq, *more):
        v = scene(*rows, *more, me=2, start=.39, seq=seq)
        v.nearby.sites.add(kind="rune", at={"x": 135, "y": 100})
        return v
    p = arranged()
    f, jobs, a = fields(p, post(1))
    assert f.facts["guard_s"] == 3. and not jobs and a.wait_reason == "guard"
    p.clock = lambda: 21.
    seen, jobs, a = fields(p, post(2, said(4, "", mode="sight_rune")))
    assert seen.facts["private_sighting"] and not seen.facts["guard_s"] and a.wait_reason != "guard"
    assert jobs
    q = arranged()
    fields(q, post(1))
    q.clock = lambda: 24.
    expired, jobs, _ = fields(q, post(2))
    assert not expired.facts["guard_s"] and jobs


def test_known_threat_changes_route_while_visible_but_a_single_rumour_does_not():
    people = [participant(3, x=75)]
    for rows in [(), (said(2, "relay", 3),), (said(2, "report", 3),),
                 (said(2, "report", 3), said(2, "report", 3))]:
        f, jobs, _ = fields(arranged(), scene(*rows, phase="night", people=people))
        assert not f.facts["avoid_post"] and "avoid" not in jobs
    for rows in [(said(3, "", mode="sight_change"),), (said(2, "report", 3), said(4, "report", 3))]:
        p = arranged()
        f, jobs, _ = fields(p, scene(*rows, phase="night", people=people))
        assert f.facts["avoid_id"] == 3 and social.urgency(f) == 71
        step = jobs["avoid"].recipe.steps[0].action
        assert step.name == "vigil.navigate" and step.arguments["place"] in ("shop", "belfry")
        gone, jobs, _ = fields(p, scene(*rows, phase="night", seq=2))
        assert "avoid" not in jobs and not gone.facts["avoid_id"]


def test_visible_patient_has_priority_over_suspicion():
    v = scene(said(3, "", mode="sight_rune"), phase="night", inventory=[KIT],
              people=[participant(3, x=75), participant(2, x=105, wounded=True)])
    v.watch.available.append(pb.ACTION_KIND_RESCUE)
    f, jobs, _ = fields(arranged("combined"), v)
    assert "avoid" not in jobs and "rescue" in jobs and social.urgency(f) == 97


def test_a_partnership_has_just_one_follower():
    rows = [said(1, "stay", target=2), said(2, "along", target=1)]
    for owner in (1, 2):
        p = arranged()
        v = scene(*rows, me=owner, phase="night", inventory=[KIT], people=[participant(3-owner, x=220)])
        f, jobs, _ = fields(p, v)
        assert ("accompany" in jobs) == (owner == 2)
        assert f.facts["escort"] == (1 if owner == 2 else 0)
    with pytest.raises(ValueError):
        arranged("unsupported")
