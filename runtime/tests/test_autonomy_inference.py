"""A short-lived request never owns an actuator or a participant identity."""
import asyncio
from dataclasses import replace
import threading

import pytest

from actor_autonomy import Frame
from actor_autonomy.inference import Cue, Opportunity, PENDING
from actor_research.live import LocalWorker, question
from actor_research.providers import Reply
from actor_vigil.counsel import SITUATIONS


def watch():
    return Frame("private-owner", "room", "day", 10, {"private": "secret"}, ("walk",))


def state():
    return Cue("ask", SITUATIONS["ask"].actions, {k: False for k in (
        "field", "marked", "work", "aid", "partners", "sight", "suspicion", "conflict")})


@pytest.mark.parametrize("changed", ["guard", "phase", "mask", "facts", "deadline", "owner", "sequence"])
async def test_advance_without_blocking_and_reject_stale_answers(changed):
    seen = []
    async def select(cue):
        seen.append(cue)
        return cue.options[0]

    now = [12.]
    a = Opportunity(select, budget=1, seconds=.3, clock=lambda: now[0])
    before, cue = watch(), state()
    assert a.poll(before, "one", cue, guard=99) is PENDING
    assert not seen
    await asyncio.sleep(0)
    assert seen == [cue] and "secret" not in repr(seen)
    after = replace(before, sequence=11)
    guard = 99
    if changed == "owner":
        after = replace(after, owner="another-owner")
    if changed == "sequence":
        after = replace(after, sequence=8)
    if changed == "guard":
        guard += 1
    if changed == "phase":
        after = replace(after, generation="other")
    if changed == "mask":
        cue = replace(cue, options=("ask", "leave"))
    if changed == "facts":
        cue = replace(cue, facts={"kit": True})
    if changed == "deadline":
        now[0] += .31
    if changed in {"owner", "sequence"}:
        with pytest.raises(ValueError):
            a.poll(after, "one", cue, guard=guard)
    else:
        assert a.poll(after, "one", cue, guard=guard) is None
        assert a.poll(after, "two", cue, guard=guard) is None
    assert not a.metrics["accepted"] and a.metrics["requested"] == 1
    await a.close()


@pytest.mark.parametrize("answer,count", [("ask", "accepted"), ("vote", "invalid"),
                                          (None, "abstained"), (KeyError, "failed")])
async def test_only_current_legal_labels_can_be_consumed_once(answer, count):
    async def select(cue):
        if answer is KeyError:
            raise KeyError("provider details")
        return answer

    a = Opportunity(select, budget=2, seconds=1.)
    f, cue = watch(), state()
    try:
        assert a.poll(f, "id", cue) is PENDING
        assert a.poll(f, "id", cue) is PENDING
        await asyncio.sleep(0)
        assert a.poll(f, "id", cue) == ("ask" if count == "accepted" else None)
        assert a.metrics[count] == 1 and a.poll(f, "id", cue) is None
        assert a.metrics["requested"] == 1 and "provider details" not in str(a.metrics)
    finally:
        await a.close()


def test_prompt_boundary_and_input_bounds():
    assert "secret" not in question(state(), 1).present()
    with pytest.raises(ValueError):
        question(replace(state(), facts={"words": "secret"}), 1)
    with pytest.raises(ValueError):
        Cue("send", ("yes", "yes"))
    for v in [0, 100, float("nan")]:
        with pytest.raises(ValueError):
            Opportunity(lambda c: "", budget=4, seconds=v)


class Cpu:
    def __init__(self):
        self.started = threading.Event()
        self.release = threading.Event()
        self.thread = None

    def answer(self, questions, style, *, cycle=False):
        self.thread = threading.get_ident()
        self.started.set()
        assert self.release.wait(3)
        return Reply("completed", .2, {"q00": "A"}, {"total_tokens": 17}, 0)


async def test_running_cpu_work_never_blocks_or_escapes_the_usage_ledger_on_timeout():
    engine = Cpu()
    worker = LocalWorker(engine, capacity=1, calls=2)
    a = Opportunity(worker, budget=1, seconds=.04)
    try:
        assert a.poll(watch(), "id", state()) is PENDING
        assert await asyncio.to_thread(engine.started.wait, 1)
        assert engine.thread != threading.get_ident()
        assert await worker(state()) is None
        await asyncio.sleep(.06)
        assert a.poll(watch(), "id", state()) is None and a.metrics["expired"] == 1
    finally:
        engine.release.set()
        await a.close()
        await worker.close()
    assert worker.profile["total_tokens"] == 17
    assert worker.profile["abandoned"] == worker.profile["saturated"] == 1
    assert worker.profile["computed"] == worker.profile["scheduled"] == 1


async def test_answers_return_to_their_caller_and_requests_are_bounded():
    engine = Cpu()
    engine.release.set()
    worker = LocalWorker(engine, calls=2)
    try:
        cue = state()
        first = await worker(cue)
        assert first in cue.options
        other = replace(cue, task="cover_job", options=SITUATIONS["cover_job"].actions)
        assert await worker(other) in other.options
        assert await worker(cue) is None
    finally:
        await worker.close()
    assert worker.profile["total_tokens"] == 34


async def test_request_that_expired_before_its_first_turn_never_enters_the_model():
    calls, now = [], [12.]

    async def select(cue):
        calls.append(cue)
        return cue.options[0]

    a = Opportunity(select, budget=2, seconds=.25, clock=lambda: now[0])
    assert a.poll(watch(), "missed", state()) is PENDING
    now[0] += .25
    await asyncio.sleep(0)
    assert a.poll(watch(), "missed", state()) is None
    assert not calls and a.metrics["expired"] == 1
    await asyncio.sleep(0)
    assert a.poll(watch(), "fresh", state()) is PENDING
    await asyncio.sleep(0)
    assert a.poll(watch(), "fresh", state()) == state().options[0]
    assert calls == [state()] and a.metrics["accepted"] == 1
    await a.close()


async def test_provider_gets_only_the_remaining_time_even_if_it_absorbs_cancellation():
    now = [0.]
    cancelled = asyncio.Event()

    async def select(cue):
        try:
            await asyncio.sleep(.4)
        except asyncio.CancelledError:
            cancelled.set()
        return cue.options[0]

    a = Opportunity(select, budget=1, seconds=3., clock=lambda: now[0])
    assert a.poll(watch(), "deferred", state()) is PENDING
    now[0] = 2.98
    try:
        await asyncio.wait_for(cancelled.wait(), .3)
        assert a.poll(watch(), "deferred", state()) is None
        assert not a.metrics["accepted"] and a.metrics["expired"] == 1
    finally:
        await a.close()
