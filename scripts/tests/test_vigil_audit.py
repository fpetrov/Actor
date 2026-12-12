"""Only whole known cohorts, with the original worker and every participant."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_audit as logcheck
import test_vigil_matrix as controls


def prepare(root):
    controls.make_panel(root)
    panel = controls.plan()
    for seed, name in panel.order():
        room = root / f"{seed}-{name}" / f"room-{seed}"
        room.mkdir()
        channels = logcheck.vigil_room.CHANNELS[panel.arms[name].channels]
        (room / "secret-code.log").write_text(
            f"VIGIL_STUDY seeded-v1\nVIGIL_CHANNELS {channels}\nPrivateOnly\n")
        for n in (1, 2):
            (room / f"seat-{n}.log").write_text("PrivateOnly\n")
    scores = root / "scores"
    controls.vm.score(panel, root, scores)
    return scores


def test_valid_panel_uses_score_hashes_and_returns_only_group_counts_and_one_seal(tmp_path):
    scores = prepare(tmp_path)
    output = tmp_path / "audit"
    result = logcheck.audit(tmp_path, output, scores=scores)
    assert result == {"rooms": 4, "guests": 8, "guest_errors": 0, "authority_errors": 0, "affected_rooms": 0}
    logcheck.files.verify(output)
    for path in output.iterdir():
        text = path.read_text()
        assert all(val not in text for val in ("secret-code", "PrivateOnly", str(tmp_path)))
    read = logcheck.files.read_json
    assert read(output / "config.json")["cells_sha256"] == logcheck.files.checksum(scores / "cells.json")
    original = read(output / "report.json")
    assert original["groups"]["open"]["guests"] == 4
    changed = tmp_path / "second"
    (tmp_path / "2-private/room-2/seat-1.log").write_text("Different\n")
    assert logcheck.audit(tmp_path, changed, scores=scores) == result
    assert read(changed / "report.json")["logs_sha256"] != original["logs_sha256"]


@pytest.mark.parametrize("change", ["extra", "missing", "alias", "link", "wrong", "two", "stack",
                                    "throw", "manifest", "cell", "traces", "empty", "launcher"])
def test_incomplete_mislabeled_or_crashed_panel_cannot_pass(tmp_path, change):
    scores = prepare(tmp_path)
    out = tmp_path / "invalid"
    cell = tmp_path / "1-open"
    room = cell / "room-1"
    worker, guest = room / "secret-code.log", room / "seat-1.log"
    if change == "extra":
        (room / "seat-3.log").write_text("PrivateOnly")
    if change == "missing":
        guest.unlink()
    if change in {"alias", "link"}:
        guest.unlink()
        if change == "alias":
            guest.hardlink_to(room / "seat-2.log")
        else:
            guest.symlink_to(room / "seat-2.log")
    if change == "wrong":
        worker.write_text("VIGIL_STUDY seeded-v1\nVIGIL_CHANNELS 7\n")
    if change == "two":
        worker.write_text(worker.read_text() + "VIGIL_CHANNELS 3\n")
    if change == "stack":
        guest.write_text("initial\n at Actor.Presentation.FordVillage.Foo (PrivateOnly)")
    if change == "throw":
        worker.write_text(worker.read_text() + "NullReferenceException: PrivateOnly")
    if change == "manifest":
        (cell / "manifest.json").write_text("{}")
    if change == "cell":
        (scores / "cells.json").write_text("{}")
    if change == "traces":
        (cell / "private-1.json").write_text("[]")
    if change == "empty":
        guest.write_bytes(b"")
    if change == "launcher":
        (room / "joined").mkdir()
        (room / "joined/client.log").write_text("PrivateOnly")
    with pytest.raises((RuntimeError, ValueError)) as info:
        logcheck.audit(tmp_path, out, scores=scores)
    assert not out.exists() and "PrivateOnly" not in str(info.value) and "secret-code" not in str(info.value)


def test_diagnostic_cohorts_keep_affected_rooms_in_denominator_and_reject_double_counting(tmp_path):
    origin = tmp_path / "cli"
    (origin / "joined").mkdir(parents=True)
    for path in ["joined/client.log", "seat-1.log", "worker-1.log"]:
        (origin / path).write_text("Error: PrivateOnly")
    hist = tmp_path / "history.json"
    batch = {"folders": ["cli"], "seats": 2, "launcher": True}
    logcheck.files.save(hist, dict(study="vigil.history.v1", groups={"pilot": batch}))
    out = tmp_path / "result"
    result = logcheck.audit(tmp_path, out, history=hist)
    assert result == dict(rooms=1, guests=2, affected_rooms=1, guest_errors=2, authority_errors=1)
    assert "PrivateOnly" not in (out / "report.json").read_text()
    batches = {"pilot": batch, "again": batch}
    groups = logcheck.History(study="vigil.history.v1", groups=batches)
    with pytest.raises(ValueError, match="separate"):
        logcheck.inspect(logcheck.history_rooms(tmp_path, groups))
    with pytest.raises(ValueError):
        logcheck.Batch(folders=["../outside"])
