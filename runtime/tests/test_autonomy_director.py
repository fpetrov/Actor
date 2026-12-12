import asyncio
from dataclasses import replace

import pytest

from actor_autonomy import Call, Check, Effect, Frame, Invoke, Recipe, Wait
from actor_autonomy.director import Advice, Agenda, Director, Goal
from actor_research.induction import fresh
from actor_research.racing import bid


def option(name, value=1, priority=10, **kw):
    return Goal(Recipe(name=name, steps=(Call(action=Invoke(name=name)),)), value, priority, **kw)


class Harbor:
    def __init__(self):
        self.frame = Frame("captain", "watch", "day", 0, {"danger": False, "n": 0},
                           ("stock", "ferry", "chart", "alert"))
        self.event = asyncio.Event()
        self.calls = []
        self.work = None

    def read(self):
        return self.frame

    def change(self, **kwargs):
        self.frame = replace(self.frame, sequence=self.frame.sequence + 1, **kwargs)
        self.event.set()
        self.event = asyncio.Event()

    async def wait_newer(self, initial):
        while self.frame.sequence == initial.sequence:
            await self.event.wait()
        return self.frame

    def validate(self, op):
        if op.arguments:
            raise ValueError("Unexpected arguments")

    async def dispatch(self, op, frame, progress):
        self.calls.append(op.name)
        if self.work:
            result = await self.work(op.name, frame)
            if result:
                return result
        self.change(facts={**self.frame.facts, "n": len(self.calls)})
        return Effect(True, "ack", self.frame.sequence)


def agenda(frame):
    return Agenda((option("stock", 5), option("ferry", 3), option("chart", 1)), "tide")


async def test_speculates_with_a_mask_while_acting_and_rechecks_legality():
    for answer in ("chart", "alert", "stock", None):
        env = Harbor()
        records = []
        started = asyncio.Event()

        async def choose(frame, names):
            assert frame.owner == "captain" and names == ("ferry", "chart")
            started.set()
            return answer

        async def work(name, frame):
            await asyncio.wait_for(started.wait(), 1.)
        env.work = work
        driver = Director(env, agenda, advice=Advice(choose, budget=1), record=records.append)
        stats = await driver.run(limit=2)
        assert stats.reason == "budget" and stats.jobs == 2 and stats.confirmed == 2
        assert stats.planner["requested"] == 1
        assert env.calls == ["stock", "chart" if answer == "chart" else "stock"]
        assert records[1].source == ("advice" if answer == "chart" else "utility")
        with pytest.raises(ValueError):
            await driver.run()


async def test_advice_cannot_resurrect_an_earlier_mask():
    env = Harbor()

    async def choose(frame, offered):
        return "chart"

    async def work(name, f):
        env.change(legal=("stock", "ferry"))
    env.work = work
    stats = await Director(env, agenda, advice=Advice(choose, 2)).run(limit=2)
    assert env.calls == ["stock"] * 2 and stats.planner["unavailable"] == 1


@pytest.mark.parametrize("kind", ("no_goal", "ineligible", "retired", "backoff", "cooldown"))
async def test_rest_causes_distinguish_no_task_from_a_permanently_suppressed_option(kind):
    env = Harbor()
    async def work(name, frame):
        if kind in ("retired", "backoff"):
            return Effect(False, "blocked", frame.sequence, retryable=kind == "backoff")
    env.work = work

    def plan(frame):
        choices = (() if kind == "no_goal" else
                   (option("absent"),) if kind == "ineligible" else
                   (option("stock", cooldown=2.),))
        return Agenda(choices, "lookout", .012)
    report = await Director(env, plan).run(seconds=.085)
    assert report.reason == "timeout" and len(env.calls) == int(kind not in ("no_goal", "ineligible"))
    assert report.waiting > .04 and report.pause_causes[kind] == pytest.approx(report.waiting)
    assert report.longest_rest == pytest.approx(report.waits["lookout"])
    assert report.retired_goals["stock"] == (report.waiting if kind == "retired" else 0.)
    rows = report.rest_summary()
    assert rows and {r["purpose"] for r in rows} == {"lookout"}
    assert {r["cause"] for r in rows} == {kind}
    assert {r["wake"] for r in rows} <= {"timer", "cancelled"}
    assert sum(r["seconds"] for r in rows) == pytest.approx(report.waiting)
    rows[0]["count"] = 0
    assert report.rest_summary()[0]["count"] >= 1


async def test_waiting_inside_a_recipe_is_counted_once_and_separately():
    env = Harbor()
    ready = Wait(reason="tide", until=(Check(fact="danger", value=True),), timeout=.6)
    goal = Goal(Recipe(name="alert", steps=(ready,)), 1)
    async def change():
        await asyncio.sleep(.04)
        env.change(facts={"danger": True})
    task = asyncio.create_task(change())
    report = await Director(env, lambda _: Agenda((goal,), "lookout")).run(seconds=1, limit=1)
    await task
    assert report.waiting > 0 and report.waiting == report.pause_causes["recipe"]
    assert not report.waits and not report.longest_rest and not report.rest_summary()


async def test_retirement_intervals_overlap_but_remain_one_pause():
    env = Harbor()
    async def unknown(name, frame):
        return Effect(False, "unknown", frame.sequence)
    env.work = unknown
    report = await Director(env, agenda).run(seconds=.1)
    assert len(env.calls) == 3
    assert report.waiting == pytest.approx(sum(report.pause_causes.values()))
    assert report.waiting > 0 and report.longest_rest == report.waiting
    assert set(report.retired_goals) == set(env.calls)
    assert report.retired_goals["chart"] == report.retired_goals["stock"] == report.waiting


async def test_a_transport_timeout_does_not_spin_in_an_intentional_wait():
    env = Harbor()
    async def broken(*args):
        raise TimeoutError("lost contact")
    env.wait_newer = broken
    driver = Director(env, lambda f: Agenda((), "lookout"))
    with pytest.raises(TimeoutError, match="lost contact"):
        await driver.run(seconds=.3)
    assert not driver.activity.reason and driver.activity.waiting < .2


@pytest.mark.parametrize("renewable,expected", [((), 1), (("ferry",), 2), (("chart",), 1)])
async def test_freshly_replan_interrupted_movement_only_with_host_opt_in(renewable, expected):
    env = Harbor()
    started = asyncio.Event()
    async def work(name, frame):
        if name == "ferry" and len(env.calls) == 1:
            started.set()
            await asyncio.Event().wait()
        if name == "alert":
            env.change(facts={"danger": False, "n": 1})
        if name == "ferry":
            env.change(status="terminated", legal=(), outcome="across")
    env.work = work
    def opportunities(f):
        return Agenda((option("alert", priority=90) if f.facts["danger"] else option("ferry"),), "tide", .5)
    history = []
    director = Director(env, opportunities, renewable=renewable, record=history.append,
                        urgency=lambda f: 90 if f.facts["danger"] else 0)
    task = asyncio.create_task(director.run(seconds=.7))
    await asyncio.wait_for(started.wait(), .5)
    env.change(facts={"danger": True, "n": 0})
    report = await task
    assert report.preemptions == 1 and env.calls[:2] == ["ferry", "alert"]
    assert env.calls.count("ferry") == expected
    assert (report.reason == "terminated") == (expected == 2)
    assert report.renewable_stops == report.replanned == report.replanned_ok == expected - 1
    assert history[0].can_renew == (expected == 2)
    assert history[0].renews is history[1].renews is None
    if expected == 2:
        assert history[2].renews == history[0].result.job and not history[2].can_renew


def test_renewal_excludes_partial_recipes_fallbacks_and_unobserved_errors():
    from types import SimpleNamespace
    director = Director(Harbor(), agenda, renewable=("ferry",))
    claim = option("ferry")
    step = claim.recipe.steps[0]
    def valid(g, **changes):
        result = SimpleNamespace(**{"status": "cancelled", "reason": "cancelled", "confirmed": 0,
                                   "calls": 1, **changes})
        return director._renewable_interruption(g, result)
    assert valid(claim)
    assert not valid(claim, confirmed=1)
    assert not valid(claim, reason="generation_changed")
    assert not valid(claim, status="failed", reason="observation_timeout")
    for steps in [(step, step), (step.model_copy(update={"fallback": Invoke(name="stock")}),)]:
        assert not valid(replace(claim, recipe=Recipe(name="ferry", steps=steps)))


async def test_react_to_urgent_change_after_cleanup_and_drop_advisory():
    env = Harbor()
    cleaned = asyncio.Event()
    started = asyncio.Event()
    drained = asyncio.Event()

    async def work(name, frame):
        if name == "stock":
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                await asyncio.sleep(.01)
                cleaned.set()
        else:
            assert name == "alert" and cleaned.is_set()
            env.change(legal=(), status="terminated", outcome="saved")

    async def slow(frame, options):
        try:
            await asyncio.Event().wait()
        finally:
            drained.set()

    env.work = work
    action = Director(env, lambda f: Agenda((option("alert", 1, 90), *agenda(f).goals), "safe")
                      if f.facts["danger"] else agenda(f),
                      urgency=lambda f: 90 if f.facts["danger"] else 0, advice=Advice(slow, budget=1))
    task = asyncio.create_task(action.run(seconds=1))
    await asyncio.wait_for(started.wait(), .5)
    env.change(facts={"danger": True, "n": 0})
    report = await task
    assert env.calls == ["stock", "alert"] and report.preemptions == 1 and drained.is_set()
    assert report.outcome == "saved" and report.reason == "terminated" and report.confirmed == 1
    assert report.stops["cancelled"] == 1


async def test_ambiguous_actions_do_not_repeat_in_the_same_generation():
    env = Harbor()

    async def fail(name, frame):
        if name == "stock":
            return Effect(False, "unknown", frame.sequence)
        if name == "ferry":
            env.change(generation="night")

    env.work = fail
    report = await Director(env, agenda).run(limit=3)
    assert env.calls == ["stock", "ferry", "stock"]
    assert report.stops["unknown"] == 2


async def test_backoff_for_acknowledged_non_effect_and_wake_deadline():
    env = Harbor()

    async def fail_once(name, frame):
        if len(env.calls) == 1:
            return Effect(False, "occupied", frame.sequence, retryable=True)
    env.work = fail_once
    report = await Director(env, lambda f: Agenda((option("stock"),), "retry", 2)).run(seconds=1, limit=2)
    assert env.calls == ["stock", "stock"] and report.stops["occupied"] == 1
    assert report.waits["retry"] >= .24 and report.confirmed == 1


async def test_wait_ignores_heartbeat_and_exits_on_changed_owner():
    env = Harbor()
    evaluations = 0

    def unavailable(frame):
        nonlocal evaluations
        evaluations += 1
        return Agenda((), "tide")
    driver = Director(env, unavailable, wake=lambda f: f.facts["danger"])
    task = asyncio.create_task(driver.run(seconds=1))
    await asyncio.sleep(.01)
    for i in range(8):
        env.change(facts={"n": i, "danger": False})
        await asyncio.sleep(0)
    env.change(owner="other")
    report = await task
    assert report.reason == "owner_changed" and evaluations == 1 and not env.calls
    assert report.waits["tide"] > 0 and report.outcome is None


async def test_timeout_accounts_inflight_cancel_and_slow_advice_cannot_block():
    env = Harbor()

    async def wait(*args):
        await asyncio.Event().wait()
    env.work = wait
    report = await Director(env, agenda, advice=Advice(wait, 1, timeout=.01)).run(seconds=.06)
    assert report.reason == "timeout" and report.outcome is None and report.jobs == 1
    assert report.acting > .03 and report.confirmed == 0 and report.operations == 1


async def test_director_runs_an_entire_independent_match_with_a_local_selector():
    env = fresh(3503)
    rows = []
    driver = Director(env, lambda f: Agenda(tuple(option(op) for op in f.legal), "others"),
                      select=lambda f, legal: bid(f), record=rows.append)
    summary = await driver.run(seconds=3)
    assert summary.reason == "terminated" and summary.outcome in ("win", "draw", "loss")
    assert summary.selected["local"] >= 4 and len(rows) == summary.jobs
    assert all(r.choice in r.candidates for r in rows)
    assert rows[-1].after.status == "terminated"


def test_schema_wait_and_typed_masks():
    f = Harbor().read()
    wait = Wait(reason="tide", until=(Check(fact="danger", value=True),), timeout=1.)
    assert Goal(Recipe(name="tide", steps=(wait,)), 0).feasible(f)
    assert not option("unregistered").feasible(f)
    with pytest.raises(ValueError):
        Agenda((option("chart"), option("chart")), "wait")
    with pytest.raises(ValueError):
        Advice(None, 0)


async def test_ambiguous_effect_blocks_only_that_incident_even_after_revisiting():
    env = Harbor()
    targets = ["berth.a", "berth.b", "berth.a"]

    def plan(f):
        return Agenda((option("stock", 2, incident=targets[f.facts["n"]]), option("chart")), "tide")

    async def lost(name, frame):
        if name == "stock":
            env.change(facts={"n": frame.facts["n"] + 1, "danger": False})
            return Effect(False, "unknown", env.read().sequence)
    env.work = lost
    await Director(env, plan).run(limit=3, seconds=1)
    assert env.calls == ["stock", "stock", "chart"]
    with pytest.raises(ValueError):
        option("ferry", incident="untrusted phrase")


async def test_advice_cannot_follow_a_name_to_a_different_incident():
    env = Harbor()

    def plan(f):
        return Agenda((option("stock", 3), option("ferry", 2),
                       option("chart", 1, incident="mark." + str(f.facts["n"]))), "tide")

    async def choose(frame, names):
        assert names == ("ferry", "chart")
        return "chart"

    stats = await Director(env, plan, advice=Advice(choose, 1)).run(limit=2)
    assert env.calls == ["stock"] * 2 and stats.planner["unavailable"] == 1


@pytest.mark.parametrize("floor, successor, expected_confirmed", [
    (None, 68, False), (72, 68, True), (72, 72, True), (72, 75, False), (72, 97, False),
])
async def test_receipt_can_follow_the_observation_that_enabled_the_next_action(floor, successor, expected_confirmed):
    env = Harbor()
    goal = option("stock", priority=55, interrupt_floor=floor)
    observed = asyncio.Event()

    def urgency(frame):
        if frame.facts["n"]:
            observed.set()
            return successor
        return 0

    async def work(name, frame):
        env.change(facts={"n": 1})
        await observed.wait()
        if not expected_confirmed:
            await asyncio.Event().wait()
        return Effect(True, "receipt", env.read().sequence)

    env.work = work
    d = Director(env, lambda _: Agenda((goal,), "delivery"), urgency=urgency)
    result = await d.run(seconds=1, limit=1)
    assert env.calls == ["stock"]
    assert result.preemptions == int(not expected_confirmed)
    assert result.confirmed == int(expected_confirmed)
    assert result.reason == "budget"


async def test_an_interruption_floor_never_promotes_a_purchase_over_more_important_work():
    for priority, floor, winner in ((55, 72, "alert"), (72, None, "stock"), (55, None, "alert")):
        env = Harbor()
        goals = option("stock", priority=priority, interrupt_floor=floor), option("alert", priority=60)
        d = Director(env, lambda _: Agenda(goals, "delivery"))
        await d.run(seconds=1, limit=1)
        assert env.calls == [winner]


async def test_no_interruption_floor_can_preserve_work_across_a_phase_boundary():
    env = Harbor()

    async def work(name, frame):
        env.change(generation="evening")
        await asyncio.Event().wait()

    env.work = work
    goal = option("stock", priority=55, interrupt_floor=100)
    d = Director(env, lambda _: Agenda((goal,), "delivery"))
    result = await d.run(seconds=1, limit=1)
    assert result.preemptions == 1 and result.confirmed == 0


@pytest.mark.parametrize("value", [True, "72", 54, 72., 101])
def test_interrupt_floor_does_not_relax_or_exceed_its_host_priority(value):
    with pytest.raises(ValueError, match="floor"):
        option("stock", priority=55, interrupt_floor=value)

def watch_crossing(token=1, watch=True):
    goal = option("ferry", priority=30, incident=f"pass.{token}")
    route = goal.recipe.model_copy(update={
        "prerequisite": (Check(fact="ticket", value=token),)})
    return replace(goal, recipe=route, watch_prerequisite=watch)


@pytest.mark.parametrize("before, after", [(1, 2), (1, 0), (1, None), (1, True)])
async def test_watched_route_is_drained_before_replanning_at_equal_urgency(before, after):
    env = Harbor()
    env.change(facts={"ticket": before})
    started, drained = asyncio.Event(), asyncio.Event()
    async def work(name, frame):
        if not started.is_set():
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                await asyncio.sleep(0)
                drained.set()
        assert drained.is_set()
        env.change(status="terminated", legal=(), outcome="ashore")
    env.work = work
    def jobs(f):
        goal = watch_crossing(2) if f.facts.get("ticket") == 2 else option("stock", priority=29)
        return Agenda((watch_crossing(), goal) if goal.name != "ferry" else (goal,), "watch")
    records = []
    director = Director(env, jobs, urgency=lambda f: 30, record=records.append, renewable=("ferry",))
    run = asyncio.create_task(director.run(seconds=1))
    await asyncio.wait_for(started.wait(), .65)
    env.change(facts={"ticket": 1, "wind": "west"})
    await asyncio.sleep(0)
    assert not drained.is_set()
    env.change(facts={} if after is None else {"ticket": after})
    report = await run
    assert report.reason == "terminated" and report.preemptions == report.invalidations == 1
    assert env.calls == ["ferry", "ferry" if after == 2 else "stock"]
    assert records[0].result.status == "cancelled" and records[1].renews is None


async def test_entry_checks_do_not_interrupt_an_ordinary_inflight_effect():
    env = Harbor()
    env.change(facts={"ticket": 1})
    async def work(name, frame):
        env.change(facts={"ticket": 0})
        await asyncio.sleep(.02)
        env.change(status="terminated", legal=(), outcome="ashore")
    env.work = work
    agenda = lambda f: Agenda((watch_crossing(watch=False),), "wait")
    report = await Director(env, agenda).run(seconds=.7)
    assert report.confirmed == 1 and not report.preemptions and not report.invalidations


def test_watches_require_a_real_predicate_and_boolean_flag():
    with pytest.raises(ValueError):
        option("ferry", watch_prerequisite=True)
    with pytest.raises(ValueError):
        watch_crossing(watch=1)

@pytest.mark.parametrize("owner,episode,generation,visible,expected", [
    ("captain", "watch", "evening", True, True),
    ("captain", "watch", "evening", False, False),
    ("other", "watch", "evening", True, False),
    ("captain", "another", "evening", True, False),
])
async def test_a_transition_can_confirm_an_objective_but_never_restore_a_cancelled_job(
        owner, episode, generation, visible, expected):
    env = Harbor()
    goal = option("stock", transition=(Check(fact="my_delivery", value=True),))
    records, stopped = [], asyncio.Event()

    async def depart(name, frame):
        env.change(owner=owner, episode=episode, generation=generation,
                   facts={"my_delivery": visible})
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    env.work = depart
    result = await Director(env, lambda _: Agenda((goal,), "delivery"), record=records.append).run(seconds=1, limit=1)
    assert env.calls == ["stock"] and stopped.is_set()
    assert len(records) == 1
    d = records[0]
    assert d.result.status == "cancelled" and d.result.confirmed == 0
    assert result.observed_transitions["stock"] == int(expected)
    assert d.observed_transition == expected
    assert not goal.observed_transition(d.before, replace(d.result, calls=0), d.after)
    assert not goal.observed_transition(d.before, replace(d.result, status="failed"), d.after)
    assert not goal.observed_transition(d.before, replace(d.result, recipe="other"), d.after)
    assert not goal.observed_transition(d.before, d.result, replace(d.after, sequence=d.before.sequence))
    assert not goal.observed_transition(d.before, d.result, replace(d.after, generation=d.before.generation))
    assert not goal.observed_transition(d.before, d.result, replace(d.after, status="truncated", legal=()))
    assert not goal.observed_transition(replace(d.before, facts={"my_delivery": True}), d.result, d.after)


@pytest.mark.parametrize("transition", [True, (True,), [], (Check(fact="done", value=True),) * 9])
def test_transition_evidence_requires_a_bounded_tuple_of_typed_checks(transition):
    with pytest.raises(ValueError):
        option("stock", transition=transition)


def test_transition_receipts_cannot_bypass_postconditions_or_enable_extra_actions():
    proof = (Check(fact="my_delivery", value=True),)
    op = Invoke(name="stock")
    for steps in ((Call(action=op, expect=proof),), (Call(action=op), Call(action=op)),
                  (Call(action=op, fallback=op),), (Call(action=op, attempts=2),)):
        with pytest.raises(ValueError, match="single calls"):
            Goal(Recipe(name="stock", steps=steps), 1, transition=proof)


async def test_joint_rest_causes_preserve_signals_boundaries_and_terminal_observations():
    env = Harbor()
    events = iter([dict(facts={"danger": True, "n": 1}), dict(generation="night"),
                   dict(status="terminated", outcome="accepted", legal=())])

    async def fresh_frame(_previous):
        env.change(**next(events))
        return env.read()
    env.wait_newer = fresh_frame
    pauses = []
    director = Director(env, lambda f: Agenda((), "lookout" if f.generation == "day" else "late"),
                        wake=lambda f: f.facts["danger"], record_pause=pauses.append)
    stats = await director.run(seconds=1.)
    assert [(p.before.generation, p.before.facts["danger"], p.wake) for p in pauses] == [
        ("day", False, "signal"), ("day", True, "boundary"), ("night", True, "terminal")]
    assert all(p.before.status == "playing" for p in pauses)
    assert sum(p.seconds for p in pauses) == pytest.approx(stats.waiting)
    groups = stats.rest_summary()
    assert {(r["purpose"], r["cause"], r["wake"], r["count"]) for r in groups} == {
        ("lookout", "no_goal", "signal", 1), ("lookout", "no_goal", "boundary", 1),
        ("late", "no_goal", "terminal", 1)}
    assert sum(r["seconds"] for r in groups) == pytest.approx(stats.waiting)


async def test_adapter_timeout_during_a_scheduled_pause_remains_an_error():
    env = Harbor()
    async def failed(_previous):
        raise TimeoutError("host gone")
    env.wait_newer = failed
    director = Director(env, lambda _: Agenda((), "lookout"),
                        record_pause=lambda _: pytest.fail("recorder must not mask errors"))
    with pytest.raises(TimeoutError, match="host gone"):
        await director.run(seconds=1.)
    assert director.activity.rest_summary()[0]["wake"] == "error"


async def test_reconsideration_records_the_original_frame_and_cancellation_skips_observer():
    env = Harbor()
    pulses = []
    first = env.read()

    def capture(pause):
        pulses.append(pause)
        env.change(status="terminated", legal=(), outcome="finished")

    observer = Director(env, lambda _: Agenda((), "lookout", .01), record_pause=capture)
    report = await observer.run(seconds=2)
    assert report.outcome == "finished" and len(pulses) == 1
    assert pulses[0].before == first and pulses[0].wake == "timer" and pulses[0].seconds > 0

    blocked = Director(Harbor(), lambda _: Agenda((), "lookout", 30.), record_pause=capture)
    result = await blocked.run(seconds=.02)
    assert len(pulses) == 1 and result.rest_summary()[0]["wake"] == "cancelled"


async def test_observer_failure_surfaces_without_changing_the_measured_interval():
    def failing(_):
        raise RuntimeError("cannot collect")
    observer = Director(Harbor(), lambda _: Agenda((), "watch", .01), record_pause=failing)
    with pytest.raises(RuntimeError, match="cannot collect"):
        await observer.run(seconds=1.)
    assert observer.activity.rest_summary()[0]["wake"] == "timer"


async def test_suppressed_provider_timeout_cannot_install_a_late_preference():
    env = Harbor()
    overrun = asyncio.Event()

    async def choose(frame, offered):
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            overrun.set()
            return "chart"

    async def work(name, frame):
        await asyncio.wait_for(overrun.wait(), 1.)

    env.work = work
    advice = Advice(choose, 1, timeout=.01, lifetime=1)
    report = await Director(env, agenda, advice=advice).run(limit=2)
    assert report.planner["timeout"] == 1 and not report.planner["accepted"]
    assert env.calls == ["stock", "stock"]


@pytest.mark.parametrize("drains", [True, False])
async def test_stale_advisor_drains_without_holding_a_new_actuator_or_overlapping_requests(drains):
    env = Harbor()
    entered, cleaning, release, cleaned = (asyncio.Event() for _ in range(4))
    calls, cleanup_before_release = [], []

    async def choose(frame, offered):
        calls.append(frame.generation)
        if len(calls) > 1:
            return "chart"
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            cleaning.set()
            await release.wait()
            cleaned.set()

    async def work(name, frame):
        if len(env.calls) == 1:
            await asyncio.wait_for(entered.wait(), 1)
            env.change(generation="next")
        elif len(env.calls) == 2:
            await asyncio.wait_for(cleaning.wait(), 1)
            cleanup_before_release.append(env.frame.generation)
            if drains:
                release.set()
                await asyncio.wait_for(cleaned.wait(), 1)
            else:
                await asyncio.sleep(.25)

    env.work = work
    driver = Director(env, agenda, advice=Advice(choose, 3, min_interval=0))
    task = asyncio.create_task(driver.run(seconds=2, limit=4))
    try:
        await asyncio.wait_for(cleaning.wait(), 1)
        # A dependent cleanup can be released only by the next operation.
        # Give the foreground a chance to run, without a timing assertion.
        report = await task
    finally:
        release.set()
        await asyncio.wait_for(cleaned.wait(), 1)
    assert report.reason == "budget" and report.planner["stale"] == 1
    assert cleanup_before_release == ["next"]
    assert env.calls[:2] == ["stock", "stock"]
    if drains:
        assert not report.planner["quarantined"] and calls[1:] and set(calls[1:]) == {"next"}
    else:
        assert report.planner["quarantined"] == 1 and calls == ["day"]
    assert len(calls) == report.planner["requested"]


async def test_answer_that_finished_in_time_can_wait_for_the_next_decision_within_its_lifetime(monkeypatch):
    from types import SimpleNamespace
    from actor_autonomy import director

    now = 1.
    monkeypatch.setattr(director, "time", SimpleNamespace(monotonic=lambda: now))
    env = Harbor()
    ready = asyncio.Event()

    async def choose(frame, names):
        ready.set()
        return "chart"

    async def work(name, frame):
        nonlocal now
        await ready.wait()
        now = 3.

    env.work = work
    advisor = Advice(choose, 1, timeout=1., lifetime=3.)
    report = await Director(env, agenda, advice=advisor).run(limit=2)
    assert report.planner["accepted"] == 1 and env.calls == ["stock", "chart"]
