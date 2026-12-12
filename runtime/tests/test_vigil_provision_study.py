"""Recompute public summaries and verify balancing without publishing player or room logs."""
from collections import Counter
import importlib
from pathlib import Path

from actor_research.artifacts import checksum, read_json
from actor_research.stats import blocks, paired


def test_benchmark_reports_every_attempt_including_the_rejection(monkeypatch):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root / "scripts"))
    module = importlib.import_module("vigil_learning")
    folder = root / "docs/research/results/vigil-provision"
    manifest = read_json(folder / "manifest.json")
    for name in ("config.json", "attempts.json", "report.json"):
        assert checksum(folder / name) == manifest["files_sha256"][name]
    study = read_json(folder / "report.json")
    trials = read_json(folder / "attempts.json")
    assert study["validation_total"] == len({r["block"] for r in trials["validation"]}) == 16
    rows = trials["test"]
    assert module.summarize(rows) == study["test"]
    for arm in module.ARMS:
        subset = [r for r in rows if r["arm"] == arm]
        assert Counter(r["trade"] for r in subset) == {k: 2 for k in range(6)}
        assert {r["room"] for r in subset} == set(range(12))
        assert all(r["dispatches"] == 4 for r in subset)
    assert sum(r["success"] for r in rows) == 47
    def gaps(arm):
        return blocks((r["room"], r["outside_dispatch_s"]) for r in rows if r["arm"] == arm)
    assert paired(gaps("reuse"), gaps("reactive"))["ci95"][1] < -1.37
