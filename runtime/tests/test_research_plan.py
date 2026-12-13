"""A resumed or simultaneous writer can only accept the same complete study plan."""
from concurrent.futures import ThreadPoolExecutor
import os
import threading

import pytest

from actor_research import artifacts as files


PLAN = dict(title="Ночная смена", arms=[True, False], seeds=list(range(32)), time=1.0)


@pytest.mark.parametrize("conflict", [False, True])
def test_four_simultaneous_shards_must_agree_on_one_plan(tmp_path, monkeypatch, conflict):
    path = tmp_path / "panel.json"
    ready = threading.Barrier(4, timeout=10)
    link = os.link

    def publish(stage, target):
        # Force the losing race without relying on the scheduler's timing.
        assert target == path and not target.exists()
        files.check_plan(stage, files.read_json(stage))
        ready.wait()
        link(stage, target)

    def writer(i):
        plan = dict(PLAN, arms=[1, False]) if conflict and i % 2 else PLAN
        try:
            files.pin_plan(path, plan)
        except ValueError as e:
            assert "plan" in str(e)
            return None
        return files.canonical(plan)

    monkeypatch.setattr(files.os, "link", publish)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(writer, range(4)))
    assert results.count(None) == (2 if conflict else 0)
    assert {r for r in results if r} == {files.canonical(files.read_json(path))}
    assert list(tmp_path.iterdir()) == [path]


def test_interruption_before_link_leaves_nothing_to_resume(tmp_path, monkeypatch):
    path = tmp_path / "panel.json"

    def crash(stage, target):
        files.check_plan(stage, PLAN)
        assert not target.exists()
        raise InterruptedError()

    with monkeypatch.context() as m:
        m.setattr(files.os, "link", crash)
        with pytest.raises(InterruptedError):
            files.pin_plan(path, PLAN)
    with pytest.raises(ValueError):
        files.check_plan(path, PLAN)
    assert list(tmp_path.iterdir()) == []
    files.pin_plan(path, PLAN)
    files.save(tmp_path / "expected", PLAN)
    assert path.read_bytes() == (tmp_path / "expected").read_bytes()


@pytest.mark.parametrize("change", [dict(time=1), dict(arms=[1, False]), dict(extra=None), dict(seeds=[1])])
def test_restart_reuses_matching_file_and_rejects_type_drift(tmp_path, change):
    path = tmp_path / "plan.json"
    files.pin_plan(path, PLAN)
    before = (path.stat(), path.read_bytes())
    files.pin_plan(path, dict(reversed(PLAN.items())))
    with pytest.raises(ValueError):
        files.pin_plan(path, dict(PLAN, **change))
    assert path.stat().st_ino == before[0].st_ino
    assert path.stat().st_mtime_ns == before[0].st_mtime_ns and path.read_bytes() == before[1]


@pytest.mark.parametrize("plan", [dict(data="a"*1_048_576), dict(seed=float("nan"))])
def test_unreadable_new_plan_does_not_reserve_a_name(tmp_path, plan):
    with pytest.raises(ValueError):
        files.pin_plan(tmp_path / "plan.json", plan)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("initial", ['{"a":1,"a":2}', "", "{", "[]"])
def test_invalid_existing_plan_cannot_be_overwritten(tmp_path, initial):
    path = tmp_path / "plan.json"
    path.write_text(initial)
    with pytest.raises(ValueError):
        files.pin_plan(path, PLAN)
    assert path.read_text() == initial


@pytest.mark.parametrize("dangling", [False, True])
def test_do_not_accept_indirect_or_retargetable_plans(tmp_path, dangling):
    path, other = tmp_path / "plan.json", tmp_path / "other"
    if not dangling:
        files.save(other, PLAN)
    try:
        path.symlink_to(other)
    except OSError:
        pytest.skip("No symlink permission on this filesystem")
    with pytest.raises(ValueError):
        files.pin_plan(path, PLAN)
    assert path.is_symlink() and other.exists() != dangling
