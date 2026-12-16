import pytest

from actor_research import standby
from test_vigil_partners import arranged, daytime
from test_vigil_social import KIT, scene, update


def players():
    p, observe = arranged("standby"), standby.Observer()
    def see(v):
        observe(update(p, v), v)
    see(daytime())
    see(daytime(seq=2, start=.61, stock=3))
    ringing = scene(me=3, phase="ringing", seq=3, start=.63, inventory=[KIT], selected=1)
    ringing.council.self = 6
    ringing.watch.position.CopyFrom(ringing.work.belfry)
    ringing.work.ClearField("belfry")  # World hides work sites until after the verdict.
    see(ringing)
    see(scene(me=3, phase="night", seq=4, start=.82, inventory=[KIT], selected=1))
    see(scene(me=3, phase="night", seq=5, start=.84, selected=0))
    see(scene(me=3, phase="day", day=2, seq=6))
    return [dict(ref=3, events=list(p.book.events), bell_window=observe.rows,
                 councils=[dict(day=1, revision=3, own=False)],
                 actions=[dict(goal="standby", day=1, phase="day", revision=2, ok=True),
                          dict(goal="rescue", day=1, phase="night", revision=6,
                               ok=True, end_day=1, end_clock=.925, end_phase="night")]),
            dict(ref=2, events=[], bell_window={}, councils=[], actions=[])]


def test_only_the_first_frame_is_retained_per_checkpoint():
    p = players()
    assert p[0]["bell_window"] == {
        "delegate": dict(revision=1, clock=pytest.approx(.58), stock=2, hand="kit", sponsor=3, volunteer=2),
        "ring": dict(revision=3, clock=pytest.approx(.63), stock=1, hand="kit", near=True),
        "night": dict(revision=4, clock=pytest.approx(.82), stock=1, hand="kit"),
    }
    counts = standby.counts(p, 2)
    assert set(counts) == set(standby.METRICS)
    assert {k for k, v in counts.items() if v == 0} == {
        "free_hand", "backup_selected", "caller_near", "ring_unlocated"}
    assert max(counts.values()) == 1


@pytest.mark.parametrize("change,expected", [
    (dict(end_clock=.930), (1, 1)), (dict(end_clock=.934), (1, 0)), (dict(end_clock=.01), (1, 0)),
    (dict(end_day=2), (0, 0)), (dict(end_phase="ended"), (0, 0)), (dict(ok=False), (0, 0)),
])
def test_only_confirmed_completions_within_twenty_simulated_seconds_of_the_first_verdict(change, expected):
    p = players()
    p[0]["actions"][-1].update(change)
    counts = standby.counts(p, 2)
    assert (counts["after_council_aid"], counts["early_aid"]) == expected


@pytest.mark.parametrize("corrupt", [
    lambda p: p[1].pop("bell_window"),
    lambda p: p[0]["events"].pop(0),
    lambda p: p[0]["events"][1].update(revision=9),
    lambda p: p[0]["bell_window"]["night"].update(stock=0),
    lambda p: p[0]["bell_window"]["delegate"].update(volunteer=3),
    lambda p: p[0]["bell_window"]["ring"].update(revision=2),
    lambda p: p[0]["actions"][-1].update(end_clock=float("nan")),
    lambda p: p[0]["councils"].clear(),
    lambda p: p[1].update(bell_window=p[0]["bell_window"]),
])
def test_corrupted_or_cross_owner_rows_fail_closed(corrupt):
    p = players()
    corrupt(p)
    with pytest.raises(ValueError):
        standby.counts(p, 2)


def test_absent_landmark_is_unknown_and_never_inferred_from_a_receipt():
    p, observe = arranged("standby"), standby.Observer()
    v = scene(phase="ringing", seq=4, start=.63)
    v.council.self = 4
    v.council.called_by_self = True
    v.work.ClearField("belfry")
    f = update(p, v)
    observe(f, v)
    assert observe.rows["ring"]["near"] is None
    player = dict(ref=1, bell_window=observe.rows, councils=[dict(day=1, revision=4, own=True)], actions=[])
    counts = standby.counts([player], 2)
    assert counts["ring_unlocated"] == 1 and not counts["near_at_ring"] and not counts["caller_near"]


def test_observed_landmark_is_not_inherited_from_another_guest():
    from dataclasses import replace
    p, observe = arranged("standby"), standby.Observer()
    v = daytime()
    frame = update(p, v)
    observe(frame, v)
    for wrong in (replace(frame, owner="another"), replace(frame, episode="next")):
        with pytest.raises(ValueError):
            observe(wrong, v)


@pytest.mark.parametrize("args", [
    {"place": "shop"}, {"place": "belfry", "aid_receipt": 3}, {"place": "person", "target": 3},
    {"place": "point", "x": 1., "y": 1.}, {"place": "belfry", "follow_wound": True},
])
def test_only_a_belfry_approach_can_watch_the_volunteer_window(args):
    from actor_vigil.skills import Walk
    with pytest.raises(ValueError):
        Walk(standby_after=3, **args)


@pytest.fixture
async def guest(registry):
    import asyncio
    from vigil_cases import connection
    client = await connection(registry)
    try:
        async with asyncio.timeout(3):
            yield client
    finally:
        client.close()


async def willing(guest, new=False, **overrides):
    from vigil_cases import observe
    from test_vigil_social import said
    from test_vigil_social_brain import book
    invitation = said(1, "invite_bell", target=2, mode="whisper", age=30.)
    agreement = said(2, "accept_bell", target=1, mode="whisper", age=28.)
    recent = [dict(invitation, day=1, number=1), dict(agreement, day=1, number=2)]
    if new:
        recent.append(dict(said(3, "alarm", mode="call"), day=1, number=3))
    state = dict(work=dict(belfry=dict(x=400, y=100)), coins=0, clock=.58, works=3, selected=1,
                 inventory=[dict(KIT, count=2)], earshot=book(*recent))
    return await observe(guest, **{**state, **overrides})


@pytest.mark.parametrize("change", [
    dict(new=True), dict(clock=.65), dict(selected=0), dict(inventory=[KIT]),
    dict(nearby=dict(people=[dict(ref=3, wounded=True, at=dict(x=111, y=100))])),
    dict(nearby=dict(people=[dict(ref=10000, at=dict(x=138, y=100))])),
])
async def test_installed_company_releases_motion_when_backing_up_no_longer_makes_sense(guest, tmp_path, change):
    import asyncio
    from actor_runtime.skills import SkillRegistry, SkillScheduler
    from actor_vigil import strategy
    from test_vigil_social_brain import start
    from vigil_cases import acknowledge

    profile = tmp_path / "standby.json"
    profile.write_bytes(strategy.build(mode="rules", conduct="standby").encode())
    await willing(guest)
    brain, ctx = await start(guest, company_profile=profile)
    try:
        job = await brain.decide(ctx)
        assert job.skill_id == "vigil.navigate" and job.arguments["standby_after"] == 2
        scheduler = SkillScheduler(guest, SkillRegistry.discover())
        run = asyncio.create_task(scheduler.run(job.skill_id, job.arguments))
        first = await acknowledge(guest)
        assert first.destination.x == 400 and first.within == 58
        await willing(guest, **change)
        assert (await acknowledge(guest)).stop
        result = await asyncio.wait_for(run, .6)
        assert result.reason == "destination_changed" and result.commands_sent == 2
    finally:
        await brain.close()


@pytest.mark.parametrize("receipt", [1, 3])
async def test_stale_or_future_receipt_never_starts_a_walk(guest, receipt):
    from actor_runtime.skills import SkillRegistry, SkillScheduler
    await willing(guest)
    scheduler = SkillScheduler(guest, SkillRegistry.discover())
    result = await scheduler.run("vigil.navigate", dict(place="belfry", standby_after=receipt))
    assert result.reason == "destination_changed" and result.commands_sent == 0
