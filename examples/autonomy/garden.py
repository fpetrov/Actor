"""A one-seat game with a revocable action, a checked adapter and a saved macro.

Install ./runtime, then run python examples/autonomy/garden.py. No engine,
credentials, networking or additional Python packages are needed.
"""
import asyncio
from dataclasses import replace

from actor_autonomy import Call, Check, Effect, Frame, FrameStream, Invoke, JobQueue, Operation, Recipe
from actor_autonomy.conformance import check_environment


class Garden:
    def __init__(self):
        self.stream = FrameStream(Frame("gardener", "spring", "day", 0,
                                       {"water": 0, "plots": 0}, ("fill",)))
        self.read = self.stream.read
        self.wait_newer = self.stream.wait_newer
        self.writes = 0

    def validate(self, op):
        # Validate the entire program, including steps that are illegal at spawn.
        if op.name == "water" and not op.arguments:
            return
        n = op.arguments.get("cups")
        if op.name != "fill" or set(op.arguments) != {"cups"} or type(n) is not int or not 1 <= n <= 2:
            raise ValueError("Use fill(cups=1 or 2), or water()")

    async def dispatch(self, op, expected, progress):
        self.validate(op)
        await asyncio.sleep(0)  # Allow interruption before touching the simulated game.
        f = self.read()
        if expected != f or op.name not in f.legal:
            return Effect(False, "unavailable", f.sequence)
        water = f.facts["water"]
        plots = f.facts["plots"]
        if op.name == "fill":
            water = op.arguments["cups"]
        else:
            water -= 1
            plots += 1
        # The fixture owns the model. In a real game a callback publishes
        # the observed result and the adapter waits for a matching change.
        self.writes += 1
        self.stream.publish(replace(f, sequence=f.sequence + 1, facts={"water": water, "plots": plots},
                                    legal=("water",) if water else ("fill",)))
        progress(1.)
        return Effect(True, "completed", self.read().sequence)


def irrigation():
    return Recipe(name="irrigate", steps=(
        Call(action=Invoke(name="fill", arguments={"cups": 2}),
             expect=(Check(fact="water", value=2),)),
        Call(action=Invoke(name="water"), expect=(Check(fact="water", value=1),)),
        Call(action=Invoke(name="water"), expect=(Check(fact="water", value=0),)),
    ), goal=(Check(fact="plots", test="ge", value=2),))


async def main():
    fixture = Garden()
    checked = await check_environment(fixture, Operation("fill", {"cups": 1}),
                                      invalid=Operation("fill", {"cups": 3}),
                                      verify=lambda a, b, e: b.facts["water"] == a.facts["water"] + 1,
                                      writes=lambda: fixture.writes)
    print(checked)
    game = Garden()
    program = Recipe.decode(irrigation().encode())
    async with JobQueue(game) as queue:
        result = await queue.submit(program).wait()
    if result.status != "succeeded" or game.read().facts["plots"] != 2:
        raise RuntimeError("Irrigation failed")
    print(result.confirmed, "confirmed actions,", game.read().facts["plots"], "plots watered")


if __name__ == "__main__":
    asyncio.run(main())
