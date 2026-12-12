"""Render one real recipient's view in a private four-client room."""
import argparse
import asyncio
import json
from pathlib import Path

from actor_runtime.skills import SkillRegistry, SkillScheduler
import vigil_room as local


async def capture(args):
    frames = args.output / "frames"
    async with local.room(args.player, args.output, seats=4, seed=623,
                          channels="personal", display=args.display) as players:
        states = await local.start_watch(players)
        me = states[0].earshot.self
        schedulers = [SkillScheduler(s, SkillRegistry.discover()) for s in players]
        async def approach(i, x, y):
            result = await schedulers[i].run("vigil.navigate",
                dict(place="point", x=float(x), y=float(y), within=4.))
            if result.status != "succeeded":
                raise RuntimeError(f"Unable to walk to the meeting point {i}, {result.reason}")

        async def post(i, voice, words, **other):
            result = await schedulers[i].run("vigil.interact", dict(operation="say", text=words, voice=voice, **other))
            if result.status != "succeeded":
                raise RuntimeError(f"Unable to send {voice} from {i}, {result.reason}")

        async def frame(name):
            await local.wait_until(lambda: (frames / name).is_file(), 12, name)

        # Move the visitors off the shared spawn using ordinary guest input.
        await asyncio.gather(approach(1, 863, 729), approach(2, 931, 725), approach(3, 899, 733))
        await post(1, "talk", "Кто идёт на мельницу?")
        await frame("01-greeting.png")
        await asyncio.gather(post(0, "whisper", "Я. Масло возьмёшь?", target=states[1].earshot.self),
                             post(2, "call", "Стойте! У реки свежие следы."))
        await frame("02-crossing.png")
        await post(3, "aside", "Уходим вдвоём. Через двор.", target=me)
        await frame("04-journal.png")
        await approach(1, 880, 721)
        await asyncio.sleep(4.5)
        await post(1, "aside", "Я видел Луну у моста. Давай спросим, что она там делала.", target=me)
        await frame("ready.txt")
        counts = [len(local.state(s).earshot.recent) for s in players]
        if counts != [5, 4, 3, 4]:
            raise RuntimeError(f"Unexpected combination of personal and nearby deliveries {counts}")
        result = {"schema": "vigil.illustration.v1", "requested": args.display, "counts": counts,
                  "frames": sorted(p.name for p in frames.glob("*.png"))}
    (args.output / "summary.json").write_text(json.dumps(result, indent=2)+"\n")
    print(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--display", default="1280x720")
    asyncio.run(capture(parser.parse_args()))
