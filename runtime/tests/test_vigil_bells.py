"""Competing callers never share the effect of one bell."""
import pytest

from actor_research import bells


def call(owner, **other):
    return dict(dict(goal="convene", day=1, phase="day", revision=50, ok=False, status="cancelled",
                     reason="generation_changed", calls=1, assigned=owner, caller=owner, backup=not owner,
                     final_revision=56, final_phase="ringing", final_day=1, transition=owner), **other)


def guest(ref, owner=False):
    return dict(ref=ref, councils=[dict(day=1, revision=55, own=owner)], summary={"effects": {}},
                actions=[call(owner)], assignment_day=1, convene_transitions=int(owner))


def test_one_of_three_attempts_credits_a_promise_without_a_confirmed_job():
    players = [guest(4), guest(1, True), guest(7)]
    c, approved = bells.reconcile(players)
    assert c["convened"] == c["councils_seen"] == c["bell_assigned_calls"] == c["bell_transitions"] == 1
    assert c["call_attempts"] == 3 and c["extra_call_attempts"] == 2
    assert not (c["bell_backup_calls"] or c["missing_caller"] or c["uncredited_caller"])
    assert approved == {4: set(), 1: {0}, 7: set()}
    players[1].update(convene_transitions=0, actions=[])
    c, approved = bells.reconcile(players)
    assert c["uncredited_caller"] == c["convened"] == 1 and not c["bell_transitions"]
    assert not any(approved.values())


def test_rejected_dispatch_before_council_and_unobserved_caller_do_not_fill_missing_credit():
    a, b = guest(1), guest(2)
    b["actions"][0].update(final_phase="day", final_revision=51, reason="rejected", status="failed")
    c, approved = bells.reconcile([a, b])
    assert c["missing_caller"] == 1 and not c["convened"] and not any(approved.values())
    a.update(actions=[], councils=[])
    b.update(actions=[], councils=[])
    c, _ = bells.reconcile([a, b])
    assert not c["councils_seen"] and not c["missing_caller"]


def test_different_days_may_have_different_callers_and_backups():
    a, b = guest(1, True), guest(2)
    for p in (a, b):
        p["councils"].append(dict(day=2, revision=100, own=p is b))
        p["assignment_day"] = 2
    b["actions"].append(call(True, day=2, revision=93, final_revision=100, final_day=2, assigned=False, backup=True))
    b["convene_transitions"] = 1
    c, approved = bells.reconcile([a, b])
    assert c["convened"] == 2 and c["bell_backup_calls"] == 1 and c["extra_call_attempts"] == 1
    assert approved == {1: {0}, 2: {1}}


@pytest.mark.parametrize("alter", [
    dict(ok=True), dict(calls=0), dict(calls=True), dict(caller=False), dict(status="failed"), dict(reason="timeout"),
    dict(transition=1), dict(assigned=1), dict(phase="night"), dict(final_phase="patrol_ringing"),
    dict(revision=55), dict(final_revision=54), dict(final_day=2), dict(goal="vote"),
])
def test_credit_requires_fresh_owner_observation_and_matching_cancelled_call(alter):
    a, b = guest(1, True), guest(2)
    a["actions"][0].update(alter)
    with pytest.raises(ValueError):
        bells.reconcile([a, b])


def test_fail_closed_on_inconsistent_or_partial_capture():
    a, b = guest(1, True), guest(2)
    for bad in (guest(2, True), dict(b, convene_transitions=1), dict(b, councils=b["councils"] * 2),
                dict(b, summary={"effects": {"convene": 1}}), dict(b, actions=[call(True)]),
                dict(b, actions=[call(False, caller=True)]), dict(b, councils=[dict(day=1, revision=55, own=0)]),
                dict(b, ref=1), dict(actions=[], ref=2)):
        with pytest.raises(ValueError):
            bells.reconcile([a, bad])
    with pytest.raises(ValueError):
        bells.reconcile([dict(a, actions=a["actions"] * 2, convene_transitions=2), b])


def test_pre_receipt_transcripts_remain_ungraded():
    assert bells.reconcile([dict(actions=[dict(goal="convene", ok=False)])]) == ({}, {})
