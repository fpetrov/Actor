from types import SimpleNamespace as NS

import pytest

from actor_research import reach
from actor_vigil import pb
from actor_vigil.play import BEAST


def read(obs, rev, *, status="playing", owner="a", folk=(), **fields):
    fact = dict(day=1, revision=rev, role="villager", can_move=True, phase="night", wounded=False,
                out=False, bleeding=False, bench=False, changing=False, busy=False, risk=-1,
                heard_request=False, wound="patient.4.1", local_aid=False, patient_range=30.,
                refuge="", **{"can.rescue": False, "item.bandage": 1})
    fact.update(fields)
    people = [dict(ref=ref, at=dict(x=px), wounded=ill) for ref, px, ill in folk]
    view = NS(nearby=pb.NearbyObservation(people=people), watch=pb.WatchObservation())
    frame = NS(facts=fact, status=status, boundary=(owner, "first", str(rev)))
    obs(frame, view)
    return frame


def test_distinct_episodes_are_local_and_censored_despite_repeated_sightings():
    now = [0.]
    obs = reach.Observer(clock=lambda: now[0])
    one = [(4, 100, True)]
    both = [(4, 28, True), (7, 20, True)]
    read(obs, 1, folk=one, wounded=True)
    now[0] += .1
    read(obs, 1, folk=both)
    now[0] += .15
    read(obs, 2, folk=one, **{"item.bandage": 0})
    now[0] += .25
    read(obs, 3, folk=[(BEAST, 10, True)])
    now[0] += .25
    read(obs, 4, folk=one, risk=130)
    now[0] += .25
    read(obs, 5, folk=one, risk=131)
    now[0] += .25
    read(obs, 6, folk=both, heard_request=True, **{"can.rescue": True})
    now[0] += 2.
    read(obs, 7, folk=[(4, 40, False)])
    now[0] += .25
    read(obs, 8, folk=one)
    now[0] += .25
    read(obs, 9, status="terminated", out=True)
    read(obs, 9, status="terminated", out=True)
    r = obs.counts({2, 4})
    assert r["samples"] == 8
    assert r["guest_seen"] == 2 and r["resident_seen"] == 1
    assert r["guest_reappeared_hurt"] == r["guest_up"] == r["guest_uncertain"] == 1
    assert r["guest_equipped"] == 2 and r["guest_near"] == 1 and r["guest_to_near_s"] == 1.25
    assert r["resident_uncertain"] == 1 and r["resident_up"] == 0
    assert r["resident_near"] == 1 and r["resident_to_near_s"] == 0
    assert r["several_s"] == r["direct_s"] == r["request_s"] == .5
    assert r["uncounted_s"] == 1.5 and r["self_wounds"] == r["self_up"] == 1
    assert r["patient_s"] == 1.75 and r["night_s"] == 2.25
    assert r["empty_s"] == r["unable_s"] == r["exposed_s"] == .25
    assert r["clear_s"] == .5
    assert "ref" not in repr(r)


def test_no_backfill_from_next_night_or_another_owner():
    obs = reach.Observer()
    read(obs, 4, folk=[(4, 25, True)], wounded=True)
    with pytest.raises(ValueError, match="Mixed"):
        read(obs, 5, owner="b")
    with pytest.raises(ValueError, match="order"):
        read(obs, 2)
    with pytest.raises(ValueError, match="Missing"):
        obs.counts(set())
    read(obs, 5, day=2, folk=[(4, 25, False)])
    read(obs, 6, day=2, status="terminated")
    r = obs.counts(set())
    assert r["resident_uncertain"] == 1 and r["resident_up"] == r["self_up"] == 0
    assert r["resident_near"] == 0
    with pytest.raises(ValueError, match="Reopened"):
        read(obs, 7)


@pytest.mark.parametrize("fields, key", [
    (dict(phase="day"), "boundary"), (dict(wounded=True), "unable"),
    ({"item.bandage": 0}, "empty"), (dict(wound="patient.4.2"), "changed"),
    (dict(local_aid=True, refuge="shop"), "contact"), (dict(patient_range=23), "contact"),
    (dict(refuge="shop"), "refuge"), ({}, "other"),
])
def test_cancel_result_records_coincident_conditions_only(fields, key):
    obs = reach.Observer()
    before = read(obs, 4)
    after = read(obs, 5, **fields)
    d = NS(before=before, after=after, choice="approach", incident="patient.4.1", result=NS(reason="cancelled"))
    obs.record(d)
    d.choice, d.result = "rescue", NS(status="failed", confirmed=0)
    obs.record(d)
    d.result = NS(status="succeeded", confirmed=1)
    obs.record(d)
    read(obs, 6, status="terminated")
    r = obs.counts({1, 2})
    assert r["cancelled"] == r["after_" + key] == 1
    assert r["attempts"] == 2 and r["treated"] == 1
    for name, n in (("cancelled", 0), ("direct_s", 1), ("patient_s", 4),
                    ("resident_seen", 1), ("uncounted_s", float("nan"))):
        with pytest.raises(ValueError):
            reach.check({**r, name: n})
