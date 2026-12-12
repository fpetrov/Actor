from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_calibration as trial

scoring = trial.calibration


@pytest.mark.parametrize("n", scoring.WIDTHS)
def test_additive_letter_prior_is_removed_without_knowing_the_target(n):
    base = [5.] + [0.] * (n-1)
    names = tuple("abcdef"[:n])
    goal = n-1
    rows = [scoring.centre([bias + ((shift + i) % n == goal) for i, bias in enumerate(base)]) for shift in range(n)]
    prior = scoring.baseline(rows, n)
    result = scoring.decisions(names, rows, scoring.centre(base), prior)
    assert result["direct"] == list(range(n))
    assert result["cycle"] == result["blank"] == result["prior"] == [goal] * n
    if n == 2:
        assert result["pair"] == result["cycle"]
    assert not any(scoring.by_meaning(prior, 1, prior))


def test_ties_are_reproducible_across_the_two_rules():
    result = scoring.decisions(("beta", "alpha", "gamma"), [[0.] * 3] * 3, [0.] * 3, [0.] * 3)
    assert result["direct"] == result["blank"] == result["prior"] == [0, 1, 2]
    assert result["pair"] == result["cycle"] == [1, 1, 1]


def one_letter():
    return dict(rows=[[100, scoring.centre([5.] + [0.] * (len(p.options) - 1))] for p in trial.prompts()],
                seconds=1.)


def test_choice_consistency_is_distinct_from_correctness():
    row = trial.grade(one_letter())
    assert not row["eligible"] and row["forwards"] == 544
    assert row["input_tokens"] == dict(blank=1500, prior=4000, evaluation=48900)
    direct = row["methods"]["direct"]
    assert direct["choices"] == 35 and direct["questions"] == 96 and direct["first_rate"] == 1
    assert direct["accuracy"] == pytest.approx(direct["uniform"])
    assert direct["stable"] == 0 and row["methods"]["cycle"]["stable"] == 35
    assert len({q.present() for q in trial.tests() if q.target is None}) == 35
    assert not {p.present() for n in scoring.WIDTHS for p in trial.stories(n)}.intersection(
        p.present() for p in trial.tests())


def test_eligibility_requires_improvement_above_both_baselines():
    direct = dict(accuracy=.3)
    row = dict(choices=35, questions=96, first_rate=.75, accuracy=.35, uniform=.25, stable=18)
    assert scoring.clears(row, direct)
    for change in (dict(stable=17), dict(questions=95), dict(accuracy=.349), dict(first_rate=.751),
                   dict(uniform=.301), dict(choices=34)):
        assert not scoring.clears(dict(row, **change), direct)


@pytest.mark.parametrize("bad", [
    lambda rows: rows.pop(), lambda rows: rows[0].__setitem__(0, True),
    lambda rows: rows[0][1].append(0.), lambda rows: rows[-1][1].__setitem__(0, float("nan")),
    lambda rows: rows[-1][1].__setitem__(0, 10.),
])
def test_cannot_replay_misaligned_or_invalid_rows(bad):
    sample = one_letter()
    bad(sample["rows"])
    with pytest.raises(ValueError):
        trial.grade(sample)


def test_local_and_offline_replay_match_without_an_installed_scorer(tmp_path, monkeypatch):
    monkeypatch.setattr(trial, "version", lambda _: "fixture")
    monkeypatch.setattr(trial, "measure", lambda _: {k: one_letter() for k in trial.SPECS})
    output = tmp_path / "initial"
    trial.execute(output, local=tmp_path)
    monkeypatch.setattr(trial, "measure", None)
    monkeypatch.setattr(trial, "version", None)
    trial.execute(tmp_path / "replay", replay=output)
    trial.artifacts.match(output, tmp_path / "replay", include=("rows.json",))
    monkeypatch.setattr(trial, "SEEDS", (12, 13))
    with pytest.raises(ValueError, match="protocol"):
        trial.execute(tmp_path / "another", replay=output)
