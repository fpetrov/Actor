"""Play one private Vigil watch with local agents, or follow one agent's screen."""
from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path
import signal
import sys
import tempfile

from actor_runtime.errors import ActorError
from actor_runtime.launching import resolve_client
from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import strategy
from actor_vigil.launcher import game_profile
import vigil_play_stats as stats
import vigil_room as local


# Vigil 0.14, seeded-v1, watch 1. NetStartWatch draws type, then index.
# Both streams pick the last peer at every table size from 2 through 8.
# Only the private broker gets the seed. Agent profiles stay unchanged.
PRACTICE_SEEDS = {"werewolf": 2632, "vampire": 2614}
RESULT_DISPLAY_SECONDS = 5


def options(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--player", type=Path, help="Vigil executable or macOS Vigil.app. Defaults to actorctl discovery")
    p.add_argument("--seats", type=int, choices=range(2, 9), default=4, help="Includes the visible player")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--watch", action="store_true", help="See one agent's own view with normal visibility")
    mode.add_argument("--name", help="Play as a human using this display name (default Иней)")
    p.add_argument("--role", choices=PRACTICE_SEEDS,
                   help="Practice as this monster in a fixed local opening. Default draws roles normally")
    team = p.add_mutually_exclusive_group()
    team.add_argument("--model", type=Path, help="Use the same offline Vigil strategy for each agent")
    team.add_argument("--local", type=Path, metavar="QWEN",
                      help="Let all agents consult one offline Qwen3-0.6B process with independent requests")
    team.add_argument("--varied", action="store_true", help="Mix different memories and goals without model weights")
    team.add_argument("--lineup", type=Path, nargs="+", metavar="PROFILE",
                      help="One local Vigil strategy JSON per agent in lobby order, excluding the human")
    p.add_argument("--terra", action="store_true", help="Use Codex Terra for adaptive field plans and ballots")
    p.add_argument("--size", choices=local.SIZES, default=local.SIZES[0])
    p.add_argument("--mute", action="store_true", help="Mute the visible client for this run too")
    p.add_argument("--seconds", type=int, default=600, help="Time limit after joining, 60 to 1800 seconds")
    p.add_argument("--output", type=Path, help="New private log directory. Default creates one under build/play")
    args = p.parse_args(argv)
    if args.watch and args.role:
        p.error("--role выбирает роль человека и несовместим с --watch")
    if args.terra and args.local:
        p.error("--terra и --local выбирают разные модели для действий в поле")
    if args.player is None:
        try:
            args.player, _ = resolve_client(game_profile())
        except (ActorError, OSError, ValueError):
            p.error("Не удалось выбрать Vigil. Проверьте actorctl doctor --game vigil или укажите --player.")
    if args.player.suffix == ".app" and args.player.is_dir():
        args.player = args.player / "Contents/MacOS/Vigil"
    if not args.player.is_file():
        p.error("Укажите исполняемый файл Vigil или Vigil.app")
    if not 60 <= args.seconds <= 1800:
        p.error("Выберите от 60 до 1800 секунд")
    if args.output is not None and args.output.exists():
        p.error("Выберите новую папку для журналов")
    try:
        # Read before opening the room. An editor saving a file during the
        # match must not change the strategy when a new objective starts.
        agents = args.seats - int(not args.watch)
        if args.local:
            from actor_vigil.local_advisor import folder
            args.local = folder(args.local)
        elif args.lineup:
            if len(args.lineup) != agents:
                p.error(f"Для --lineup нужен отдельный файл на каждого агента. Ожидается {agents}.")
            args.lineup = tuple(strategy.load(path) for path in args.lineup)
        elif args.varied:
            args.lineup = strategy.varied(agents)
        elif args.model:
            args.lineup = (strategy.load(args.model),) * agents
        name = "Иней" if args.name is None else args.name
        args.window = local.Window(None if args.watch else name, args.size, args.mute)
    except (ValueError, ActorError) as exc:
        p.error(str(exc))
    return args


async def seats(sessions):
    """Pick lobby professions independently. Never change a human's trade."""
    registry = SkillRegistry.discover()

    async def choose(s, trade):
        steps = SkillScheduler(s, registry)
        for _ in range(6):
            if local.state(s).trade == trade:
                return
            result = await steps.run("vigil.interact", {"operation": "trade"})
            if result.status != "succeeded":
                break
        raise RuntimeError("Не удалось выбрать профессию до начала игры")

    async with asyncio.TaskGroup() as group:
        for i, session in enumerate(sessions):
            group.create_task(choose(session, i % 6))


async def game(sessions, args):
    await seats(sessions)
    if args.watch:
        print("Вы видите деревню глазами одного агента.", flush=True)
    else:
        print("До старта 8 секунд. Tab меняет ремесло. В игре Shift + Enter открывает речь.", flush=True)
        await asyncio.sleep(8)
    if any(local.state(s).players != args.seats for s in sessions):
        raise RuntimeError("Один из гостей покинул комнату")
    print("Дозор начинается.", flush=True)
    if args.local:
        print("Для всех агентов загружается одна локальная модель. Пока она запускается, действуют правила.",
              flush=True)
        result = await local.match(sessions, args.seconds, brain="vigil-local", model=args.local, share_model=True)
        model = result["shared_model"]
        usage = result.get("advice", {})
        if model["failed"] or usage.get("failures"):
            print("Локальная модель недоступна. Агенты продолжили по правилам.", flush=True)
        print(f"Модель обработала {model['completed']} запросов. Агенты применили {usage.get('accepted', 0)} "
              f"ответов. Входных токенов {model['tokens']}.", flush=True)
    else:
        result = await local.match(sessions, args.seconds, brain="vigil-company", lineup=args.lineup,
                                   terra_planning=args.terra)
    if not result["passed"]:
        raise RuntimeError("Нет общего подтверждённого исхода. Проверьте лимит времени и журналы.")
    return result


async def follow(sessions, args):
    """Stop only the private room if its window closes or the human leaves via the lobby."""
    window = args.window.process
    watching = asyncio.create_task(window.wait())
    playing = asyncio.create_task(game(sessions, args))
    tasks = {watching, playing}
    if not args.watch:
        tasks.add(asyncio.create_task(local.wait_watch(
            sessions[0], lambda w: w.players < args.seats, timeout=args.seconds + 90)))
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        if watching in done and watching.result() != 0:
            raise RuntimeError("Игровое окно закрылось с ошибкой")
        if playing not in done:
            for t in done:
                t.result()
            print("Окно закрыто или игрок вышел. Локальная комната остановлена.")
            return
        result = playing.result()
        winner = "Победила деревня." if result["winner"] == "village" else "Победил монстр."
        print(f"{winner} Игровое окно закроется автоматически через {RESULT_DISPLAY_SECONDS} с.", flush=True)
        await asyncio.wait({watching}, timeout=RESULT_DISPLAY_SECONDS)
        return result
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def run(args):
    if args.output is not None:
        return await play_once(args, args.output)
    root = local.ROOT / "build/play"
    root.mkdir(parents=True, exist_ok=True)
    for attempt in range(2):
        directory = Path(tempfile.mkdtemp(prefix="vigil-", dir=root)) / "room"
        try:
            return await play_once(args, directory)
        except local.GuestExit as exc:
            # The room context has already closed the broker and guests.
            # Never reopen a human window or replay a started watch.
            if (attempt or args.watch or args.window.process is not None
                    or exc.stage != "bridge connection" or getattr(signal, "SIGPIPE", None) != 13
                    or exc.status != -13 or not 1 <= exc.number < args.seats):
                raise
            try:
                local.interrupted_lobby_logs(directory, exc.number)
            except (OSError, ValueError):
                raise exc from None
            print("Один из агентов не запустился. Окно игры ещё не открывалось. Повторяю запуск один раз.",
                  flush=True)


async def play_once(args, directory):
    print(f"Локальная игра. Журналы останутся в {directory.resolve()}", flush=True)
    seed = PRACTICE_SEEDS.get(args.role)
    left = False
    try:
        async with local.room(args.player, directory, args.seats, window=args.window, seed=seed) as sessions:
            if len(sessions) != args.seats - int(not args.watch) or args.window.process is None:
                raise RuntimeError("Состав локальной комнаты изменился")
            result, report = await stats.observe(sessions, not args.watch, follow(sessions, args))
            left = result is None
    except local.UnseededRoom:
        # Closing the window during the lobby countdown never draws roles.
        if not left or seed is None:
            raise
        return None
    if report:
        stats.save(directory, report)
    return result


def main():
    args = options()
    os.environ.setdefault("VIGIL_COUNCIL_CHAT", "1")
    if args.terra:
        os.environ["VIGIL_TERRA_BALLOT"] = "1"
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        print("Локальный дозор прерван.")
    except (OSError, TimeoutError, RuntimeError, ActorError) as exc:
        print(f"Запуск остановлен. {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
