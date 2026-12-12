from dataclasses import replace

import pytest

from actor_autonomy import Frame
from actor_autonomy.director import Pause
from actor_research import field_choices as field, stats
from actor_vigil.actions import Action


def observation(allowed=(), **changes):
    x = {"phase": "day", "role": "villager", "runes": 0, "night_form": False, "cooling": False,
         "visible": 0, "item.bandage": 0, **{"can." + k: k in allowed for k in field.DIRECT}, **changes}
    return Frame("guest", "episode", "generation", 2, x, ("vigil.interact",))


def report(observer, duration=4., role="villager", count=2):
    rest = dict(cause="no_goal", purpose="watch", wake="timer", count=count, seconds=duration)
    return dict(field_choices=stats.rounded(observer.export()), summary=dict(
        seconds=9., waiting_s=duration, role=role, waits={"watch": duration}, pause_causes={"no_goal": duration},
        rests=[rest]))


def test_union_counts_simultaneous_affordances_once_and_only_for_an_empty_field_agenda():
    actor = field.Observer()
    x = observation(("pickup", "salvage", "rescue"), **{"can.say": True, "x": 641.})
    p = Pause(x, "watch", "no_goal", "timer", 3.)
    actor(p)
    actor(replace(p, cause="retired"))
    actor(replace(p, purpose="ceremony"))
    actor(replace(p, seconds=1., before=observation(phase="night")))
    sample = report(actor)
    c = field.measure(sample)
    assert c["field_any_seconds"] == 4 and c["field_any_with_choice"] == 3
    assert c["field_civilian_day_pickup"] == c["field_civilian_day_salvage"] == 3
    assert c["field_civilian_day_rescue"] == c["field_civilian_night_pickup"] == 0
    assert "641" not in str(sample) and "guest" not in str(sample)
    sample["field_choices"]["stages"]["day"]["salvage"] = 0.
    assert actor.export()["stages"]["day"]["salvage"] == 3.


def test_no_cross_episode_accumulation_including_ignored_intervals():
    o = field.Observer()
    p = Pause(observation(), "guard", "retired", "timer", .1)
    o(p)
    assert o.export() == dict(stages={}, periods=0)
    for key in ("owner", "episode"):
        with pytest.raises(ValueError, match="one guest"):
            o(replace(p, before=replace(p.before, **{key: "another"})))


@pytest.mark.parametrize("phase,form,cooling,runes,visible,expected", [
    ("day", False, False, 1, 0, "day_short"),
    ("day", False, False, 3, 1, "day_ready"),
    ("night", False, False, 1, 1, "night_human"),
    ("night", True, True, 0, 1, "cooling"),
    ("night", True, False, 0, 1, "visible"),
    ("night", True, False, 0, 0, "alone"),
])
def test_marked_observation_categories(phase, form, cooling, runes, visible, expected):
    x = observation(("interact",), phase=phase, role="vampire", night_form=form,
                    cooling=cooling, runes=runes, visible=visible)
    assert field.stage(x.facts) == expected
    assert ("interact" in field.controls(x)) is not cooling
    o = field.Observer()
    o(Pause(x, "lookout", "no_goal", "signal", 1.))
    assert field.measure(report(o, duration=1., role="vampire", count=1))["field_marked_" + expected + "_seconds"]


def test_mask_requires_legal_skill_and_nonindexed_action_models():
    frame = observation(field.DIRECT, **{"item.bandage": 1})
    assert field.controls(replace(frame, legal=())) == ()
    assert set(field.controls(frame)) == set(field.DIRECT)
    for op in field.controls(frame):
        assert Action(operation=op).operation == op
    with pytest.raises(ValueError):
        field.stage(observation(phase="voting").facts)


@pytest.mark.parametrize("change", [
    {"seconds": 1.}, {"seconds": 5.}, {"pickup": 5.}, {"pickup": True},
    {"with_choice": 5.}, {"with_choice": -1}, {"target": 7}, {"pickup": 0.},
])
def test_measured_time_union_and_visible_schema_must_match(change):
    o = field.Observer()
    o(Pause(observation(("pickup",)), "watch", "no_goal", "timer", 4.))
    row = report(o, count=1)
    row["field_choices"]["stages"]["day"].update(change)
    with pytest.raises(ValueError):
        field.measure(row)


def test_missing_interval_or_inconsistent_team_cannot_enter_the_analysis():
    o = field.Observer()
    o(Pause(observation(), "watch", "no_goal", "timer", 4.))
    with pytest.raises(ValueError):
        field.measure(report(o))
    with pytest.raises(ValueError):
        field.measure(report(o, count=1, role="werewolf"))
