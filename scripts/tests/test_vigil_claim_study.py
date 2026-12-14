import math
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_claims as study
from actor_research import witnesses as w

PLAN = study.artifacts.read_json(study.DESIGN)


def event(i, who=2, subject=3, intent="report", **extra):
    return dict(dict(number=i, revision=i, source=who, target=0, subject=subject, voice="council", day=1,
                     intent=intent), **extra)


def sample(events, *, actual=3, culprit=2, revision=4):
    player = dict(ref=1, events=events)
    return w.sample(player, (1, 2, 3, 4), dict(day=1, revision=revision, target=actual), culprit)


def prepare():
    room = w.Room(3, (sample([event(1)]), sample([event(1, subject=1)], actual=0)))
    histogram = w.histogram([room] * 108)
    return room, histogram, w.fit(PLAN, histogram)


def test_outcome_vote_and_future_words_cannot_enter_candidate_rows():
    a = sample([event(1)])
    later = event(6, 2, 2, "sight_attack", voice="sight_attack")
    b = sample([event(1), later], actual=0, culprit=4)
    assert a.observation.label != b.observation.label and a.confirmed != b.confirmed
    assert a.observation.rows == b.observation.rows and a.evidence == b.evidence
    assert sample([event(1), later], revision=6) is None
    assert a.neutral == a.observation.rows
    witness = sample([event(1, intent="recognize")])
    assert a.neutral == witness.neutral != witness.observation.rows


def test_historical_rows_collapsed_and_refitted_without_observer_identifiers(tmp_path):
    room, data, models = prepare()
    assert data == w.histogram([w.Room(3, tuple(reversed(room.ballots)))] * 108)
    assert all(set(p) == {"options", "label", "count"} for p in data["patterns"])
    assert len(data["patterns"]) == 2 and all(p["count"] == 108 for p in data["patterns"])
    panel = study.plan("channels")
    cfg = dict(study=study.FIT, design=PLAN, seeds=panel.seeds, arms=sorted(panel.arms), panel="channels")
    report, files = study.fit(cfg, data)
    assert report["included"] == 216 and report["excluded"] == 108
    study.save(tmp_path / "original", cfg, report, files)
    study.replay(tmp_path / "original", tmp_path / "copy")
    assert study.load(tmp_path / "copy") == models
    with pytest.raises(ValueError, match="disjoint"):
        study.registered(dict(cfg, study=study.TEST))
    files["weights.json"]["full"]["weights"][0] += 1
    study.save(tmp_path / "tampered", cfg, report, files)
    with pytest.raises(ValueError, match="reproduce"):
        study.load(tmp_path / "tampered")


def test_replay_keeps_the_local_fit_but_export_uses_the_verified_policy(tmp_path, monkeypatch, capsys):
    reference = tmp_path / "original"
    replay = tmp_path / "replay"
    public = study.PLANS.parents[1] / "docs/research/results/vigil-claims-fit"
    cfg = study.artifacts.read_json(public / "config.json")
    report, data = study.fit(cfg, study.artifacts.read_json(public / "patterns.json"))
    study.save(reference, cfg, report, data)
    original = study.load(reference)
    refit = study.fit

    def other_libm(config, histogram):
        summary, files = refit(config, histogram)
        values = files["weights.json"]["attributed"]["weights"]
        values[0] = math.nextafter(values[0], math.inf, steps=8)
        return summary, files

    monkeypatch.setattr(study, "fit", other_libm)
    assert study.load(reference) == original
    study.replay(reference, replay)
    assert "maximum difference 8 ULP" in capsys.readouterr().out
    assert study.match_fit(reference, replay) == 3
    assert study.match_fit(replay, replay) == 4
    actual = study.load(replay)["attributed"].weights
    assert actual[0] == math.nextafter(original["attributed"].weights[0], math.inf, steps=8)
    with pytest.raises(ValueError, match="differs"):
        study.artifacts.match(reference, replay, include=("weights.json",))
    # Even whitespace-only corruption must fail the manifest check.
    with (reference / "weights.json").open("ab") as f:
        f.write(b" ")
    with pytest.raises(ValueError, match="artifact mismatch"):
        study.load(reference)


@pytest.mark.parametrize("weight", [
    math.nextafter(1., math.inf, steps=9), -1., 0., 1, True, float("nan"), float("inf"),
])
def test_refit_rejects_drift_or_invalid_coefficients(weight):
    model = study.conditional.Model(("a",), (1.,))
    with pytest.raises(ValueError):
        study._refit_distance({"x": model}, {"x": study.conditional.Model(("a",), (weight,))})


def test_refit_preserves_model_names_feature_order_and_structural_zeros():
    def table(weights, columns=("a", "b")):
        return {"x": study.conditional.Model(columns, weights)}

    expected = table((0., -1.))
    assert study._refit_distance(expected, table((0., math.nextafter(-1., 0.)))) == 1
    for other in ({}, table((math.ulp(0.), -1.)), table((0., -1.), ("b", "a"))):
        with pytest.raises(ValueError, match="reproduce"):
            study._refit_distance(expected, other)


def test_paired_exposure_and_missing_starts_are_not_a_vote():
    room, _, models = prepare()
    block = w.score([room], models, .64)
    absent = w.score([w.Room(1, ())], models, .64)
    assert block["actual"] == {"mistaken": 1, "abstained": 1}
    report = w.summarize({1: block, 2: absent})
    assert report["missing"] == 1 and report["included"] == 2
    assert report["paired"]["attributed_minus_evidence"]["brier"]["ci95"] is None
    assert report["models"]["uniform"]["abstained"] == 2
    assert report["models"]["full_neutral"] == report["models"]["full"]
    assert report["support"]["named_me_true"] == 1
    assert w.summarize({2: absent})["paired"] == {}


def test_no_partial_or_duplicate_aggregate_blocks():
    room, _, models = prepare()
    panel = study.plan("timing")
    cfg = dict(study=study.TEST, design=PLAN, seeds=panel.seeds, arms=sorted(panel.arms), panel="timing")
    def series(n):
        block = study.stats.rounded(w.score([room]*n, models, .64))
        return {str(seed): block for seed in panel.seeds}
    table = {a: series(1) for a in panel.arms}
    table["all"] = series(len(panel.arms))
    result, _ = study.evaluate(cfg, table)
    assert result["included"] == 2 * len(panel.arms) * len(panel.seeds)
    assert result["comparisons"]["all"]["paired"]["story_minus_attributed"]["brier"]["blocks"] == 12
    del table["all"][str(panel.seeds[0])]
    with pytest.raises(ValueError, match="Incomplete"):
        study.evaluate(cfg, table)


@pytest.mark.parametrize("problem", ["text", "outcome", "count", "duplicate"])
def test_refuse_unknown_or_malformed_training_rows(problem):
    _, data, _ = prepare()
    row = data["patterns"][0]
    if problem == "text":
        row["options"][1] = "observer"
    elif problem == "outcome":
        row["label"] = 4
    elif problem == "count":
        row["count"] = 0
    else:
        data["patterns"].append(row)
    with pytest.raises(ValueError):
        w.decode(data)
