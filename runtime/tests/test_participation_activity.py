"""Account once for elapsed time. Preserve the distinction between missing and zero."""
from types import SimpleNamespace

import pytest

from actor_runtime.telemetry import participation_activity


def closed():
    return dict(
        elapsed=13.,
        pauses=dict(waiting=1., suspended=2., restart=.25, unknown_secret=7),
        episodes=[dict(
            skills=[{"skill_id": "look", "duration_seconds": 2., "output": {"who": "private"}},
                    {"skill_id": "act", "duration_seconds": 4., "status": "cancelled"}],
            decisions=[{"duration_seconds": 1.}, {"duration_seconds": 3., "decision_reason": "plan_continuation"}],
            result={"duration_seconds": 8.})],
        definitions={"look": SimpleNamespace(owned_command_capabilities=()),
                     "act": SimpleNamespace(owned_command_capabilities=("hidden",))},
        reactions=2.)


def test_account_for_success_and_interruption_without_duplicating_parallel_time():
    actual = participation_activity(**closed())
    assert actual == {"wall_seconds": dict(waiting=1., suspended=2., restart=.25, command=4.,
                                           read_only=2., decision=1., episode_other=1., between=1.75),
                      "parallel_seconds": dict(continuation=3., reaction=2.)}
    assert sum(actual["wall_seconds"].values()) == 13.


@pytest.mark.parametrize("bad", [-1, True, float("inf"), float("nan"), "10", None, 20])
def test_impossible_intervals_are_explicitly_unavailable(bad):
    data = closed()
    data["episodes"][0]["skills"][0]["duration_seconds"] = bad
    assert participation_activity(**data) is None


def test_never_invent_a_role_for_a_masked_or_uninstalled_skill():
    data = closed()
    del data["definitions"]["act"]
    assert participation_activity(**data) is None
    data["episodes"] = []
    assert participation_activity(**data)["wall_seconds"]["between"] == 9.75
