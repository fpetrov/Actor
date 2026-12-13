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
    with pytest.raises(vigil_room.GuestExit, match=r"guest 3 exited with status -9 during bridge connection") as failure:
        await asyncio.wait_for(vigil_room.join_guest(c, c, 3), 2)
    assert (failure.value.number, failure.value.status, failure.value.stage) == (3, -9, "bridge connection")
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


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario,channels", [("match", "personal"), ("council", "local"), ("smoke", "meeting")])
async def test_council_camera_cannot_be_enabled_without_a_speaking_meeting(tmp_path, scenario, channels):
    out = tmp_path / "captures"
    with pytest.raises(SystemExit) as error:
        await vigil_room.main(["--player", str(tmp_path / "missing"), "--output", str(out),
                               "--scenario", scenario, "--channels", channels, "--council-display", "960x540"])
    assert error.value.code == 2 and not out.exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("unsupported", [dict(display=None), dict(time_frames=True), dict(channels="local"),
                                         dict(launcher_seconds=30)])
async def test_read_only_council_view_is_isolated_from_other_room_probes(tmp_path, unsupported):
    out = tmp_path / "conflict"
    options = dict(display="1280x720", council_frames=True, seed=665)
    options.update(unsupported)
    with pytest.raises(ValueError, match="Council capture"):
        async with vigil_room.room(Path(sys.executable), out, **options):
            pytest.fail("Conflict reached the broker")
    assert not out.exists()


class LobbySeat:
    """Stand-in for one subprocess and, when managed here, its session."""

    def __init__(self, players):
        self.players = players
        self.closed = asyncio.Event()
        self.returncode = None
        self.world = SimpleNamespace(changed=asyncio.Condition())
        self.monitoring = asyncio.Event()
        self.release = asyncio.Event()
        self.finished = False
        self.on_cleanup = None

    async def wait(self):
        self.monitoring.set()
        try:
            await self.release.wait()
            return self.returncode
        finally:
            self.finished = True
            if self.on_cleanup:
                self.on_cleanup()

    async def update(self, n):
        async with self.world.changed:
            self.players = n
            self.world.changed.notify_all()


@pytest.fixture
def roster(monkeypatch):
    monkeypatch.setattr(vigil_room, "state", lambda s: s)
    return [LobbySeat(3), LobbySeat(2), LobbySeat(3)]


async def assembling(seats, owned=3):
    task = asyncio.create_task(vigil_room.confirm_roster(seats[:owned], seats, 3))
    await asyncio.wait_for(seats[-1].monitoring.wait(), 1)
    return task


@pytest.mark.asyncio
@pytest.mark.parametrize("owned", [2, 3])
async def test_roster_waits_for_one_consistent_view_even_if_an_earlier_seat_falls_behind(roster, owned):
    task = await assembling(roster, owned)
    await roster[0].update(2)
    await roster[1].update(3)
    await asyncio.sleep(0)
    assert not task.done()
    await roster[0].update(3)
    await asyncio.wait_for(task, 1)
    assert all(c.finished and c.returncode is None and not c.closed.is_set() for c in roster)


@pytest.mark.asyncio
async def test_already_counted_session_closed_without_a_world_update(roster):
    task = await assembling(roster)
    roster[0].closed.set()
    with pytest.raises(RuntimeError, match="guest 1 disconnected during roster confirmation"):
        await asyncio.wait_for(task, 1)
    assert all(c.finished for c in roster)


@pytest.mark.asyncio
@pytest.mark.parametrize(("owned", "status"), [(2, 0), (2, -13), (3, -9)])
async def test_guest_exit_during_roster_sync_keeps_the_number_and_stage(roster, owned, status):
    task = await assembling(roster, owned)
    roster[-1].returncode = status
    roster[-1].release.set()
    with pytest.raises(vigil_room.GuestExit) as exit_info:
        await asyncio.wait_for(task, 1)
    e = exit_info.value
    assert (e.number, e.stage, e.status) == (3, "roster confirmation", status)
    assert all(c.finished for c in roster)


@pytest.mark.asyncio
async def test_late_change_while_releasing_monitors_blocks_handoff(roster):
    task = await assembling(roster)
    roster[-1].on_cleanup = lambda: setattr(roster[0], "players", 2)
    await roster[1].update(3)
    with pytest.raises(RuntimeError, match=r"Lobby changed before handoff at seats \[1\]"):
        await asyncio.wait_for(task, 1)
    assert all(c.finished for c in roster)


@pytest.mark.asyncio
async def test_roster_timeout_reports_only_the_missing_numbers(roster):
    roster[0].players = 2
    with pytest.raises(TimeoutError, match=r"timed out at seats \[1, 2\]"):
        await vigil_room.confirm_roster(roster, roster, 3, timeout=.02)
    assert all(c.finished for c in roster)


@pytest.mark.asyncio
async def test_cancelling_roster_wait_releases_monitors_and_leaves_clients_alone(roster):
    task = await assembling(roster)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert all(c.finished and c.returncode is None and not c.closed.is_set() for c in roster)


@pytest.mark.asyncio
async def test_malformed_roster_never_starts_monitoring(roster):
    with pytest.raises(ValueError):
        await vigil_room.confirm_roster(roster[:1], roster, 3)
    assert not any(c.monitoring.is_set() for c in roster)
