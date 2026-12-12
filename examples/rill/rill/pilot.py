"""Runtime plugins. The Runtime receives no reference to the game or its private state."""
from typing import Literal

from actor.core.v1 import actor_pb2 as core
from actor_runtime.brains import SkillCall, FinishObjective
from actor_runtime.episodes import EpisodeDirective
from actor_runtime.skills import ActorSkill, CapabilityRequirement, SkillDefinition, SkillError, SkillModel
from actor_standard import LOCOMOTION, TRANSFORM, Locomotion2DCommand, Transform2DObservation

from . import BERTH, GAME, VERSION


class Stroke(SkillModel):
    direction: Literal["east", "north", "south"]


class Position(SkillModel):
    x: float
    y: float


class Row(ActorSkill):
    async def execute(self, context, arguments):
        before = context.observation_entry(TRANSFORM, Transform2DObservation)
        x, y = {"east": (1, 0), "north": (0, 1), "south": (0, -1)}[arguments.direction]
        command = context.command(LOCOMOTION, Locomotion2DCommand(desired_move_x=x, desired_move_y=y))
        receipt = await context.wait_command(command)
        if receipt.status != core.COMMAND_STATUS_ACCEPTED:
            raise SkillError("stroke_declined", "Did not receive an accepted stroke")
        after = await context.wait_observation(TRANSFORM, Transform2DObservation, after_sequence=before.sequence)
        return Position(x=after.payload.x, y=after.payload.y)

    async def cleanup(self, context):
        # The simulator consumes an impulse once. No persistent velocity to clear.
        pass


def skills():
    return (SkillDefinition(skill_id="rill.row", version=VERSION, input_model=Stroke,
        result_model=Position, factory=Row, timeout_seconds=3,
        description="Row one square. The current can change the landing point.",
        required_capabilities=(CapabilityRequirement(TRANSFORM, Transform2DObservation, "observation"),
                               CapabilityRequirement(LOCOMOTION, Locomotion2DCommand, "command")),
        owned_command_capabilities=(LOCOMOTION,),
        availability=lambda ctx: (ctx.game_id, ctx.game_version) == (GAME, VERSION)),)


class Crossing:
    def evaluate(self, session):
        if (session.manifest.game_id, session.manifest.game_version) != (GAME, VERSION):
            raise SkillError("wrong_course", "Rill policy requires a compatible simulator")
        position = session.world.latest(Transform2DObservation)
        if position is None:
            return EpisodeDirective(state="waiting")
        if (position.x, position.y) == BERTH:
            return EpisodeDirective(state="terminal", scope_id="crossing", episode_key="row", reason="docked", outcome={"docked": True})
        return EpisodeDirective(state="active", scope_id="crossing", episode_key="row")


class Pilot:
    async def start(self, objective, catalog):
        if not any(skill["id"] == "rill.row" for skill in catalog):
            raise SkillError("no_oars", "The rowing Skill is unavailable here")

    async def decide(self, context):
        # Correct drift from the newest observation. No course ID or hard-coded turn sequence.
        boat = next(item for item in context.observations
                    if item.entity_id == context.actor_id and item.capability_id == TRANSFORM)
        if boat.stale or boat.truncated or not isinstance(boat.value, dict):
            return FinishObjective(status="failure", reason="position unavailable")
        x, y = boat.value["x"], boat.value["y"]
        if (x, y) == BERTH:
            return FinishObjective(status="success")
        direction = "north" if y < 0 else "south" if y > 0 else "east"
        return SkillCall(skill_id="rill.row", arguments={"direction": direction})

    async def interrupt(self):
        pass

    async def close(self):
        pass
