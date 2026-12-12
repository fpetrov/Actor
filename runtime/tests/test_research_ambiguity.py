"""Paired observational equivalence with no cross-account inputs to a prediction."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from actor_research import ambiguity as testbed
from test_research_intentions import party


def account():
    return testbed.capture(party(), "evidence")


def test_all_agree_but_a_speaker_changes_their_mind():
    left = account()
    right = deepcopy(left)
    right.votes[4] = 0
    row = testbed.compare(left, right)
    assert testbed.validate(row) == {"civilian.peer.same": 9, "marked.peer.to_abstention": 3}
    assert testbed.compare(right, left)["marked.peer.from_abstention"] == 3
    right.votes[4] = 2
    assert testbed.compare(left, right)["marked.peer.other_name"] == 3


def test_seeing_a_different_event_splits_only_the_diagnostic_level_for_others():
    a = account()
    b = deepcopy(a)
    b.messages[4].append(dict(day=1, phase="day", voice="sight_rune", source=2, target=0,
                              intent="sight_rune", subject=2))
    assert testbed.compare(a, b) == {
        "marked.owner.same": 3, "civilian.common.same": 3, "civilian.peer.same": 6}
    b.messages[4][1].update(phase="voting")
    b.messages[4][0].update(revision=700, risk_before=.4, number=1, player_name="Private")
    assert all(".peer." in k for k in testbed.compare(a, b))


def test_a_whisper_overheard_is_shared_only_with_the_parties_and_has_no_private_fields():
    e = dict(phase="day", day=1, voice="whisper", source=3, target=1, intent="help",
             subject=0, words="Private", echo=False, status="heard")
    heard = testbed.project([e])
    assert heard and heard == testbed.project([e], 3) == testbed.project([e], 1)
    assert "Private" not in str(heard)
    assert not testbed.project([e], 2)
    assert not testbed.project([dict(e, day=2)])


def test_repeated_evidence_dropouts_and_seat_mismatch():
    a = account()
    b = deepcopy(a)
    b.messages[1] *= 2
    assert testbed.compare(a, b)["marked.estimate.same"] == 1
    b.votes.pop(4)
    assert testbed.validate(testbed.compare(a, b)).total() == 6
    b.seats = b.seats[::-1]
    with pytest.raises(ValueError):
        testbed.compare(a, b)


@pytest.mark.parametrize("row", [
    {"marked.peer.same": 2}, {"marked.estimate.same": 3}, {"civilian.common.same": 12},
    {"civilian.peer.same": 8, "civilian.peer.other_name": 1, "marked.owner.same": 3},
    {"civilian.common.same": True}, {"owner": 2}, {"name": "sensitive"}, [],
])
def test_only_whole_directed_pair_counts_are_published(row):
    with pytest.raises(ValueError):
        testbed.validate(row)


def test_directions_do_not_inflate_the_error_bound_or_the_number_of_starts():
    plan = SimpleNamespace(seats=4, seeds=[1, 2])
    games = {k: {s: account() for s in plan.seeds} for k in ("rules", "speech", "ballot", "both")}
    for k in ("ballot", "both"):
        games[k][1].votes[4] = 0
    blocks = testbed.extract("transfer", plan, games)
    out = testbed.aggregate("transfer", plan, blocks)
    primary = out["ballot"]
    assert primary["all"]["possible"] == 48
    assert primary["all"]["levels"]["owner"] == dict(matched=48, different=6, starts=1,
        unavoidable_fraction=.0625, to_abstention=6, from_abstention=0, other_name=0)
    assert primary["marked"]["levels"]["common"]["unavoidable_fraction"] == .25
    assert out["speech"]["all"]["levels"]["common"]["unavoidable_fraction"] == 0
    blocks["rules-ballot"].pop("1")
    with pytest.raises(ValueError):
        testbed.aggregate("transfer", plan, blocks)
