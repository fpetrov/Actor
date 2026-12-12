"""Post-match team returns, channel masks and independent support."""
import pytest

from actor_vigil.counsel import SITUATIONS
from actor_vigil.social_learning import Returns, policy, teach, trajectory


def player(act="ask", result="village", target=2):
    vote = {2: "accused", 3: "speaker", 0: "abstain"}[target]
    return dict(ref=1, summary=dict(result=result, role="villager"),
        advice=[dict(revision=4, key="ask", labels=["ask", "silence"], action=act, default="ask"),
                dict(revision=9, key="vote_one", labels=["abstain", "accused", "speaker"],
                     action=vote, default="abstain")],
        speech=[dict(revision=4, choice=act, status="withheld" if act == "silence" else "succeeded")],
        actions=[dict(goal="vote", revision=9, ok=True, target=target)])


def test_utterance_cannot_forge_its_own_reward():
    p = player()
    s, v = trajectory(p, 2)
    assert s.progress == 0 and s.outcome is None and s.next_key == "vote_one"
    assert v.progress == .25 and v.outcome == 1.
    p["summary"]["result"] = "monster"
    p["actions"][0]["target"] = 3
    assert trajectory(p, 2)[1].outcome == -1
    assert trajectory(p, 2)[1].progress == -.25
    p["actions"][0]["ok"] = False
    assert trajectory(p, 2)[1].progress == 0.
    p["summary"]["result"] = None
    with pytest.raises(ValueError, match="incomplete"):
        trajectory(p, 2)


def test_refuse_out_of_order_and_mismatched_authority_data():
    p = player()
    p["advice"][0]["revision"] = p["advice"][1]["revision"] = 4
    with pytest.raises(ValueError, match="reordered"):
        trajectory(p, 2)
    p = player()
    p["speech"][0]["choice"] = "silence"
    with pytest.raises(ValueError, match="differs"):
        trajectory(p, 2)
    p = player()
    p["advice"][0]["labels"].append("attack")
    with pytest.raises(ValueError, match="Invalid"):
        trajectory(p, 2)


def test_training_support_requires_distinct_games_and_two_competing_actions():
    win, loss = trajectory(player(), 2), trajectory(player("silence", "monster", 3), 2)
    allowed = SITUATIONS["vote_one"].actions
    obj = Returns().fit([[win, win, loss, loss]])
    assert obj.model.scores("vote_one", allowed) == {}
    obj.fit([[win, win, loss], [win]])
    assert obj.choose("vote_one", allowed) is None
    obj.fit([[win, win, loss], [win, loss]])
    assert obj.choose("vote_one", allowed) == "accused"
    data = obj.export()
    assert Returns.restore(data).export() == data
    corrupt = obj.export()
    corrupt["support"][0][-1] = 1
    with pytest.raises(ValueError, match="Unsupported"):
        Returns.restore(corrupt)


def test_unsupported_q_backs_off_to_demonstration_then_rules():
    table = {"teacher": {k: s.actions[-1] for k, s in SITUATIONS.items()}}
    labels = ("ask", "silence")
    assert teach(table).choose("ask", labels) == "silence"
    advisor, counts = policy("hybrid", teachers=table, model=Returns())
    assert advisor.select("ask", labels, "ask", 11) == "silence"
    assert counts["ensemble"] == 1 and not counts["q"]
    assert advisor.select("ask", ("ask", "invite_kit"), "ask", 12) is None
    assert len(advisor.decisions) == 1
    for mode in ["q", "q_ballot", "q_speech", "hybrid", "ensemble", "unknown"]:
        with pytest.raises(ValueError):
            policy(mode)


@pytest.mark.parametrize("mode", ["q_speech", "q_ballot"])
def test_scoped_q_never_consults_a_model_outside_its_task(mode):
    class Reject:
        def choose(self, key, labels):
            assert key.startswith("vote_") == (mode == "q_ballot")
            return labels[-1]

    advisor, counts = policy(mode, model=Reject())
    for i, (key, spec) in enumerate(SITUATIONS.items(), 1):
        vote = spec.actions[-1] == "abstain"
        assert vote == key.startswith("vote_")
        answer = advisor.select(key, spec.actions, spec.actions[0], i)
        if vote == (mode == "q_ballot"):
            assert answer == ("abstain" if vote else "silence")
        else:
            assert answer is None
        assert advisor.decisions[-1]["action"] == answer
    assert counts["q"] and counts["outside_scope"] and sum(counts.values()) == len(SITUATIONS)


def test_seeded_exploration_is_private_and_reproducible():
    def calls(i):
        c, sources = policy("explore", stream=i)
        for j in range(40):
            c.select("ask", ("ask", "silence"), "ask", j+1)
        assert sum(sources.values()) == 40
        return c.decisions
    assert calls(60) == calls(60) != calls(61)
