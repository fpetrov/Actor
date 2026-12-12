"""Run portable jobs through a game's negotiated Skill lease."""
from __future__ import annotations

import asyncio
from collections.abc import Callable

from actor_autonomy import Effect, Frame, Operation, Progress

from .session import RuntimeSession
from .skills import SkillError, SkillResult, SkillScheduler


class SkillPort:
    """Trusted plugin supplies features, effect verification and progress.

    Operation names are explicit. Neither the game nor a recipe can enumerate
    and run an arbitrary locally installed Skill. The Skill registry revalidates
    dynamic availability and the execution policy at actual dispatch.
    """
    def __init__(self, scheduler: SkillScheduler, *, operations: tuple[str, ...],
                 project: Callable[[RuntimeSession], Frame],
                 verify: Callable[[Operation, Frame, Frame, SkillResult], Effect],
                 progress: Callable[[Operation, Frame, Frame], float]):
        self.scheduler = scheduler
        self.session = scheduler.session
        self._project, self._verify, self._progress = project, verify, progress
        self._allowed = frozenset(operations)
        if not self._allowed or len(self._allowed) != len(operations):
            raise ValueError("Provide an explicit operation set")
        for name in operations:
            scheduler.registry.definition(name)
        self._busy = False

    def read(self) -> Frame:
        frame = self._project(self.session)
        if frame.owner != self.session.world.self_actor_id or not self._allowed.issuperset(frame.legal):
            raise ValueError("Projection escaped the negotiated owner or job catalogue")
        return frame

    def validate(self, operation: Operation):
        if operation.name not in self._allowed:
            raise ValueError("Operation not allowed for this controller")
        definition = self.scheduler.registry.definition(operation.name)
        definition.input_model.model_validate(dict(operation.arguments), strict=True)

    async def wait_newer(self, after):
        world = self.session.world

        async def watch():
            cursor = after.sequence
            while True:
                async with world.changed:
                    await world.changed.wait_for(lambda: world.last_sequence > cursor)
                    cursor = world.last_sequence
                # A transport frame may be unrelated to the projection, or
                # every envelope may have failed the installed owner filter.
                # Consume that cursor exactly once even if the job view did
                # not advance. The close task still wakes either case.
                value = self.read()
                if (value.sequence > after.sequence or value.boundary != after.boundary
                        or value.status != "playing"):
                    return value

        tasks = asyncio.create_task(watch()), asyncio.create_task(self.session.closed.wait())
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            if self.session.closed.is_set():
                return self.read()
            return tasks[0].result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def dispatch(self, operation: Operation, expected: Frame, progress: Progress) -> Effect:
        self.validate(operation)
        current = self.read()
        if (current.boundary != expected.boundary or current.sequence < expected.sequence
                or current.status != "playing"):
            return Effect(False, "boundary_changed", current.sequence)
        if operation.name not in current.legal:
            return Effect(False, "unavailable", current.sequence, retryable=True)
        if self._busy or self.scheduler.working_skill_metadata() is not None:
            return Effect(False, "actuator_busy", current.sequence, retryable=True)
        old_guard = self.scheduler.execution_guard

        def guard():
            frame = self.read()
            return (frame.boundary == expected.boundary and frame.status == "playing"
                    and (old_guard is None or old_guard() is True))

        self._busy = True
        self.scheduler.execution_guard = guard
        running = asyncio.create_task(self.scheduler.run(operation.name, dict(operation.arguments)))
        observer = None
        try:
            while not running.done():
                observer = asyncio.create_task(self.wait_newer(current))
                done, _ = await asyncio.wait((running, observer), return_when=asyncio.FIRST_COMPLETED)
                if observer not in done:
                    break
                current = observer.result()
                if current.boundary != expected.boundary or current.status != "playing":
                    if not running.done():
                        await self.scheduler.cancel(reason="preempted_by_event",
                                                    details={"cause": "generation_changed"})
                    break
                progress(self._progress(operation, expected, current))
            result = await running
            return self._verify(operation, expected, self.read(), result)
        except SkillError:
            return Effect(False, "skill_error", current.sequence)
        finally:
            if observer is not None:
                observer.cancel()
            if not running.done():
                running.cancel()
            try:
                await asyncio.gather(running, *([observer] if observer else []), return_exceptions=True)
            finally:
                self.scheduler.execution_guard = old_guard
                self._busy = False
