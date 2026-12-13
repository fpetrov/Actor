"""The night can inform a later belief, never the choice at the first council."""
from copy import deepcopy
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_cutoff as study
import vigil_results as viewer
from actor_research import artifacts, perspectives
from actor_vigil import dialogue, social_memory


def seat(owner, *, when=2, phase="night", confirmed=True):
    roster = (1, 2, 3, 4)
    role = "villager" if owner != 4 else "werewolf"
    book = perspectives.replay_ledger(owner, roster, [], "evidence", role=role)
    if owner != 4:
        sight = social_memory.Receipt(1, 1, 0., "sight_rune", 4, 0, dialogue.Statement("sight_rune", 4))
        book._record(sight)
        book.events[-1].update(phase=phase, revision=when)
    vote = dict(day=1, goal="vote", phase="voting", revision=1, ok=confirmed)
    return dict(summary={"role": role}, ref=owner, actions=[vote], evicted=0,
                events=list(book.events), estimates=book.estimates, suspect=book.suspect())


def observations(**changes):
    people = [seat(ref, **changes) for ref in range(1, 5)]
    return study.collect(1, "example", people, {"memory": "evidence", "seats": 4})


def test_first_vote_predates_later_discovery_and_does_not_consult_choice():
    row = observations()
    assert row["viewers"] == row["scored"] == row["improved"] == row["with_later"] == 3
    assert row["at_vote"] == 2 and row["at_end"] == 0
    early = observations(when=1, phase="voting")
    assert early["at_vote"] == 0 and early["later_receipts"] == 0
    assert early["all_final"] == row["all_final"]
    with pytest.raises(ValueError, match="Outside"):
        observations(when=1)


def test_missing_and_incomplete_are_not_abstentions_or_zero_errors():
    missing = observations(confirmed=False)
    assert missing["missing"] == 3 and not missing["scored"]
    assert study.summary([missing])["decision_brier"] is None
    p = seat(1, when=1, phase="voting")
    p["events"][0]["number"] = 2
    assert study.snapshot(p, (1, 2, 3, 4), "evidence") == ("incomplete", None, 0)
    p["actions"].append(p["actions"][0])
    with pytest.raises(ValueError, match="Ambiguous"):
        study.snapshot(p, (1, 2, 3, 4), "evidence")


def test_an_untrue_late_report_can_worsen_risk_without_altering_the_earlier_measurement():
    people = [seat(ref) for ref in range(1, 5)]
    for owner, p in enumerate(people[:3], 1):
        book = perspectives.replay_ledger(owner, (1, 2, 3, 4), [], "evidence")
        if owner == 1:
            book._record(social_memory.Receipt(1, 1, 0., "talk", 2, 0, dialogue.Statement("report", 3)))
            book.events[-1].update(phase="night", revision=2)
        p.update(events=list(book.events), estimates=book.estimates, suspect=book.suspect())
    row = study.collect(1, "example", people, {"memory": "evidence", "seats": 4})
    assert row["worsened"] == 1 and row["improved"] == 0
    assert row["at_end"] > row["at_vote"] == observations()["at_vote"]
    study.validate(row, {"belief_brier": row["at_end"]/3}, 3)


def fixture():
    plan = SimpleNamespace(seats=4, arms={"base": {}, "new": {}}, reference="base", seeds=(9, 4))
    first = observations(when=1, phase="discussion")
    second = observations()
    rows = {"base": {"4": second, "9": first}, "new": {"9": second, "4": deepcopy(second)}}
    cells = {k: {str(s): {"belief_brier": 0.} for s in plan.seeds} for k in rows}
    totals = {k: {"counts": {"villagers": 6, "civilian_ballots": 6, "role_brier_sum": 0.}} for k in rows}
    return plan, rows, cells, totals


def test_held_out_start_order_metric_direction_and_missing_pair_policy():
    plan, rows, cells, totals = fixture()
    raw = study.calculate("agents", plan, rows, cells, totals)
    assert raw["complete"] and raw["arms"]["new"]["final_brier"] == 0
    assert raw["metrics"]["decision_brier"]["base"]["points"] == pytest.approx([0., 2/3])
    assert raw["metrics"]["decision_brier"]["new"]["delta"] == pytest.approx(1/3)
    assert raw["metrics"]["later_brier_change"]["new"]["delta"] == pytest.approx(-1/3)
    rows["new"]["4"] = observations(confirmed=False)
    partial = study.calculate("agents", plan, rows, cells, totals)
    assert not partial["complete"] and partial["metrics"] == {}
    assert partial["arms"]["new"]["missing"] == 3


@pytest.mark.parametrize("edit", [
    dict(viewers=True), dict(utterance="unpublished"), dict(with_later=0),
    dict(missing=1), dict(at_vote=7.), dict(at_end=.1), dict(all_final=.2),
    dict(worsened=1), dict(improved=0), dict(at_vote=float("inf")),
    dict(at_vote=True), dict(at_vote=-1), dict(later_receipts=0),
])
def test_public_fields_are_minimal_and_terminal_estimates_have_to_agree(edit):
    with pytest.raises(ValueError):
        study.validate({**observations(), **edit}, {"belief_brier": 0.}, 3)


@pytest.mark.parametrize("kind", ["missing", "total", "arm", "vote_count"])
def test_no_silent_removal_of_missing_or_invalid_starts(kind):
    plan, rows, cells, totals = fixture()
    if kind == "missing":
        del rows["new"]["9"]
    if kind == "total":
        totals["new"]["counts"]["role_brier_sum"] = 1
    if kind == "arm":
        rows["extra"] = {}
    if kind == "vote_count":
        totals["new"]["counts"]["civilian_ballots"] -= 1
    with pytest.raises(ValueError):
        study.calculate("agents", plan, rows, cells, totals)


def test_viewer_binds_both_source_archives_and_recomputes_displayed_points(tmp_path, monkeypatch):
    plan, rows, cells, totals = fixture()
    assert viewer.log_name("channels") == "vigil-channel-logs"
    assert viewer.log_name("agents") == "vigil-agent-logs"
    assert viewer.log_name("reword") == "vigil-reword-panel-logs"
    folder = tmp_path / "vigil-cutoff-agents"
    folder.mkdir()
    cfg = dict(**study.design("agents"), scores="a"*64, logs="b"*64)
    digest = artifacts.digest(cfg)
    report = dict(config_sha256=digest, **study.calculate("agents", plan, rows, cells, totals))
    meta = dict(config_sha256=digest, files_sha256={"blocks.json": "c"*64})
    logs = dict(source_manifest_sha256=cfg["logs"])
    monkeypatch.setattr(artifacts, "verify", lambda path: meta if path == folder else logs)
    monkeypatch.setattr(artifacts, "read_json", lambda path, *args: rows if path.name == "blocks.json" else report)

    def attach():
        output = {"metrics": {}}
        viewer.include_cutoff(tmp_path, "agents", plan, dict(source_manifest_sha256=cfg["scores"]),
                              dict(values=cells), dict(totals=totals), output)
        return output

    assert attach()["metrics"] == report["metrics"]
    report["metrics"]["decision_brier"]["base"]["points"][0] = 1.
    with pytest.raises(ValueError, match="reproduce"):
        attach()
    logs["source_manifest_sha256"] = "d"*64
    with pytest.raises(ValueError, match="Stale"):
        attach()
