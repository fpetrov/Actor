"""Four ordinary clients, an earned supply and a race for the same physical drop.

Only the setup and the third traveller's intervention are scripted. Each
participant in the exchange chooses from its own view, with no reward or hint.
The test stops after pickup. It cannot establish frequency or match benefit.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from pathlib import Path
import sys
import time

from actor_autonomy import JobQueue
from actor_research import artifacts as files
from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import dialogue, duties, initiative, pb, sharing, skills, social, social_memory
from actor_vigil.play import distance
import vigil_learning
import vigil_room as local
import vigil_study


def check(value, reason):
    if not value:
        raise RuntimeError(reason)


async def exchange(players, personal, intercept):
    await vigil_learning.ready(players, range(4))
    # The fixture needs two villagers in ordinary form. The policies never
    # read this evaluator ordering, anybody else's money or another bag.
    party = sorted(players, key=lambda s: local.state(s).role != "villager")
    shopper, giver, supplier, observer = range(4)
    registry = SkillRegistry.discover()
    control = [SkillScheduler(s, registry) for s in party]
    minds = [social.Perspective(conduct="sharing") for s in party]
    refs = [local.state(s).earshot.self for s in party]
    operations = Counter()
    start = time.monotonic()

    async def run(i, skill, **kwargs):
        result = await control[i].run("vigil." + skill, kwargs)
        check(result.status == "succeeded", f"Failed {skill} at {i} ({result.reason})")
        operations[skill] += 1

    def frame(i):
        return minds[i](party[i])

    def kits():
        return [frame(i).facts["item.bandage"] for i in range(4)]

    def plan(i):
        return social.Company()(frame(i)).goals

    async def line(i, address, expected):
        p = minds[i]
        await local.wait_until(lambda: frame(i).facts.get("exchange_line") == expected,
                               2, "directed exchange opportunity")
        args = p.initiative.voice(frame(i), p.view, p.clock()) if p.initiative else None
        check(args and args.get("target") == refs[address] and p.initiative.log[-1]["choice"] == expected,
              f"Autonomous {expected} missing or directed elsewhere")
        check(args["voice"] == ("aside" if personal else "whisper"), "Unexpected channel")
        await run(i, "say", **args)
        await asyncio.gather(*(local.wait_watch(party[k], lambda w: any(r.words == args["text"]
                                for r in w.earshot.recent)) for k in ([i, address] if personal else range(4))))
        for k in range(4):
            frame(k)

    async def decide(i, side):
        goal, = plan(i)
        check(goal.name == "share_" + side, "Expected the physical exchange")
        async with JobQueue(duties.controller_port(party[i], minds[i], scheduler=control[i])) as jobs:
            outcome = await jobs.submit(goal.recipe, priority=goal.priority).wait()
            check(outcome.status == "succeeded" and outcome.confirmed == 1, f"Unconfirmed {side} ({outcome.reason})")
        operations[side] += 1

    check(kits() == [0] * 4 and all(not local.state(s).inventory for s in party), "Unexpected stock")
    await asyncio.gather(run(shopper, "market", item="Bread", max_spend=2),
                         run(giver, "market", item="Bandage", max_spend=3),
                         run(supplier, "market", item="Bandage", max_spend=3),
                         run(observer, "navigate", place="shop", within=18.))
    check(kits() == [0, 1, 1, 0], "Purchase failed")
    # Consolidate two earned kits using the original belt controls.
    await run(supplier, "interact", operation="drop", item="Bandage", slot=1)
    await local.wait_until(lambda: frame(giver).facts["near.pickup"] >= 0, 4, "supply on ground")
    await run(giver, "navigate", place="pickup", within=12.)
    await run(giver, "interact", operation="pickup")
    check(kits() == [0, 2, 0, 0], "Consolidation failed")
    if local.state(party[giver]).selected != 1:
        await run(giver, "interact", operation="select", slot=1, item="Bandage")
    at = local.state(party[giver]).position
    await asyncio.gather(*(run(i, "navigate", place="point", x=at.x, y=at.y, within=7.)
                           for i in (shopper, supplier, observer)))
    await local.wait_watch(party[shopper], lambda w: w.clock >= .36 and w.clock < .55, timeout=15)
    await local.wait_until(lambda: frame(shopper).facts.get("exchange_ref") == refs[giver],
                           3, "identified a neighbour who might help")
    for s in party:
        check(distance(local.state(s).position, at) <= 11., "Fixture not in contact")
    await line(shopper, giver, "spare")
    await line(giver, shopper, "lay")
    await decide(giver, "give")
    await local.wait_until(lambda: frame(shopper).facts.get("exchange") == "take", 3, "offer and drop")
    check(kits() == [0, 1, 0, 0], "Drop changed someone else's inventory")
    check(all(not any(g.name.startswith("share_") for g in plan(i)) for i in (supplier, observer)),
          "A bystander received a private goal")
    if intercept:
        await local.wait_watch(party[supplier], lambda w: pb.ACTION_KIND_PICKUP in w.available)
        await run(supplier, "interact", operation="pickup")
        await local.wait_until(lambda: not frame(shopper).facts.get("exchange") and
                               frame(shopper).facts["near.pickup"] < 0, 2, "withdraw unavailable option")
        check(not any(g.name == "share_take" for g in plan(shopper)), "Stale pickup invitation")
    else:
        await decide(shopper, "take")
    check(kits() == ([0, 1, 1, 0] if intercept else [1, 1, 0, 0]), "Wrong recipient or inventory")
    echoes = []
    for i, p in enumerate(minds):
        frame(i)
        heard = [r.intent for r in p.book.turns if r.intent in ("spare", "lay")]
        check(heard == ([] if personal and i >= 2 else ["spare", "lay"]), "Wrong audience")
        echoes.append(len(heard))
    return dict(empty_start=True, purchased=2, kept=1, requested=1, agreed=1, dropped=1,
                in_recipient_bag=int(not intercept), in_bystander_bag=int(intercept),
                bystander_receipts=sum(echoes[2:]), operations=operations, elapsed=round(time.monotonic() - start, 3))


async def run_all(player, output, seed):
    cases = {"private": (True, False), "whisper": (False, False), "intercept": (False, True)}
    run = files.Run(output, dict(study="vigil.handoff.v1", build=vigil_study.identify(player),
                                 seed=seed, seats=4, cases=sorted(cases)))
    results = {}
    for name, (personal, intercept) in cases.items():
        channels = "personal" if personal else "both"
        async with local.room(player, output / name, seats=4, seed=seed, channels=channels) as actors:
            results[name] = await exchange(actors, personal, intercept)
        print(name, results[name], flush=True)
    run.finish(dict(config_sha256=run.config, results=results),
               [sys.modules[__name__], sharing, skills, social, social_memory, initiative, dialogue,
                local, vigil_learning, vigil_study, files])
    files.verify(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--player", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--seed", type=int, default=705)
    a = p.parse_args()
    asyncio.run(run_all(a.player, a.output, a.seed))
