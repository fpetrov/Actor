import asyncio

import pytest
from pydantic import ValidationError

from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import duties, pb, social
from actor_vigil.skills import Rescue
from vigil_cases import acknowledge, connection, observe


@pytest.fixture
async def guest(registry):
    session = await connection(registry)
    try:
        async with asyncio.timeout(3):
            yield session
    finally:
        session.close()


KIT = {"slot": 1, "item": "Bandage", "count": 1}


def hurt(ref=4, x=110, down=True):
    return dict(ref=ref, at=dict(x=x, y=100), wounded=down, targetable=down)


async def sight(guest, *people, kit=True, partial=False, selected=0, bleeding=False, available=()):
    await observe(guest, "night", can_move=True, inventory=[KIT] if kit else [], selected=selected,
                  nearby={"people": people, "partial": partial}, bleeding=bleeding, available=available)


def start(guest):
    player = SkillScheduler(guest, SkillRegistry.discover())
    return asyncio.create_task(player.run("vigil.rescue", {"target": 4, "monitor": True}))


@pytest.mark.parametrize("opts", [{}, {"target": 4, "allow_purchase": True}, {"target": 0}])
def test_explicit_monitor_requires_a_patient_and_no_unobserved_market_trip(opts):
    with pytest.raises(ValidationError):
        Rescue(monitor=True, **opts)


@pytest.mark.parametrize("people,stock,reason", [
    ([hurt(down=False)], False, ""),
    ([hurt(down=False)], True, "patient_recovered"),
    ([hurt()], False, "healing_unconfirmed"),
    ([], True, "patient_missing"),
    ([hurt(ref=6, down=False)], False, "healing_unconfirmed"),
])
async def test_a_direct_rescue_needs_recovery_and_consumption_together(guest, people, stock, reason):
    await sight(guest, hurt(), available=[pb.ACTION_KIND_RESCUE])
    task = start(guest)
    assert (await acknowledge(guest)).kind == pb.ACTION_KIND_RESCUE
    await sight(guest, hurt())  # delayed authority, unchanged inventory
    await sight(guest, *people, kit=stock)
    # A normal timeout takes two seconds. A changed patient ends the wait now.
    result = await asyncio.wait_for(task, .6)
    assert result.reason == reason and result.commands_sent == 1
    assert (result.status == "succeeded") == (reason == "")


@pytest.mark.parametrize("extra,partial,bleeding", [
    ([hurt(7)], False, False), ([hurt(duties.BEAST, x=105)], False, False), ([], True, False), ([], False, True)
])
async def test_ambiguous_hotkey_forces_an_explicit_target(guest, extra, partial, bleeding):
    await sight(guest, hurt(), *extra, partial=partial, bleeding=bleeding, selected=1,
                available=[pb.ACTION_KIND_RESCUE, pb.ACTION_KIND_USE])
    task = start(guest)
    cmd = await acknowledge(guest)
    assert cmd.target == 4 and cmd.kind == pb.ACTION_KIND_USE and cmd.slot == 1
    await sight(guest, hurt(down=False), *extra, kit=False)
    assert (await task).status == "succeeded"


async def test_a_visible_recovery_interrupts_selection_without_a_second_command(guest):
    await sight(guest, hurt(), hurt(7), available=[pb.ACTION_KIND_SELECT, pb.ACTION_KIND_RESCUE])
    task = start(guest)
    assert (await acknowledge(guest)).kind == pb.ACTION_KIND_SELECT
    await sight(guest, hurt(down=False), hurt(7), selected=1, available=[pb.ACTION_KIND_RESCUE])
    result = await asyncio.wait_for(task, .6)
    assert result.reason == "patient_recovered" and result.commands_sent == 1


async def test_no_treatment_on_arrival_after_another_helper(guest):
    await sight(guest, hurt(x=260))
    task = start(guest)
    assert (await acknowledge(guest)).within == 16
    await sight(guest, hurt(x=260, down=False))
    assert (await acknowledge(guest)).stop
    assert (await task).reason == "patient_recovered"


@pytest.mark.parametrize("mode,watch,skill", [
    ("standard", False, "vigil.interact"), ("monitor", False, "vigil.rescue"), ("attentive", True, "vigil.rescue"),
])
async def test_policy_choice_controls_the_route_separately_from_the_treatment(guest, mode, watch, skill):
    perspective = social.Perspective(conduct=mode)
    company = social.Company()
    port = duties.controller_port(guest, perspective)
    await sight(guest, hurt(x=210))
    frame = port.read()
    goal = next(g for g in company(frame).goals if g.name == "approach")
    goal.recipe.checked(port)
    assert goal.watch_prerequisite == watch
    await sight(guest, hurt(), available=[pb.ACTION_KIND_RESCUE])
    contact = port.read()
    action = next(g for g in company(contact).goals if g.name == "rescue").recipe.steps[0].action
    assert action.name == skill
    if watch:
        assert action.arguments == {"target": 4, "monitor": True}
        assert goal.recipe.prerequisite[0].holds(contact)
        await sight(guest, hurt(down=False))
        assert not goal.recipe.prerequisite[0].holds(port.read())
        await sight(guest, hurt())
        assert not goal.recipe.prerequisite[0].holds(port.read())  # new injury, same person

@pytest.mark.parametrize("remains", [False, True])
async def test_director_stops_the_old_route_when_the_patient_leaves_or_recovers(guest, remains):
    from actor_autonomy.director import Director
    outlook = social.Perspective(conduct="attentive")
    records = []
    driver = Director(duties.controller_port(guest, outlook), social.Company(),
                      wake=social.wake, urgency=social.urgency, record=records.append,
                      renewable=("vigil.navigate",))
    await sight(guest, hurt(x=280))
    run = asyncio.create_task(driver.run(seconds=2.5, limit=1))
    assert (await acknowledge(guest)).within == 18
    await sight(guest, *([hurt(x=280, down=False)] if remains else []))
    assert (await acknowledge(guest)).stop
    result = await run
    assert result.preemptions == 1 and result.confirmed == 0
    assert records[0].choice == "approach" and records[0].result.status == "cancelled"
    assert outlook.profile["recoveries_seen"] == int(remains)


@pytest.mark.parametrize("args", [dict(place="shop"), dict(place="point", x=30., y=5., aid_receipt=7),
                                  dict(place="person"), dict(place="person", target=4, aid_receipt=7)])
def test_follow_wound_requires_an_exclusive_person_target(args):
    from actor_vigil.skills import Walk
    with pytest.raises(ValidationError):
        Walk(follow_wound=True, **args)


@pytest.mark.parametrize("people", [
    [], [hurt(x=110, down=False)], [hurt(2), hurt(x=240)], [dict(hurt(x=240), flying=True)],
])
async def test_company_skill_rechecks_the_selected_patient_while_walking(guest, tmp_path, people):
    from actor_vigil import strategy
    from test_vigil_social_brain import book, start as begin

    path = tmp_path / "care.json"
    path.write_bytes(strategy.build(mode="rules", conduct="attentive").encode())
    await observe(guest, "night", can_move=True, earshot=book(), inventory=[KIT],
                  nearby={"people": [hurt(x=280)]})
    brain, ctx = await begin(guest, company_profile=path)
    try:
        choice = await brain.decide(ctx)
        assert choice.skill_id == "vigil.navigate"
        assert choice.arguments["follow_wound"] and choice.arguments["target"] == 4
        scheduler = SkillScheduler(guest, SkillRegistry.discover())
        run = asyncio.create_task(scheduler.run(choice.skill_id, choice.arguments))
        assert (await acknowledge(guest)).destination.x == 280
        await sight(guest, *people)
        assert (await acknowledge(guest)).stop
        result = await asyncio.wait_for(run, .6)
        assert result.reason == "destination_changed" and result.commands_sent == 2
    finally:
        await brain.close()


@pytest.mark.parametrize("mode", ["monitor", "standard"])
async def test_unguarded_company_profiles_keep_their_normal_route(guest, tmp_path, mode):
    from actor_vigil import strategy
    from test_vigil_social_brain import book, start as begin

    path = tmp_path / "care.json"
    path.write_bytes(strategy.build(mode="rules", conduct=mode).encode())
    await observe(guest, "night", can_move=True, earshot=book(), inventory=[KIT],
                  nearby={"people": [hurt(x=280)]})
    brain, ctx = await begin(guest, company_profile=path)
    try:
        choice = await brain.decide(ctx)
        assert choice.skill_id == "vigil.navigate" and choice.arguments["target"] == 4
        assert not choice.arguments.get("follow_wound")
    finally:
        await brain.close()


@pytest.mark.parametrize("options", [{}, {"monitor": True}, {"allow_purchase": True}])
def test_rescue_does_not_start_a_job_or_spend_coins_on_a_temporary_appearance(options):
    with pytest.raises(ValidationError, match="resident handle"):
        Rescue(target=duties.BEAST, **options)
