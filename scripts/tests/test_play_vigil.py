"""The visible human is outside the Runtime. A window closing revokes the other seats."""
import asyncio
from pathlib import Path
import sys
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import play_vigil as play
from vigil_room import Window


def test_window_and_names():
    for human in ("леВ", "Иней", None):
        for n in range(2, 9):
            w = Window(human=human)
            names = w.names(n)
            assert len(names) == len({name.casefold() for name in names}) == n
            if human is not None:
                assert names[-1] == human
            for number in range(1, n+1):
                flags = w.render(number, n)
                shown = number == (1 if human is None else n)
                assert ("-batchmode" not in flags) == ("-disableaudio" not in flags) == shown
                assert ("-screen-width" in flags) == shown
                assert "-disableaudio" in Window(human=human, mute=True).render(number, n)


@pytest.mark.parametrize("name", ["", " x", " x ", "a\nb", "--ford-create", "Я" * 19, "И·я", "🧵", "<tag>"])
def test_only_plain_player_names(name):
    with pytest.raises(ValueError):
        Window(human=name)


def test_cli_defaults_to_player_and_requires_a_fresh_path(tmp_path):
    app = tmp_path / "Vigil.app"
    exe = app / "Contents/MacOS/Vigil"
    exe.parent.mkdir(parents=True)
    exe.touch()
    args = ["--player", str(app)]
    manual = play.options(args)
    assert manual.player == exe and manual.seats == 4 and manual.window.human == "Иней"
    spectator = play.options([*args, "--watch", "--mute"])
    assert spectator.window.human is None and spectator.window.mute
    for bad in (["--watch", "--name", "Мир"], ["--output", str(tmp_path)], ["--seconds", "12"],
                ["--seats", "9"], ["--model", str(exe)]):
        with pytest.raises(SystemExit):
            play.options([*args, *bad])


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["watch", "play", "left", "stop", "fail", "terminal"])
async def test_window_lifecycle(monkeypatch, mode):
    started = asyncio.Event()
    closed = set()
    async def game(*args):
        started.set()
        try:
            if mode == "terminal":
                return {"winner": "village"}
            await asyncio.Future()
        finally:
            closed.add("game")

    async def window():
        await started.wait()
        try:
            if mode == "terminal":
                await asyncio.sleep(.01)
            if mode in ("left", "stop"):
                await asyncio.Future()
            return int(mode == "fail")
        finally:
            closed.add("window")

    async def leave(*args, **kwargs):
        await started.wait()
        try:
            if mode != "left":
                await asyncio.Future()
        finally:
            closed.add("leave")

    monkeypatch.setattr(play, "game", game)
    monkeypatch.setattr(play.local, "wait_watch", leave)
    opts = NS(window=NS(process=NS(wait=window)), watch=mode == "watch", seats=2, seconds=120)
    task = asyncio.create_task(play.follow([object()], opts))
    await started.wait()
    await asyncio.sleep(0)
    if mode == "stop":
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    elif mode == "fail":
        with pytest.raises(RuntimeError):
            await task
    else:
        output = await asyncio.wait_for(task, .5)
        assert bool(output) == (mode == "terminal")
    assert closed == ({"game", "window"} if opts.watch else {"game", "window", "leave"})


@pytest.mark.asyncio
async def test_human_join_has_no_runtime_endpoint_or_token(tmp_path, monkeypatch):
    local = play.local
    calls, closed = [], []
    class Process:
        returncode = None
        def terminate(self):
            self.returncode = 0
            closed.append(self)
        async def wait(self):
            return self.returncode

    async def spawn(*args, **kwargs):
        calls.append((args, kwargs["env"]))
        return Process()

    class Server:
        port = 12345
        def __init__(self, *a, **kw): pass
        async def start(self): pass
        async def stop(self): pass

    async def listing(*args):
        return [{"code": "TEST22"}] if len(calls) > 1 else []

    async def fresh(*args): return object()

    monkeypatch.setattr(local, "rooms", listing)
    monkeypatch.setattr(local, "port", lambda _: 12346)
    monkeypatch.setattr(local, "join_guest", fresh)
    monkeypatch.setattr(local, "wait_watch", fresh)
    monkeypatch.setattr(local, "RuntimeServer", Server)
    monkeypatch.setattr(local, "state", lambda s: NS(players=2))
    monkeypatch.setattr(local, "check_native_logs", lambda *a: None)
    monkeypatch.setattr(local.asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setenv("ACTOR_BRIDGE_TOKEN", "external")
    w = Window(human="Веста")
    async with local.room(Path(__file__), tmp_path / "local", 2, window=w) as sessions:
        assert len(sessions) == 1 and w.process
        (_, env), (other, agent), (shown, human) = calls
        assert env["FORD_QUIET"] == env["FORD_LOOPBACK_ONLY"] == "1"
        assert "--actor-endpoint" in other and agent["ACTOR_BRIDGE_TOKEN"] != "external"
        assert "ACTOR_BRIDGE_TOKEN" not in human and "--control-mode" not in shown
        assert "--actor-endpoint" not in shown and "--ford-join" in shown and "Веста" in shown
        assert human.get("FORD_QUIET") is None and "-disableaudio" not in shown
    assert len(closed) == 3 and w.process in closed
