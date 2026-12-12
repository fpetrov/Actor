"""Authority. Only the game sees the course and current. One step samples one impulse."""
import argparse
import asyncio
from importlib import resources
import json
import os
from pathlib import Path

from actor_runtime.extensions import ExtensionRegistry
from actor_runtime.turns import play_turns, turn_manifest
from actor_standard import LOCOMOTION, TRANSFORM, Transform2DObservation, extension_package

from . import BERTH, GAME, VERSION, course


class River:
    def __init__(self, label, report):
        self.label = course(label)
        self.report = report
        self.track = [(0, 0)]

    def observe(self):
        x, y = self.track[-1]
        return {TRANSFORM: Transform2DObservation(x=x, y=y)}

    def step(self, intent):
        x, y = self.track[-1]
        dx, dy = intent.desired_move_x, intent.desired_move_y
        if (x, y) == BERTH or (dx, dy) not in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            return False
        # A sideways current on entering the central column from the west.
        current = (1 if self.label == "Bend-7B" else -1) if x == 1 and dx == 1 else 0
        position = int(x + dx), int(y + dy + current)
        if not (0 <= position[0] <= 4 and abs(position[1]) <= 2):
            return False
        self.track.append(position)
        if position == BERTH:
            # Authority evidence is used after the run. The Brain sees only transforms.
            self.report.write_text(json.dumps(dict(course=self.label, docked=True, track=self.track)))
        return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--course", required=True)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    game = River(args.course, args.report)
    standard = ExtensionRegistry()
    standard.register(extension_package())
    manifest = turn_manifest(game_id=GAME, game_version=VERSION, actor_id="boat",
        documents=[resources.files("actor.metadata").joinpath("standard.v1.json").read_bytes()],
        capabilities=[TRANSFORM, LOCOMOTION])
    asyncio.run(play_turns(manifest, standard, endpoint=args.endpoint, token=os.environ.pop("ACTOR_BRIDGE_TOKEN"),
                           observe=game.observe, step=game.step, seconds=20, max_commands=16))
