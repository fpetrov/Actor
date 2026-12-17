"""Bounded local room for exercising the real Vigil client, authority and Actor bridge.

Only loopback URLs and our own child processes are used. Each agent has its
own RuntimeServer and owner credential. A coordinator may grade both seats
after the match but a policy receives just its own RuntimeSession.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
import json
import math
import os
from pathlib import Path
import re
import secrets
import socket
import sys
import time
import urllib.request

from actor.core.v1 import actor_pb2 as core
from actor_runtime.extensions import ExtensionRegistry
from actor_runtime.brains import BrainRegistry
from actor_runtime.episodes import EpisodeLimits, MatchEpisodeController, MatchPolicyRegistry
from actor_runtime.server import RuntimeServer
from actor_runtime.skills import SkillRegistry, SkillScheduler, skill_lanes
from actor_vigil import ACT, COUNCIL, NAVIGATE, WATCH, WORK, morning, pb
from actor_vigil.actions import printable

ROOT = Path(__file__).resolve().parents[1]
CHANNELS = {"meeting": 1, "local": 2, "both": 3, "personal": 7}
SIZES = ("1280x720", "960x540", "640x360", "1600x900")
NATIVE_FAILURE = re.compile(
    rb"^(?:Unhandled Exception:|(?:[\w.]+)?Exception:|Fatal error|Crash!!!|Assertion failed|Error:|"
    rb"VIGIL_\w+_ERROR\b|\s*at Actor\.Presentation\.FordVillage\.)")


def native_process_logs(output: Path, seats: int, launcher: bool):
    """Enumerate exactly the expected processes, with the authority first."""
    if type(seats) is not int or not 2 <= seats <= 8 or type(launcher) is not bool:
        raise ValueError("Invalid process count")
    workers = [p for p in output.glob("*-*.log") if not p.name.startswith("seat-")]
    guests = [output / f"seat-{i+1}.log" for i in range(seats - int(launcher))]
    joined = output / "joined/client.log"
    if (set(output.glob("seat-*.log")) != set(guests) or joined.exists() != launcher):
        raise RuntimeError("Native process set differs from the requested guest count")
    if launcher:
        guests.append(joined)
    if len(workers) != 1:
        raise RuntimeError("Expected a single isolated authority log")
    paths = (*workers, *guests)
    for number, path in enumerate(paths):
        if path.is_symlink() or path.parent.is_symlink() or not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError(f"Missing native log for process {number}")
    if len({(p.stat().st_dev, p.stat().st_ino) for p in paths}) != len(paths):
        raise RuntimeError("Each native process must have a separate log")
    return paths


def first_native_error(path: Path):
    with path.open("rb") as stream:
        for line, data in enumerate(stream, 1):
            if NATIVE_FAILURE.match(data):
                return line


def interrupted_lobby_logs(path: Path, guest: int):
    """Validate a clean, incomplete start after every native process has stopped."""
    if (type(guest) is not int or not 1 <= guest <= 8
            or not path.is_dir() or path.is_symlink()):
        raise ValueError("Expected a local lobby log folder")
    logs = sorted(path.iterdir())
    if not logs or any(p.is_symlink() or not p.is_file() or p.suffix != ".log" for p in logs):
        raise ValueError("Unexpected lobby files")
    seats = {p.name for p in logs if p.name.startswith("seat-")}
    hosts = [p for p in logs if p.name not in seats and p.name != "broker.log"]
    if (not (path / "broker.log").is_file() or len(hosts) > 1
            or guest > 1 and (not hosts or any(p.stat().st_size == 0 for p in logs if p.name != "broker.log"))
            or len({(p.stat().st_dev, p.stat().st_ino) for p in logs}) != len(logs)):
        raise ValueError("Unexpected lobby process logs")
    if seats != {f"seat-{i}.log" for i in range(1, guest)} or any(first_native_error(p) for p in logs):
        raise ValueError("Guest already logged or native errors found in lobby")
    return logs


def check_native_logs(output: Path, seats: int, launcher: bool):
    """Check every guest and the worker before issuing a valid study result."""
    paths = native_process_logs(output, seats, launcher)
    for number, path in enumerate(paths):
        if line := first_native_error(path):
            # Never copy a player-supplied string or a code into the public report.
            raise RuntimeError(f"Native gameplay error in process {number} at line {line}")
    return paths[0]


def port(kind: int) -> int:
    with socket.socket(socket.AF_INET, kind) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


async def stop(process):
    if process.returncode is not None:
        return
    try:
        process.terminate()
        await asyncio.wait_for(process.wait(), 12)
    except ProcessLookupError:
        await process.wait()
    except TimeoutError:
        process.kill()
        await process.wait()


async def wait_until(predicate, timeout: float, label: str, processes=()):
    async with asyncio.timeout(timeout):
        while not (value := predicate()):
            if any(p.returncode is not None for p in processes):
                raise RuntimeError(f"Local process exited while waiting for {label}")
            await asyncio.sleep(.03)
        return value


async def rooms(api, broker):
    # Listing never leaves the isolated broker. Do not inherit HTTP proxies.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler())

    def query():
        with opener.open(api + "/rooms", timeout=1) as response:
            return json.load(response)["rooms"]

    async with asyncio.timeout(15):
        while broker.returncode is None:
            try:
                return await asyncio.to_thread(query)
            except OSError:
                await asyncio.sleep(.1)
        raise RuntimeError("Local room broker failed to start")


def state(session):
    return session.world.latest(pb.WatchObservation, capability_id=WATCH)


def work(session):
    return session.world.latest(pb.WorkObservation, capability_id=WORK)


async def wait_watch(session, predicate, *, timeout=10):
    async with asyncio.timeout(timeout):
        async with session.world.changed:
            while True:
                if session.closed.is_set():
                    raise RuntimeError("Local player disconnected")
                view = state(session)
                if view is not None and predicate(view):
                    return view
                await session.world.changed.wait()


class UnseededRoom(RuntimeError):
    """The authority did not confirm a requested draw, e.g. if nobody started the watch."""


class GuestExit(RuntimeError):
    """Native process exit while assembling a lobby, before returning the sessions."""

    def __init__(self, number, status, stage):
        self.number, self.status, self.stage = number, status, stage
        super().__init__(f"Vigil guest {number} exited with status {status} during {stage}")


async def join_guest(server, client, number):
    """Fail promptly on an early native exit, even before the first log file."""
    stage = "bridge connection"

    async def lobby():
        nonlocal stage
        session = await server.next_session(timeout=70)
        stage = "bridge readiness"
        await asyncio.wait_for(session.ready.wait(), 10)
        stage = "lobby observation"
        await wait_watch(session, lambda v: v.stamp.phase == "lobby")
        return session

    joined, stopped = asyncio.create_task(lobby()), asyncio.create_task(client.wait())
    try:
        done, _ = await asyncio.wait((joined, stopped), return_when=asyncio.FIRST_COMPLETED)
        if stopped in done:
            raise GuestExit(number, stopped.result(), stage)
        try:
            return joined.result()
        except TimeoutError as exc:
            raise TimeoutError(f"Vigil guest {number} timed out during {stage}") from exc
    finally:
        # The room owns cleanup of both the process and the RuntimeServer.
        for task in (joined, stopped):
            task.cancel()
        await asyncio.gather(joined, stopped, return_exceptions=True)


async def confirm_roster(sessions, clients, seats, *, timeout=10):
    """Require a full roster in every live owner's latest view before handing out control."""
    if len(clients) != seats or len(sessions) not in (seats, seats - 1) or not sessions:
        raise ValueError("Missing local lobby participant")

    def missing():
        return [n for n, session in enumerate(sessions, 1)
                if (view := state(session)) is None or view.players != seats]

    async def ready():
        # An earlier observation can go stale as other clients connect.
        # Recheck all seats together whenever the first lagging one catches up.
        while waiting := missing():
            await wait_watch(sessions[waiting[0] - 1], lambda view: view.players == seats, timeout=timeout)

    # A closed session need not publish another world update. Also monitor
    # the final human / CLI process, which has no session in this interpreter.
    roster = asyncio.create_task(ready())
    monitors = [asyncio.create_task(s.closed.wait()) for s in sessions]
    monitors.extend(asyncio.create_task(p.wait()) for p in clients)
    tasks = [roster, *monitors]
    try:
        done, _ = await asyncio.wait(tasks, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    # Do not suspend between this last check and the room's yield.
    for number, client in enumerate(clients, 1):
        if client.returncode is not None:
            raise GuestExit(number, client.returncode, "roster confirmation")
    for number, session in enumerate(sessions, 1):
        if session.closed.is_set():
            raise RuntimeError(f"Vigil guest {number} disconnected during roster confirmation")
    for monitor in done - {roster}:
        monitor.result()
    try:
        if roster not in done:
            raise TimeoutError()
        roster.result()
    except TimeoutError:
        raise TimeoutError(f"Roster confirmation timed out at seats {missing()}") from None
    if waiting := missing():
        raise RuntimeError(f"Lobby changed before handoff at seats {waiting}")


@dataclass
class Window:
    """One visible client. A human receives neither an Actor lease nor a token."""

    human: str | None = None
    size: str = SIZES[0]
    mute: bool = False
    process: asyncio.subprocess.Process | None = field(init=False, default=None)

    def __post_init__(self):
        name = self.human
        if (self.size not in SIZES or type(self.mute) is not bool or name is not None
                and (not isinstance(name, str) or not printable(name) or len(name) > 18 or name != name.strip()
                     or name.startswith("-") or "·" in name)):
            raise ValueError("Use a supported window size and 1–18 printable Vigil characters")

    def names(self, seats):
        agents = ("Марта", "Лев", "Луна", "Ян", "Рада", "Влас", "Ива", "Тим")
        if self.human is None:
            return agents[:seats]
        choices = tuple(n for n in agents if n.casefold() != self.human.casefold())
        return (*choices[:seats-1], self.human)

    def render(self, number, seats):
        visible = seats if self.human is not None else 1
        if number != visible:
            return ["-batchmode", "-nographics", "-disableaudio"]
        w, h = self.size.split("x")
        return ["-screen-fullscreen", "0", "-screen-width", w, "-screen-height", h,
                *(["-disableaudio"] if self.mute else [])]


@asynccontextmanager
async def room(player: Path, output: Path, seats=2, *, launcher_seconds=None, seed=None, channels=None,
               display=None, brain="vigil-pilot", model=None, time_frames=False, window=None, council_frames=False):
    if not 2 <= seats <= 8 or not player.is_file():
        raise ValueError("Require a Vigil executable and 2..8 participants")
    if seed is not None and (type(seed) is not int or not 0 <= seed <= 2**31 - 1):
        raise ValueError("Use a nonnegative 32-bit authority seed")
    if channels is not None and channels not in CHANNELS:
        raise ValueError("Unknown channel treatment")
    if display is not None and display not in SIZES:
        raise ValueError("Unknown screen size")
    if window is not None and (not isinstance(window, Window) or window.process is not None
                               or display or time_frames or launcher_seconds is not None):
        raise ValueError("Use one fresh play window without a recording or CLI probe")
    if time_frames and (not display or seed is None or launcher_seconds is not None):
        raise ValueError("Frame timing requires a visible, seeded local study")
    if council_frames and (not display or time_frames or channels == "local" or launcher_seconds is not None):
        raise ValueError("Council capture needs a visible discussion with speech enabled")
    exe = player.resolve(strict=True)
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    http_port = port(socket.SOCK_STREAM)
    api = f"http://127.0.0.1:{http_port}"
    clean = {key: os.environ[key] for key in ("PATH", "HOME", "LANG", "SYSTEMROOT", "SystemRoot",
             "TMPDIR", "TEMP", "TMP", "USER", "LOGNAME", "USERPROFILE", "LOCALAPPDATA", "APPDATA")
             if key in os.environ}
    broker_env = dict(clean, FORD_SERVER=str(exe), FORD_HTTP_PORT=str(http_port),
                      FORD_BIND="127.0.0.1", FORD_PUBLIC_HOST="127.0.0.1", FORD_LOOPBACK_ONLY="1", FORD_QUIET="1",
                      FORD_FIRST_PORT=str(port(socket.SOCK_DGRAM)), FORD_MAX_ROOMS="1",
                      FORD_LOG_DIR=str(output))
    if seed is not None:
        broker_env["FORD_STUDY_SEED"] = str(seed)
    if channels is not None:
        broker_env["FORD_STUDY_CHANNELS"] = channels
    clients, servers, sessions = [], [], []
    registry = ExtensionRegistry.discover()
    with (output / "broker.log").open("wb") as log:
        broker = await asyncio.create_subprocess_exec(
            sys.executable, str(ROOT / "deploy/ford/room_broker.py"),
            env=broker_env, stdout=log, stderr=log, stdin=asyncio.subprocess.DEVNULL)
    try:
        if await rooms(api, broker):
            raise RuntimeError("Isolated room broker must be empty")
        code = None
        for number in range(1, seats + 1):
            if window and window.human is not None and number == seats:
                # The host is an agent. The ordinary player joins last.
                window.process = await asyncio.create_subprocess_exec(
                    str(exe), *window.render(number, seats), "-logFile", str(output / f"seat-{number}.log"),
                    "--ford-api", api, "--ford-name", window.human, "--ford-join", code, env=clean,
                    stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
                clients.append(window.process)
                await wait_until(lambda: state(sessions[0]).players == seats, 70, "human guest", clients)
                break
            if number == seats and launcher_seconds is not None:
                config = output / "participation.json"
                config.write_text(json.dumps({"participation": {"duration_seconds": launcher_seconds}}))
                with (output / "actorctl.log").open("wb") as log:
                    launcher = await asyncio.create_subprocess_exec(sys.executable, "-m", "actor_runtime.control",
                        "join", code, "--game", "vigil", "--player-name", "Local Pilot", "--api-url", api,
                        "--headless", "--client", str(exe), "--output", str(output / "joined"),
                        "--config", str(config), "--brain", brain, *(["--model", str(model)] if model else []),
                        env=clean, stdin=asyncio.subprocess.DEVNULL,
                        stdout=log, stderr=log)
                clients.append(launcher)
                await wait_until(lambda: state(sessions[0]).players == seats, 70, "CLI guest", [launcher])
                break
            token = secrets.token_urlsafe(36)
            server = RuntimeServer(registry, token, port=0, command_timeout_ms=800)
            await server.start()
            servers.append(server)
            # Batch mode alone can still open Core Audio for each guest.
            rendering = ["-batchmode", "-nographics", "-disableaudio"]
            if display and number == 1:
                w, h = display.split("x")
                proof = ("--vigil-frame-proof" if time_frames else
                         "--vigil-council-proof" if council_frames else "--vigil-voice-proof")
                rendering = ["-disableaudio", "-screen-fullscreen", "0", "-screen-width", w, "-screen-height", h,
                             proof, str(output / "frames")]
            name = ("Марта", "Лев", "Луна", "Ян")[number-1] if display and number <= 4 else f"Pilot {number}"
            if window:
                name = window.names(seats)[number-1]
                rendering = window.render(number, seats)
            client = await asyncio.create_subprocess_exec(
                str(exe), *rendering, "-logFile", str(output / f"seat-{number}.log"),
                "--ford-api", api, "--ford-name", name, "--ford-capacity", str(seats),
                "--control-mode", "actor", "--actor-endpoint", f"http://127.0.0.1:{server.port}",
                *(["--ford-join", code] if code else ["--ford-create", "Локальный дозор" if window else "Local research"]),
                env=dict(clean, ACTOR_BRIDGE_TOKEN=token), stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            clients.append(client)
            if window and window.human is None and number == 1:
                window.process = client
            session = await join_guest(server, client, number)
            sessions.append(session)
            if code is None:
                listing = await rooms(api, broker)
                if len(listing) != 1:
                    raise RuntimeError("Expected one isolated room")
                code = listing[0]["code"]
            print(f"Vigil guest {number}/{seats} ready", flush=True)
        await confirm_roster(sessions, clients, seats)
        yield sessions
        if launcher_seconds is not None:
            await asyncio.wait_for(launcher.wait(), 30)
    finally:
        try:
            await asyncio.gather(*(s.stop() for s in servers), return_exceptions=True)
        finally:
            try:
                await asyncio.gather(*(stop(c) for c in clients))
            finally:
                await stop(broker)
    worker = check_native_logs(output, seats, launcher_seconds is not None)
    if seed is not None or channels is not None:
        log = worker.read_bytes().splitlines()
        if seed is not None and b"VIGIL_STUDY seeded-v1" not in log:
            raise UnseededRoom("This authority did not acknowledge the requested seeded study")
        if channels is not None and f"VIGIL_CHANNELS {CHANNELS[channels]}".encode() not in log:
            raise RuntimeError("This authority did not acknowledge the requested channels")


async def command(session, capability, request, *, reject=False):
    number = session.command(capability, request, ttl_ms=750)
    result = await wait_until(lambda: next((r for r in session.command_results if r.command_id == number), None),
                              3, "bridge response")
    expected = core.COMMAND_STATUS_REJECTED if reject else core.COMMAND_STATUS_ACCEPTED
    if result.status != expected:
        raise RuntimeError(f"Unexpected {capability} reply {result.status} ({result.error.code})")
    return result


async def start_watch(sessions):
    owner = next(s for s in sessions if state(s).host)
    await command(owner, ACT, pb.ActionCommand(expected=state(owner).stamp, kind=pb.ACTION_KIND_START))
    return await asyncio.gather(*(wait_watch(s, lambda v: v.stamp.phase == "day") for s in sessions))


async def smoke(sessions):
    started = time.monotonic()
    guest = next(s for s in sessions if not state(s).host)
    lobby = state(guest).stamp
    await command(guest, ACT, pb.ActionCommand(expected=lobby, kind=pb.ACTION_KIND_START), reject=True)
    views = await start_watch(sessions)
    if (sum(v.role in ("werewolf", "vampire") for v in views) != 1 or
            not all(v.coins == 3 and not v.inventory and not v.selected for v in views)):
        raise RuntimeError("Unexpected role or starting inventory")
    await command(guest, ACT, pb.ActionCommand(expected=lobby, kind=pb.ACTION_KIND_TRADE), reject=True)
    await command(guest, NAVIGATE, pb.NavigateCommand(expected=state(guest).stamp,
                  destination=pb.Point(x=-1), within=12), reject=True)
    pos = state(guest).position
    dest = work(guest).order.destination
    if not work(guest).order.HasField("destination"):
        raise RuntimeError("No active personal order")
    if math.hypot(pos.x - dest.x, pos.y - dest.y) < 65:
        dest = work(guest).engineer
    await command(guest, NAVIGATE, pb.NavigateCommand(expected=state(guest).stamp, destination=dest, within=12))
    await wait_watch(guest, lambda v: math.hypot(pos.x-v.position.x, pos.y-v.position.y) > 7, timeout=4)
    await asyncio.sleep(1.2)
    after = state(guest).position
    await asyncio.sleep(.6)
    settled = state(guest).position
    drift = math.hypot(after.x - settled.x, after.y - settled.y)
    if drift > 2:
        raise RuntimeError("An expired navigation intent kept moving the client")
    return {"schema": "vigil.smoke.v1", "players": len(sessions), "private_roles": True,
            "empty_start": True, "expected_rejections": 3, "expiry_drift": round(drift, 2),
            "observed_motion": round(math.hypot(pos.x-after.x, pos.y-after.y), 2),
            "elapsed_after_ready": round(time.monotonic()-started, 3)}


def progress_counts(events):
    """Count increases within each attempt, keeping observed values private."""
    count, steps, last = 0, set(), 0.
    active = None
    for sequence, event in enumerate(events, 1):
        if event.sequence != sequence:
            raise RuntimeError("Macro update history has gaps")
        if event.event == "dispatch":
            last = 0.
            active = (event.job, event.step)
        elif event.event in ("rejected", "confirmed"):
            active = None
        if event.event == "progress":
            if (active != (event.job, event.step) or type(event.progress) is not float
                    or not last < event.progress <= 1):
                raise RuntimeError("Expected increasing progress within each dispatch")
            last = event.progress
            count += 1
            steps.add(event.step)
        elif event.progress is not None:
            raise RuntimeError("Unexpected progress value on another event")
    return dict(signals=len(events), progress_reports=count, progress_steps=len(steps))


async def activities(sessions, scenario):
    """Choose the professions in the lobby. Never assign roles or move seats through a test API."""
    registry = SkillRegistry.discover()
    schedulers = [SkillScheduler(s, registry) for s in sessions]

    async def run(i, name, **args):
        engine = schedulers[i]
        result = await engine.run("vigil." + name, args)
        row = {"skill": name, "status": result.status, "reason": result.reason,
               "seconds": round(result.duration_seconds, 3), "commands": result.commands_sent}
        if name != "interact" or args.get("operation") != "trade":
            print(f"Seat {i + 1}", json.dumps(row), flush=True)
        if result.status != "succeeded":
            print("Diagnostic", i + 1, state(sessions[i]).stamp.phase, result.details,
                  [s["id"] for s in registry.catalog(sessions[i])], flush=True)
        return row

    async def choose(i):
        for _ in range(6):
            if state(sessions[i]).trade == i % 6:
                return
            if (await run(i, "interact", operation="trade"))["status"] != "succeeded":
                break
        raise RuntimeError("Failed to select a profession in the lobby")

    await asyncio.gather(*(choose(i) for i in range(len(sessions))))
    views = await start_watch(sessions)
    if any(v.trade != i % 6 or v.inventory for i, v in enumerate(views)):
        raise RuntimeError("Unexpected profession or nonempty start")
    if scenario == "macro":
        from dataclasses import asdict
        from actor_autonomy import JobQueue, Recipe
        from actor_vigil.jobs import port
        recipe = Recipe.decode((ROOT / "examples/vigil/provision.json").read_bytes())

        async def execute(seat):
            async with JobQueue(port(seat), history=4096) as queue:
                result = await queue.submit(recipe).wait()
                row = {k: round(v, 4) if isinstance(v, float) else v for k, v in asdict(result).items()}
                row.update(progress_counts(queue.updates()))
                print("Macro", json.dumps(row), flush=True)
                return row

        rows = await asyncio.gather(*(execute(s) for s in sessions))
        return {"schema": "vigil.macro.v1", "players": len(sessions), "attempts": rows,
                "passed": all(row["status"] == "succeeded" and row["confirmed"] >= 3 for row in rows)}
    if scenario == "runes":
        selected = [i for i, v in enumerate(views) if v.role in ("werewolf", "vampire")]
    else:
        selected = range(len(sessions))
    rows = await asyncio.gather(*(run(i, scenario) for i in selected))
    return {"schema": "vigil.activity.v1", "players": len(sessions), "scenario": scenario,
            "attempts": rows, "passed": bool(rows) and all(row["status"] == "succeeded" for row in rows)}


async def match(sessions, seconds, *, brain="vigil-pilot", model=None, lineup=None, share_model=False,
                terra_planning=False):
    """One bounded participation per seat. Only the evaluator aggregates outcomes."""
    from actor_vigil.strategy import Profile
    from actor_vigil.local_advisor import SharedScorer
    if terra_planning and brain != "vigil-company":
        raise ValueError("Terra planning requires the vigil-company provider")
    if type(share_model) is not bool or share_model and (brain != "vigil-local" or lineup is not None):
        raise ValueError("Only local participants may use a shared scorer")
    shared = SharedScorer(model, len(sessions)) if share_model else None
    if lineup is not None and (type(lineup) is not tuple or not 1 <= len(lineup) == len(sessions) <= 8
                               or brain != "vigil-company" or model is not None
                               or any(type(p) is not Profile for p in lineup)):
        raise ValueError("Supply one offline vigil-company strategy per controlled seat")
    brains = BrainRegistry.discover()

    async def participate(session, provider, profile):
        selected = str(profile) if profile is not None and type(profile) is not Profile else profile
        options = ({"shared": shared} if shared is not None else
                   {"model": selected} if selected is not None else {})
        if terra_planning:
            from actor_vigil.match import VigilMatchPolicy
            from actor_vigil.terra_planning import TerraPlanner

            planner = TerraPlanner()
            options["planner"] = planner
            policy = VigilMatchPolicy(planner=planner)
            limits = EpisodeLimits(duration_seconds=seconds, restart_cooldown_seconds=.15,
                                   max_episodes=160, max_decisions=2400)
        else:
            policy = MatchPolicyRegistry.create("vigil")
            limits = EpisodeLimits(duration_seconds=seconds, restart_cooldown_seconds=.15,
                                   max_decisions=800 if os.environ.get("VIGIL_COUNCIL_CHAT") == "1" else 160)
        controller = MatchEpisodeController(session, SkillRegistry.discover(),
            lambda: brains.create(provider, **options), policy, limits=limits)
        result = await controller.run()
        print("Participation", result.status, result.reason, result.decisions, flush=True)
        return result, controller.report()

    try:
        async with asyncio.TaskGroup() as group:
            seats = []
            for i, session in enumerate(sessions):
                if i > 0 and brain == "vigil-local" and shared is None:
                    task = participate(session, "vigil-company", None)
                else:
                    task = participate(session, brain, lineup[i] if lineup is not None else model)
                seats.append(group.create_task(task))
            await start_watch(sessions)
    finally:
        if shared is not None:
            await shared.close()
    results = [seat.result() for seat in seats]
    winners = {r.outcome.get("winner") for r, _ in results if r.authoritative_terminal}
    completed = all(r.status == "completed" and r.authoritative_terminal for r, _ in results)
    report = {"schema": "vigil.participation.v1", "players": len(sessions), "brain": brain,
            "elapsed": round(max(r.duration_seconds for r, _ in results), 3),
            "passed": completed and len(winners) == 1 and None not in winners,
            "winner": next(iter(winners)) if completed and len(winners) == 1 else None,
            "decisions": 0, "terminal": 0, "reasons": Counter(),
            "skills": Counter(), "non_success": Counter()}
    if report["passed"]:
        endings = {w.result_text for session in sessions if (w := state(session)) is not None
                   and w.stamp.phase == "ended" and w.result == report["winner"] and w.result_text}
        if len(endings) == 1:
            report["result_text"] = endings.pop()
    for i, (_, participant) in enumerate(results):
        expected = lineup[i].sha256 if lineup is not None and completed else None
        include_participant(report, participant, expected_strategy=expected)
    if shared is not None:
        usage = report.get("advice", {})
        members = [p.get("reactions", {}).get("advice", {}) for _, p in results]
        # Session reports omit private counters after a non-authoritative
        # cutoff. Do not mistake an incomplete watch for a billing error.
        if completed and (usage.get("computed", 0) != shared.completed or usage.get("input_tokens", 0) != shared.tokens
                or not shared.completed <= shared.sent <= usage.get("requested", 0) <= 6 * len(sessions)):
            raise ValueError("Shared model and private usage do not reconcile")
        report["shared_model"] = dict(starts=shared.starts, sent=shared.sent, completed=shared.completed,
                                      ready=sum(m.get("ready_ms", 0) > 0 for m in members),
                                      served=sum(m.get("computed", 0) > 0 for m in members),
                                      used=sum(m.get("accepted", 0) > 0 for m in members),
                                      most_requests=max(m.get("requested", 0) for m in members),
                                      tokens=shared.tokens, failed=shared.failed, closed=shared.closed)
    return report


def include_participant(report, participant, *, expected_strategy=None):
    result = participant["participation"]
    report["terminal"] += int(result["authoritative_terminal"])
    report["decisions"] += result["decisions"]
    report["reasons"][result["reason"]] += 1
    if result["authoritative_terminal"] and (activity := participant.get("activity")):
        wall, other = activity["wall_seconds"], activity["parallel_seconds"]
        if (set(wall) != {"waiting", "suspended", "restart", "decision", "command",
                          "read_only", "episode_other", "between"}
                or set(other) != {"reaction", "continuation"}
                or any(type(t) not in (float, int) or not 0 <= t <= 86400
                       for t in (*wall.values(), *other.values()))
                or not math.isclose(math.fsum(wall.values()), result["duration_seconds"], abs_tol=1e-5)):
            raise ValueError("Invalid participation timing")
        report["timed_players"] = report.get("timed_players", 0) + 1
        report.setdefault("wall_person_seconds", Counter()).update(wall)
        report.setdefault("parallel_person_seconds", Counter()).update(other)
    if side := participant.get("reactions"):
        report.setdefault("reactions", Counter()).update({k: side[k] for k in (
            "attempts", "completed", "commands", "during_work")})
        if "advice" in side:
            from dataclasses import asdict
            from actor_runtime.reactions import AdviceUsage
            measured = AdviceUsage(**side["advice"])
            if measured.total_tokens != result["measured_tokens"]:
                raise ValueError("Vigil voice and participation accounting differ")
            report.setdefault("advice", Counter()).update(asdict(measured))
            report["advised_players"] = report.get("advised_players", 0) + 1
    sources, digests = Counter(), set()
    opening = None
    for episode in participant.get("episodes", []):
        provider = episode.get("brain") or {}
        if "visit_plans" in provider:
            n = provider["visit_plans"]
            work = provider.get("work")
            if type(n) is not int or type(work) is not int or not 0 <= n <= work <= provider.get("decisions", 0):
                raise ValueError("Invalid number of visit plans")
            report["visit_plans"] = report.get("visit_plans", 0) + n
        if "conversation_waits" in provider:
            n = provider["conversation_waits"]
            if type(n) is not int or not 0 <= n <= provider.get("decisions", 0):
                raise ValueError("Invalid count of conversation waits")
            report["conversation_waits"] = report.get("conversation_waits", 0) + n
        # A new Brain per objective still shares a single first-job
        # decision for this participant. Reject repeated credit.
        for action in morning.ACTIONS:
            count = provider.get("first_" + action, 0)
            if type(count) is not int or count not in (0, 1) or (count and opening is not None):
                raise ValueError("Invalid or repeated opening decision")
            if count:
                opening = action
        if provider.get("strategy_sha256"):
            digests.add(provider["strategy_sha256"])
            # These are cumulative within one watch, even after a new
            # ObjectiveRunner takes over. Never add the same decision twice.
            for k, n in provider.get("watch_sources", {}).items():
                if k in ("witness_considered", "witness_suggested"):
                    if type(n) is not int or n not in (0, 1):
                        raise ValueError("Invalid witness availability")
                    sources[k] = max(sources[k], n)
                elif k in ("rules", "q", "ensemble", "outside_scope") and type(n) is int and 0 <= n <= 64:
                    sources[k] = max(sources[k], n)
        for row in episode.get("skills", []):
            report["skills"][row["skill_id"]] += 1
            if row["skill_id"] in ("actor.wait", "vigil.monitor") and "duration_seconds" in row:
                report.setdefault("wait_person_seconds", Counter())[row["skill_id"]] += row["duration_seconds"]
            if row["status"] != "succeeded":
                report["non_success"][row["reason"]] += 1
            elif row["skill_id"] not in ("vigil.monitor", "vigil.consult", "actor.wait") and row.get("commands_sent", 0):
                report.setdefault("completed_with_commands", Counter())[row["skill_id"]] += 1
    if expected_strategy is not None and digests != {expected_strategy}:
        raise ValueError("A controlled seat reported a different strategy")
    if digests:
        if len(digests) != 1:
            raise ValueError("A participant reported multiple strategies")
        report.setdefault("strategies", Counter()).update(digests)
        report.setdefault("proposals", Counter()).update(sources)
    if opening is not None:
        report.setdefault("opening_choices", Counter())[opening] += 1


async def speech(sessions, run, channels):
    """Exercise simultaneous fan-out, overhearing and a listener leaving the square."""
    count = len(sessions)
    expected = set()
    if channels != "meeting":
        expected.update(("talk", "whisper", "call"))
    if channels != "local":
        expected.add("council")
    if channels == "personal":
        expected.add("aside")
    books = [state(s).earshot for s in sessions]
    people = {b.self for b in books}
    if len(people) != count or not all(set(b.channels) == expected and not b.recent and
           {p.ref for p in b.participants} == people for b in books):
        raise RuntimeError("Authority did not project the expected empty, participant-only journals")
    report = {"schema": "vigil.speech.v1", "players": count, "channels": channels, "passed": True}
    if channels == "meeting":
        for s in sessions:
            await command(s, ACT, pb.ActionCommand(expected=state(s).stamp, kind=pb.ACTION_KIND_SAY,
                                                   voice="call", text="Вызов"), reject=True)
        return dict(report, local_rejected=count)

    def rows(index):
        return state(sessions[index]).earshot.recent

    async def ready(index, mode):
        await wait_watch(sessions[index], lambda w: mode in w.earshot.available, timeout=8)

    async def wait_line(index, text):
        return await wait_watch(sessions[index], lambda w: any(row.words == text for row in w.earshot.recent))

    before = time.monotonic()
    await asyncio.gather(*(run(i, operation="say", voice="talk", text=f"С площади {i}") for i in range(count)))
    await asyncio.gather(*(wait_watch(s, lambda w: len(w.earshot.recent) >= count) for s in sessions))
    report["burst_ms"] = round(1000 * (time.monotonic() - before), 2)
    for i in range(count):
        if ({p.person for p in rows(i)} != people or [p.number for p in rows(i)] != list(range(1, count + 1))
                or any(p.kind != "talk" or p.target for p in rows(i))):
            raise RuntimeError("Concurrent speech lost, duplicated or misattributed")
    report["burst_deliveries"] = count * count
    await ready(0, "whisper")
    await run(0, operation="say", voice="whisper", target=books[1].self, text="Слышишь ручей?")
    await asyncio.gather(*(wait_line(i, "Слышишь ручей?") for i in range(count)))
    if any(rows(i)[-1].target != books[1].self for i in range(count)):
        raise RuntimeError("Missing explicit whisper addressee")
    report["overheard"] = count - 2
    if channels == "personal":
        await ready(1, "aside")
        await run(1, operation="say", voice="aside", target=books[0].self, text="У тихой воды")
        await wait_line(0, "У тихой воды")
        report["personal"] = 2
    else:
        await command(sessions[1], ACT, pb.ActionCommand(expected=state(sessions[1]).stamp,
            kind=pb.ACTION_KIND_SAY, voice="aside", target=books[0].self, text="У тихой воды"), reject=True)
        report["personal"] = 0

    # An actual walk along the public route leaves normal, whisper and call range.
    origin = state(sessions[0]).position
    def distance(point):
        return math.hypot(origin.x - point.x, origin.y - point.y)
    # Public watermill entrance from FordVillageJobBook. The nearest work
    # destinations vary by trade and some all fall within call distance.
    await run(count - 1, "navigate", place="point", x=1215., y=733.)
    report["away_pixels"] = round(distance(state(sessions[-1]).position))
    if report["away_pixels"] <= 260:
        raise RuntimeError("Expected to leave earshot")
    await ready(0, "call")
    await run(0, operation="say", voice="call", text="Осторожно у кузницы")
    await asyncio.gather(*(wait_line(i, "Осторожно у кузницы") for i in range(count - 1)))
    # Ambient snapshots beyond the reliable send, without assuming equal guest clocks.
    rev = state(sessions[-1]).stamp.revision
    await wait_watch(sessions[-1], lambda w: w.stamp.revision >= rev + 4)
    for i in range(count):
        private = sum(row.kind == "aside" for row in rows(i))
        if private != int(channels == "personal" and i < 2):
            raise RuntimeError("Wrong personal audience")
        if any(row.kind == "call" for row in rows(i)) != (i < count - 1):
            raise RuntimeError("Wrong warning audience")
        if any(row.words in str(sessions[i].summary()) for row in rows(i)):
            raise RuntimeError("Session diagnostics included private speech")
    return dict(report, warning_received=count - 1)


async def travel_check(sessions, run, *, walk):
    """Compare a walking control and an optional transfer on the same public route.

    Only the evaluator selects the seat. The Skill still uses that guest's
    negotiated observations, ordinary commands and live round clock.
    """
    from actor_vigil import NEARBY, jobs, travel
    from actor_vigil.play import distance

    marked = [i for i, s in enumerate(sessions) if state(s).role == "vampire"]
    if len(marked) != 1:
        raise RuntimeError("Expected a vampire start. Use four seats with seed 411 or 413")
    who, = marked
    session = sessions[who]

    def check_other_views():
        for other in sessions:
            if other is session:
                continue
            private = state(other)
            near = other.world.latest(pb.NearbyObservation, capability_id=NEARBY)
            if (private.flight_cooldown or private.flight_remaining or near is None
                    or any(site.kind == "roost" for site in near.sites)):
                raise RuntimeError("A private flight field escaped the owning guest")

    check_other_views()
    origin, target = 2, 3
    await run(who, "runes")
    if state(session).runes != 3:
        raise RuntimeError("Unable to verify rune progress")
    await run(who, "navigate", place="roost", roost=origin, within=48.)
    await wait_watch(session, lambda w: pb.ACTION_KIND_TRANSFORM in w.available, timeout=106)
    await run(who, operation="transform")
    await wait_watch(session, lambda w: w.can_move and w.transformed and not w.changing)
    _, before = jobs.read_view(session)
    destination = travel.Travel(place="roost", roost=target, within=14.)
    pads = travel.pads(before)
    choice = travel.plan(before, destination)
    if (not choice or (choice.entry, choice.exit) != (origin, target)
            or distance(before.watch.position, pads[origin]) > 55):
        raise RuntimeError("The planned public trip was not available")
    result = await run(who, "navigate" if walk else "travel", **destination.model_dump(exclude_none=True))
    _, after = jobs.read_view(session)
    gap = distance(after.watch.position, pads[target])
    cooled = after.watch.flight_cooldown > 0
    options = (await run(who, "consult", topic="options")).output["card"]
    if options["fly"] != (sorted(set(travel.pads(after)) - {target}) if walk else []):
        raise RuntimeError("Unexpected destinations after travel or during cooldown")
    check_other_views()
    if (gap > destination.within or after.watch.flight_remaining > 0 or not after.watch.transformed
            or after.watch.flight_cooldown < 0 or cooled == walk
            or cooled and after.available(pb.ACTION_KIND_FLY)
            or result.output["effect"] != ("arrived" if walk else "flight_arrived")):
        raise RuntimeError("Missing arrival or unexpected flight state")
    return dict(schema="vigil.travel.v1", players=len(sessions), passed=True, private_views=True,
                mode="walk" if walk else "transfer", from_roost=origin, to_roost=target,
                initial_gap=round(distance(before.watch.position, pads[target]), 2),
                final_gap=round(gap, 2), elapsed=round(result.duration_seconds, 3),
                cooldown=round(after.watch.flight_cooldown, 2), commands=result.commands_sent)


async def callers(sessions, run):
    """Contend for one council with independent leases. Compare the views only afterwards."""
    from actor_vigil import duties
    if len(sessions) < 3:
        raise ValueError("Use at least two civilian seats for a bell race")
    eligible = [i for i, s in enumerate(sessions) if state(s).role == "villager"]
    if len(eligible) != len(sessions) - 1:
        raise RuntimeError("Expected one marked participant")
    await asyncio.gather(*(run(i, "navigate", place="belfry") for i in eligible))
    await asyncio.gather(*(wait_watch(sessions[i], lambda v: pb.ACTION_KIND_RING in v.available, timeout=80)
                           for i in eligible))

    async def attempt(session):
        records = []
        driver = duties.director(session, convene=True, record=records.append)
        activity = await driver.run(seconds=4, limit=1)
        if len(records) != 1 or records[0].choice != "convene" or activity.operations != 1:
            raise RuntimeError("Each competitor must start exactly one bell action")
        return records[0]

    records = await asyncio.gather(*(attempt(sessions[i]) for i in eligible))
    await asyncio.gather(*(wait_watch(s, lambda v: v.stamp.phase == "discussion") for s in sessions))
    council = [s.world.latest(pb.CouncilObservation, capability_id=COUNCIL) for s in sessions]
    owners = [i for i, c in enumerate(council) if c.called_by_self]
    credited = [i for i, d in zip(eligible, records, strict=True) if d.observed_transition]
    if (len(owners) != 1 or owners != credited or any(c.self <= 0 or c.voted for c in council)
            or any(d.result.confirmed or d.observed_transition and d.result.status != "cancelled" for d in records)):
        raise RuntimeError("Caller, job transition and independent readbacks disagree")
    return dict(schema="vigil.callers.v1", players=len(sessions), attempts=len(records), credits=len(credited),
                owners=len(owners), confirmed_jobs=0, observed=len(council), passed=True)


async def late_reply(speaker, listener, run, name, duration, *, interview=False):
    """Send typed public text. Let the ordinary speech lane decide if and when to respond."""
    from actor_autonomy.director import Director
    from actor_vigil import duties, social
    from actor_vigil.dialogue import Statement, interpret, vocabulary
    from actor_vigil.social_brain import CompanyBrain

    roster = {p.ref: p.name for p in state(speaker).earshot.participants}
    lexicon = vocabulary(roster)
    suspect = state(listener).earshot.self
    words = f"Думаю, что {name} — волк."
    timings = {}
    if interview and duration < 55:
        raise RuntimeError("The interview requires the extended discussion clock")

    async def ask(prompt, *, left, expected, field):
        await wait_watch(speaker, lambda w: w.stamp.phase == "discussion" and left - 8 < w.phase_seconds_left <= left,
                         timeout=duration)
        await run(0, operation="speak", text=prompt)
        heard = await wait_watch(listener, lambda w: any(
            r.words == prompt and r.kind == "council" and r.person != suspect for r in w.earshot.recent))
        number = next(r.number for r in heard.earshot.recent if r.words == prompt)
        # Receipt numbers are personal. Locate the response on the speaker's
        # timeline by the speaker's own echo, never by the listener's number.
        def reply(w):
            start = next((r.number for r in w.earshot.recent if r.person == w.earshot.self
                          and r.kind == "council" and r.words == prompt), None)
            return start and any(r.kind == "council" and r.person == suspect and r.number > start
                and interpret(r.words, lexicon).intent in expected
                for r in w.earshot.recent)
        answer = await wait_watch(speaker, reply)
        timings[field] = answer.phase_seconds_left
        return number

    def late(w):
        return w.stamp.phase == "discussion" and 0 < w.phase_seconds_left <= 5

    def denial(w):
        return any(r.kind == "council" and r.person == suspect and
                   interpret(r.words, lexicon) == Statement("deny") for r in w.earshot.recent)

    mind = CompanyBrain().new_perspective()
    async with skill_lanes(listener, SkillRegistry.discover(), work=social.WORK, speech=("vigil.say",)) as lanes:
        env = duties.controller_port(listener, mind, scheduler=lanes["work"])
        agent = Director(env, social.Company(convene=True))
        async with asyncio.TaskGroup() as group:
            voice = group.create_task(social.speak_while_working(agent, mind, lanes["speech"]))
            try:
                # No override or private instruction goes to the speaking agent.
                if interview:
                    question = await ask(f"{name}, что ты видел?", left=39,
                                         expected=("nothing", "unidentified", "veiled"), field="answer_left")
                    opinion = await ask(f"{name} кого подозреваешь?", left=22,
                                        expected=("caution",), field="opinion_left")
                await wait_watch(speaker, late, timeout=duration + 10)
                await run(0, operation="speak", text=words)
                heard = await wait_watch(listener, lambda w: any(
                    r.words == words and r.kind == "council" and r.person != w.earshot.self for r in w.earshot.recent))
                turn = next(r.number for r in heard.earshot.recent if r.words == words)
                receipt = await wait_watch(speaker, lambda w: late(w) and denial(w))
                await wait_watch(listener, lambda w: w.stamp.phase == "voting")
            finally:
                await lanes["speech"].cancel()
                voice.cancel()
    attempts = [a for a in mind.initiative.log if a["status"] != "withheld"]
    replies = [a for a in attempts if a["choice"] == "deny" and a["reply"] == turn]
    if interview:
        for topic, number in (("answer", question), ("opinion", opinion)):
            answers = [a for a in attempts if a["topic"] == topic]
            if len(answers) != 1 or answers[0]["reply"] != number or answers[0]["subject"]:
                raise RuntimeError(f"Expected one {topic} response with no named suspect")
    if (len(replies) != 1 or not 1 <= len(attempts) <= 4 or
            any(a["status"] != "succeeded" or a["commands"] != 1 for a in attempts) or
            len({(a["choice"], a["subject"]) for a in attempts}) != len(attempts)):
        raise RuntimeError("The listener missed, repeated or failed to confirm a council statement")
    return dict(defence_left=receipt.phase_seconds_left, agent_statements=len(attempts), **timings)


async def gather_at_bell(sessions, run, caller):
    await run(caller, "navigate", place="belfry")
    await wait_watch(sessions[caller], lambda w: pb.ACTION_KIND_RING in w.available, timeout=80)
    await run(caller, operation="ring")
    await asyncio.gather(*(wait_watch(s, lambda w: w.stamp.phase == "discussion") for s in sessions))


async def check_listener_vote(sessions, run, guest, decisions, expected):
    official = sessions[guest].world.latest(pb.CouncilObservation, capability_id=COUNCIL)
    if (len(decisions) != 1 or decisions[0].choice != "vote" or not decisions[0].result.confirmed
            or decisions[0].result.status != "succeeded" or decisions[0].before.facts["vote_ref"] != expected
            or not official.voted or not any(seat.number == official.own_choice and seat.person_ref == expected
                                             for seat in official.seats)):
        raise RuntimeError("The chosen suspect did not match the sealed ballot")
    await asyncio.gather(*(run(i, operation="vote", index=0) for i in range(4) if i != guest))
    await asyncio.gather(*(wait_watch(s, lambda w: w.stamp.phase == "verdict", timeout=22) for s in sessions))


async def discretion(sessions, run):
    """A false private accusation may change a vote without turning into public testimony."""
    from actor_vigil import social
    from actor_vigil.dialogue import Statement, interpret, phrase, vocabulary

    # Only the test driver assigns the roles of the two speakers. The
    # independent controller receives the ordinary guest session below.
    guest = next(i for i in (0, 1) if state(sessions[i]).role == "villager")
    author = 1 - guest
    listener = sessions[guest]
    who = state(listener).earshot.self
    source = state(sessions[author]).earshot.self
    names = {p.ref: p.name for p in state(listener).earshot.participants}
    lexicon = vocabulary(names)
    words = phrase(Statement("report", who), names)
    await wait_watch(sessions[author], lambda w: "aside" in w.earshot.available)
    await run(author, operation="say", voice="aside", target=who, text=words)
    await wait_watch(listener, lambda w: any(r.person == source and r.target == who and r.words == words
                                              and r.kind == "aside" for r in w.earshot.recent))
    await gather_at_bell(sessions, run, 2)
    for i, session in enumerate(sessions):
        heard = [r for r in state(session).earshot.recent if r.words == words or r.kind == "aside"]
        if len(heard) != int(i in (guest, author)):
            raise RuntimeError("A sealed message reached the wrong audience")

    decisions = []
    async with asyncio.TaskGroup() as group:
        # Give the player the entire discussion and one job, its own vote.
        agent = group.create_task(social.participate(listener, seconds=77, limit=1, record=decisions.append))
        await wait_watch(sessions[3], lambda w: w.stamp.phase == "discussion"
                         and 25 < w.phase_seconds_left <= 35, timeout=45)
        await run(3, operation="speak", text=f"{names[who]}, кого ты подозреваешь?")
        await wait_watch(sessions[3], lambda w: any(r.kind == "council" and r.person == who
                         and interpret(r.words, lexicon).intent == "caution" for r in w.earshot.recent))
    _, mind = agent.result()
    attempts = [row for row in mind.initiative.log if row["status"] != "withheld"]
    if (not 1 <= len(attempts) <= 4 or any(row["subject"] or row["status"] != "succeeded" for row in attempts)
            or sum(row["topic"] == "opinion" and row["choice"] == "caution" for row in attempts) != 1):
        raise RuntimeError("Missing answer or unwanted disclosure")
    for s in sessions:
        spoken = [r.words for r in state(s).earshot.recent if r.kind == "council" and r.person == who]
        if len(spoken) != len(attempts) or any(interpret(line, lexicon).intent not in ("ask", "caution")
                                              for line in spoken):
            raise RuntimeError("Independent council journals disagree with the public answer")
    await check_listener_vote(sessions, run, guest, decisions, source)
    return dict(schema="vigil.discretion.v1", players=4, private_copies=2, public_answers=1,
                public_statements=len(attempts), journals=4, named=0, own_vote=True, passed=True)


async def reasons(sessions, run):
    """Two public reports, the agent's own opinion, then two questions from the accused."""
    from actor_vigil import social
    from actor_vigil.dialogue import Statement, interpret, phrase, vocabulary

    guest = next(i for i in (0, 1) if state(sessions[i]).role == "villager")
    listener, asker = sessions[guest], sessions[3]
    refs = [state(s).earshot.self for s in sessions]
    who, accused = refs[guest], refs[3]
    names = {p.ref: p.name for p in state(listener).earshot.participants}
    lexicon = vocabulary(names)
    await gather_at_bell(sessions, run, 2)
    report = Statement("report", accused)
    for i, seat in enumerate((1 - guest, 2)):
        await run(seat, operation="speak", text=phrase(report, names, i))

    def journal(w):
        return [(r.person, interpret(r.words, lexicon)) for r in w.earshot.recent if r.kind == "council"]

    opening = [(refs[1 - guest], report), (refs[2], report)]
    endorsement = (who, Statement("accuse", accused))
    prompt = (accused, Statement("ask_basis", who))
    reason = (who, Statement("basis_public"))
    await wait_watch(listener, lambda w: all(r in journal(w) for r in opening))
    decisions = []
    async with asyncio.TaskGroup() as group:
        agent = group.create_task(social.participate(listener, seconds=77, limit=1, record=decisions.append))
        await wait_watch(asker, lambda w: endorsement in journal(w))
        await wait_watch(asker, lambda w: w.stamp.phase == "discussion" and 25 < w.phase_seconds_left <= 35,
                         timeout=45)
        await run(3, operation="speak", text=f"{names[who]}, почему ты так думаешь?")
        received = await wait_watch(asker, lambda w: reason in journal(w))
        await wait_watch(asker, lambda w: w.stamp.phase == "discussion" and 9 < w.phase_seconds_left <= 15,
                         timeout=28)
        await run(3, operation="speak", text=f"{names[who]}, почему?")
    _, mind = agent.result()
    public = [row for row in mind.initiative.log if row["status"] != "withheld"]
    for session in sessions:
        timeline = journal(state(session))
        # Ignore unrelated resident speech, but require all four travellers'
        # words in order, including the unanswered second question.
        if [r for r in timeline if r[0] in refs] != [*opening, endorsement, prompt, reason, prompt]:
            raise RuntimeError("Public accounts disagree or an extra statement was made")
    asked = [r.number for r in state(listener).earshot.recent if r.kind == "council" and r.person == accused
             and interpret(r.words, lexicon) == prompt[1]]
    if (len(asked) != 2 or [p["topic"] for p in public] != ["endorse", "basis"]
            or public[1]["reply"] != asked[0] or any(p["status"] != "succeeded" for p in public)):
        raise RuntimeError("The explanation must refer to the first question on the listener's timeline")
    await check_listener_vote(sessions, run, guest, decisions, accused)
    return dict(schema="vigil.reasons.v1", players=4, witnesses=2, questions=2, explanations=1, journals=4,
                answer_left=received.phase_seconds_left, own_vote=True, passed=True)


async def exercise(sessions, scenario, channels=None, *, interview=False):
    """Bounded player actions with explicit readbacks in one isolated watch."""
    await start_watch(sessions)
    schedulers = [SkillScheduler(s, SkillRegistry.discover()) for s in sessions]
    counts = Counter()
    timings = {}

    async def run(i, skill="interact", **args):
        result = await schedulers[i].run("vigil." + skill, args)
        label = args.get("operation", skill)
        if result.status != "succeeded":
            raise RuntimeError(f"Unable to confirm {label}: {result.status} {result.reason}")
        counts[label] += 1
        return result

    if scenario in ("flight", "flight_walk"):
        return await travel_check(sessions, run, walk=scenario == "flight_walk")
    if scenario == "speech":
        return await speech(sessions, run, channels or "personal")
    if scenario == "discretion":
        return await discretion(sessions, run)
    if scenario == "reasons":
        return await reasons(sessions, run)
    if scenario == "callers":
        return await callers(sessions, run)
    if scenario == "crossing":
        # Start a continuous steering lease. Confirm speech before the trip
        # ends, then confirm the same job arrives and the audience changes.
        speaker, listener = sessions[:2]
        origin = state(speaker).position
        def distance(w):
            return math.hypot(w.position.x - origin.x, w.position.y - origin.y)
        words = "Я проверю мельницу. Как там у вас?"
        async with skill_lanes(speaker, schedulers[0].registry, travel=("vigil.navigate",),
                               speech=("vigil.say",)) as group:
            trip = asyncio.create_task(group["travel"].run(
                "vigil.navigate", dict(place="point", x=1215., y=733.)))
            await wait_watch(speaker, lambda w: distance(w) >= 10 and w.route_remaining > 120)
            sent = await group["speech"].run("vigil.say", dict(voice="talk", text=words))
            await wait_watch(listener, lambda w: any(r.words == words for r in w.earshot.recent))
            overlap = not trip.done() and state(speaker).route_remaining > 0
            reached = await trip
        if (not overlap or reached.status != "succeeded" or sent.status != "succeeded" or
                sent.commands_sent != 1 or distance(state(speaker)) <= 260):
            raise RuntimeError(f"Overlapping trip and speech failed ({reached.reason}, {sent.reason})")
        await wait_watch(speaker, lambda w: "talk" in w.earshot.available)
        missed = await schedulers[0].run("vigil.say", dict(voice="talk", target=state(listener).earshot.self,
                                                         text="Я на месте."))
        if missed.commands_sent or missed.reason != "listener_missing":
            raise RuntimeError("A second speech lease addressed a stale listener")
        return {"schema": "vigil.crossing.v1", "passed": True, "overlap": overlap,
                "route_commands": reached.commands_sent, "distance": round(distance(state(speaker))),
                "speech_commands": sent.commands_sent, "out_of_range": missed.reason}
    if scenario == "economy":
        await run(0, "navigate", place="shop", within=18.)
        offers = (await run(0, "consult", topic="options")).output["card"]
        if "Bread" not in offers["buy"] or offers["make"]:
            raise RuntimeError("No bread at the first counter")
        await run(0, "market", item="Bread", max_spend=2)
        if (await run(0, "consult", topic="options")).output["card"]["buy"]:
            raise RuntimeError("A second purchase would exceed the remaining one coin")
        bread = (await run(0, "consult", topic="offer", item="Bread")).output["card"]["offers"]["buy"]
        if bread["shortCoins"] != 1 or not bread["fits"] or bread["canTradeHere"]:
            raise RuntimeError("The guest has room for bread but needs one more coin")
        await run(0, operation="swap", slot=1, item="Bread", other_slot=5)
        await run(0, operation="select", slot=5, item="Bread")
        await run(0, operation="drop", slot=5, item="Bread")
        await run(0, operation="pickup")
        slot = next(p.slot for p in state(sessions[0]).inventory if p.item == "Bread")
        if state(sessions[0]).selected != slot:
            await run(0, operation="select", slot=slot, item="Bread")
        await run(0, operation="use", slot=slot, item="Bread")
        w = state(sessions[0])
        if w.inventory or w.fed <= 0 or w.coins != 1:
            raise RuntimeError("Unexpected meal result")
        await run(1, "market", item="Cloth", max_spend=2)
        await run(1, "navigate", place="engineer", within=18.)
        offers = (await run(1, "consult", topic="options")).output["card"]
        if set(offers["make"]) != {"Bandage"} or offers["buy"]:
            raise RuntimeError("The engineer should accept only the cloth recipe")
        kit = (await run(1, "consult", topic="offer", item="Bandage")).output["card"]["offers"]
        if (not kit["make"]["canTradeHere"] or kit["make"]["shortItems"] or kit["buy"]["canTradeHere"]
                or kit["make"]["index"] != offers["make"]["Bandage"]):
            raise RuntimeError("The bandage advice contradicts the active engineer menu")
        await run(1, operation="make", index=offers["make"]["Bandage"])
        w = state(sessions[1])
        if w.coins or len(w.inventory) != 1 or w.inventory[0].item != "Bandage" or w.inventory[0].count != 2:
            raise RuntimeError("The selected recipe failed to turn cloth and one coin into two bandages")
    else:
        def ballot(i):
            return sessions[i].world.latest(pb.CouncilObservation, capability_id=COUNCIL)
        await run(0, "navigate", place="belfry")
        await wait_watch(sessions[0], lambda v: pb.ACTION_KIND_RING in v.available, timeout=80)
        await run(0, operation="ring")
        discussion = await asyncio.gather(*(wait_watch(s, lambda v: v.stamp.phase == "discussion")
                                             for s in sessions))
        durations = {w.phase_duration_seconds for w in discussion}
        if len(durations) != 1:
            raise RuntimeError("The guests received different discussion clocks")
        duration = timings["discussion"] = durations.pop() or 23
        if [i for i in range(len(sessions)) if ballot(i).called_by_self] != [0]:
            raise RuntimeError("Expected exactly one private bell receipt")

        async def check_voices(expected):
            card = (await run(0, "consult", topic="speech")).output["card"]
            if card["available"] != expected or card["formalAccusation"] != "Под подозрением — {name}":
                raise RuntimeError("Speech guidance disagrees with this player's council permissions")

        await check_voices([] if channels == "local" else ["council"])
        if channels == "local":
            if any(pb.ACTION_KIND_SPEAK in state(s).available for s in sessions):
                raise RuntimeError("Speech unexpectedly available during a silent meeting")
            await asyncio.gather(*(command(s, ACT, pb.ActionCommand(expected=state(s).stamp,
                kind=pb.ACTION_KIND_SPEAK, text="Тишина"), reject=True) for s in sessions))
        else:
            from actor_vigil.dialogue import Statement, phrase
            # A deliberately nonbinding statement. The test speaker will abstain.
            local_book = state(sessions[0]).earshot
            speaker = local_book.self
            names = {p.ref: p.name for p in local_book.participants}
            if len(sessions) > 2 or duration < 45:
                subject = state(sessions[2 if len(sessions) > 2 else 1]).earshot.self
                words = phrase(Statement("report", subject), names)
                await run(0, operation="speak", text=words)
                await check_voices([])
                await wait_watch(sessions[1], lambda _: any(seat.words == words for seat in ballot(1).seats))
                guesses = (await run(1, "consult", topic="outlook")).output["card"]["predictions"]
                if not any(g["person"] == speaker and g["claim"] == g["declared"] == subject for g in guesses):
                    raise RuntimeError("The listener did not recover the speaker's declared target")
            if interview or duration >= 45:
                name = names[state(sessions[1]).earshot.self]
                timings.update(await late_reply(*sessions[:2], run, name, duration, interview=interview))
        votes = await asyncio.gather(*(wait_watch(s, lambda v: v.stamp.phase == "voting",
                                                timeout=duration + 10) for s in sessions))
        if len({w.phase_duration_seconds for w in votes}) != 1:
            raise RuntimeError("The guests received different voting clocks")
        timings["voting"] = votes[0].phase_duration_seconds
        await check_voices([])
        closed = (await run(1, "consult", topic="outlook")).output["card"]
        if closed["status"] != "outside_forecast_window" or closed["predictions"]:
            raise RuntimeError("Forecast should close when the sealed ballot opens")
        permitted = (await run(0, "consult", topic="options")).output["card"]["vote"]
        own = ballot(0).self
        if permitted != [0, *sorted(s.number for s in ballot(0).seats if s.number != own)]:
            raise RuntimeError("Ballot choices must include abstention and other participants only")
        await run(0, operation="vote", index=0)
        if (await run(0, "consult", topic="options")).output["card"]["vote"]:
            raise RuntimeError("Ballot was still offered after voting")
        if ballot(1).voted or any(seat.votes for seat in ballot(1).seats):
            raise RuntimeError("An open ballot disclosed another seat's vote")
        await asyncio.gather(*(run(i, operation="vote", index=0) for i in range(1, len(sessions))))
        await asyncio.gather(*(wait_watch(s, lambda v: v.stamp.phase == "verdict", timeout=22) for s in sessions))
    return {"schema": "vigil.exercise.v1", "scenario": scenario, "players": len(sessions),
            "confirmed": dict(counts), "passed": True, **timings}


async def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="new private diagnostics directory")
    parser.add_argument("--seats", type=int, choices=range(2, 9), default=2)
    parser.add_argument("--scenario", choices=["smoke", "field_order", "craft", "runes", "match", "actorctl",
                                                "economy", "council", "callers", "macro", "speech", "crossing",
                                                "flight", "flight_walk", "discretion", "reasons"], default="smoke")
    parser.add_argument("--channels", choices=CHANNELS)
    parser.add_argument("--brain", choices=["vigil-pilot", "vigil-social", "vigil-company", "vigil-local"],
                        default="vigil-pilot")
    parser.add_argument("--model", type=Path, help="strategy file for vigil-company or local weights for vigil-local")
    parser.add_argument("--seconds", type=int, default=340)
    parser.add_argument("--council-display", choices=SIZES,
                        help="Show one local guest and save its own council views to the private output")
    parser.add_argument("--seed", type=int, help="local authority draw streams, never delivered to clients")
    parser.add_argument("--interview", action="store_true",
                        help="Check testimony, suspicion and a late defence in the four-seat council fixture")
    args = parser.parse_args(argv)
    if args.scenario == "discretion" and (args.channels != "personal" or args.seats != 4):
        parser.error("Discretion requires --channels personal and --seats 4")
    if args.scenario == "reasons" and (args.channels != "meeting" or args.seats != 4):
        parser.error("Reasons requires --channels meeting and --seats 4")
    if args.interview and (args.scenario != "council" or args.channels == "local" or args.seats != 4):
        parser.error("--interview requires four participants and council speech")
    if args.council_display and (args.scenario != "council" or args.channels == "local"):
        parser.error("Use --council-display only in a council with speech enabled")
    local = args.brain == "vigil-local"
    if local:
        if not args.model or args.scenario not in ("actorctl", "match"):
            parser.error("Use --model with vigil-local and actorctl or match")
        from actor_vigil.local_advisor import folder
        args.model = folder(args.model)
    elif args.model:
        if args.brain != "vigil-company" or args.scenario not in ("actorctl", "match"):
            parser.error("Use --model with vigil-company and actorctl or match")
        from actor_vigil.strategy import load
        args.model = args.model.resolve()
        strategy_id = load(args.model).sha256
    if not 1 <= args.seconds <= 1200:
        parser.error("Choose a participation cap of 1..1200 seconds")
    if args.seats > 6 and args.scenario in ("macro", "craft"):
        parser.error("Use at most six seats for one distinct workshop per guest")
    onboard = args.scenario == "actorctl"
    async with room(args.player, args.output, args.seats,
                    launcher_seconds=args.seconds if onboard else None, seed=args.seed, channels=args.channels,
                    display=args.council_display, council_frames=bool(args.council_display),
                    brain=args.brain, model=args.model) as sessions:
        if args.scenario in ("match", "actorctl"):
            # Keep one local copy of the weights even in an eight-player room.
            # In the CLI scenario the external entrant owns it. Otherwise the
            # first in-process participant does. Peers use the same rules.
            if local and onboard:
                report = await match(sessions, args.seconds, brain="vigil-company")
            else:
                report = await match(sessions, args.seconds, brain=args.brain, model=args.model)
        elif args.scenario == "smoke":
            report = await smoke(sessions)
        elif args.scenario in ("economy", "council", "callers", "speech", "crossing", "flight", "flight_walk",
                                "discretion", "reasons"):
            report = await exercise(sessions, args.scenario, args.channels, interview=args.interview)
        else:
            report = await activities(sessions, args.scenario)
    if args.council_display:
        folder = args.output / "frames"
        frames = ("01-statement", "02-response", "03-history", "04-ballot")
        if (not (folder / "ready.txt").is_file() or any(not (folder / f"{f}.png").is_file() for f in frames)):
            raise RuntimeError("The council capture did not record all four personal views")
        report["frames"] = list(frames)
    if onboard:
        runtime = json.loads((args.output / "joined/runtime.json").read_text())
        guest = runtime["match"]
        launched = json.loads((args.output / "joined/launch.json").read_text())
        result = guest["result"]
        report.update(players=args.seats, actorctl=launched["state"], cleanup=launched["cleanup_complete"])
        report["elapsed"] = round(max(report["elapsed"], result["duration_seconds"]), 3)
        include_participant(report, runtime["cognitive"])
        report["passed"] = (report["passed"] and guest["passed"] and launched["state"] == "completed"
                            and launched["brain"] == args.brain
                            and report["cleanup"] and result["outcome"]["winner"] == report["winner"])
    if args.seed is not None:
        report["seed"] = args.seed
    if args.channels:
        report["channels"] = args.channels
    if local:
        report.update(brain="vigil-local", peers="vigil-company", local_entrant="cli" if onboard else "first")
        advice = report.get("advice", {})
        report["passed"] = bool(report["passed"] and report.get("advised_players") == 1 and
            advice.get("ready_ms", 0) > 0 and advice.get("failures") == 0 and advice.get("requested", 0) <= 6
            and advice.get("computed") == advice.get("requested") and advice.get("input_tokens", 0) <= 6144)
    elif args.model:
        report["passed"] = report["passed"] and report.get("strategies") == {strategy_id: args.seats}
    (args.output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))
    if not report.get("passed", True):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
