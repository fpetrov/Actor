"""Safety checks for the warning timing comparison and its matched controls."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
from actor_research import alerts, rests
import vigil_matrix as matrix
import vigil_results


def plan():
    return json.loads((vigil_results.PLANS / "warnings.json").read_text())


def test_warning_groups_are_interleaved_and_hold_the_room_conditions_fixed():
    panel = matrix.Panel.model_validate(plan())
    assert len(set(panel.order())) == 96 and panel.seeds == list(range(2600, 2624))
    assert panel.arms["notice"] == panel.arms["repeat"]
    reports = {arm: ({}, {s: {"night_turns": int(arm == "heed")} for s in panel.seeds}) for arm in panel.arms}
    result = matrix.conduct_pair(panel, reports, "heed", "delayed")["heed_minus_delayed"]["night_turns"]
    assert result["delta"] == 1 and result["blocks"] == 24
    assert set(alerts.METRICS) <= set(vigil_results.EXTRA["warnings"])


@pytest.mark.parametrize("edit", [dict(conduct="standard"), dict(channels="meeting"), dict(silent=True)])
def test_no_uninstrumented_or_inaudible_control(edit):
    cfg = plan()
    cfg["arms"]["notice"].update(edit)
    with pytest.raises(ValueError, match="warnings"):
        matrix.Panel.model_validate(cfg)


def job(i, name, *, patient=3, phase="night", ok=True, held=False):
    return dict(day=1, phase=phase, revision=i, goal=name, warning_hold=held, patient=patient, ok=ok,
                reason="completed" if ok else "cancelled", seconds=.56)


def row(mode="heed"):
    calls = [dict(source=2, day=1, phase="night", voice="call", intent="danger", revision=i+10,
                  number=i) for i in (1, 2)]
    calls.insert(0, dict(calls[0], source=1, revision=10, number=0))
    start = {"notice": None, "heed": 0, "delayed": 6000}[mode]
    record = dict(day=1, number=1, revision=11, first_ms=start, last_ms=start)
    players = [dict(ref=i, summary=dict(role="villager" if i != 2 else "werewolf", seconds=143., waits={}),
                    evicted=0, events=[], warning=[], actions=[], care=mode) for i in range(1, 5)]
    players[0].update(events=calls, warning=[record])
    if mode != "notice":
        players[0]["summary"]["waits"]["warning"] = .64
    return players


@pytest.mark.parametrize("mode", ["notice", "heed", "delayed"])
def test_cancellation_turn_and_repeated_walk_may_still_lead_to_confirmation(mode):
    players = row(mode)
    players[0]["actions"] = [job(104, "approach", ok=False), job(113, "shelter"),
                             job(134, "approach"), job(150, "rescue")]
    m = alerts.counts(players)
    assert set(m) == set(alerts.METRICS)
    assert m["alert_heard"] == 1 and m["alert_exposed"] == int(mode != "notice")
    assert m["alert_wait_s"] == (.64 if mode != "notice" else 0)
    assert m["night_approaches"] == 2
    assert m["night_turns"] == m["night_cancelled"] == m["night_confirmations"] == 1
    assert m["night_refuges"] == m["turned_back"] == 1 and m["turn_s"] == .56


@pytest.mark.parametrize("jobs", [
    [], [job(12, "approach", ok=False)], [job(12, "approach"), job(14, "shelter")],
    [job(12, "approach", ok=False), job(13, "return"), job(14, "shelter")],
    [job(12, "approach", ok=False), job(14, "shelter", phase="day")],
])
def test_no_exposure_or_no_immediate_retreat_still_counts_as_a_room(jobs):
    players = row("notice")
    players[0].update(events=[], warning=[], actions=jobs)
    metrics = alerts.counts(players)
    assert metrics["night_turns"] == metrics["alert_exposed"] == metrics["alert_heard"] == 0


@pytest.mark.parametrize("change", [
    dict(first_ms=True), dict(first_ms=-1), dict(last_ms=3000), dict(first_ms=4),
    dict(last_ms=None), dict(number=True), dict(number=2, revision=12), dict(day=2), dict(utterance="text"),
])
def test_measurements_cannot_move_the_call_or_account_for_repeated_warnings(change):
    players = row()
    players[0]["warning"][0].update(change)
    with pytest.raises(ValueError):
        alerts.counts(players)


@pytest.mark.parametrize("edit", [
    lambda p: p[0].pop("warning"),
    lambda p: p[1].update(care="delayed"),
    lambda p: p[0].update(evicted=1),
    lambda p: p[0].update(warning=[]),
    lambda p: p[0]["summary"]["waits"].update(warning=float("inf")),
    lambda p: p[0]["events"][1].update(voice="talk"),
    lambda p: p[0]["actions"].append(job(11, "approach", held=True)),
    lambda p: p[0]["actions"].append(job(11, "rescue", held=True)),
    lambda p: p[0]["actions"].append(job(10, "shelter", held=True)),
    lambda p: p[0]["actions"].append(dict(job(13, "shelter", held=True), day=2)),
    lambda p: p[0]["actions"].append(dict(job(13, "shelter", held=True), day=True)),
    lambda p: p[0]["actions"].extend([job(15, "rescue"), job(12, "shelter")]),
    lambda p: p[0]["actions"].append(job(12, "shelter", phase="day", held=True)),
    lambda p: p[1]["actions"].append(job(12, "shelter", held=True)),
])
def test_reject_unexplained_delays_or_missing_receipts(edit):
    people = row()
    edit(people)
    with pytest.raises(ValueError):
        alerts.counts(people)


def test_a_second_night_needs_new_evidence_of_exposure():
    people = row()
    p = people[0]
    p["events"].append(dict(p["events"][1], number=3, revision=800, day=2))
    p["warning"].append(dict(day=2, number=3, revision=800, first_ms=None, last_ms=None))
    p["actions"] = [job(11, "shelter", held=True), dict(job(800, "shelter", held=True), day=2)]
    with pytest.raises(ValueError, match="during warning"):
        alerts.counts(people)
    p["warning"][-1].update(first_ms=30, last_ms=500)
    assert alerts.counts(people)["alert_exposed"] == 1


def test_waiting_for_a_warning_to_expire_is_a_bounded_social_pause():
    report = dict(seconds=80., waiting_s=.28, waits={"warning": .28}, pause_causes={"no_goal": .28})
    assert rests.field_bounds(report) == (0., 0.)
