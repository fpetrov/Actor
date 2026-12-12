"""Exercise native startup failure paths without a game process."""
import asyncio
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vigil_room


class Connection:
    def __init__(self):
        self.ready = asyncio.Event()
        self.start = asyncio.Event()
        self.ended = set()
        self.exit = asyncio.Event()

    async def next_session(self, timeout):
        assert timeout == 70
        self.start.set()
        try:
            await self.ready.wait()
            return self
        finally:
            self.ended.add("connect")

    async def wait(self):
        try:
            await self.exit.wait()
            return -9
        finally:
            self.ended.add("wait")


@pytest.mark.asyncio
async def test_wait_for_lobby_does_not_wait_for_the_end_of_a_running_game(monkeypatch):
    c = Connection()
    c.ready.set()
    async def lobby(session, predicate):
        assert session is c
        assert not predicate(SimpleNamespace(stamp=SimpleNamespace(phase="day")))
        assert predicate(SimpleNamespace(stamp=SimpleNamespace(phase="lobby")))
    monkeypatch.setattr(vigil_room, "wait_watch", lobby)
    assert await asyncio.wait_for(vigil_room.join_guest(c, c, 4), 2) is c
    assert c.ended == {"connect", "wait"}
    assert not c.exit.is_set()


@pytest.mark.asyncio
async def test_stop_before_connection_closes_the_pending_waiter():
    c = Connection()
    c.exit.set()
    with pytest.raises(RuntimeError, match=r"guest 3 exited with status -9 during bridge connection"):
        await asyncio.wait_for(vigil_room.join_guest(c, c, 3), 2)
    assert c.ended == {"connect", "wait"}


@pytest.mark.asyncio
async def test_timeout_labels_the_correct_guest_and_phase(monkeypatch):
    c = Connection()
    c.ready.set()
    async def hang(*args):
        raise TimeoutError()
    monkeypatch.setattr(vigil_room, "wait_watch", hang)
    with pytest.raises(TimeoutError, match=r"guest 2 timed out during lobby observation"):
        await asyncio.wait_for(vigil_room.join_guest(c, c, 2), 2)
    assert c.ended == {"connect", "wait"}


@pytest.mark.asyncio
async def test_cancelling_boot_releases_both_waiters():
    c = Connection()
    launch = asyncio.create_task(vigil_room.join_guest(c, c, 1))
    await asyncio.wait_for(c.start.wait(), 2)
    launch.cancel()
    with pytest.raises(asyncio.CancelledError):
        await launch
    assert c.ended == {"connect", "wait"}
