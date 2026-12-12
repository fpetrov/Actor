from contextlib import closing
from dataclasses import replace
import sqlite3

import pytest

from actor_autonomy import Call, Check, Invoke, JobQueue, Operation, Recipe
from actor_autonomy.library import Library, induce, lower_bound, trial
from actor_research.induction import demonstrate, fresh, vocabulary
from actor_research.racing import greedy, weather


async def train(spec, teacher=weather):
    examples = [await demonstrate("oil", teacher, i) for i in range(20)]
    return induce(spec, examples)


async def evidence(spec, candidate):
    return [await trial(spec, candidate, str(i), fresh(i)) for i in range(100, 112)]


async def test_reusable_branch_is_checked_in_another_process_boundary(tmp_path):
    spec = vocabulary("oil")
    candidate = await train(spec)
    program = candidate.recipe(spec)
    assert len(program.steps) == 7 and sum(bool(s.when) for s in program.steps) == 4
    assert all(s.expect for s in program.steps if s.when)
    assert all(b"courier" not in candidate.body and x not in candidate.body for x in
               (b"role", b"partner", b"opponent", b"trip"))
    with pytest.raises(ValueError):
        await trial(spec, candidate, "1", fresh(1))
    path = tmp_path / "skills.sqlite"
    store = Library(path)
    trials = await evidence(spec, candidate)
    version = store.promote(spec, candidate, trials)
    with pytest.raises(ValueError):
        store.promote(spec, candidate, trials)
    db = Library(path)
    env = fresh(500)
    entry, = db.find(spec, env)
    assert entry.recipe == program and entry.version == version
    assert entry.successes == 12 and entry.attempts == 12
    assert not db.find(vocabulary("bread"), env)
    async with JobQueue(env) as queue:
        result = await queue.submit(entry.recipe).wait()
        assert result.confirmed == 5 and result.skipped == 2 and result.reason == "goal_confirmed"
    assert not db.find(spec, env)
    assert db.retire(version) and not db.retire(version)
    assert not db.find(spec, fresh(501))
    with pytest.raises(ValueError):
        db.promote(spec, candidate, trials)


async def test_reject_ambiguous_failed_or_repeated_evidence(tmp_path):
    spec = vocabulary("oil")
    db = Library(tmp_path / "test.sqlite")
    candidate = await train(spec, greedy)
    trials = await evidence(spec, candidate)
    assert lower_bound(12, 12) > .65 > lower_bound(11, 12)
    t = trials[0]
    for invalid in [trials[:11], trials[:11] + [t], trials[:11] + [replace(t, block="2")],
                    trials[:11] + [replace(t, block="new", version="elsewhere")],
                    trials[:11] + [replace(t, block="new", success=False)],
                    trials[:11] + [replace(t, block="new", ticks=-4)]]:
        with pytest.raises(ValueError):
            db.promote(spec, candidate, invalid)
    assert not db.find(spec, fresh(204))
    with pytest.raises(ValueError):
        candidate.recipe(vocabulary("bread"))


async def test_no_private_state_or_unregistered_actions_can_be_induced():
    spec = vocabulary("oil")
    _, trace = await demonstrate("oil", weather, 26)
    for op in [Operation("take.oil", {"speech": "Amy"}), Operation("secret")]:
        with pytest.raises(ValueError):
            induce(spec, [(str(i), [replace(trace[0], operation=op), *trace[1:]]) for i in range(3)])
    with pytest.raises(ValueError):
        induce(spec, [("one", trace)] * 3)
    failed = replace(trace[0], effect=replace(trace[0].effect, confirmed=False))
    with pytest.raises(ValueError):
        induce(spec, [(str(i), [failed, *trace[1:]]) for i in range(8)])
    with pytest.raises(ValueError):
        induce(spec, [(str(i), trace[:-1]) for i in range(8)])
    with pytest.raises(ValueError):
        spec.validate(spec.recipe((Call(action=Invoke(name="express"), fallback=Invoke(name="hidden")),)))
    with pytest.raises(ValueError):
        spec.validate(spec.recipe((Call(action=Invoke(name="express"), timeout=60., stall=12.,
                                        when=(spec.stages[0], Check(fact="storm", value=1))),)))
    with pytest.raises(ValueError):
        spec.validate(Recipe(name="leaked", steps=(Call(action=Invoke(name="express")),)))


async def test_corrupt_store_returns_no_candidate(tmp_path):
    path = tmp_path / "test.sqlite"
    db = Library(path)
    spec = vocabulary("oil")
    proposal = await train(spec)
    db.promote(spec, proposal, await evidence(spec, proposal))
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("UPDATE skill_v1 SET body=?", (b"untrusted",))
    assert not db.find(spec, fresh(400))
    assert b"courier" not in path.read_bytes()
