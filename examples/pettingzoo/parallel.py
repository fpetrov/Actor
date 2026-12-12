"""Run two independent async Actor policies in a simultaneous PettingZoo game."""
import asyncio
import random

from pettingzoo.classic import rps_v2

from actor_pettingzoo import ParallelMatch


def player(owner):
    rng = random.Random(owner + "/41")

    async def choose(frame):
        # Replace the short wait with a cancellable local inference request.
        await asyncio.sleep(.005)
        previous = frame.facts["other"]
        if previous == 3 or rng.random() < .5:
            return rng.choice(frame.legal)
        return f"act.{(previous + 1) % 3}"

    return choose


async def main():
    with ParallelMatch(rps_v2.parallel_env(max_cycles=12), "demo", seed=41,
                       project=lambda _, obs: {"other": int(obs)},
                       outcome=lambda _, score: "draw" if not score else "win" if score > 0 else "loss") as game:
        final = await game.play_async({k: player(k) for k in game.owners}, seconds=5)
        for name, frame in final.items():
            print(name, frame.status, "rounds", len(game.turns(name)), "score", frame.facts["score"])


if __name__ == "__main__":
    asyncio.run(main())
