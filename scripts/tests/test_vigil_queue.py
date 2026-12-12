from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import vigil_queue as queue


def example():
    return [dict(device=device, source=queue.artifacts.digest(i),
                 report=queue.artifacts.read_json(ROOT / f"docs/research/results/local-{device}/report.json"))
            for i, device in enumerate(queue.ORDER)]


def test_slots_account_for_every_answer_including_misses():
    # Repeat two *fixtures* to check aggregation without doing any inference.
    summary = queue.summarize(example())
    for device in ["cpu", "mps"]:
        for mode in queue.MODES:
            result = summary[device][mode]
            assert result["n"] == 64
            assert sum(result["by_slot"]) == sum(result["by_launch"]) == result["on_time"]
    assert summary["cpu"]["direct"]["by_slot"] == [16, 16, 16, 0]
    assert summary["mps"]["direct"]["by_slot"] == [16] * 4
    assert summary["direct_same"] == 64


@pytest.mark.parametrize("kind", ["order", "duplicate", "incomplete", "invalid", "lost", "nonfinite"])
def test_partial_queue_launch_is_not_a_measurement(kind):
    rows = example()
    burst = rows[2]["report"]["cycle"]["runs"][0]
    if kind == "order":
        rows.reverse()
    if kind == "duplicate":
        rows[1]["source"] = rows[2]["source"]
    if kind == "incomplete":
        rows[3]["report"]["direct"]["runs"].pop()
    if kind == "invalid":
        burst["answers"]["kit"] = "arbitrary words"
    if kind == "lost":
        burst["usage"]["computed"] = 3
    if kind == "nonfinite":
        burst["response"][3] = float("nan")
    with pytest.raises(ValueError):
        queue.summarize(rows)


def test_queue_replay_never_runs_a_model(tmp_path, monkeypatch):
    study = tmp_path / "source"
    run = queue.artifacts.Run(study, queue.config("x", "y"))
    rows = example()
    queue.artifacts.save(study / "rows.json", rows)
    run.finish(dict(config_sha256=run.config, devices=queue.summarize(rows)), [queue])
    monkeypatch.setattr(queue, "measure", None)
    queue.execute(tmp_path / "again", replay=study)
    assert queue.artifacts.match(study, tmp_path / "again", include=["rows.json"]) == 3
    with pytest.raises(ValueError):
        queue.execute(tmp_path / "wrong", local=tmp_path, replay=study)
