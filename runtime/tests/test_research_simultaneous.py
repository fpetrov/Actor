"""The crossover schedule and independent trace check require no game package."""
from collections import Counter
from dataclasses import replace
from types import SimpleNamespace

import pytest

from actor_autonomy import Frame, Operation
from actor_pettingzoo import Turn
from actor_research import artifacts, simultaneous as study


SMALL = {"study": "simultaneous.v1", "seed": 4, "rounds": 3, "pairs": 2}


@pytest.mark.parametrize("bad", [{"pairs": 5}, {"seed": 0}, {"rounds": 1}, {"pairs": 64, "rounds": 48},
                                 {"seed": True}, {"study": "unknown"}])
def test_finite_counterbalanced_budget(bad):
    with pytest.raises(ValueError):
        study.Config.model_validate({**SMALL, **bad})


def test_schedule_counterbalances_every_condition_and_position():
    cfg = study.Config.model_validate({**SMALL, "pairs": 20})
    runs = list(study.schedule(cfg))
    assert len(set((s, c) for s, c, _ in runs)) == 100
    counts = Counter((case, order[0]) for _, case, order in runs)
    assert len(counts) == 10 and set(counts.values()) == {10}
    positions = Counter((c, i % 5) for i, (_, c, _) in enumerate(runs))
    assert len(positions) == 25 and set(positions.values()) == {4}


def test_full_trace_rejects_a_leak_even_when_final_scores_match():
    trace = study.reference(2, 3)
    histories = {}
    for i, owner in enumerate(study.OWNERS):
        frames = [Frame(owner, "demo", "phase", tick, {
            "turn": True, "score": total - reward,
            "reward": trace[tick - 1][i][2] if tick else 0, "other": previous,
        }, ("act.0", "act.1", "act.2"))
            for tick, row in enumerate(trace) for previous, action, reward, total in [row[i]]]
        frames.append(Frame(owner, "demo", "phase", 3, {"turn": False, "score": trace[-1][i][3],
                                                        "reward": trace[-1][i][2]}, (), "truncated"))
        histories[owner] = [Turn(frames[j], Operation(f"act.{row[i][1]}"), frames[j + 1], row[i][2])
                            for j, row in enumerate(trace)]
    game = SimpleNamespace(turns=histories.__getitem__)
    study.audit(game, trace)
    first = histories["player_1"][0]
    leaked = replace(first.before, facts={**first.before.facts, "other": trace[0][0][1]})
    histories["player_1"][0] = replace(first, before=leaked)
    with pytest.raises(ValueError, match="private"):
        study.audit(game, trace)


def test_profile_needs_all_pairs_and_disallows_impossible_overlap():
    cfg = study.Config.model_validate(SMALL)
    rows = []
    for seed, case, order in study.schedule(cfg):
        key = "confirmed_jobs" if case == "director" else "overlap_ms"
        rows.append({"seed": seed, "case": case, "first": order[0],
                     "aec": {"wall_ms": 9., key: 0}, "parallel": {"wall_ms": 5., key: 1}})
    summary = study.summarize(cfg, rows)
    assert summary["direct"]["saved_ms"]["delta"] == 4
    with pytest.raises(ValueError, match="crossover"):
        study.summarize(cfg, rows[:-1])
    rows[1]["aec"]["overlap_ms"] = 1
    with pytest.raises(ValueError, match="overlap"):
        study.summarize(cfg, rows)


async def test_replay_keeps_traces_and_recomputes_timing_separately(tmp_path):
    pytest.importorskip("pettingzoo.classic.rps_v2")
    a, b = tmp_path / "first", tmp_path / "repeat"
    result = await study.execute(SMALL, a)
    assert result == await study.execute(SMALL, b)
    assert artifacts.match(a, b) == 2
    assert result["games"] == 20 and result["matched_api_pairs"] == 10 and result["decisions"] == 120
    study.verify(a)
    study.verify(b)
