"""Port conformance, bounded scripts, effects and command ownership without an engine."""
import asyncio
from dataclasses import replace
import json

import pytest

from actor_autonomy import Call, Check, Effect, Environment, Frame, Invoke, JobQueue, Operation, Recipe, Wait


def call(name, **fields):
    return Call(action=Invoke(name=name), **fields)


def script(*steps, name="test", **fields):
    return Recipe(name=name, steps=tuple(call(s) if isinstance(s, str) else s for s in steps), **fields)


class Cart:
    def __init__(self):
        self.state = Frame("owner", "episode", "day", 1, {"stock": 0}, ("pack", "carry", "rest"))
        self.changed = asyncio.Event()
        self.started = asyncio.Event()
        self.commands = []
        self.handlers = {}
        self.active = self.max_active = 0

    def read(self):
        return self.state

    def update(self, **fields):
        self.state = replace(self.state, sequence=self.state.sequence + 1, **fields)
        self.changed.set()
        self.changed = asyncio.Event()
        return self.state

    def validate(self, action):
        if action.name not in ("pack", "carry", "rest", "extra") or action.arguments:
            raise ValueError("Operation is not registered")

    async def wait_newer(self, after):
        while self.state.sequence <= after.sequence:
            await self.changed.wait()
        return self.state

    async def dispatch(self, action, expected, progress):
        assert expected == self.state
        assert action.name in expected.legal
        self.commands.append(action.name)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        self.started.set()
        try:
            if action.name in self.handlers:
                return await self.handlers[action.name](progress)
            frame = self.update(facts={"stock": expected.facts["stock"] + 1})
            return Effect(True, "delivered", frame.sequence)
        finally:
            self.active -= 1


def test_owner_view_and_operation_detach_and_validate():
    features = {"n": 1}
    state = Frame("p", "e", "day", 1, features, ("pack",))
    action = Operation("pack", features)
    features["n"] = 3
    assert state.facts["n"] == action.arguments["n"] == 1
    assert isinstance(Cart(), Environment)
    with pytest.raises(TypeError):
        state.facts["n"] = 3
    for fields in ({"owner": ""}, {"sequence": False}, {"legal": ("a", "a")}, {"outcome": "win"},
                   {"status": "terminated"}, {"facts": {"bad": None}}, {"facts": {"f": float("nan")}},
                   {"status": "truncated", "legal": (), "outcome": "loss"}):
        with pytest.raises(ValueError):
            replace(state, **fields)
    for args in ({"a": []}, {"b": "x" * 513}, {"k": 2**55}, {"file/path": 1}):
        with pytest.raises(ValueError):
            Operation("pack", args)
    with pytest.raises(ValueError):
        Effect(True, "ok", 1, retryable=True)


def test_recipe_roundtrip_fail_closed_for_arbitrary_or_unbounded_scripts():
    r = script("carry", call("rest", attempts=2, fallback=Invoke(name="pack")))
    assert Recipe.decode(r.encode()) == r
    for source in (b"", b"null", b'{"name":"n","name":"b"}', b"x" * 20000, b"[" * 3400,
                   b'{"spec":"actor.recipe.v1","name":"a","steps":[{"kind":"exec","code":"x"}]}',
                   r.encode().replace(b'"carry"', b'"../bad"'),
                   r.encode().replace(b'"carry"', b'"carry","name":"pack"'),
                   r.encode().replace(b'"lifetime":120.0', b'"lifetime":NaN'),
                   r.encode().replace(b'"lifetime":120.0', b'"lifetime":true')):
        with pytest.raises(ValueError):
            Recipe.decode(source)
    with pytest.raises(ValueError):
        script(*(call("pack", attempts=3) for _ in range(22)))
    with pytest.raises(ValueError):
        script(Wait(reason="busy", until=(), timeout=1))
    with pytest.raises(ValueError):
        script(call("pack", attempts=0))


def test_predicate_type_safety():
    state = Cart().read()
    assert Check(fact="stock", value=0.0).holds(state)
    assert not Check(fact="stock", value=False).holds(state)
    assert not Check(fact="unknown", test="ne", value="x").holds(state)
    assert not Check(fact="stock", test="ne", value="0").holds(state)
    assert Check(fact="stock", test="lt", value=1).holds(state)
    with pytest.raises(ValueError):
        Check(fact="stock", test="ge", value=True)


async def test_prevalidate_dormant_branches_and_detach_mutable_arguments():
    cart = Cart()
    async with JobQueue(cart) as queue:
        with pytest.raises(ValueError):
            queue.submit(script(call("pack", fallback=Invoke(name="untrusted"))))
        r = script("carry")
        handle = queue.submit(r)
        r.steps[0].action.arguments["untrusted"] = True
        outcome = await handle.wait()
        assert outcome.confirmed == 1 and cart.commands == ["carry"]


async def test_serial_jobs_priority_fifo_bounded_capacity_and_goal_short_circuit():
    cart = Cart()
    async with JobQueue(cart, capacity=3) as queue:
        late = queue.submit(script("rest"))
        high = queue.submit(script("carry", "carry", goal=(Check(fact="stock", value=1),)), priority=3)
        second = queue.submit(script("pack"), priority=3)
        with pytest.raises(asyncio.QueueFull):
            queue.submit(script("rest"))
        results = await asyncio.gather(late.wait(), high.wait(), second.wait())
        assert [r.reason for r in results] == ["completed", "goal_confirmed", "completed"]
        assert cart.commands == ["carry", "pack", "rest"] and cart.max_active == 1
        skipped = await queue.submit(script("rest", goal=(Check(fact="stock", value=3),))).wait()
        assert skipped.reason == "already_met" and skipped.calls == 0


async def test_urgent_request_displaces_only_lower_priority_and_never_overlaps_cleanup():
    cart = Cart()
    events = []

    async def long_work(progress):
        try:
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(.01)
            events.append("stopped")

    cart.handlers["carry"] = long_work
    async with JobQueue(cart, capacity=1) as queue:
        slow = queue.submit(script("carry"))
        await asyncio.wait_for(cart.started.wait(), 1)
        low = queue.submit(script("rest"))
        alarm = queue.submit(script("pack"), priority=100, interrupt=True)
        assert (await asyncio.wait_for(alarm.wait(), 1)).confirmed == 1
        assert events == ["stopped"] and cart.max_active == 1
        assert (await slow.wait()).reason == "preempted"
        assert (await low.wait()).reason == "displaced"
        assert cart.commands == ["carry", "pack"]


async def test_wait_is_observation_driven_and_handles_explicit_cancellation():
    cart = Cart()
    script1 = script(Wait(reason="await_delivery", until=(Check(fact="stock", value=3),), timeout=1), "rest")
    async with JobQueue(cart, history=4) as queue:
        job = queue.submit(script1)
        await asyncio.sleep(.005)
        assert queue.updates()[-1].event == "waiting"
        last = queue.updates()[-1].sequence
        waiter = asyncio.create_task(queue.wait_updates(last))
        cart.update(facts={"stock": 2})
        await asyncio.sleep(.001)
        assert not job.done
        cart.update(facts={"stock": 3})
        assert (await asyncio.wait_for(waiter, 1))[0].event == "awakened"
        assert (await job.wait()).waiting > 0
        assert len(queue.updates()) == 4
        again = queue.submit(script1)
        await asyncio.sleep(.005)
        assert again.cancel()
        assert (await again.wait()).status == "cancelled"
        assert not again.cancel()
    assert await queue.wait_updates(9999) == ()


async def test_observer_cancellation_does_not_cancel_execution_and_close_drains():
    cart = Cart()
    q = JobQueue(cart)
    job = q.submit(script(Wait(reason="await_delivery", until=(Check(fact="stock", value=9),), timeout=1)))
    other = q.submit(script("rest"))
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(job.wait(), .01)
    assert not job.done and other.cancel()
    await q.close()
    assert (await job.wait()).reason == "queue_closed"
    assert (await other.wait()).reason == "cancelled"
    with pytest.raises(RuntimeError):
        q.submit(script("carry"))


async def test_stall_ignores_repeating_low_water_marks_and_unrelated_frames():
    cart = Cart()

    async def circle(progress):
        while True:
            cart.update()
            progress(.3)
            progress(.2)
            await asyncio.sleep(.002)

    cart.handlers["carry"] = circle
    async with JobQueue(cart) as q:
        result = await asyncio.wait_for(q.submit(script(call("carry", stall=.03))).wait(), 1)
        assert result.reason == "no_progress" and result.acting > .025
        assert [e.progress for e in q.updates() if e.event == "progress"] == [.3]
        assert all(e.progress is None for e in q.updates() if e.event != "progress")
        assert cart.active == 0


async def test_increasing_progress_stays_alive_and_queued_work_expires():
    cart = Cart()

    async def progress_work(progress):
        for i in range(1, 6):
            await asyncio.sleep(.012)
            progress(i / 5)
        return Effect(True, "delivered", cart.update().sequence)

    cart.handlers["carry"] = progress_work
    async with JobQueue(cart) as q:
        first = q.submit(script(call("carry", stall=.04)))
        expires = q.submit(script("rest", lifetime=.02))
        assert (await first.wait()).status == "succeeded"
        assert (await expires.wait()).status == "expired"
        assert cart.commands == ["carry"]
        assert [u.progress for u in q.updates() if u.job == first.id and u.event == "progress"] == [
            .2, .4, .6, .8, 1.]


async def test_late_progress_cannot_revive_an_expired_watchdog(monkeypatch):
    from types import SimpleNamespace
    from actor_autonomy import jobs

    now = 1.
    monkeypatch.setattr(jobs, "time", SimpleNamespace(monotonic=lambda: now))
    cart = Cart()

    async def blocked(progress):
        nonlocal now
        progress(.25)
        now += .5
        progress(.8)
        return Effect(True, "delivered", cart.update().sequence)

    cart.handlers["carry"] = blocked
    async with JobQueue(cart) as q:
        result = await q.submit(script(call("carry", stall=.5, attempts=2))).wait()
        assert result.reason == "no_progress" and result.calls == 1 and not result.confirmed
        assert [u.progress for u in q.updates() if u.progress is not None] == [.25]


async def test_progress_is_bounded_and_resets_on_each_attempt():
    cart = Cart()

    async def report(progress):
        for value in (True, "private", float("inf"), float("nan"), -1, 2, .3, .3, .1):
            progress(value)
        if len(cart.commands) == 1:
            return Effect(False, "busy", cart.state.sequence, retryable=True)
        progress(1)
        return Effect(True, "delivered", cart.update().sequence)

    cart.handlers["carry"] = report
    async with JobQueue(cart) as q:
        result = await q.submit(script(call("carry", attempts=2, retry_delay=.01))).wait()
        assert result.calls == 2 and result.confirmed == 1
        assert [u.progress for u in q.updates() if u.progress is not None] == [.3, .3, 1.]


async def test_pending_expiry_resolves_ticket_and_recovers_space_without_touching_the_lease():
    cart = Cart()
    release = asyncio.Event()

    async def hold(progress):
        await release.wait()
        return Effect(True, "delivered", cart.update().sequence)

    cart.handlers["carry"] = hold
    async with JobQueue(cart, capacity=2) as q:
        first = q.submit(script("carry"))
        await cart.started.wait()
        later = q.submit(script("rest", lifetime=5), priority=2)
        early = q.submit(script("pack", lifetime=.01), priority=1)
        cursor = q.updates()[-1].sequence
        updates = await q.wait_updates(cursor, seconds=.5)
        assert [(u.job, u.event, u.code) for u in updates] == [(early.id, "expired", "lifetime")]
        assert early.done and not early.cancel() and not later.done and q.active_id == first.id
        r = await early.wait()
        assert r.elapsed == r.queued >= .01 and r.acting == r.waiting == r.calls == 0
        assert q.pending == 1 and cart.commands == ["carry"]
        fresh = q.submit(script("pack"), priority=3)
        release.set()
        for t in (first, fresh, later):
            assert (await t.wait()).status == "succeeded"
        assert cart.commands == ["carry", "pack", "rest"]
        assert sum(u.event == "expired" for u in q.updates()) == 1


async def test_pending_jobs_can_expire_during_preemption_cleanup():
    cart = Cart()
    cleaning, release = asyncio.Event(), asyncio.Event()

    async def interruptible(progress):
        try:
            await asyncio.Event().wait()
        finally:
            cleaning.set()
            await release.wait()

    cart.handlers["carry"] = interruptible
    async with JobQueue(cart) as q:
        first = q.submit(script("carry"))
        await cart.started.wait()
        urgent = q.submit(script("pack", lifetime=.025), interrupt=True, priority=9)
        await cleaning.wait()
        try:
            r = await asyncio.wait_for(urgent.wait(), .5)
            assert r.status == "expired" and not r.calls and not q.pending and q.active_id == first.id
        finally:
            release.set()
        assert (await first.wait()).reason == "preempted"
        assert (await q.submit(script("rest")).wait()).status == "succeeded"
        assert cart.commands == ["carry", "rest"]


async def test_expiry_beats_eviction_and_cancellation_even_before_the_next_loop_turn(monkeypatch):
    from types import SimpleNamespace
    from actor_autonomy import jobs

    now = 1.
    monkeypatch.setattr(jobs, "time", SimpleNamespace(monotonic=lambda: now))
    cart = Cart()
    async with JobQueue(cart, capacity=2) as q:
        low = q.submit(script("rest"), priority=0)
        high = q.submit(script("pack", lifetime=1), priority=5)
        now += 2
        new = q.submit(script("carry", lifetime=1), priority=1, interrupt=True)
        assert high.done and not low.done and q.pending == 2
        now += 2
        assert not new.cancel() and new.done
        assert (await new.wait()).status == (await high.wait()).status == "expired"
        assert (await low.wait()).status == "succeeded"
        assert cart.commands == ["rest"]


async def test_removing_earliest_pending_job_rearms_for_the_next_deadline():
    cart = Cart()

    async def hold(progress):
        await asyncio.Event().wait()

    cart.handlers["carry"] = hold
    async with JobQueue(cart) as q:
        first = q.submit(script("carry"))
        await cart.started.wait()
        long = q.submit(script("pack", lifetime=4))
        mid = q.submit(script("rest", lifetime=.04))
        short = q.submit(script("pack", lifetime=.02))
        assert short.cancel()
        assert (await asyncio.wait_for(mid.wait(), .5)).status == "expired"
        assert (await short.wait()).status == "cancelled"
        assert not first.done and not long.done and q.pending == 1
    assert (await long.wait()).reason == "queue_closed"
    assert (await first.wait()).reason == "queue_closed"
    assert cart.commands == ["carry"]
    assert sum(u.event == "expired" for u in q.updates()) == 1


async def test_ambiguous_outcome_never_replays_but_known_no_effect_may_recover():
    cart = Cart()

    async def missing(progress):
        return Effect(False, "unknown_outcome", cart.state.sequence)

    async def safe(progress):
        return Effect(False, "occupied", cart.state.sequence, retryable=True)

    cart.handlers["carry"] = missing
    async with JobQueue(cart) as q:
        r = script(call("carry", attempts=2, retry_delay=.01, fallback=Invoke(name="rest")))
        bad = await q.submit(r).wait()
        assert bad.status == "failed" and bad.calls == 1 and not bad.fallbacks
        cart.handlers["carry"] = safe
        ok = await q.submit(r).wait()
        assert ok.calls == 3 and ok.retries == ok.fallbacks == ok.confirmed == 1
        assert cart.commands == ["carry", "carry", "carry", "rest"]


@pytest.mark.parametrize("condition,reason", [
    ("blocked", "prerequisite"), ("skip", "no_applicable_step"), ("mask", "unavailable"),
    ("phase", "generation_changed"), ("owner", "generation_changed"), ("truncated", "truncated"),
    ("effect", "postcondition_failed"), ("goal", "goal_unmet"),
    ("missing", "missing_readback"), ("future", "invalid_sequence"),
])
async def test_recheck_conditions_and_generation_at_execution(condition, reason):
    cart = Cart()
    never = (Check(fact="stock", value=99),)
    cases = {
        "blocked": script("pack", prerequisite=never), "skip": script(call("carry", when=never)),
        "mask": script("extra"), "effect": script(call("carry", expect=never)), "goal": script("rest", goal=never),
    }

    async def invalid(progress):
        return Effect(True, "delivered", cart.state.sequence + int(condition == "future"))

    cart.handlers["pack"] = invalid
    async with JobQueue(cart) as q:
        job = q.submit(cases.get(condition, script("pack")))
        if condition == "phase":
            cart.update(generation="night")
        elif condition == "owner":
            cart.update(owner="other")
        elif condition == "truncated":
            cart.update(status="truncated", legal=())
        assert (await job.wait()).reason == reason
        if condition in ("blocked", "skip", "mask", "phase", "owner", "truncated"):
            assert not cart.commands


async def test_quarantine_adapter_that_does_not_drain():
    cart = Cart()
    released = asyncio.Event()

    async def stubborn(progress):
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await released.wait()
            return Effect(False, "cancelled", cart.state.sequence)

    cart.handlers["carry"] = stubborn
    async with JobQueue(cart, drain_seconds=.02) as q:
        task = q.submit(script(call("carry", stall=.02)))
        next_task = q.submit(script("pack"))
        try:
            assert (await asyncio.wait_for(task.wait(), 1)).reason == "cleanup_timeout"
            assert not q.healthy and (await next_task.wait()).reason == "adapter_quarantined"
            assert cart.commands == ["carry"]
        finally:
            released.set()
            await asyncio.sleep(0)


@pytest.mark.parametrize("mode,reason", [
    ("cancel", "cancelled"), ("preempt", "preempted"), ("close", "queue_closed"),
])
async def test_stop_between_worker_start_and_adapter_entry_does_not_issue_a_command(mode, reason):
    cart = Cart()
    async with JobQueue(cart) as q:
        ticket = q.submit(script("pack"))
        arrived = []

        async def revoke():
            # The queue worker has scheduled its operation task. This task
            # was already runnable, so dispatch has not yet begun.
            assert q.active_id == ticket.id and not cart.commands
            if mode == "close":
                await q.close()
            elif mode == "preempt":
                arrived.append(q.submit(script("rest"), priority=99, interrupt=True))
            else:
                assert ticket.cancel()

        await asyncio.create_task(revoke())
        result = await ticket.wait()
        assert result.status == "cancelled" and result.reason == reason
        assert result.calls == result.confirmed == 0
        assert not any(x.event == "dispatch" and x.job == ticket.id for x in q.updates())
        for next_job in arrived:
            assert (await next_job.wait()).confirmed == 1
        assert cart.commands == (["rest"] if mode == "preempt" else [])


@pytest.mark.parametrize("kind,reason", [
    ("lifetime", "lifetime"), ("timeout", "step_deadline"), ("stall", "no_progress"),
])
async def test_command_cannot_start_after_its_own_deadline(monkeypatch, kind, reason):
    from types import SimpleNamespace
    from actor_autonomy import jobs

    now = 1.
    monkeypatch.setattr(jobs, "time", SimpleNamespace(monotonic=lambda: now))

    def overdue():
        nonlocal now
        now += .5

    cart = Cart()
    step = call("pack", **({kind: .5} if kind != "lifetime" else {}))
    async with JobQueue(cart) as q:
        ticket = q.submit(script(step, lifetime=.5 if kind == "lifetime" else 10.))
        asyncio.get_running_loop().call_soon(overdue)
        result = await ticket.wait()
        assert result.reason == reason and not cart.commands and not result.calls
        assert not any(x.event == "dispatch" for x in q.updates())


@pytest.mark.parametrize("condition,reason", [
    ("mask", "unavailable"), ("when", "precondition_changed"), ("owner", "generation_changed"),
    ("goal", "goal_confirmed"), ("episode", "generation_changed"), ("truncated", "truncated"),
    ("fresh", "goal_confirmed"),
])
async def test_observation_can_change_before_adapter_entry(condition, reason):
    cart = Cart()
    updates = dict(mask={"legal": ("rest",)}, when={"facts": {"stock": 2}},
                   owner={"owner": "new"}, goal={"facts": {"stock": 1}}, episode={"episode": "other"},
                   truncated={"legal": (), "status": "truncated"}, fresh={"facts": {"stock": 0, "turn": 1}})
    async with JobQueue(cart) as q:
        step = call("pack", when=(Check(fact="stock", value=0),))
        ticket = q.submit(script(step, goal=(Check(fact="stock", value=1),)))
        asyncio.get_running_loop().call_soon(lambda: cart.update(**updates[condition]))
        result = await ticket.wait()
        assert result.reason == reason
        assert result.calls == result.confirmed == int(condition == "fresh")
        assert cart.commands == (["pack"] if condition == "fresh" else [])


async def test_retry_cannot_repeat_a_goal_reached_during_backoff():
    cart = Cart()

    async def occupied(progress):
        asyncio.get_running_loop().call_soon(lambda: cart.update(facts={"stock": 1}))
        return Effect(False, "occupied", cart.state.sequence, retryable=True)

    cart.handlers["pack"] = occupied
    async with JobQueue(cart) as q:
        step = call("pack", attempts=2, retry_delay=.01, fallback=Invoke(name="carry"))
        answer = await q.submit(script(step, goal=(Check(fact="stock", value=1),))).wait()
        assert answer.status == "succeeded" and answer.reason == "goal_confirmed"
        assert answer.calls == 1 and answer.retries == answer.fallbacks == answer.confirmed == 0
        assert cart.commands == ["pack"]


async def test_script_prerequisite_must_still_hold_at_entry_but_may_change_as_a_result():
    cart = Cart()
    async with JobQueue(cart) as q:
        plan = script("pack", "carry", prerequisite=(Check(fact="stock", value=0),))
        ticket = q.submit(plan)
        asyncio.get_running_loop().call_soon(lambda: cart.update(facts={"stock": 1}))
        result = await ticket.wait()
        assert result.reason == "prerequisite" and not cart.commands
        cart.update(facts={"stock": 0})
        assert (await q.submit(plan).wait()).confirmed == 2
        assert cart.commands == ["pack", "carry"]


async def test_cancel_rejects_boolean_and_float_aliases_of_an_integer_id():
    cart = Cart()
    async with JobQueue(cart) as q:
        ticket = q.submit(script("pack"))
        assert not q.cancel(True) and not q.cancel(float(ticket.id))
        assert (await ticket.wait()).confirmed == 1


@pytest.mark.parametrize("during_wait", [False, True])
async def test_goal_fulfilled_by_another_agent_ends_an_unrelated_wait(during_wait):
    cart = Cart()
    entered = asyncio.Event()
    wait = cart.wait_newer

    async def listening(frame):
        entered.set()
        return await wait(frame)

    cart.wait_newer = listening
    async with JobQueue(cart) as queue:
        step = Wait(reason="shop_open", until=(Check(fact="shop", value=True),), timeout=.25)
        job = queue.submit(script(step, "pack", goal=(Check(fact="stock", value=1),)))
        if during_wait:
            await asyncio.wait_for(entered.wait(), 1)
            cart.update(facts={"stock": 1})
        else:
            asyncio.get_running_loop().call_soon(lambda: cart.update(facts={"stock": 1}))
        result = await job.wait()
        assert result.status == "succeeded" and result.reason == "goal_confirmed"
        assert not cart.commands and not result.calls and not result.confirmed
        assert entered.is_set() == during_wait
