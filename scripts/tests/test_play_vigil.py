"""The visible human is outside the Runtime. A window closing revokes the other seats."""
import asyncio
from contextlib import asynccontextmanager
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
    for bad in (["--watch", "--name", "Мир"], ["--watch", "--role", "vampire"], ["--role", "host"],
                ["--output", str(tmp_path)], ["--seconds", "12"],
                ["--seats", "9"], ["--model", str(exe)]):
        with pytest.raises(SystemExit):
            play.options([*args, *bad])


@pytest.mark.parametrize("role,seed", [(None, None), ("werewolf", 2632), ("vampire", 2614)])
@pytest.mark.parametrize("outcome", ["complete", "left", "unconfirmed", "native_error"])
async def test_practice_draw_is_local_and_does_not_change_the_agents(tmp_path, monkeypatch, role, seed, outcome):
    args = play.options(["--player", __file__, "--output", str(tmp_path / "session"), "--varied",
                         *(["--role", role] if role else [])])

    @asynccontextmanager
    async def room(player, directory, seats, **options):
        assert options == {"seed": seed, "window": args.window}
        assert args.window.names(seats)[-1] == "Иней"
        args.window.process = object()
        yield [object()] * (seats - 1)
        if outcome == "native_error":
            raise RuntimeError("native log failure")
        if seed and outcome in ("left", "unconfirmed"):
            raise play.local.UnseededRoom("draw missing")

    async def follow(sessions, settings):
        assert len(sessions) == 3 and settings.lineup == play.strategy.varied(3)
        return None if outcome in ("left", "native_error") else {"passed": True}

    monkeypatch.setattr(play.local, "room", room)
    monkeypatch.setattr(play, "follow", follow)
    if outcome == "native_error":
        with pytest.raises(RuntimeError, match="native log failure"):
            await play.run(args)
    elif seed and outcome == "unconfirmed":
        with pytest.raises(play.local.UnseededRoom):
            await play.run(args)
    else:
        assert bool(await play.run(args)) == (outcome != "left")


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
@pytest.mark.parametrize("mode", ["human", "muted", "batch", "display"])
async def test_audio_is_limited_to_the_interactive_window_and_human_gets_no_token(tmp_path, monkeypatch, mode):
    local = play.local
    calls, closed = [], []
    class Process:
        returncode = None
        def terminate(self):
            self.returncode = 0
            closed.append(self)
        async def wait(self):
            if self.returncode is None:
                await asyncio.Future()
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

    async def fresh(*args): return NS(closed=asyncio.Event())

    monkeypatch.setattr(local, "rooms", listing)
    monkeypatch.setattr(local, "port", lambda _: 12346)
    monkeypatch.setattr(local, "join_guest", fresh)
    monkeypatch.setattr(local, "wait_watch", fresh)
    monkeypatch.setattr(local, "RuntimeServer", Server)
    monkeypatch.setattr(local, "state", lambda s: NS(players=2))
    monkeypatch.setattr(local, "check_native_logs", lambda *a: None)
    monkeypatch.setattr(local.asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setenv("ACTOR_BRIDGE_TOKEN", "external")
    w = Window(human="Веста", mute=mode == "muted") if mode in ("human", "muted") else None
    display = local.SIZES[0] if mode == "display" else None
    async with local.room(Path(__file__), tmp_path / "local", 2, window=w, display=display) as sessions:
        (_, env), (other, agent), (shown, human) = calls
        assert env["FORD_QUIET"] == env["FORD_LOOPBACK_ONLY"] == "1"
        assert "--actor-endpoint" in other and agent["ACTOR_BRIDGE_TOKEN"] != "external"
        assert other.count("-disableaudio") == 1
        assert ("-batchmode" in other) == (mode != "display")
        assert human.get("FORD_QUIET") is None
        assert shown.count("-disableaudio") == (mode != "human")
        if w:
            assert len(sessions) == 1 and w.process
            assert "ACTOR_BRIDGE_TOKEN" not in human and "--control-mode" not in shown
            assert "--actor-endpoint" not in shown and "--ford-join" in shown and "Веста" in shown
        else:
            assert len(sessions) == 2 and "-batchmode" in shown
    assert len(closed) == 3 and (not w or w.process in closed)


def test_lineup_in_lobby_order_is_loaded_before_launch_and_only_counts_agents(tmp_path):
    app = tmp_path / "Vigil"
    app.touch()
    paths = []
    profiles = play.strategy.varied(4)
    for i, p in enumerate(profiles):
        path = tmp_path / f"{i}.json"
        path.write_bytes(p.encode())
        paths.append(str(path))
    base = ["--player", str(app)]
    assert play.options(base + ["--varied"]).lineup == profiles[:3]
    assert play.options(base + ["--watch", "--varied"]).lineup == profiles
    assert play.options(base + ["--model", paths[0]]).lineup == (profiles[0],) * 3
    assert play.options(base + ["--watch", "--lineup", *paths]).lineup == profiles
    requested = [paths[2], paths[0], paths[2]]
    settings = play.options(base + ["--name", "Гость", "--lineup", *requested])
    Path(paths[2]).write_bytes(b"changed")
    assert settings.lineup == (profiles[2], profiles[0], profiles[2])
    assert settings.lineup[0].open() is not settings.lineup[-1].open()
    for bad in (["--model", paths[0], "--varied"], ["--varied", "--lineup", *paths],
                ["--lineup", paths[0]], ["--lineup", *requested], ["--lineup", *paths],
                ["--watch", "--lineup", paths[0], paths[1], paths[1]]):
        with pytest.raises(SystemExit):
            play.options(base + bad)


@pytest.mark.asyncio
async def test_reject_lineup_mistakes_before_starting_a_room():
    team = play.strategy.varied(2)
    for options in (dict(lineup=team, brain="vigil-local"), dict(lineup=team, model="also.json"),
                    dict(lineup=team[:1]), dict(lineup=("one.json", "two.json"))):
        with pytest.raises(ValueError, match="per controlled seat"):
            await play.local.match([object(), object()], 10, **dict({"brain": "vigil-company"}, **options))


def test_local_model_is_checked_before_creating_a_private_room(tmp_path, monkeypatch):
    from actor_research import qwen

    path = tmp_path / "model"
    path.mkdir()
    monkeypatch.setattr(qwen, "FILES", {"config.json": (2, "unit")})
    args = ["--player", __file__, "--local", str(path), "--mute"]
    with pytest.raises(SystemExit):
        play.options(args)
    (path / "config.json").write_bytes(b"{}")
    opts = play.options([*args, "--watch"])
    assert opts.local == path.resolve() and opts.window.mute and opts.lineup is None
    for extra in [["--varied"], ["--model", __file__], ["--lineup", __file__]]:
        with pytest.raises(SystemExit):
            play.options(args + extra)


async def test_only_local_players_may_share_weights():
    for extra in (dict(brain="vigil-company"), dict(brain="vigil-pilot"),
                  dict(brain="vigil-local", lineup=play.strategy.varied(2))):
        with pytest.raises(ValueError, match="Only local"):
            await play.local.match([object(), object()], 10, share_model=True, **extra)


async def test_watch_uses_one_scorer_for_all_controlled_seats(monkeypatch):
    sessions = [object()] * 4
    settings = NS(seats=4, watch=True, seconds=180, local=Path("weights"))

    async def seats(group):
        assert group is sessions

    async def match(group, duration, **options):
        assert group is sessions and duration == 180
        assert options == dict(brain="vigil-local", share_model=True, model=settings.local)
        return {"passed": True, "shared_model": dict(completed=7, tokens=915, failed=False),
                "advice": dict(accepted=4)}

    monkeypatch.setattr(play, "seats", seats)
    monkeypatch.setattr(play.local, "match", match)
    monkeypatch.setattr(play.local, "state", lambda s: NS(players=4))
    assert (await play.game(sessions, settings))["passed"]


@pytest.mark.parametrize("path", [
    "build/ford-flat/Vigil.app/Contents/MacOS/Vigil", "build/ford-windows/Vigil.exe",
    "build/vigil/Vigil.app/Contents/MacOS/Vigil", "build/vigil/Vigil.exe",
])
def test_local_table_and_doctor_find_the_same_single_build(tmp_path, monkeypatch, path):
    from actor_runtime.launching import resolve_client
    from actor_vigil.launcher import game_profile

    monkeypatch.chdir(tmp_path)
    host = "win32" if path.endswith(".exe") else "darwin"
    monkeypatch.setattr("actor_vigil.launcher.sys", NS(platform=host))
    monkeypatch.delenv("ACTOR_GAME_CLIENT", raising=False)
    binary = tmp_path / path
    binary.parent.mkdir(parents=True)
    binary.touch(mode=0o755)
    client, proof = resolve_client(game_profile())
    assert proof["integrity"] == "unverified_local"
    assert play.options(["--mute"]).player == client == binary
    assert all(p.endswith(".exe") == (host == "win32") for p in game_profile().client_candidates)


def test_override_wins_and_failed_manifest_never_falls_through(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    local = tmp_path / "build/ford-flat/Vigil.app/Contents/MacOS/Vigil"
    local.parent.mkdir(parents=True)
    local.touch(mode=0o755)
    custom = tmp_path / "test version"
    custom.touch(mode=0o755)
    monkeypatch.setenv("ACTOR_GAME_CLIENT", str(custom))
    assert play.options(["--mute"]).player == custom
    assert play.options(["--player", str(local)]).player == local
    (tmp_path / "client-manifest.json").write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit):
        play.options(["--mute"])

@pytest.mark.asyncio
@pytest.mark.parametrize("issue", ["recover", "first", "repeat", "later", "code", "timeout", "log",
                                   "error", "unknown", "explicit", "watch", "window", "human", "cancel"])
async def test_only_one_clean_pre_window_retry_keeps_the_original_logs(tmp_path, monkeypatch, issue):
    monkeypatch.setattr(play.local, "ROOT", tmp_path)
    monkeypatch.setattr(play.signal, "SIGPIPE", 13, raising=False)
    args = play.options(["--player", __file__, "--mute", "--varied",
                         *(["--watch"] if issue == "watch" else ["--role", "werewolf"]),
                         *(["--output", str(tmp_path / "custom")] if issue == "explicit" else [])])
    tried = []
    closed = []
    played = []

    @asynccontextmanager
    async def room(player, directory, seats, **options):
        assert args.window.process is None and args.window.mute
        assert len(tried) == len(closed)
        assert options["seed"] == (None if issue == "watch" else 2632)
        directory.mkdir()
        tried.append(directory)
        try:
            (directory / "broker.log").touch()
            if len(tried) == 2 and issue != "repeat":
                args.window.process = object()
                yield [object()] * (seats - 1)
                return
            if issue != "first":
                (directory / "owner-0.log").write_text("connected")
                (directory / "seat-1.log").write_text("Fatal error" if issue == "error" else "ok")
            if issue == "log":
                (directory / "seat-2.log").touch()
            if issue == "unknown":
                (directory / "receipt.json").touch()
            if issue == "window":
                args.window.process = object()
            if issue == "timeout":
                raise TimeoutError
            if issue == "cancel":
                raise asyncio.CancelledError
            number = seats if issue == "human" else 1 if issue == "first" else 2
            raise play.local.GuestExit(number, -9 if issue == "code" else -13,
                                       "bridge readiness" if issue == "later" else "bridge connection")
        finally:
            closed.append(directory)

    async def playing(sessions, settings):
        played.append(len(sessions))
        assert settings.lineup == play.strategy.varied(3)
        return dict(passed=True)

    async def observe(sessions, human, follow):
        return await follow, None

    monkeypatch.setattr(play.local, "room", room)
    monkeypatch.setattr(play, "follow", playing)
    monkeypatch.setattr(play.stats, "observe", observe)
    if issue in ("first", "recover"):
        assert (await play.run(args))["passed"]
        assert played == [3]
    else:
        exc = {"timeout": TimeoutError, "cancel": asyncio.CancelledError}.get(issue, play.local.GuestExit)
        with pytest.raises(exc):
            await play.run(args)
        assert not played
    assert len(set(tried)) == len(tried) == (2 if issue in ("first", "recover", "repeat") else 1)
    assert tried == closed and all((path / "broker.log").is_file() for path in tried)
