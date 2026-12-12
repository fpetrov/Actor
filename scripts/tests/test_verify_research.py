from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import verify_research as lab
from actor_research import artifacts

ROOT = lab.DOCS / "results"


def test_public_evidence_closed_inventory_and_consistent_panels():
    result = lab.verify()
    assert result["games"] >= 108 and result["archives"] >= 46
    assert result["status"]["withdrawn"] >= 2
    assert result["diagnostics"] >= 7 and result["omitted"] > 0


def test_missing_or_undeclared_evidence_and_wrong_status(tmp_path):
    r = artifacts.Run(tmp_path / "experiment", {"study": "small"})
    r.finish({"config_sha256": r.config}, [lab])
    doc = {"format": "actor.evidence.v1", "diagnostics": {},
           "archives": {"experiment": {"status": "benchmark", "code": "d" * 40}}}
    assert lab.inventory(tmp_path, doc)[-1] == 0
    doc["archives"]["experiment"]["unresolved"] = ["lab"]
    with pytest.raises(ValueError, match="status"):
        lab.inventory(tmp_path, doc)
    doc["archives"]["experiment"]["status"] = "development"
    artifacts.save(r.path / "private-4.json", {"redacted": True})
    with pytest.raises(ValueError, match="Unexpected"):
        lab.inventory(tmp_path, doc)
    doc["archives"]["lost"] = {"status": "benchmark", "code": "0" * 40}
    with pytest.raises(ValueError, match="lost"):
        lab.inventory(tmp_path, doc)


def test_no_passing_audit_on_the_wrong_panel_or_when_one_slot_failed():
    src = ROOT / "vigil-channels"
    log = ROOT / "vigil-channel-logs"
    plan = artifacts.read_json(src / "config.json")["panel"]
    manifest = artifacts.verify(src)
    cfg = artifacts.read_json(log / "config.json")
    report = artifacts.read_json(log / "report.json")
    lab.check_logs(cfg, report, manifest, plan)
    with pytest.raises(ValueError, match="audit"):
        lab.check_logs(dict(cfg, cells_sha256="0" * 64), report, manifest, plan)
    report["groups"]["local"]["guest_errors"] += 1
    with pytest.raises(ValueError, match="audit"):
        lab.check_logs(cfg, report, manifest, plan)


@pytest.mark.parametrize("name", ["beliefs", "openings"])
def test_summary_requires_complete_verified_blocks(name):
    dest = ROOT / ("vigil-channel-" + name)
    cfg = artifacts.read_json(dest / "config.json")
    report = artifacts.read_json(dest / "report.json")
    blocks = artifacts.read_json(dest / "blocks.json")
    args = (lab.SIDECARS[name], cfg["plan"], cfg["scores"])
    lab.check_blocks(cfg, report, blocks, *args)
    with pytest.raises(ValueError, match="Unrelated"):
        lab.check_blocks(dict(cfg, scores="e" * 64), report, blocks, *args)
    samples = blocks["personal"]
    one = next(iter(samples))
    samples[one]["games"] = 7
    with pytest.raises(ValueError, match="Counts"):
        lab.check_blocks(cfg, report, blocks, *args)
    del samples[one]
    with pytest.raises(ValueError, match="starting block"):
        lab.check_blocks(cfg, report, blocks, *args)


def test_history_reads_blobs_without_importing_versioned_modules(monkeypatch):
    src = lab.research_sources
    entry = {"code": "e" * 40, "status": "profile", "entry": "scripts/example.py"}
    manifest = {"source_sha256": {"__main__": "1" * 64, "actor_research.stats": "2" * 64}}
    monkeypatch.setattr(src, "tree",
                        lambda code: {"scripts/example.py": "a", "runtime/actor_research/stats.py": "b"})
    monkeypatch.setattr(src, "digests", lambda ids: {"a": "1" * 64, "b": "2" * 64})
    assert src.check({"x": entry}, {"x": manifest}, {})["modules"] == 2
    manifest["source_sha256"]["__main__"] = "f" * 64
    with pytest.raises(ValueError, match="source differences"):
        src.check({"x": entry}, {"x": manifest}, {})
    with pytest.raises(ValueError, match="entry point"):
        src.module_path("__main__", {"entry": "../scripts/example.py"})
