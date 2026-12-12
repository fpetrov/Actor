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
