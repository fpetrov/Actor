"""Retry a confirmed pre-connection SIGPIPE, preserving all evidence, before any agent acts."""
import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_matrix
import vigil_room
import vigil_social as social


def options(n=1):
    return SimpleNamespace(player=Path("client"), channels="personal", seats=4, lobby_retries=n)


def early():
    return vigil_room.GuestExit(2, -13, "bridge connection")


def install(monkeypatch, failures, *, mutate=None):
    calls = []
    monkeypatch.setattr(social.signal, "SIGPIPE", 13, raising=False)

    @asynccontextmanager
    async def room(player, output, *, seats, seed, channels):
        output.mkdir()
        (output / "broker.log").touch()
        (output / "authority-101.log").write_text("private room label")
        (output / "seat-1.log").write_text("guest")
        calls.append((player, seats, seed, channels))
        try:
            if failures:
                if mutate:
                    mutate(output)
                raise failures.pop(0)
            yield ["ready"]
        finally:
            calls.append("closed")
    monkeypatch.setattr(vigil_room, "room", room)
    return calls


@pytest.mark.asyncio
@pytest.mark.parametrize(("budget", "count"), [(0, 0), (1, 0), (1, 1), (2, 2)])
async def test_close_first_attempt_before_join_and_yield_once(tmp_path, monkeypatch, budget, count):
    calls = install(monkeypatch, [early() for _ in range(count)])
    async with social.lobby(options(budget), tmp_path, 41) as sessions:
        assert sessions == ["ready"]
        assert calls.count("closed") == count
    assert calls == [(Path("client"), 4, 41, "personal"), "closed"] * (count + 1)
    social.check_lobby(tmp_path, 41, 4, budget)
    receipt = tmp_path / "lobby-41.json"
    assert receipt.is_file() == bool(budget)
    if budget:
        journal = json.loads(receipt.read_text())
        assert len(journal) == count and "private room" not in receipt.read_text()
        for i, row in enumerate(journal, 1):
            failed = tmp_path / f"interrupted-41-{i}"
            assert row == json.loads((failed / "attempt.json").read_text())
            assert row["guest"] == 2 and row["status"] == -13
            assert (failed / "logs/authority-101.log").read_text() == "private room label"


@pytest.mark.asyncio
async def test_budget_exhaustion_does_not_discard_or_seal_last_failure(tmp_path, monkeypatch):
    calls = install(monkeypatch, [early(), early(), early()])
    with pytest.raises(vigil_room.GuestExit):
        async with social.lobby(options(2), tmp_path, 41):
            pytest.fail("The agents must not act")
    assert calls.count("closed") == 3
    assert (tmp_path / "room-41/seat-1.log").is_file()
    assert (tmp_path / "interrupted-41-2/attempt.json").is_file()
    assert not (tmp_path / "lobby-41.json").exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [
    TimeoutError(), asyncio.CancelledError(), RuntimeError("exit -13 during bridge connection"),
    vigil_room.GuestExit(2, -9, "bridge connection"), vigil_room.GuestExit(2, -13, "bridge readiness"),
    vigil_room.GuestExit(2, -13, "lobby observation"), vigil_room.GuestExit(2, -13, "roster confirmation"),
])
async def test_other_crashes_timeouts_and_cancellation_propagate(tmp_path, monkeypatch, failure):
    calls = install(monkeypatch, [failure])
    with pytest.raises(type(failure)):
        async with social.lobby(options(2), tmp_path, 41):
            pytest.fail("Unexpected repeat")
    assert calls.count("closed") == 1


@pytest.mark.asyncio
async def test_same_exception_from_inside_a_game_never_replays(tmp_path, monkeypatch):
    calls = install(monkeypatch, [])
    with pytest.raises(vigil_room.GuestExit):
        async with social.lobby(options(2), tmp_path, 41):
            raise early()
    assert calls.count("closed") == 1
    assert not list(tmp_path.glob("interrupted-*"))


@pytest.mark.asyncio
@pytest.mark.parametrize("mutate", [
    lambda d: (d / "seat-2.log").touch(),
    lambda d: (d / "seat-1.log").write_text("Fatal error"),
    lambda d: (d / "broker.log").unlink(),
    lambda d: (d / "seat-1.log").write_text(""),
    lambda d: (d / "extra.log").symlink_to(d / "seat-1.log"),
    lambda d: (d / "match.json").touch(),
    lambda d: (d.parent / "interrupted-41-1").mkdir(),
])
async def test_never_overwrite_or_suppress_native_evidence(tmp_path, monkeypatch, mutate):
    calls = install(monkeypatch, [early()], mutate=mutate)
    with pytest.raises((ValueError, FileExistsError)):
        async with social.lobby(options(), tmp_path, 41):
            pytest.fail("Unexpected retry")
    assert calls.count("closed") == 1 and (tmp_path / "room-41").is_dir()


@pytest.mark.asyncio
@pytest.mark.parametrize("mutate", [
    lambda d: (d / "interrupted-41-1/logs/seat-1.log").write_text("changed"),
    lambda d: (d / "interrupted-41-1/attempt.json").write_text("{}"),
    lambda d: (d / "lobby-41.json").write_text("[]"),
    lambda d: (d / "interrupted-41-2").mkdir(),
])
async def test_recheck_preconnection_diagnostics(tmp_path, monkeypatch, mutate):
    install(monkeypatch, [early()])
    async with social.lobby(options(), tmp_path, 41):
        pass
    with pytest.raises(ValueError):
        social.check_lobby(tmp_path, 41, 4, 0)
    mutate(tmp_path)
    with pytest.raises(ValueError):
        social.check_lobby(tmp_path, 41, 4, 1)


def test_limit_is_strict_and_part_of_the_plan_without_changing_prior_plans():
    panel = {"study": "vigil.panel.v1", "seats": 4, "seconds": 285, "order_seed": 1, "seeds": [41, 42],
             "reference": "a", "arms": {"a": {"channels": "personal"}, "b": {"channels": "local"}}}
    legacy = vigil_matrix.Panel.model_validate(panel)
    assert "lobby_retries" not in legacy.model_dump()
    assert "lobby_retries" not in legacy.settings(41, "a", {})
    for n in (1, 2):
        plan = vigil_matrix.Panel.model_validate(dict(panel, lobby_retries=n))
        assert plan != legacy and plan.model_dump()["lobby_retries"] == n
        assert plan.settings(42, "b", {})["lobby_retries"] == n
    for bad in (True, -1, 3, "1", 1.0):
        with pytest.raises(ValueError):
            social.retry_limit(bad)
        with pytest.raises(ValueError):
            vigil_matrix.Panel.model_validate(dict(panel, lobby_retries=bad))
