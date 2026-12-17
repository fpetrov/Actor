"""Keep a single server-managed Vigil seat connected between rounds."""
import asyncio
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import secrets
import signal
import sys

from actor_runtime.episodes import EpisodeLimits, MatchEpisodeController
from actor_runtime.events import EventRouter
from actor_runtime.extensions import ExtensionRegistry
from actor_runtime.server import RuntimeServer
from actor_runtime.skills import SkillRegistry

from . import WATCH, pb, strategy
from .match import VigilMatchPolicy
from .social_brain import CompanyBrain
from .terra_planning import TerraPlanner


async def next_round(session, previous):
    async with session.world.changed:
        while not session.closed.is_set():
            watch = session.world.latest(pb.WatchObservation, capability_id=WATCH)
            if watch and watch.stamp.round > previous and watch.stamp.phase not in ("lobby", "ended"):
                return watch.stamp.round
            try:
                await asyncio.wait_for(session.world.changed.wait(), .8)
            except TimeoutError:
                pass


async def participate(server, profile):
    session = await server.next_session(timeout=28)
    await asyncio.wait_for(session.ready.wait(), timeout=8)
    previous = -1
    while (round_number := await next_round(session, previous)) is not None:
        previous = round_number
        session.event_router = EventRouter(session)
        planner = TerraPlanner() if os.environ.get("VIGIL_TERRA_PLANNING") == "1" else None
        controller = MatchEpisodeController(
            session, SkillRegistry.discover(), lambda: CompanyBrain(profile, planner=planner),
            VigilMatchPolicy(planner=planner),
            limits=EpisodeLimits(duration_seconds=3600, max_episodes=160, max_decisions=2400,
                                 restart_cooldown_seconds=.15),
        )
        result = await controller.run()
        plans = dict(planner.counts) if planner is not None else {}
        print(f"ROUND {round_number} {result.status} {result.reason} {json.dumps(plans)}", flush=True)


async def run(executable, api, log_stem, admission):
    token = secrets.token_urlsafe(36)
    server = RuntimeServer(ExtensionRegistry.discover(), token, port=0, command_timeout_ms=900)
    await server.start()
    seat = json.loads(admission)["peer"]
    profile = strategy.varied(8)[seat - 1]
    env = dict(os.environ, ACTOR_BRIDGE_TOKEN=token, FORD_AGENT_ADMISSION=admission)
    client = None
    tasks = ()
    try:
        client = await asyncio.create_subprocess_exec(
            executable, "-batchmode", "-nographics", "-disableaudio", "-job-worker-count", "1",
            "-logFile", str(log_stem) + "-game.log", "--control-mode", "actor",
            "--actor-endpoint", f"http://127.0.0.1:{server.port}", "--ford-api", api,
            env=env, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        tasks = asyncio.create_task(participate(server, profile)), asyncio.create_task(client.wait())
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        if client is not None and client.returncode is None:
            client.terminate()
            try:
                await asyncio.wait_for(client.wait(), 3)
            except TimeoutError:
                client.kill()
                await client.wait()
        await asyncio.gather(*tasks, return_exceptions=True)
        await server.stop()


async def terra_authenticated():
    from actor_codex.adapter import configuration, sdk_module

    sdk = sdk_module()
    with TemporaryDirectory(prefix="vigil-room-terra-") as cwd:
        async with sdk.AsyncCodex(configuration(sdk, cwd)) as client:
            return (await client.account()).account is not None


async def main():
    executable, api, log_stem = sys.argv[1:]
    admission = os.environ.pop("FORD_AGENT_ADMISSION")
    task = asyncio.current_task()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, task.cancel)
    try:
        if os.environ.get("VIGIL_TERRA_PLANNING") == "1" or os.environ.get("VIGIL_TERRA_BALLOT") == "1":
            try:
                authenticated = await asyncio.wait_for(terra_authenticated(), 9)
            except Exception:
                authenticated = False
            if not authenticated:
                print("Terra requires an authenticated Codex SDK account for the room service", flush=True)
                return 78
        if os.environ.get("VIGIL_CHAT_URL") or os.environ.get("VIGIL_QWEN_URL"):
            from .council_model import configured

            try:
                chat_ready = await configured().ready()
            except (OSError, ValueError):
                chat_ready = False
            if not chat_ready:
                print("Vigil dialogue service unavailable", flush=True)
                return 79
        await run(executable, api, Path(log_stem), admission)
    except asyncio.CancelledError:
        pass


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
