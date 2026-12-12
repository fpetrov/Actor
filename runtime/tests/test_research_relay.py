import asyncio
from dataclasses import replace

import pytest

from actor_autonomy import Call, Check, Environment, Invoke, JobQueue, Operation, Recipe
from actor_research.racing import Learner, bid, greedy, learn_offline, learn_online, samples, seats, weather
from actor_research.relay import Map, Relay, RelayPort


def test_invalid_batch_never_partially_runs_and_rejects_seed_aliases():
    r = Relay(Map(12))
    for batch in [{}, {False: "take.oil", 1: "take.oil", 2: "take.oil", 3: "take.oil"},
                  {i: "take.bread" if i < 3 else "collect" for i in range(4)}]:
        with pytest.raises(ValueError):
            r.step(batch)
        assert r.tick == 0 and r.ready == (0, 1, 2, 3)
    for kw in ({"seed": True}, {"seed": -1}, {"seed": 5, "forecast": "leak"}):
        with pytest.raises(ValueError):
            Map(**kw)


def test_public_bids_are_local_and_a_step_is_simultaneous():
    r = Relay(Map(8), coordination=(False, True))
    assert not any(k.startswith("partner") for k in r.observe(1).facts)
    before = r.observe(2).facts
    assert before["partner.cost.oil"] == r.observe(3).facts["cost.oil"]
    assert "storm" not in before and "seed" not in before and "rival.cost.oil" not in before
    acts = {i: "take.oil" for i in range(4)}
    r.step(acts)
    assert all(r.observe(i).facts["stage"] == "outbound" for i in range(4))
    assert r.observe(2).facts["partner.reserved"] == "oil" and "storm" in r.observe(1).facts
    assert "partner.cost.oil" not in r.observe(2).facts
    assert r.history[3][1].before.facts["partner.reserved"] == "none"


def test_symmetric_maps_draw_and_terminal_sign_changes_with_crew_order():
    unique = set()
    for seed in range(18):
        r = Relay(Map(seed)).play((greedy,) * 4)
        assert r.done and r.winner is None and r.observe(0).outcome == "draw"
        assert r.tick <= r.level.horizon and r.ready == ()
        with pytest.raises(ValueError):
            r.step({})
        a = Relay(Map(seed), coordination=(True, False)).play((bid, bid, greedy, greedy))
        b = Relay(Map(seed), coordination=(False, True)).play((greedy, greedy, bid, bid))
        unique.add(a.winner)
        assert a.tick == b.tick and a.score(1) == b.score(0)
        assert a.observe(0).outcome == b.observe(2).outcome
        assert sum(t.ticks for t in seats(a)[2]) == a.tick
    assert 0 in unique


def test_hierarchical_credit_separates_travel_from_match_result_and_truncation():
    race = Relay(Map(53)).play((weather,) * 4)
    turns = seats(race)[0]
    flat, options = samples(turns, hierarchical=False), samples(turns)
    assert len(flat) == len(turns) and len(options) < len(flat)
    assert options[0].ticks == sum(t.ticks for t in turns[:5])
    assert options[0].progress == 1 and options[1].outcome == 0
    assert samples(turns[:1])[0].status == "truncated"
    with pytest.raises(ValueError):
        samples([turns[0], turns[2]])
    with pytest.raises(ValueError):
        samples([replace(turns[0], after=seats(race)[1][0].after)])
    short = Relay(Map(53))
    short.step({i: "take.oil" for i in short.ready})
    short.step({i: "shelter" for i in short.ready})
    short.truncate()
    assert short.observe(0).status == "truncated" and short.observe(0).outcome is None
    assert [s.status for s in samples(seats(short)[0])] == ["truncated", "truncated"]


async def test_port_is_an_actual_queue_environment_for_ordinary_recipes():
    race = Relay(Map(200))
    port = RelayPort(race, 0, {1: weather, 2: bid, 3: bid})
    assert isinstance(port, Environment)
    start = port.read()
    future = asyncio.create_task(port.wait_newer(start))
    steps = tuple(Call(action=Invoke(name=op)) for op in ("take.oil", "express", "collect", "shelter", "deliver"))
    program = Recipe(name="supply", steps=steps, goal=(Check(fact="delivered", value=1),))
    async with JobQueue(port) as queue:
        result = await queue.submit(program).wait()
    assert result.confirmed == 5 and (await future).sequence > 0
    assert port.read().facts["delivered"] == 1 and race.tick > 5
    stale = await port.dispatch(Operation("take.oil"), start, lambda _: None)
    assert stale.retryable and not stale.confirmed
    with pytest.raises(ValueError):
        port.validate(Operation("take.oil", {"bypass": True}))


def test_tables_repeat_and_restore_and_checkpoint_freezes():
    imitation, flat, opt, counts = learn_offline(range(8))
    assert counts["flat_intervals"] == counts["actions"]
    assert sum(imitation.sources.values()) == counts["labels"]
    for policy in (flat, opt):
        assert Learner.restore(policy.export()).export() == policy.export()
    a, saves, _ = learn_online(range(26), self_play=True, checkpoints=(5, 25))
    b, _, _ = learn_online(range(26), self_play=True)
    assert a.export() == b.export() and saves[5].export() != a.export()


async def test_port_conformance_in_synchronous_relay():
    from actor_autonomy.conformance import check_environment
    race = Relay(Map(200))
    port = RelayPort(race, 0, {1: weather, 2: bid, 3: bid})
    checked = await check_environment(port, Operation("take.oil"), invalid=Operation("unknown"),
                                      verify=lambda a, b, e: "express" in b.legal and e.code == "completed")
    assert checked.progress_signals == 1 and checked.revisions == checked.duration_ticks > 0
