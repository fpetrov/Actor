from collections import Counter
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import test_vigil_matrix as controls
import vigil_debrief as analysis


def scored(path, monkeypatch):
    original = controls.samples
    def completed():
        for player in original():
            player["summary"].update(exit="terminated", won=player["ref"] == 1)
            player["profile"]["survival_s"] = 4.
            if player["ref"] == 2:
                player.update(estimates={}, suspect=0)
            yield player
    monkeypatch.setattr(controls, "samples", completed)
    controls.make_panel(path)
    output = path / "aggregate"
    controls.vm.score(controls.plan(), path, output)
    return output


def test_bind_debrief_to_original_match_scores_independently_of_later_report_formats(tmp_path, monkeypatch):
    scores = scored(tmp_path, monkeypatch)
    # Adding timing columns in a subsequent experiment must not break
    # private replay or require mutating an earlier score in place.
    monkeypatch.setattr(controls.vm.conversations, "summary", lambda rows: {"extra": None})
    out = tmp_path / "new"
    analysis.execute(tmp_path, scores, out)
    meta = analysis.files.verify(out)
    assert set(meta["files_sha256"]) == {"config.json", "report.json", "blocks.json"}
    assert analysis.files.read_json(out / "config.json")["scores"] == analysis.files.checksum(scores / "manifest.json")
    report = analysis.files.read_json(out / "report.json")
    assert report["arms"]["private"]["rates"]["brier"] == 0.
    assert report["arms"]["private"]["rates"]["alive_villager"] == 1.
    assert report["arms"]["open"]["rates"]["fulfilled"] is None
    assert report["arms"]["open"]["paired"]["shared_vs_prior"] is None
    assert report["arms"]["open"]["paired"]["evidence_vs_direct"]["blocks"] == 2
    with pytest.raises(FileExistsError):
        analysis.execute(tmp_path, scores, out)


def test_even_a_valid_new_manifest_is_not_the_original_trial(tmp_path, monkeypatch):
    scores = scored(tmp_path, monkeypatch)
    folder = tmp_path / "2-open"
    file = folder / "manifest.json"
    file.write_text(file.read_text() + "\n")
    analysis.files.verify(folder)
    with pytest.raises(ValueError, match="changed"):
        analysis.samples(tmp_path, scores)
    (folder / "private-2.json").write_text("[]")
    with pytest.raises(ValueError, match="artifact"):
        analysis.samples(tmp_path, scores)


def test_pooled_rates_and_paired_block_means_use_different_denominators():
    report = analysis.report({
        1: Counter(forecast_pairs=1, forecast_error_prior=1., forecast_error_shared=0.),
        2: Counter(forecast_pairs=20, forecast_error_prior=0., forecast_error_shared=10.),
        3: Counter(viewers=4)})
    values = report["paired"]["shared_vs_prior"]
    assert values["blocks"] == 2 and values["delta"] == -.25
    assert report["rates"]["forecast_error_shared"] == 10/21
    assert report["paired"]["evidence_vs_direct"]["ci95"] is None


def test_opening_diagnostic_has_its_own_version_and_no_observer_fields(tmp_path, monkeypatch):
    scores = scored(tmp_path, monkeypatch)
    out = tmp_path / "opening"
    analysis.execute(tmp_path, scores, out, openings=True)
    analysis.files.verify(out)
    cfg = analysis.files.read_json(out / "config.json")
    assert cfg["study"] == "vigil.openings.v1"
    assert cfg["scores"] == analysis.files.checksum(scores / "manifest.json")
    report = analysis.files.read_json(out / "report.json")
    assert report["arms"]["open"]["counts"] == {"games": 2, "complete": 2}
    assert analysis.files.read_json(out / "blocks.json")["open"]["1"] == {"games": 1, "complete": 1}
