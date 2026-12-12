from collections import Counter
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_choices as audit


def speaker(source="q", change="silence"):
    labels = audit.counsel.SITUATIONS["ask"].actions
    assert labels[0] == "ask"
    policy = Counter()
    def decide(*args):
        policy[source] += 1
        return change
    player = dict(advice=[dict(key="ask", revision=1, labels=list(labels), default="ask", action=change)],
                  sources={source: 1}, speech=[dict(revision=1, options=list(labels), choice=change or "ask",
                     status="withheld" if change == "silence" else "succeeded",
                     source="policy" if change else "rules")])
    return (audit.counsel.Counsel(decide), policy), player


def test_matching_default_fallback_and_deliberate_silence_are_distinct():
    stable = audit.checked_seat(*speaker(), ["ask"])["q_stable"]
    assert stable["decisions"] == stable["changed"] == stable["changed_to_silence"] == 1
    assert stable["changed_sent"] == 0
    same = audit.checked_seat(*speaker(change="ask"), [])["q_sensitive"]
    assert same["decisions"] == 1 and same["changed"] == 0
    fallback = audit.checked_seat(*speaker("rules", None), ["ask"])
    assert list(fallback) == ["rules"]


@pytest.mark.parametrize("change", [
    lambda x: x["advice"][0].update(action="ask"),
    lambda x: x["sources"].update(q=2),
    lambda x: x["speech"][0].update(source="rules"),
    lambda x: x["speech"][0].update(status="succeeded"),
    lambda x: x["speech"].clear(),
    lambda x: x["advice"].append(x["advice"][0]),
])
def test_reject_wrong_policy_application_or_source(change):
    seat, player = speaker()
    change(player)
    with pytest.raises(ValueError):
        audit.checked_seat(seat, player, [])


def test_recommendation_to_abstain_does_not_count_as_a_confirmed_vote_without_receipt():
    row = dict(key="vote_one", labels=list(audit.counsel.SITUATIONS["vote_one"].actions),
               default="speaker", action="abstain", revision=10)
    def apply(actions):
        seat, _ = speaker(change="abstain")
        return audit.checked_seat(seat, dict(sources={"q": 1}, advice=[row], actions=actions), [])["q_sensitive"]
    assert apply([])["vote_receipts"] == 0
    assert apply([dict(goal="vote", revision=10, target=0, ok=True)])["changed_vote_receipts"] == 1
    with pytest.raises(ValueError):
        apply([dict(goal="vote", revision=10, target=1, ok=True)])
