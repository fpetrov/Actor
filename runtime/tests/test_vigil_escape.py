"""Local mobility when no landmark makes a useful shelter."""
from dataclasses import replace
import math

import pytest

from actor_vigil import guidance, keeper, pb, retreat, social
from actor_vigil.play import BEAST, distance
from test_vigil_social import KIT, scene, update


def corner(*, gap=88, seq=1, phase="night", role="villager", still=0, **kwargs):
    v = scene(seq=seq, phase=phase, role=role, route_remaining=still, **kwargs)
    v.watch.position.CopyFrom(pb.Point(x=360, y=430))
    v.work.workshop.CopyFrom(v.watch.position)
    v.work.belfry.CopyFrom(pb.Point(x=950, y=745))
    v.work.shop.CopyFrom(pb.Point(x=815, y=622))
    v.work.engineer.CopyFrom(pb.Point(x=1130, y=640))
    if gap is not None:
        v.nearby.people.add(ref=BEAST, at=pb.Point(x=360+gap, y=430))
    return v


def goals(f):
    return {g.name: g for g in social.Company()(f).goals}


def test_run_when_all_public_posts_are_on_the_wrong_side():
    v = corner()
    p = social.Perspective()
    assert not keeper.refuge_from(v, v.person(BEAST).at)
    f = update(p, v)
    option = goals(f)["evade"]
    assert option.priority == keeper.urgency(f) == 93
    move, = option.recipe.steps
    assert move.action.name == "vigil.navigate" and move.action.arguments["place"] == "point"
    args = move.action.arguments
    target = pb.Point(x=args["x"], y=args["y"])
    assert distance(target, v.person(BEAST).at) > 240 and distance(target, v.watch.position) <= retreat.STRIDE + .1
    assert not p.review and not f.facts["refuge"]


@pytest.mark.parametrize("x,y,dx,dy", [
    (42, 625, 80, 0), (1111, 1365, 0, -28), (2010, 910, -20, -5),
    (700, 32, 0, 40), (100, 100, 0, 0), (1850, 1300, 10, 0),
])
def test_a_short_route_stays_in_the_valley_and_increases_distance(x, y, dx, dy):
    pos = pb.Point(x=x, y=y)
    other = pb.Point(x=x+dx, y=y+dy)
    a, b = retreat.waypoint(pos, other)
    assert 0 <= a < retreat.WIDTH and 0 <= b < retreat.HEIGHT
    assert math.hypot(a - other.x, b - other.y) > math.hypot(dx, dy) + 40


@pytest.mark.parametrize("flag", ["flying", "restrained", "wounded"])
def test_inactive_creature_or_lost_contact_never_creates_a_destination(flag):
    v = corner()
    setattr(v.nearby.people[0], flag, True)
    p = social.Perspective()
    assert not retreat.close(v) and "evade" not in goals(update(p, v))
    assert "evade" in goals(update(p, corner(seq=2)))
    lost = update(p, corner(gap=None, seq=3))
    assert "evade" not in goals(lost) and lost.facts["escape_x"] == lost.facts["escape_y"] == 0


def test_only_a_mobile_unoccupied_villager_leaves_and_a_rescue_at_hand_takes_precedence():
    for v in (corner(phase="day"), corner(role="vampire"), corner(out=True), corner(wounded=True),
              corner(bleeding=True), corner(changing=True), corner(gap=145)):
        assert "evade" not in goals(update(social.Perspective(), v))
    patient = corner(inventory=[KIT])
    patient.watch.available.append(pb.ACTION_KIND_RESCUE)
    patient.nearby.people.add(ref=3, wounded=True, at=patient.watch.position)
    options = goals(update(social.Perspective(), patient))
    assert "rescue" in options and "evade" not in options


def test_monitor_wakes_on_crossing_but_not_on_every_frame_and_existing_journey_yields_once():
    p = social.Perspective(clock=lambda: 10.)
    before = corner(gap=170, still=300)
    starting = guidance.cues(before)
    assert starting == guidance.cues(corner(gap=141, still=288))
    assert starting != guidance.cues(corner(gap=129, still=271))
    update(p, before)
    update(p, corner(gap=123, still=270, seq=2))
    assert p.review == 1
    for seq, gap in enumerate((131, 129, None, 106), 3):
        p.clock = lambda: 10.2
        update(p, corner(gap=gap, seq=seq, still=231))
    assert p.review == 1


def test_stuck_walker_changes_direction_but_does_not_issue_unbounded_restarts():
    p = social.Perspective(clock=lambda: 0.)
    f = update(p, corner())
    first = goals(f)["evade"]
    for i in range(1, 12):
        p.clock = lambda: i * 1.3
        later = update(p, corner(seq=i+1, still=120))
        other = goals(later)["evade"]
        if i == 1:
            assert other.key != first.key and other.recipe.steps != first.recipe.steps
    assert p.review == 3
    assert p.profile["escape_reviews"] == 3


def test_outer_edges_and_corners_have_a_finite_way_out_on_both_grids():
    """This checks a target, not pathfinding or collisions with static terrain."""
    counts = []
    for xs, ys in [
        ((32, 64, 125, 210, 501, 1024, 1880, 1980, 2016), (32, 64, 105, 199, 701, 1185, 1320, 1376)),
        ((1, 15, 25, 33, 53, 2015, 2024, 2035, 2047), (1, 12, 23, 34, 60, 1376, 1390, 1407)),
    ]:
        cases = 0
        for x in xs:
            for y in ys:
                pos = pb.Point(x=x, y=y)
                for angle in range(0, 360, 10):
                    for d in (0, 38, 75, 105, 130):
                        dx, dy = d * math.cos(math.radians(angle)), d * math.sin(math.radians(angle))
                        px, py = x + dx, y + dy
                        if 0 <= px < retreat.WIDTH and 0 <= py < retreat.HEIGHT:
                            cases += 1
                            result = retreat.waypoint(pos, pb.Point(x=px, y=py))
                            assert result and 0 <= result[0] < retreat.WIDTH and 0 <= result[1] < retreat.HEIGHT
                            assert math.dist(result, (px, py)) > d + 40
        counts.append(cases)
    assert counts == [10448, 6421]


def test_a_clear_route_or_an_indirect_route_is_chosen_using_only_a_personal_sighting():
    pos = pb.Point(x=370, y=400)
    post = pb.Point(x=910, y=490)
    threat = pb.Point(x=575, y=420)
    assert retreat.next_leg(pos, post, None) == (910, 490)
    assert retreat.next_leg(pos, post, post) is None
    flank = retreat.next_leg(pos, post, threat)
    assert flank and flank != (910, 490)
    assert retreat.clearance(pos, *flank, threat) >= retreat.CLEAR
    assert retreat.clearance(post, *flank, threat) >= retreat.CLEAR
    assert retreat.next_leg(pos, post, pb.Point(x=390, y=155)) == (910, 490)


def test_an_unstocked_civilian_can_make_rounds_and_remembers_a_dangerous_approach_for_eight_seconds():
    p = social.Perspective(clock=lambda: 10.)
    visible = corner(gap=214)
    f = update(p, visible)
    selected = f.facts["round_post"]
    assert selected and goals(f)["rounds"].incident == selected
    assert "evade" not in goals(f) and not f.facts["survey"]
    public = getattr(visible.work, selected)
    direct = public.x, public.y
    detour = f.facts["round_x"], f.facts["round_y"]
    assert detour != direct and retreat.clearance(visible.watch.position, *detour, visible.person(BEAST).at) >= 170
    p.clock = lambda: 16.
    unseen = update(p, corner(gap=None, seq=2))
    assert (unseen.facts["round_x"], unseen.facts["round_y"]) == detour
    assert not unseen.facts["danger"] and not unseen.facts["private_sighting"]
    p.clock = lambda: 19.
    after = update(p, corner(gap=None, seq=3))
    assert (after.facts["round_x"], after.facts["round_y"]) == direct
    assert not p.avoid


def test_nonurgent_rounds_defer_to_a_patient_a_request_or_a_warning():
    p = social.Perspective()
    v = corner(gap=None)
    v.nearby.people.add(ref=3, wounded=True, at=v.watch.position)
    assert "rounds" not in goals(update(p, v))
    v = corner(gap=None, seq=2)
    f = update(p, v)
    assert "rounds" in goals(f)
    for flags in (dict(heard_request=True), dict(heard_danger=True, alert_post=f.facts["round_post"])):
        assert "rounds" not in goals(replace(f, facts={**f.facts, **flags}))
    day = update(p, corner(gap=None, seq=3, phase="day"))
    assert "rounds" not in goals(day)
