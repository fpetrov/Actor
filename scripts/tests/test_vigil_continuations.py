"""No checkpoints, model download or native activity required."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_continuations as study

model = study.continuations


def test_text_scores_are_invariant_to_menu_order_and_gain_differs_from_raw_likelihood():
    data = (["a", "b", "c"], [1, 5, 2], [-2., -3., -4.], [-3., -6., -6.])
    result = model.choices(*data)
    assert result == dict(sum=0, mean=1, gain=1, gain_mean=0)
    for k in range(1, 3):
        moved = model.choices(*(x[k:] + x[:k] for x in data))
        assert result == {key: (i + k) % 3 for key, i in moved.items()}


@pytest.mark.parametrize("idx,change", [
    (0, ["a", "a"]), (1, [True, 1]), (1, [17, 1]), (1, []),
    (2, [1, -3.]), (2, [float("nan"), 0]), (3, [False, -1.]),
])
def test_replay_rejects_impossible_inputs(idx, change):
    data = [["a", "b"], [1, 1], [-1., -2.], [-1., -1.]]
    data[idx] = change
    with pytest.raises(ValueError):
        model.choices(*data)


def test_padded_suffix_accounting_excludes_unconsumed_last_token():
    assert model.usage(100, [2, 1, 4]) == dict(serial=304, shared_prefix=200, padding=5, processed=109)
    assert model.usage(100, [1, 1])["processed"] == 100


def test_target_changes_with_the_cue_and_not_the_position():
    for seed in study.SEEDS:
        cases = list(study.contrast(seed))
        for a, b in zip(cases[::2], cases[1::2], strict=True):
            assert a.group == b.group and a.options == b.options and a.target != b.target
            assert a.pair == b.pair and a.question != b.question
    tasks = study.cases()
    optimal = [c.target or 0 for c in tasks]
    oracle = study.grade(tasks, optimal, [.1] * len(tasks))
    first = study.grade(tasks, [0] * len(tasks), [.1] * len(tasks))
    assert oracle["correct"] == 96 and oracle["paired"] == oracle["changed"] == 32
    assert first["paired"] == first["changed"] == 0 and len(oracle["choices"]) == 35
    assert study.clears(oracle, first)
    for key, bad in (("paired", 15), ("on_time", 32), ("accuracy", .3)):
        assert not study.clears(dict(oracle, **{key: bad}), first)
    assert not study.clears(oracle, dict(first, paired=29))


def simulated():
    tasks = study.cases()
    for i, c in enumerate(tasks):
        scores = [-float(j+1) for j in range(len(c.options))]
        base = dict(prefix=4, scores=scores, seconds=.4)
        if i in study.checkpoints(tasks):
            base.update(reference=scores, reference_s=.5)
        yield dict(direct=0, direct_tokens=2, direct_s=.2, conditional=base.copy(), neutral=base.copy(),
                   lengths=[1] * len(scores))


def test_partial_or_disagreeing_sentinel_cannot_be_published():
    rows = list(simulated())
    result = study.measure_results(rows)
    assert not result["eligible"] and result["checks"] == 10 and result["worst_absolute_error"] == 0.
    assert result["usage"]["reference"]["candidates"] > 40
    with pytest.raises(ValueError):
        study.measure_results(rows[:-1])
    rows[0]["neutral"].pop("reference")
    with pytest.raises(ValueError, match="uncached"):
        study.measure_results(rows)
    rows[0]["neutral"]["reference"] = [-3] * len(rows[0]["lengths"])
    with pytest.raises(ValueError, match="independent"):
        study.measure_results(rows)


def test_posthoc_diagnostic_does_not_use_the_correct_answer_to_break_length_ties():
    import vigil_shortcuts as checks
    assert checks.shortest([1, 2, 1], 0) == ([0, 2], .5)
    assert checks.shortest([1, 2, 1], 1) == ([0, 2], 0.)
    report = checks.audit(Path(__file__).parents[2] / "docs/research/results/vigil-continuations")
    assert report["qwen"]["likelihood"]["shortest_expected"] == 18.5
    assert report["smol"]["likelihood"]["correct"] == report["smol"]["likelihood"]["without_question"] == 19
