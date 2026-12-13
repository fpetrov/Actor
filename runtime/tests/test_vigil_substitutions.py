"""Before voting, own inputs only. Afterwards, keep every other slip fixed."""
from copy import deepcopy
from itertools import product
from random import Random

import pytest

from actor_research import perspectives, substitutions as study, verdict
from actor_vigil import social_memory as memory, dialogue

ROSTER = (1, 2, 3, 4)
SEATS = (6, 2, 1, 5, 4, 3)


class Advice:
    def __init__(self, expected, reply):
        self.expected, self.reply = expected, reply

    def choose(self, key, labels):
        assert self.expected == key
        return self.reply


def person(owner, *messages):
    role = "vampire" if owner == 4 else "villager"
    book = perspectives.replay_ledger(owner, ROSTER, [], "evidence", role=role)
    for i, (speaker, intent, subject) in enumerate(messages, 1):
        voice = intent if intent.startswith("sight_") else "council"
        book._record(memory.Receipt(i, 1, i, voice, speaker, 0, dialogue.Statement(intent, subject)))
        book.events[-1].update(revision=i, phase="discussion")
    return dict(ref=owner, summary=dict(role=role, result="monster"), events=list(book.events), evicted=0,
                estimates=dict(book.estimates), suspect=book.suspect(), speech=[],
                actions=[dict(goal="vote", day=1, phase="voting", revision=2, ok=True, target=0)])


def test_only_owner_receipts_through_decision_even_if_final_suspicion_is_different():
    p = person(1, (3, "ask", 0), (2, "report", 4), (4, "sight_rune", 4))
    p["events"][1]["phase"] = "voting"
    p["events"][2]["phase"] = "night"
    p["actions"][0]["target"] = 3
    assert p["suspect"] == 4
    model = Advice("vote_one", "accused")
    assert study.predict(p, ROSTER, SEATS, "evidence", model) == study.Choice(0, 4)
    # The verified terminal projection is intentionally not used for selection.
    p.update(suspect=2, estimates={}, verdict={"expelled": 2})
    assert study.predict(p, ROSTER, SEATS, "evidence", model) == study.Choice(0, 4)
    assert study.predict(p, ROSTER, SEATS, "evidence", Advice("vote_one", None)) == study.Choice(0, 0)
    p["actions"][0]["revision"] = 3
    with pytest.raises(ValueError, match="causal"):
        study.predict(p, ROSTER, SEATS, "evidence", model)


def test_same_legal_choices_as_live_policy_including_residents_and_latest_bluff():
    for actor, expected, model in (
        (person(3, (6, "report", 4)), (4, 4), Advice("vote_local", "accused")),
        (person(4, (4, "report", 1), (4, "accuse", 3)), (3, 0), Advice("vote_bluff", "abstain")),
        (person(1, (4, "sight_rune", 4)), (4, 4), Advice(None, None)),
        (person(2, (2, "accuse", 4)), (0, 0), Advice(None, None)),
        (person(2, (1, "report", 4)), (0, 0), Advice("vote_one", "invalid")),
    ):
        pair = study.predict(actor, ROSTER, SEATS, "evidence", model)
        assert pair == study.Choice(*expected)


def silent_room():
    people = [person(ref) for ref in ROSTER]
    for p in people:
        p["verdict"] = dict(informal=False, ending="fallen", day=1, works=1,
                            ballot=dict(seats=list(SEATS), votes=[0] * 6, self_ref=p["ref"],
                                        own=0, expelled=0, tied=False))
    return people


def evaluate(people):
    return study.evaluate(people, "evidence", Advice(None, None))


def test_separate_missing_unconfirmed_and_white_slips():
    people = silent_room()
    full = evaluate(people)
    assert full["base_abstained"] == 3 and all(full[k] == "no_exile" for k in study.ORDERS)
    for p in people[:2]:
        p["actions"][0]["ok"] = False
    assert evaluate(people) == dict(missing=0, unconfirmed=2)
    for p in people:
        p["actions"] = []
        p["verdict"]["ballot"] = None
    assert evaluate(people) == dict(missing=1, unconfirmed=0)


@pytest.mark.parametrize("edit", [
    lambda p: p.update(evicted=1),
    lambda p: p["actions"].append(p["actions"][0]),
    lambda p: p["actions"][0].update(target=4),
    lambda p: p["verdict"]["ballot"].update(self_ref=3),
    lambda p: p.update(suspect=3),
    lambda p: p["summary"].update(role="werewolf"),
    lambda p: p["actions"][0].update(phase="day"),
])
def test_reject_damaged_or_ambiguous_inputs(edit):
    people = silent_room()
    edit(people[0])
    with pytest.raises(ValueError):
        evaluate(people)


def test_default_must_reproduce_both_the_confirmed_action_and_the_official_vote():
    people = silent_room()
    for p in people:
        p["verdict"]["ballot"]["votes"][4] = 1
    people[0]["actions"][0].update(target=4)
    people[0]["verdict"]["ballot"].update(own=4)
    with pytest.raises(ValueError, match="Default"):
        evaluate(people)


def leader(slips, seats):
    results = {r: slips.count(r) for r in seats}
    top = max(results.values())
    if top <= slips.count(0):
        return "no_exile"
    winners = {r for r in results if results[r] == top}
    return ("sole_" if len(winners) == 1 else "shared_") + ("marked" if 4 in winners else "innocent")


def example(old, new, seats=ROSTER):
    remaining = old[4:]
    eligible = [r for r in seats if old.count(r) == max(old.count(s) for s in set(old))
                and old.count(r) > old.count(0)]
    expelled = eligible[-1] if eligible else 0
    ballot = verdict.Ballot(seats=list(seats), votes=[old.count(s) for s in seats],
                            self_ref=1, own=old[0], expelled=expelled, tied=len(eligible) > 1)
    cell = dict(verdicts=1, unverified_choices=0, controlled_correct=old[:3].count(4),
                controlled_abstain=old[:3].count(0), controlled_mistakes=sum(v not in (0, 4) for v in old[:3]),
                winner_ties=int(ballot.tied), no_exile=int(expelled == 0), correct_exile=int(expelled == 4),
                innocent_exile=int(expelled not in (0, 4)), council_size=len(seats),
                resident_correct=remaining.count(4), resident_abstain=remaining.count(0))
    choices = {r: study.Choice(old[r-1], new[r-1]) for r in ROSTER}
    row = study.recount(ballot, choices, 4)
    study.validate(row, cell)
    return row, cell


def test_every_original_ballot_with_two_residents_and_permuted_seats():
    rng = Random(842)
    seen = set()
    possibilities = [(0, *(v for v in SEATS if v != i)) for i in sorted(SEATS)]
    # All 6**4 controlled votes, two independently chosen resident votes,
    # and the same residents in all four potential tallies.
    for start in product(*possibilities[:4]):
        old = start + tuple(rng.choice(p) for p in possibilities[4:])
        new = tuple(rng.choice(p) for p in possibilities[:3]) + (0,)
        row, _ = example(old, new, SEATS)
        for order, civilians, marked in zip(study.ORDERS, (old, new, old, new), (old, old, new, new), strict=True):
            expected = leader((*civilians[:3], marked[3], *old[4:]), SEATS)
            assert row[order] == expected
            seen.add(expected)
    assert seen == set(study.LEADS)


def test_abstention_by_marked_voter_can_remove_a_sole_lead():
    row, _ = example((4, 4, 0, 1), (4, 4, 0, 0))
    assert row["original"] == row["civilians"] == "sole_marked"
    assert row["marked"] == row["both"] == "no_exile"


def test_two_factors_per_start_unavailable_games_and_repeat_excluded():
    row, cell = example((4, 0, 0, 1), (4, 4, 0, 0))
    absent = {"missing": 1, "unconfirmed": 0}
    unplayed = dict(verdicts=0, unverified_choices=0)
    blocks = {k: {"1": row, "2": absent} for k in (*study.ARMS, "repeat")}
    cells = {k: {"1": cell, "2": unplayed} for k in blocks}
    blocks["repeat"]["2"], cells["repeat"]["2"] = row, cell
    report = study.aggregate([1, 2], blocks, cells)
    assert report["main"]["rooms"] == 8 and report["main"]["missing"] == 4
    assert report["arms"]["repeat"]["recounted"] == 2
    p = report["primary"]
    assert p["civilians"]["delta"] == .25 and p["marked"]["delta"] == -.25
    assert p["interaction"]["delta"] == -.5 and p["interaction"]["leave_one_out"] == [-1., 0.]
    del blocks["repeat"]["2"]
    with pytest.raises(ValueError):
        study.aggregate([1, 2], blocks, cells)


@pytest.mark.parametrize("edit", [
    dict(text="private"), dict(base_correct=True), dict(base_abstained=1),
    dict(changed_civilians=0), dict(changed_marked=0), dict(marked="arbitrary"),
    dict(original="sole_marked"), dict(civilians="shared_marked"), dict(both="sole_marked"),
    dict(new_marked_abstain=2),
])
def test_public_replay_rejects_impossible_and_extra_fields(edit):
    row, cell = example((4, 0, 0, 1), (4, 4, 0, 0))
    changed = deepcopy(row)
    changed.update(edit)
    with pytest.raises(ValueError):
        study.validate(changed, cell)
