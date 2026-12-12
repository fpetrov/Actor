"""One observer's view is the only input to a shadow forecast."""
import pytest

from actor_research import perspectives as analysis
from actor_vigil import pb
from actor_vigil.dialogue import Statement
from actor_vigil.social_memory import Ledger, Receipt


ROSTER = (1, 2, 3, 4)


def row(number, source, intent="report", subject=4, target=0, mode="council", day=1):
    return Receipt(number, day, number * 1., mode, source, target, Statement(intent, subject))


def person(ref, *rows, ballot=None, memory="evidence"):
    role = "werewolf" if ref == 4 else "villager"
    watch = pb.WatchObservation(role=role, stamp={"round": 4, "day": 1},
        earshot={"self": ref, "participants": [{"ref": n, "name": f"n{n}"} for n in ROSTER]})
    book = Ledger(watch, "a", memory=memory)
    for r in rows:
        if book.day != r.day:
            book._reset_day(r.day)
        book._record(r)
        book.events[-1].update(revision=r.number)
    actions = [] if ballot is None else [action("vote", 4, target=ballot)]
    return dict(ref=ref, summary=dict(role=role, exit="terminated", survived=ref != 4,
                won=ref != 4, result="village", confirmed=len(actions), operations=len(actions), seconds=30.),
                profile={"survival_s": 30.}, events=list(book.events), speech=[], actions=actions,
                allies=[], assignment="", evicted=0, estimates=dict(book.estimates), suspect=book.suspect())


def action(goal, at, *, day=1, ok=True, **other):
    return dict(goal=goal, day=day, revision=at, ok=ok, **other)


def answer(job, at, reply, day=1, **other):
    return dict(choice=job, target=2, status="succeeded", voice="talk", revision=at,
                reply=reply, day=day, **other)


@pytest.mark.parametrize("memory", analysis.MEMORIES)
def test_reproduce_update_and_remove_the_only_direct_sighting(memory):
    p = person(1, row(1, 4, "sight_rune", mode="sight_rune"), ballot=4, memory=memory)
    others = [person(2, ballot=0), person(3), person(4, ballot=1)]
    score = analysis.evaluate([p, *others], memory)
    assert score["watches"] == 1
    assert score["viewers"] == 3 and score["forecast_pairs"] == 2
    assert score["effect_sight"] == pytest.approx(2/3)
    assert score["changed_sight"] == score["sensitive_sight"] == 1 and not score["misled_sight"]
    assert score["won_villager"] == 3 and not score["alive_werewolf"]
    assert score["forecast_vote_shared"] == 1
    assert score["brier"] == pytest.approx(score["replay_" + memory])


def test_listener_model_uses_shared_access_without_private_sights_or_unrelated_asides():
    see = row(1, 3, "sight_attack", 3, mode="sight_attack")
    aside = row(2, 3, target=1, mode="aside")
    talk = row(3, 3, target=2, mode="talk")
    def predict(*rows):
        view = person(1, *rows)["events"]
        # Stored labels are for the private replay audit and must never
        # influence these alternatives or the other player's forecast.
        for e in view:
            e.update(trust_before=-3., risk_after=2., suspect_after=8)
        return analysis.shadow(1, 2, ROSTER, view, "evidence")

    one = predict(see, aside)
    assert one["shared"] == one["prior"]
    assert one["all_words"].risk[4] > one["shared"].risk[4]
    assert one["self_projection"].risk[3] == 1
    two = predict(see, aside, talk)
    assert two["shared"].risk[4] == one["all_words"].risk[4]
    assert two["shared"] == predict(talk)["shared"] == predict(row(3, 3))["shared"]
    with pytest.raises(ValueError, match="distinct"):
        analysis.shadow(1, 1, ROSTER, [], "direct")


def test_no_future_knowledge_when_scoring_the_vote():
    past = person(1, row(1, 3), ballot=0)
    late = person(1, row(1, 3), row(6, 4, "sight_change", mode="sight_change"), ballot=0)
    others = [person(2, row(1, 3), ballot=0), person(3), person(4)]
    before, after = [analysis.evaluate([first, *others], "evidence") for first in (past, late)]
    assert after["brier"] < before["brier"]
    assert after["forecast_error_shared"] == before["forecast_error_shared"] == 0.
    assert before["forecast_error_self_projection"] == after["forecast_error_self_projection"]
    late["actions"].append(action("vote", 7, target=4))
    with pytest.raises(ValueError, match="Two completed votes"):
        analysis.evaluate([late, *others], "evidence")


@pytest.mark.parametrize(("invalid", "message"), [
    (row(2, 2, target=3, mode="aside"), "Impossible"),
    (row(2, 4, target=1, mode="council"), "Impossible"),
    (row(2, 3, mode="omniscient"), "Impossible"),
    (row(2, 3, mode="sight_beast"), "private sight"),
    (row(2, 3, "sight_rune", 4, mode="sight_rune"), "private sight"),
    (row(1, 3), "Unordered"),
])
def test_reject_invalid_evidence(invalid, message):
    with pytest.raises(ValueError, match=message):
        analysis.verify_replay(person(1, row(1, 3), invalid), ROSTER, "evidence")


def test_reject_tampered_outcome_receipt_or_posterior_and_separate_evictions():
    people = [person(1, row(1, 3)), person(2), person(3), person(4)]
    last = people[-1]
    last["summary"]["won"] = True
    with pytest.raises(ValueError, match="outcome"):
        analysis.evaluate(people, "evidence")
    last["summary"].update(won=False, exit="timeout")
    with pytest.raises(ValueError, match="complete"):
        analysis.evaluate(people, "evidence")
    last["summary"]["exit"] = "terminated"
    people[1]["estimates"][1] = 0.
    with pytest.raises(ValueError, match="final"):
        analysis.evaluate(people, "evidence")
    people[0]["events"][0]["trust_before"] = .02
    with pytest.raises(ValueError, match="trust_before"):
        analysis.evaluate(people, "evidence")
    last["evicted"] = 1
    score = analysis.evaluate(people, "evidence")
    assert score["incomplete_ledgers"] == 1 and score["seats_villager"] == 3 and not score["viewers"]


def job(ref, name, *, day=1):
    a, b = ("stay", "along") if name == "stay" else ("invite_" + name, "accept_" + name)
    return row(ref, 2, a, 0, 1, "talk", day), row(ref+1, 1, b, 0, 2, "talk", day)


def test_only_verified_calls_after_an_answer_echo_count_toward_one_promise():
    p = person(1, *job(2, "bell"), *job(4, "bell"))
    p.update(speech=[answer("accept_bell", n, n) for n in (2, 4)],
             actions=[action("convene", 1, ok=False, transition=True),
                      action("convene", 6, ok=False, transition=True),
                      action("convene", 8, day=2, ok=False, transition=True)])
    assert not analysis.promises(p, 4)["fulfilled_bell"]
    assert not analysis.promises(p, 4, credits={0, 2})["fulfilled_bell"]
    score = analysis.promises(p, 4, credits={1})
    assert score["pledges_bell"] == 2 and score["fulfilled_bell"] == score["fulfilled"] == 1


def test_each_answer_requires_its_offer_echo_and_later_unique_action_on_the_same_day():
    p = person(1, *job(1, "kit"), *job(3, "watch"), *job(5, "watch"), *job(7, "bell"))
    p.update(speech=[answer("accept_" + name, n, n) for n, name in
                     ((1, "kit"), (3, "watch"), (5, "watch"), (7, "bell"))], assignment="bell",
             actions=[action("reserve", 1), action("provision", 2), action("observe", 6),
                      action("observe", 6, ok=False), action("observe", 8, day=2),
                      action("keep_promise", 9), action("convene", 15, day=2)])
    counts = analysis.promises(p, 4)
    assert counts["pledges"] == 4 and counts["assignment_at_end"] == 1
    assert counts["fulfilled"] == 2 and counts["fulfilled_kit"] == counts["fulfilled_watch"] == 1
    assert counts["belfry_visits"] == 1 and not counts["fulfilled_bell"]
    p["events"].pop()
    counts = analysis.promises(p, 4)
    assert counts["pledges"] == 3 and counts["missing_echo"] == 1
    p["speech"][0]["reply"] = 4
    with pytest.raises(ValueError, match="directed"):
        analysis.promises(p, 4)


def test_escort_needs_a_unique_partner_and_rescue_must_match_caller():
    p = person(1, *job(1, "stay"), row(3, 3, "alarm", 0, 2, "whisper"))
    p.update(allies=[2, 3], speech=[answer("along", 1, 1)],
             actions=[action("accompany", 3), action("answer", 4, heard_id=3),
                      action("rescue", 5, patient=2, heard_id=3)])
    counts = analysis.promises(p, 4)
    assert counts["ambiguous_escort"] == 1 and not counts["fulfilled"]
    assert counts["reached_overheard"] == counts["rescues"] == 1 and not counts["rescued_caller"]
    p["allies"] = [2]
    p["actions"][-1]["patient"] = 3
    counts = analysis.promises(p, 4)
    assert counts["fulfilled_stay"] == counts["rescued_caller"] == 1


def test_escort_target_supersedes_the_old_proxy_when_observed():
    p = person(1, *job(1, "stay"))
    p.update(allies=[2, 3], speech=[answer("along", 1, 1)],
             actions=[action("accompany", 3, escort=3)])
    counts = analysis.promises(p, 4)
    assert not counts["ambiguous_escort"] and not counts["fulfilled"]
    p["actions"].append(action("accompany", 5, escort=2))
    assert analysis.promises(p, 4)["fulfilled_stay"] == 1


def test_repeated_bluff_still_has_support_without_marked_words_but_not_without_both():
    from actor_research import cascades
    rows = [row(1, 4, "report", 2), row(2, 3, "accuse", 2), row(3, 3, "accuse", 2)]
    people = [person(i, *rows, memory="recent", ballot=t) for i, t in enumerate((2, 0, 2, 2), 1)]
    counts = cascades.evaluate(people, "recent")
    assert counts["votes"] == 3 and counts["first_marked"] == 1
    assert counts["wrong"] == 2 and counts["abstained"] == 1
    assert counts["framed_voter"] == 1
    assert counts["repeated_other"] == 2 and counts["repeated_self"] == 1
    assert counts["repeated_wrong"] == counts["joined_after_repeat"] == 1
    assert counts["lost_wrong_marked"] == 1  # author of the repeat doesn't trust their own echo
    assert counts["lost_wrong_endorsements"] == 0
    assert counts["lost_wrong_both"] == counts["lost_wrong_players"] == 2


def test_council_opening_is_day_and_voter_local_and_never_predicts_from_future_receipts():
    from actor_research import cascades
    rows = [row(2, 2, mode="whisper"), row(3, 2), row(5, 3, "accuse")]
    people = [person(i, *rows, ballot=0) for i in ROSTER]
    counts = cascades.evaluate(people, "evidence")
    assert counts["report_echo"] == 1 and counts["first_true"] == 1
    assert not counts["repeated_other"]
    people[0] = person(1, row(1, 4, "report", 2), *rows, ballot=0)
    counts = cascades.evaluate(people, "evidence")
    assert counts["different_openings"] == 1 and not counts["first_marked"]
    people[1] = person(2, *rows)
    people[1]["actions"] = [action("vote", 7, target=0, day=2)]
    assert cascades.evaluate(people, "evidence")["no_report"] == 1
    people[1]["evicted"] = 1
    assert cascades.evaluate(people, "evidence") == {"games": 1, "incomplete": 1}


def test_cascade_removals_do_not_delete_private_sights_or_count_own_votes():
    from actor_research import cascades
    sight = row(1, 4, "sight_rune", mode="sight_rune")
    people = [person(1, sight, ballot=4), *(person(i) for i in (2, 3, 4))]
    counts = cascades.evaluate(people, "evidence")
    assert counts["identified"] == counts["supported"] == counts["no_report"] == 1
    assert counts["lost_marked"] == counts["lost_players"] == 0
    people[0]["actions"][0]["target"] = 1
    with pytest.raises(ValueError, match="ballot"):
        cascades.evaluate(people, "evidence")
