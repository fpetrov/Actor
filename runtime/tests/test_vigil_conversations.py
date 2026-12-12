"""All hidden truth is introduced here, after the players have returned."""
import pytest
from actor_research.conversations import grade, summary


def player(ref, role, **overrides):
    result = dict(ref=ref, events=[], speech=[], actions=[], profile={"projection_ns": 60, "projection_count": 3},
                  evicted=0, assignment="", allies=[], estimates={3-ref: 1.}, suspect=0,
                  summary=dict(role=role, result="monster", survived=True, effects={}, operations=1,
                               confirmed=1, interrupted=0, active_s=3., seconds=9.))
    result.update(overrides)
    return result


def test_a_matching_promise_does_not_change_the_count_of_confirmed_jobs():
    row = dict(goal="convene", day=1, phase="day", revision=55, ok=False, status="cancelled", reason="cancelled",
               calls=1, assigned=True, caller=True, backup=False, final_revision=56, final_phase="ringing",
               final_day=1, transition=True)
    p = player(1, "villager", actions=[row], councils=[dict(day=1, revision=56, own=True)],
               assignment_day=1, assignment="bell", convene_transitions=1)
    other = player(2, "werewolf", councils=[dict(day=1, revision=57, own=False)],
                   assignment_day=1, assignment="bell", convene_transitions=0)
    report = grade([p, other])
    c = report["counts"]
    assert c["accepted"] == c["confirmed"] == 2
    assert c["fulfilled"] == c["bell_transitions"] == c["convened"] == 1
    assert "convene" not in report["goals"]
    p["assignment_day"] = 2
    assert not grade([p, other])["counts"]["fulfilled"]


def test_missing_or_inconsistent_outcome_is_not_a_loss():
    one = player(1, "villager")
    for result in ["village", None]:
        other = player(2, "werewolf")
        other["summary"]["result"] = result
        with pytest.raises(ValueError):
            grade([one, other])
    with pytest.raises(ValueError):
        grade([one, one])


def test_role_scores_and_pre_claim_reliability_exclude_self_and_unobserved_interactions():
    events = [dict(echo=True), dict(echo=False, voice="sight_beast"), dict(
        number=3, echo=False, voice="whisper", source=2, intent="deny", overheard=False,
        subject=2, disputed=True, trust_before=.6, risk_before=0., risk_after=1.,
        suspect_before=0, suspect_after=2)]
    p = player(1, "villager", events=events, allies=[2], actions=[dict(goal="vote", target=2, ok=True)])
    report = summary([grade([p, player(2, "werewolf")])])
    c = report["counts"]
    assert c["claims"] == c["false"] == c["false_flag"] == c["correct_switch"] == c["voted_switch"] == 1
    assert c["agreements"] == 0 and report["rates"]["agreement_quality"] is None
    assert report["rates"]["source_brier"] == .36 and report["rates"]["belief_brier"] == 0.
    assert report["rates"]["work_share"] == pytest.approx(1/3, abs=.000001)
    assert report["rates"]["receipts_per_line"] is None


def test_a_reciprocal_pair_counts_once_and_requires_both_owners():
    p = player(1, "villager", allies=[2])
    q = player(2, "werewolf", allies=[1])
    report = summary([grade([p, q])])
    assert report["counts"]["agreements"] == 1 and report["rates"]["agreement_quality"] == 0


def test_unique_audience_alignment_excludes_repeated_lines_and_known_gaps():
    from actor_research.conversations import exposure
    u = dict(choice="deny", status="succeeded", target=2, audience=[2], day=1, voice="whisper", subject=0)
    e = dict(echo=False, source=1, day=1, voice="whisper", target=2, intent="deny", subject=1)
    one = player(1, "villager", speech=[u])
    two = player(2, "werewolf", events=[e])
    three = player(3, "villager", events=[e])
    c = exposure([one, two, three])
    assert c["audience_lines"] == c["reached"] == c["extra_bystanders"] == 1
    assert c["audience_heard"] == 2 and c["local_exact"] == 0
    one["speech"].append(u)
    assert exposure([one, two, three]) == {"audience_ambiguous": 2}
    three["evicted"] = 1
    assert exposure([one, two, three]) == {"audience_incomplete": 1}
    three["evicted"] = 0
    e["voice"] = "aside"
    with pytest.raises(ValueError, match="escaped"):
        exposure([one, two, three])


def test_charges_abandoned_forwards_and_rejects_unmetered_choices():
    one = player(1, "villager", inference={"requested": 2, "accepted": 1, "expired": 1},
                 speech=[dict(source="policy", topic="inquire", options=["ask", "silence"],
                              choice="silence", status="withheld", reply=0)])
    other = player(2, "werewolf")
    meter = dict(usage=dict(scheduled=2, computed=2, abandoned=1, total_tokens=400, input_tokens=400),
                 latency=[.2, 1.3])
    result = summary([grade([one, other], meter=meter)])
    assert result["rates"]["tokens_per_used"] == 400 and result["rates"]["live_coverage"] == .5
    assert result["rates"]["mean_latency"] == .75 and result["counts"]["model_changes"] == 1
    meter["usage"]["cached_input_tokens"] = 71
    warmed = summary([grade([one, other], meter=meter)])
    assert warmed["counts"]["worker_cached_input_tokens"] == 71
    assert warmed["rates"]["tokens_per_used"] == 400
    for invalid in (401, -1, True):
        with pytest.raises(ValueError, match="inference"):
            grade([one, other], meter={**meter, "usage": {**meter["usage"], "cached_input_tokens": invalid}})
    with pytest.raises(ValueError, match="inference"):
        grade([one, other], meter={**meter, "latency": [.2]})
    one["inference"]["accepted"] = 2
    with pytest.raises(ValueError, match="decisions"):
        grade([one, other], meter=meter)


def test_pause_breakdown_is_complete_and_handles_overlapping_held_goals():
    one, two = player(1, "villager"), player(2, "werewolf")
    unmeasured = grade([one, two])
    assert "retired_share" not in summary([unmeasured])["rates"]
    for seat in (one, two):
        seat["summary"].update(pause_causes={"no_goal": 1., "retired": 4., "recipe": .5},
            retired_goals={"approach": 4., "assemble": 3.}, waiting_s=5.5, longest_rest=4., waits={"guard": 5.})
    one["profile"].update(audience_forecasts=3, audience_replays=1)
    result = grade([one, two])
    report = summary([result])
    assert report["rates"]["retired_share"] == pytest.approx(4/9, abs=1e-6)
    assert report["rates"]["mean_longest_rest"] == 4.
    assert report["counts"]["retired_approach"] == 8. and report["counts"]["retired_assemble"] == 6.
    assert report["counts"]["audience_forecasts"] == 3 and report["counts"]["wait_guard"] == 10.
    with pytest.raises(ValueError, match="incompatible"):
        summary([result, unmeasured])
    one["summary"]["pause_causes"]["phantom"] = 0
    with pytest.raises(ValueError, match="pause"):
        grade([one, two])
    one["summary"]["pause_causes"].pop("phantom")
    one["summary"]["waiting_s"] = 0.
    with pytest.raises(ValueError, match="pause"):
        grade([one, two])
    one["summary"].pop("pause_causes")
    with pytest.raises(ValueError, match="Incomplete"):
        grade([one, two])


def test_joint_rests_are_optional_but_cannot_be_pooled_with_legacy_summaries():
    one, two = player(1, "villager"), player(2, "werewolf")
    for seat in (one, two):
        seat["summary"].update(pause_causes={"no_goal": 1., "recipe": .5}, waits={"lookout": 1.},
                               retired_goals={}, waiting_s=1.5, longest_rest=1.)
    legacy = grade([one, two])
    assert "field_no_goal_share" not in summary([legacy])["rates"]
    one["summary"].update(rests=[dict(purpose="lookout", cause="no_goal", wake="timer", count=2, seconds=1.)])
    with pytest.raises(ValueError, match="joint rest"):
        grade([one, two])
    two["summary"].update(rests=[dict(purpose="lookout", cause="no_goal", wake="signal", count=1, seconds=1.)])
    complete = grade([one, two])
    rates = summary([complete])["rates"]
    assert rates["field_no_goal_share"] == .111111
    assert rates["wake_timer_share"] == .666667
    assert rates["wake_signal_share"] == .333333
    with pytest.raises(ValueError, match="joint rest"):
        summary([legacy, complete])
    del one["summary"]["pause_causes"]
    with pytest.raises(ValueError, match="rest groups"):
        grade([one, two])


def test_only_effects_with_confirmed_readbacks_count_as_avoidance_or_a_backup():
    p = player(1, "villager", actions=[
        dict(goal="avoid", ok=True, avoided=2), dict(goal="avoid", ok=False, avoided=2),
        dict(goal="assemble", ok=True, backup=True), dict(goal="convene", ok=False, backup=True)])
    report = grade([p, player(2, "werewolf")])
    assert report["counts"]["identified_avoidance"] == report["counts"]["backup_assemble"] == 1
    assert "backup_convene" not in report["counts"]


def routed():
    s = player(1, "villager")
    s["routes"] = dict(enabled=True, eligible=1, retried=1, finished=1)
    s["summary"].update(jobs=3, waits={"recovery": 1.}, waiting_s=3., pause_causes={"retired": 2., "no_goal": 1.})
    move = dict(goal="shelter", incident="ford", job=1, generation="night", segment=1, renews=None,
                can_renew=True, reason="cancelled", ok=False)
    result = dict(move, job=3, renews=1, can_renew=False, ok=True, reason="completed")
    s["actions"] = [move, dict(result, job=2, incident="mill", renews=None), result]
    return s


def test_followups_track_incidents_within_one_generation_even_after_a_stop():
    from collections import Counter
    from actor_research.conversations import renewals
    observer = routed()
    counts = Counter()
    renewals(observer, counts, True)
    assert counts["civilian_finished"] == counts["civilian_retried"] == counts["civilian_eligible"] == 1
    assert counts["civilian_recovery_s"] == 1. and counts["civilian_retired_s"] == 2.
    observer["actions"][-1].update(segment=3, renews=None)
    observer["routes"].update(retried=0, finished=0)
    counts.clear()
    renewals(observer, counts, True)
    assert counts["civilian_eligible"] == 1 and counts["civilian_retried"] == 0


@pytest.mark.parametrize("bad", [
    {"renews": 2}, {"renews": None}, {"renews": True}, {"goal": "rescue"}, {"incident": "mill"},
    {"segment": 3}, {"generation": "day"}, {"job": 1}, {"can_renew": True}, {"ok": False},
])
def test_never_link_a_different_job_generation_or_failed_effect(bad):
    from collections import Counter
    from actor_research.conversations import renewals
    observer = routed()
    observer["actions"][-1].update(bad)
    with pytest.raises(ValueError):
        renewals(observer, Counter(), True)


def test_mirror_counters_keep_private_results_separate_from_claims_and_payments():
    from actor_research.conversations import investigations
    p = player(1, "villager", actions=[
        dict(goal="procure", deal="buy.2", ok=True, spent=3, mirrors=0),
        dict(goal="procure", deal="make.6", ok=True, spent=3, mirrors=1),
        dict(goal="procure", ok=False),
        dict(goal="vote", revision=61, day=1, ok=True)],
        events=[dict(voice="sight_marked", subject=2, source=2, day=1, revision=60),
                dict(voice="sight_clear", subject=3, source=3, day=2, revision=70)],
        speech=[dict(choice="mirror", status="withheld"), dict(choice="alibi", status="succeeded")])
    c = investigations(p, 2)
    assert c["mirror_trades"] == 2 and c["mirror_coins"] == 6 and c["mirrors"] == 1
    assert c["mirror_checks"] == 2 and c["mirror_before_vote"] == 1
    assert c["mirror_alibi"] == c["mirror_marks"] == c["mirror_clear"] == 1
    assert c["mirror_witness"] == 0
    with pytest.raises(ValueError, match="receipt"):
        investigations(p, 3)
    p["actions"][1]["spent"] = 0
    with pytest.raises(ValueError, match="purchase"):
        investigations(p, 2)
    p["economy"] = True
    with pytest.raises(ValueError, match="Partial"):
        grade([p, player(2, "werewolf")])


def test_interrupted_transaction_with_matching_effects_is_never_a_completed_purchase():
    from actor_research.conversations import investigations, settlements, supply_changes
    before = dict.fromkeys(("item.glass", "item.copper", "item.silverdust", "item.mirrorcharm"), 1)
    after = {**dict.fromkeys(before, 0), "item.mirrorcharm": 2}
    made = supply_changes("make.6", before, after)
    assert made == {"Glass": -1, "Copper": -1, "SilverDust": -1, "MirrorCharm": 1}
    paid = dict(goal="procure", deal="buy.13", ok=False, spent=13, mirrors=1, delta={"MirrorCharm": 1})
    p = player(1, "villager", actions=[
        dict(goal="procure", deal="make.6", ok=True, spent=3, mirrors=1, delta=made),
        paid, {**paid, "spent": 0, "mirrors": 0, "delta": {"MirrorCharm": 0}}, {**paid, "spent": 9}])
    charges = settlements(p)
    assert charges["mirror_attempts"] == 4
    assert charges["mirror_unconfirmed"] == charges["mirror_unconfirmed_items"] == 1
    assert charges["mirror_unconfirmed_coins"] == 13
    assert charges["mirror_unchanged"] == charges["mirror_unexplained"] == 1
    confirmed = investigations(p, 2)
    assert confirmed["mirrors"] == confirmed["mirror_trades"] == 1 and confirmed["mirror_coins"] == 3
    made["Copper"] = 0
    with pytest.raises(ValueError, match="ingredient"):
        settlements(p)
    made["Copper"] = False
    with pytest.raises(ValueError, match="inventory"):
        settlements(p)
    p.update(economy=True, stock_deltas=True)
    with pytest.raises(ValueError, match="Partial inventory"):
        grade([p, {**player(2, "vampire"), "economy": True}])


def test_field_time_profiles_cannot_silently_disappear_at_room_or_cohort_level():
    from actor_research.field_choices import COLUMNS

    one, two = player(1, "villager"), player(2, "vampire")
    for p in (one, two):
        p["summary"].update(waiting_s=1., waits={"watch": 1.}, pause_causes={"no_goal": 1.},
                            retired_goals={}, longest_rest=1., rests=[
                                dict(purpose="watch", cause="no_goal", wake="timer", seconds=1., count=1)])
    original = grade([one, two])
    row = {**dict.fromkeys(COLUMNS, 0), "seconds": 1.}
    one["field_choices"] = dict(periods=1, stages={"day": row})
    with pytest.raises(ValueError, match="Incomplete field"):
        grade([one, two])
    two["field_choices"] = dict(periods=1, stages={"day_short": dict(row, with_choice=1., pickup=1.)})
    observed = grade([one, two])
    assert summary([observed])["rates"]["field_choice_share"] == .5
    with pytest.raises(ValueError, match="field choice"):
        summary([observed, original])
