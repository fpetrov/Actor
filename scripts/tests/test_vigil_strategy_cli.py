"""Check offline CLI regeneration and native accounting of each seat."""
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import vigil_room
import vigil_strategy

from actor_vigil import strategy
from actor_vigil.counsel import SITUATIONS


def test_regenerate_ensemble_and_filter_unexpected_inputs(tmp_path):
    example = ROOT / "examples/vigil/ensemble.json"
    records = ROOT / "docs/research/results/counsel-v1"
    path = tmp_path / "file.json"
    args = ["--mode", "ensemble", "--decisions", str(records), "--output", str(path)]
    vigil_strategy.main(args)
    assert path.read_bytes() == example.read_bytes()
    assert strategy.load(path).open().select is not None
    assert set(json.loads(path.read_bytes())["settings"]["teachers"]) == set(vigil_strategy.TEACHERS)
    with pytest.raises(FileExistsError):
        vigil_strategy.main(args)
    for mode in ("q", "rules", "hybrid"):
        with pytest.raises(ValueError):
            vigil_strategy.compile_profile(mode, decisions=records)
    with pytest.raises(ValueError):
        vigil_strategy.compile_profile("ensemble", decisions=records, teachers=["qwen", "qwen"])


def test_total_proposals_follow_cumulative_seat_counters():
    from collections import Counter
    report = dict(terminal=0, decisions=0, reasons=Counter())
    life = {"authoritative_terminal": True, "decisions": 3, "reason": "watch_ended"}
    episodes = [dict(brain=dict(strategy_sha256="d"*64,
                              watch_sources=dict(ensemble=i, q=1, outside_scope=2, text="hidden")))
                for i in (1, 2, 2)]
    for _ in range(2):
        vigil_room.include_participant(report, {"participation": life, "episodes": episodes})
    assert report["strategies"] == {"d"*64: 2}
    assert report["proposals"] == {"q": 2, "ensemble": 4, "outside_scope": 4}
    episodes[-1]["brain"]["strategy_sha256"] = "a"*64
    with pytest.raises(ValueError, match="multiple"):
        vigil_room.include_participant(report, {"participation": life, "episodes": episodes})


@pytest.mark.parametrize("mode", ["q_speech", "q_ballot"])
def test_partial_profile_has_the_same_weights_and_different_controls(tmp_path, mode):
    records = ROOT / "docs/research/results/vigil-social-fit"
    path = tmp_path / "policy.json"
    vigil_strategy.main(["--mode", mode, "--fitted", str(records), "--output", str(path)])
    reference = vigil_strategy.compile_profile("q", fitted=records)
    assert json.loads(path.read_bytes())["settings"]["values"] == json.loads(reference.encode())["settings"]["values"]
    assert strategy.load(path).sha256 != reference.sha256
    seat = strategy.load(path).open()
    for i, (key, action) in enumerate([("dispute", "silence"), ("vote_one", "speaker")], 1):
        labels = SITUATIONS[key].actions
        choice = seat.select.select(key, labels, labels[0], i)
        assert choice == (action if key.startswith("vote_") == (mode == "q_ballot") else None)
    assert seat.strategy_sources == {"q": 1, "outside_scope": 1}


def test_rebuild_hybrid_from_published_results(tmp_path):
    example = ROOT / "examples/vigil/hybrid.json"
    records = ROOT / "docs/research/results"
    path = tmp_path / "hybrid.json"
    vigil_strategy.main(["--mode", "hybrid", "--decisions", str(records / "counsel-v1"),
                         "--fitted", str(records / "vigil-social-fit"), "--output", str(path)])
    assert path.read_bytes() == example.read_bytes()
    assert strategy.load(path).open().select is not None


def test_time_is_aggregated_across_seats_without_counting_the_speech_lane_twice():
    from collections import Counter
    report = dict(terminal=0, decisions=0, reasons=Counter(), skills=Counter(), non_success=Counter())
    life = {"authoritative_terminal": True, "decisions": 2, "reason": "terminal", "duration_seconds": 10.}
    wall = dict(waiting=0., suspended=0., restart=1., decision=1., command=3., read_only=5.,
                episode_other=0., between=0.)
    activity = dict(wall_seconds=wall, parallel_seconds=dict(continuation=0., reaction=1.))
    episodes = [dict(skills=[
        dict(skill_id="vigil.navigate", status="succeeded", duration_seconds=3., commands_sent=8),
        dict(skill_id="vigil.monitor", status="cancelled", duration_seconds=5., reason="phase")])]
    for _ in range(2):
        vigil_room.include_participant(report, dict(participation=life, activity=activity, episodes=episodes))
    assert report["timed_players"] == 2
    assert sum(report["wall_person_seconds"].values()) == 20.
    assert sum(report["parallel_person_seconds"].values()) == 2.
    assert report["wait_person_seconds"] == {"vigil.monitor": 10.}
    assert report["completed_with_commands"] == {"vigil.navigate": 2}
    wall["read_only"] += .01
    with pytest.raises(ValueError, match="timing"):
        vigil_room.include_participant(report, dict(participation=life, activity=activity, episodes=episodes))


@pytest.mark.parametrize("received", ([], ["b" * 64], ["a" * 64, "b" * 64]))
def test_lineup_rejects_missing_changed_or_reordered_strategy(received):
    from collections import Counter
    report = dict(terminal=0, decisions=0, reasons=Counter())
    life = {"authoritative_terminal": True, "decisions": 3, "reason": "watch_result"}
    episodes = [dict(brain=dict(strategy_sha256=s)) for s in received]
    with pytest.raises(ValueError, match="different strategy"):
        vigil_room.include_participant(report, dict(participation=life, episodes=episodes), expected_strategy="a"*64)


def test_listener_cli_roundtrip_and_no_overwrite(tmp_path):
    target = tmp_path / "listener.json"
    args = ["--mode", "rules", "--clarify", "pause", "--output", str(target)]
    vigil_strategy.main(args)
    assert target.read_bytes() == (ROOT / "examples/vigil/listener.json").read_bytes()
    assert strategy.load(target).open().clarify == "pause"
    with pytest.raises(FileExistsError):
        vigil_strategy.main(args)
    with pytest.raises(SystemExit):
        vigil_strategy.main(["--mode", "rules", "--clarify", "forever", "--output", str(target)])


def test_conversation_waits_are_local_to_each_episode_and_bounded_by_decisions():
    from collections import Counter
    report = dict(terminal=0, decisions=0, reasons=Counter())
    life = {"authoritative_terminal": True, "decisions": 5, "reason": "watch_ended"}
    episodes = [dict(brain=dict(decisions=2, conversation_waits=n)) for n in (1, 2)]
    vigil_room.include_participant(report, {"participation": life, "episodes": episodes})
    assert report["conversation_waits"] == 3
    for bad in (False, -1, 2.5, 3):
        episodes[-1]["brain"]["conversation_waits"] = bad
        with pytest.raises(ValueError, match="conversation waits"):
            vigil_room.include_participant(report, {"participation": life, "episodes": episodes})


def test_small_witness_profile_matches_all_anonymous_patterns_on_three_previous_panels(tmp_path):
    from itertools import permutations
    import vigil_corroboration as prior
    fit = ROOT / "docs/research/results/vigil-claims-fit"
    target = tmp_path / "witness.json"
    vigil_strategy.main(["--mode", "rules", "--witness", str(fit), "--output", str(target)])
    assert target.read_bytes() == (ROOT / "examples/vigil/witness.json").read_bytes()
    installed = strategy.load(target).witness_selector().policies
    original = prior.trained(fit, prior.design())
    total = 0
    for panel in ("agents", "coordination", "timing"):
        path = fit.parent / ("vigil-corroboration-" + panel)
        for block in json.loads((path / "patterns.json").read_text()).values():
            for bits, count in block:
                rows, decision, _ = prior.decode(bits)
                total += count
                for order in permutations(range(3)):
                    view = tuple(rows[i] for i in order)
                    existing = None if decision is None else order.index(decision)
                    assert installed.compare(view, existing) == original.compare(view, existing)
    assert total == 614
    with pytest.raises(ValueError):
        vigil_strategy.compile_profile("rules", witness=fit, memory="recent")
    with pytest.raises(ValueError):
        vigil_strategy.compile_profile("rules", witness=fit.parent / "vigil-claims-coordination")


@pytest.mark.parametrize("episodes", [
    [{"first_order": True}], [{"first_provision": 2}], [{"first_search": -1}],
    [{"first_search": 1.0}], [{"first_search": 1, "first_order": 1}],
    [{"first_provision": 1}, {}, {"first_provision": 1}], [{"first_search": 1}, {"first_order": 1}],
])
def test_only_one_opening_decision_is_possible_across_episode_restarts(episodes):
    from collections import Counter
    report = dict(terminal=0, decisions=0, reasons=Counter())
    life = {"authoritative_terminal": True, "decisions": 3, "reason": "watch_ended"}
    with pytest.raises(ValueError, match="opening"):
        vigil_room.include_participant(report, dict(participation=life, episodes=[dict(brain=e) for e in episodes]))
    assert "opening_choices" not in report


def test_first_assignment_counted_once_per_owner_not_per_room():
    from collections import Counter
    report = dict(terminal=0, decisions=0, reasons=Counter())
    life = {"authoritative_terminal": True, "decisions": 4, "reason": "watch_ended"}
    for action in ("search", "provision", "search", None):
        brain = {"first_" + action: 1} if action else {}
        vigil_room.include_participant(report, dict(participation=life, episodes=[{}, dict(brain=brain), {}]))
    assert report["opening_choices"] == {"search": 2, "provision": 1}


@pytest.mark.parametrize("claims", [True, 1., 4, -1])
def test_unverified_trip_count_cannot_exceed_the_amount_of_work(claims):
    from collections import Counter
    report = dict(terminal=0, decisions=0, reasons=Counter())
    life = dict(authoritative_terminal=True, decisions=4, reason="watch_ended")
    brain = dict(visit_plans=claims, decisions=3, work=2)
    with pytest.raises(ValueError, match="visit"):
        vigil_room.include_participant(report, dict(participation=life, episodes=[dict(brain=brain)]))
