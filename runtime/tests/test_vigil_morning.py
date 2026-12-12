from dataclasses import replace

import pytest

from actor_autonomy import Frame
from actor_research import morning
from actor_vigil.morning import ACTIONS, FirstJob, Opening


def start(**updates):
    facts = dict(phase="day", day=1, clock=.30, role="villager", works=0, need_field=True, orders=0,
                 free=5, coins=3, assignment="", opening=False, can_move=True, trade=1)
    facts["item.bandage"] = 0
    return Frame("guest", "watch", "day", 1, {**facts, **updates}, ("navigate",))


PROFILE = Opening(("order", "search", "provision", "order", "search", "provision"))


def test_opening_for_first_decision_only():
    ctl = FirstJob(PROFILE)
    assert ctl.select(start(), ACTIONS) == "search"
    assert ctl.select(start(), ACTIONS) is None
    other = FirstJob(PROFILE)
    other.record(None)
    assert other.select(start(), ACTIONS) is None
    assert PROFILE.select(start(), ACTIONS[::-1]) is None
    assert PROFILE.select(start(), ("order", "provision")) is None
    assert PROFILE.select(start(), ACTIONS + ("collect",)) is None
    assert PROFILE.select(start(trade=2), ACTIONS) == "provision"
    with pytest.raises(ValueError):
        Opening.fixed("vote")


@pytest.mark.parametrize("changes", [
    {"day": 2}, {"clock": .321}, {"phase": "night"}, {"role": "werewolf"}, {"role": "vampire"},
    {"free": 4}, {"coins": 2}, {"works": 1}, {"orders": 1}, {"item.bandage": 1}, {"trade": -1},
    {"opening": True}, {"assignment": "watch"}, {"can_move": False}, {"wounded": True},
    {"exchange_wait": True}, {"heard_request": True}, {"heard_danger": True}, {"patient": 2},
    {"danger": True}, {"busy": True}, {"bleeding": True}, {"awaiting_reply": True},
])
def test_never_preempt_other_duties_or_override_changed_start(changes):
    ctl = FirstJob(PROFILE)
    assert ctl.select(start(**changes), ACTIONS) is None
    assert ctl.select(start(), ACTIONS) is None


def observed():
    recorder = morning.Window(PROFILE)
    frame = start()
    recorder.controller.select(frame, ACTIONS)
    for i in range(451):
        state = {"item.bandage": int(40 <= i < 180 or i >= 300)}
        frame = replace(start(clock=.3 + i / 1800, works=2 if i > 80 else 1,
                              need_field=i < 100, **state), sequence=i + 1)
        recorder.observe(frame, None)
        recorder.observe(frame, None)
    recorder.observe(start(day=2), None)
    return recorder.export()


def test_integrate_after_observation_and_count_unassigned_villagers():
    row = observed()
    assert morning.score(row, PROFILE) == dict(kit=290, work=350, ready=230)
    guest = dict(morning=row, summary={"role": "villager"}, actions=[{"goal": "search"}],
                 learn={"transitions": [dict(legal=ACTIONS, action="search")], "decisions": [{"source": "local"}]})
    early = dict(morning=dict(row, chosen=None), summary=guest["summary"])
    marked = dict(morning=dict(row, role="vampire", chosen=None), summary={"role": "vampire"})
    assert morning.counts([guest, early, marked], PROFILE) == dict(
        morning_eligible=1, morning_seats=2, morning_kit=580, morning_work=700, morning_ready=460)
    guest["actions"][0]["goal"] = "order"
    with pytest.raises(ValueError, match="executed"):
        morning.counts([guest], PROFILE)


def test_incomplete_clock_gap_and_changed_owner_are_not_scored():
    monitor = morning.Window(PROFILE)
    monitor.observe(start(), None)
    with pytest.raises(ValueError):
        monitor.export()
    with pytest.raises(ValueError):
        monitor.observe(replace(start(), owner="another"), None)
    with pytest.raises(ValueError):
        monitor.observe(replace(start(), sequence=2, status="truncated"), None)
    row = observed()
    for samples in (row["samples"][:-1], row["samples"][::15], row["samples"][11:],
                    [[0, 3], *row["samples"][1:]], [[0, 0], [1, True], [450, 1]]):
        with pytest.raises(ValueError):
            morning.score(dict(row, samples=samples), PROFILE)
    with pytest.raises(ValueError):
        morning.score(row, Opening.fixed("provision"))
