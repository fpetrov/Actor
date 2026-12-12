"""Historical movements after a confirmed offer to stay together."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_partners as pairs


def owner():
    return dict(ref=2, summary=dict(role="villager"),
                actions=[dict(goal="accompany", revision=2, escort=1, day=1, ok=True),
                         dict(goal="approach", revision=4, day=1, ok=False),
                         dict(goal="accompany", revision=5, escort=3, day=1, ok=True)],
                events=[dict(number=1, revision=1, day=1, source=1, target=2, echo=False, intent="stay"),
                        dict(number=3, revision=3, day=1, source=2, target=1, echo=True, intent="along", voice="talk")],
                speech=[dict(choice="along", day=1, status="succeeded", voice="talk", phase="night",
                             revision=2, reply=1, target=1)])


def test_reach_is_not_a_substitute_for_acceptance_or_following_the_right_person():
    p = owner()
    other = dict(ref=1, summary=dict(role="villager"), actions=[], events=[], speech=[])
    row = pairs.measure([p, other])
    assert row == dict(agreements=1, villager=1, to_villager=1, night=1, any_walk=2, arrived=2,
                       next_approach=1, after=1)
    p["actions"][-1]["escort"] = 1
    assert pairs.participant(p)["kept"] == 1
    p["actions"][-1]["day"] = 2
    assert not pairs.participant(p)["after"]
    p["speech"][0]["status"] = "withheld"
    assert not pairs.participant(p)["agreements"]


@pytest.mark.parametrize("change", ("no_echo", "wrong_person", "early", "repeated", "reordered", "int"))
def test_source_and_order_are_required(change):
    p = owner()
    if change == "no_echo":
        p["events"].pop()
    if change == "wrong_person":
        p["events"][0]["source"] = 3
    if change == "early":
        p["events"][1]["revision"] = 1
    if change == "repeated":
        p["speech"] *= 2
    if change == "reordered":
        p["actions"].reverse()
    if change == "int":
        p["actions"][1]["ok"] = 1
    with pytest.raises(ValueError):
        pairs.participant(p)


def test_public_view_reconciles_both_evaluations():
    records = {"model": {"123": dict(pairs.participant(owner()))}}
    ref = {"model": {"123": dict(pledges_stay=1)}}
    scores = {"model": dict(goals=dict(accompany=2))}
    del records["model"]["123"]["kept"]
    assert pairs.totals(records, ref, scores)["arrived"] == 2
    for extra in (dict(next_other=1), dict(after=2), dict(any_walk=1), dict(agreements=2),
                  dict(villager=True), dict(kept=1), dict(arrived=1), dict(target=3)):
        broken = {**records["model"]["123"], **extra}
        with pytest.raises(ValueError):
            pairs.totals({"model": {"123": broken}}, ref, scores)
    with pytest.raises(ValueError):
        pairs.totals(records, {"model": {}}, scores)
    with pytest.raises(ValueError):
        pairs.totals({}, ref, scores)
