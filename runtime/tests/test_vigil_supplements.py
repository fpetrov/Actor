"""Use real personal ledgers and public first-council totals with a forced white-stone tie."""
from dataclasses import asdict

import pytest

from actor_research import supplements, verdict
from actor_vigil import social
from test_vigil_social import said, scene, update
from test_vigil_testimony import profile


def journal(mode, monster=2):
    cfg = profile()
    actors = []
    # Two ordinary residents (5 and 6) abstain. The marker remains
    # private until the scorer joins the four histories below.
    for owner in (1, 2, 3, 4):
        selector = cfg.witness_selector(apply=mode == "guarded")
        p = social.Perspective(select=selector)
        lines = [(2, "report", 3), (4, "accuse", 2), (4, "accuse", 3), (2, "deny", 0), (3, "deny", 0)]
        rows = [said(*line, mode="council") for line in lines]
        if owner not in (monster, 1):
            rows.insert(0, said(monster, "", mode="sight_rune"))
        role = "vampire" if owner == monster else "villager"
        result = update(p, scene(*rows, me=owner, role=role, phase="voting"))
        vote = dict(goal="vote", day=1, phase="voting", ok=True, revision=1, target=result.facts["vote_ref"])
        if selector.recent:
            vote["supplement"] = asdict(selector.recent[1])
        actors.append(dict(ref=owner, events=list(p.book.events), actions=[vote], speech=[],
                           summary=dict(role=role), witness=dict(profile=cfg.encode().decode(), mode=mode)))
    choices = [p["actions"][0]["target"] for p in actors] + [0, 0]
    tally = [choices.count(x) for x in range(7)]
    best = verdict.leaders(tally)
    for p, vote in zip(actors, choices[:4], strict=True):
        p["verdict"] = dict(ending="expelled" if best else "fallen", works=1, day=1, informal=False,
                            ballot=dict(self_ref=p["ref"], own=vote, votes=tally[1:], seats=list(range(1, 7)),
                                        expelled=best[0] if best else 0, tied=len(best) > 1))
        p["summary"]["result"] = "village" if best else "monster"
    return actors


@pytest.mark.parametrize("mode", ["shadow", "guarded"])
def test_single_observation_can_change_whether_white_stones_block_the_marked_candidate(mode):
    rows = journal(mode)
    official = verdict.counts(rows, 2)
    c = supplements.counts(rows, 2)
    assert set(c) == set(supplements.COUNTS)
    assert c["witness_supported"] == c["witness_eligible"] == c["witness_proposed_correct"] == 1
    assert c["witness_gained"] == int(mode == "shadow") == official["no_exile"]
    assert c["witness_lost"] == int(mode == "guarded") == official["correct_exile"]
    assert c["witness_applied_correct"] == c["witness_applied"] == int(mode == "guarded")
    assert c["witness_applied_wrong"] == c["witness_missing"] == 0
    assert official["controlled_correct"] == 2 + int(mode == "guarded")


def test_false_suggestion_counts_even_when_every_other_player_is_right():
    rows = journal("guarded", monster=3)
    result = verdict.counts(rows, 3)
    c = supplements.counts(rows, 3)
    assert result["controlled_mistakes"] == c["witness_applied_wrong"] == 1
    assert c["witness_proposed_correct"] == c["witness_applied_correct"] == 0


def test_no_intervention_credit_before_receipt_and_no_substitute_for_a_missing_vote():
    rows = journal("guarded")
    rows[0]["actions"][0]["ok"] = False
    c = supplements.counts(rows, 2)
    assert c["witness_unconfirmed"] == c["witness_attempts"] == c["witness_missing"] == 1
    assert c["witness_applied"] == c["witness_eligible"] == c["witness_lost"] == 0
    for p in rows:
        p["actions"].clear()
        p["verdict"].update(ballot=None, ending="fallen")
    c = supplements.counts(rows, 2)
    assert c["witness_missing"] == 3 and sum(c.values()) == 3


@pytest.mark.parametrize("tamper", [
    lambda p: p[0]["actions"][0].update(target=0),
    lambda p: p[0]["actions"][0]["supplement"].update(table=3),
    lambda p: p[0]["actions"][0].pop("supplement"),
    lambda p: p[0]["actions"][0].update(day=2),
    lambda p: p[0]["actions"][0].update(phase="discussion"),
    lambda p: p[0]["events"].pop(0),
    lambda p: p[0]["events"][0].update(source=4),
    lambda p: p[0]["events"][0].update(revision=2),
    lambda p: p[1]["actions"][0].update(target=4),
    lambda p: p[2]["actions"][0].update(target=1),
    lambda p: p[3]["witness"].update(mode="shadow"),
    lambda p: p[3].pop("witness"),
    lambda p: p[3]["witness"].update(profile="{}"),
    lambda p: p[3].pop("verdict"),
])
def test_ballot_audit_rejects_forged_recommendations_and_wrong_scope(tamper):
    rows = journal("guarded")
    tamper(rows)
    with pytest.raises(ValueError):
        supplements.counts(rows, 2)


def test_supplement_only_uses_receipts_prior_to_the_vote():
    rows = journal("shadow")
    later = {**rows[0]["events"][-1], "revision": 5, "number": 6, "intent": "accuse"}
    rows[0]["events"].append(later)
    assert supplements.counts(rows, 2)["witness_proposed_correct"] == 1
    supplements.check_assignment(rows, "shadow", profile().sha256)
    for mode, digest in [(None, None), ("guarded", profile().sha256), ("shadow", "a" * 64)]:
        with pytest.raises(ValueError):
            supplements.check_assignment(rows, mode, digest)
