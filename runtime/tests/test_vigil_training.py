from dataclasses import replace
import json

import pytest

from actor_autonomy import Frame, Result
from actor_autonomy.director import Decision
from actor_vigil.training import Tape, Tactics, records, restore, state_key


def frame(seq, **kwargs):
    facts = dict(role="villager", phase="day", danger=False, patient=0, bleeding=False,
                 coins=3, need_field=False, works=0, orders=0, runes=0, night_form=False,
                 notice="private words", x=987654, person=901337)
    facts["item.bandage"] = 0
    return Frame("owner-57", "private-round", "day", seq, {**facts, **kwargs}, ("vigil.craft",))


def decision(before, after, pick="craft", *, succeeded=True):
    result = Result(1, pick, "succeeded" if succeeded else "failed", "completed", 1,
                    int(succeeded), 0, 0, 0, 1., 0., 1., 0.)
    return Decision(before, ("order", "craft"), pick, "local", result, after)


def test_time_until_next_decision_and_official_credit_follow_the_owner():
    ticks = iter((12., 15., 19.))
    a, b, c = frame(1), frame(2, coins=5), frame(3, orders=1, works=1)
    tape = Tape(a, clock=lambda: next(ticks))
    tape(decision(a, b))
    tape(decision(b, c, "order"))
    rows, labels = tape.close(replace(c, sequence=9, status="terminated", legal=(), outcome="monster"))
    assert [s.ticks for s in rows] == [30, 50]
    assert [s.progress for s in rows] == [.3, .65] and rows[-1].outcome == -1
    data = json.dumps(records(rows, labels))
    assert not any(s in data for s in ("owner-57", "private-round", "987654", "901337", "private words"))
    assert restore(json.loads(data)) == (rows, labels)
    with pytest.raises(ValueError):
        tape.close(c)
    bad = json.loads(data)
    bad["transitions"][0]["next_key"] = "other"
    with pytest.raises(ValueError):
        restore(bad)


def test_truncation_and_failed_action_are_not_losses_or_achievements():
    start = frame(0, role="vampire")
    tape = Tape(start)
    after = frame(1, role="vampire", coins=5)
    tape(decision(start, after, succeeded=False))
    rows, labels = tape.close(after)
    assert len(rows) == 1 and rows[0].status == "truncated"
    assert rows[0].outcome is None and rows[0].progress == 0 and not tape.effects
    policy = Tactics().fit([(rows, labels)])
    assert not policy.values.updates and policy.values.skipped == 1
    assert policy.selector("q")(start, ("order", "craft")) is None


def test_never_merge_episodes_or_change_teams():
    a = frame(1)
    for end in (replace(a, owner="other"), replace(a, episode="previous"), frame(0), frame(2, role="vampire")):
        with pytest.raises(ValueError):
            Tape(a)(decision(a, end))


def test_clone_disagreement_and_unsupported_actions_stay_separate():
    data = []
    state = frame(0)
    for pick in ["order"] * 2 + ["craft"] * 4:
        tape = Tape(state)
        tape(decision(state, frame(1), pick))
        final = replace(frame(2), status="terminated", outcome="village" if pick == "order" else "monster", legal=())
        data.append(tape.close(final))
    policy = Tactics.load(json.loads(json.dumps(Tactics().fit(data).export())))
    assert policy.selector("clone")(state, ("order", "craft")) == "craft"
    assert policy.selector("hybrid")(state, ("order", "craft")) == "order"
    assert policy.selector("q")(state, ("order", "rescue")) is None
    assert policy.selector("rules")(state, ("order", "craft")) is None
    assert policy.selector("hybrid")(state, ("rescue", "vote")) is None
    assert state_key(state) != state_key(frame(1, heard_danger=True))
    assert state_key(state) != state_key(frame(1, heard_request=True))
    policy.online(data[0][0])
    assert policy.values.updates == 73
