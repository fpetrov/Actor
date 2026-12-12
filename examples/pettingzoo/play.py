"""Run two independent Actor controllers in an unmodified PettingZoo game."""
import asyncio
import random

from pettingzoo.classic import tictactoe_v3

from actor_pettingzoo import Match, controller


def project(owner, observation):
    # Use the same order as the action mask. The two planes are already
    # relative to this player. Each participant sees their own marks as X.
    cells = observation["observation"].reshape(9, 2)
    return {"board": "".join("X" if own else "O" if other else "." for own, other in cells)}


def outcome(owner, score):
    return "win" if score > 0 else "loss" if score < 0 else "draw"


def player(owner, port):
    rng = random.Random(owner + "/41")
    return controller(port, lambda frame: rng.choice(frame.legal))


async def main():
    with Match(tictactoe_v3.env(), "demo", seed=41, project=project, outcome=outcome) as match:
        results = await match.run(player, seconds=5, limit=9)
        for owner, report in results.items():
            print(owner, report.reason, report.outcome, "moves", len(match.turns(owner)))


if __name__ == "__main__":
    asyncio.run(main())
