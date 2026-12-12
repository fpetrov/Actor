"""One legal transfer between observed roosts. No use of the evaluator's map."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from actor_autonomy.transit import Route, Transfer, choose
from actor_runtime.skills import SkillError

from . import pb
from .handbook import handbook
from .play import Destination, View, distance

ENTRY_RADIUS = 14.
SAVING = .75
DETOUR = 1.15
RESERVE = .25


class Travel(Destination):
    """A point, public landmark, known roost or currently visible person."""
    place: Literal["point", "person", "workshop", "shop", "engineer", "belfry", "roost"]


@dataclass(frozen=True, slots=True)
class Link:
    entry: int
    exit: int
    via: Transfer


def links(start, end, roosts, *, speed, ready_in, within=14., at=None) -> list[Link]:
    """Lower bounds in seconds. Obstacles and current actions stay with the client."""
    duration = handbook().flightSeconds
    onward = {i: max(0., distance(p, end) - within) / speed for i, p in roosts.items()}
    result = []
    for i, entrance in roosts.items():
        access = 0. if i == at else max(0., distance(start, entrance) - ENTRY_RADIUS) / speed
        for j, exit_time in onward.items():
            if i != j:
                result.append(Link(i, j, Transfer(f"roost.{i}", f"roost.{j}", access, duration,
                                                 exit_time, ready_in)))
    return result


def route(direct, options, *, horizon, minimum_saving=SAVING, reserve=RESERVE, access_factor=DETOUR) -> Route:
    return choose(direct, (link.via for link in options), horizon=horizon,
                  minimum_saving=minimum_saving, reserve=reserve, access_factor=access_factor)


def pads(v: View):
    places = {}
    if v.watch.role != "vampire":
        return places
    for site in v.nearby.sites:
        if site.kind != "roost":
            continue
        if (not 0 <= site.index < len(handbook().roosts) or not site.HasField("at")
                or site.index in places or site.at in places.values()):
            raise SkillError("incoherent_view", "Expected distinct open roosts from the owner")
        places[site.index] = site.at
    return places


def launch_site(v, roosts):
    if v.available(pb.ACTION_KIND_FLY):
        choices = [i for i, p in roosts.items() if distance(p, v.watch.position) <= handbook().roostReach]
        if len(choices) == 1:
            return choices[0]
    return None


def eligible(v):
    w = v.watch
    clock = handbook().clock
    return (v.phase == "night" and w.role == "vampire" and w.transformed and w.can_move
            and not (w.wounded or w.out or w.changing or w.restrained > 0)
            and w.flight_remaining == 0 and w.flight_cooldown >= 0
            and (clock.night <= w.clock <= 1 or 0 <= w.clock < clock.dawn))


def remaining(w):
    return handbook().clock.until_dawn(w.clock)


def speed(w):
    # Optimistic speed prevents relying on temporary slowing to pay a cooldown.
    return handbook().changedSpeed * (1.18 if w.fed > 0 else 1.)


def plan(v: View, destination: Destination, *, boarding=False):
    if not eligible(v):
        return None
    w = v.watch
    target = destination.resolve(v)
    direct = max(0., distance(w.position, target) - destination.within) / speed(w)
    if direct <= handbook().flightSeconds + SAVING:
        return None
    roosts = pads(v)
    current = launch_site(v, roosts)
    if boarding and current is None:
        return None
    options = links(w.position, target, roosts, speed=speed(w),
                    ready_in=w.flight_cooldown, within=destination.within, at=current)
    if boarding:
        options = [link for link in options if link.entry == current]
    selected = route(direct, options, horizon=remaining(w))
    return next((link for link in options if link.via is selected.transfer), None)


def confirm_landing(before: View, after: View, index: int) -> bool:
    # Spending a cooldown confirms a launch. The authority can still refuse
    # the handoff when circumstances change in mid-air.
    pad = pads(before).get(index)
    return (pad is not None and after.watch.flight_cooldown > before.watch.flight_cooldown
            and after.watch.flight_remaining <= 0 and distance(after.watch.position, pad) <= 6.)


async def execute(player, destination: Travel):
    """At most one launch, with a fresh decision at the departure point."""
    from .actions import Action, perform

    start = player.view()
    if not eligible(start):
        raise SkillError("flight_unavailable", "Travel requires an active vampire form at night")
    # The nearest open roost may change while travelling.
    if destination.place == "roost" and destination.roost is None:
        target = destination.resolve(start)
        index = next(i for i, p in pads(start).items() if p == target)
        destination = destination.model_copy(update={"roost": index})

    def still_valid(v):
        if not eligible(v):
            return False
        if destination.place == "person":
            person = v.person(destination.target)
            return person is not None and not person.wounded and not person.flying
        return True

    def reached(v):
        return distance(v.watch.position, destination.resolve(v)) <= destination.within

    async def finish(flown=False):
        result = await player.walk(destination, guard=still_valid)
        return result, "flight_arrived" if flown else "arrived"

    if not still_valid(start):
        raise SkillError("target_missing", "Check the current visible target")
    choice = plan(start, destination)
    if choice is None:
        return await finish()
    departure = pads(start)[choice.entry]

    def same_entry(v):
        return still_valid(v) and pads(v).get(choice.entry) == departure

    def here(v):
        return launch_site(v, pads(v)) == choice.entry

    async def settled(stopped):
        # A stop is a latest-value command. Let the guest apply it before
        # issuing either a closer approach or a reliable takeoff command.
        # Check the new owner position and eligibility again after motion.
        updated = await player.until(lambda v: v.sequence > stopped.sequence, 1.2)
        if not same_entry(updated):
            raise SkillError("destination_changed", "The target or departure point is no longer available")
        return updated

    if not here(start):
        approach = Destination(place="roost", roost=choice.entry, within=ENTRY_RADIUS)
        current = await player.walk(approach, guard=same_entry, early=reached, confirm_stop=True)
        if reached(current):
            return current, "arrived"
        current = await settled(current)
        if not reached(current) and not here(current) and current.watch.flight_cooldown <= 0:
            # A wall can make a short Euclidean distance insufficient.
            # Check the guest's launch affordance once more after approaching.
            current = await player.walk(approach.model_copy(update={"within": 4.}), seconds=3.,
                                        guard=same_entry, early=lambda v: here(v) or reached(v),
                                        confirm_stop=True)
            current = await settled(current)
        if not here(current) or reached(current):
            return await finish()

    # A moving target, loss of sight, or impending dawn can revoke the trip.
    current = player.view()
    if not same_entry(current):
        raise SkillError("destination_changed", "The route is no longer available")
    latest = plan(current, destination, boarding=True)
    if latest is None or latest.entry != choice.entry:
        return await finish()
    await perform(player, Action(operation="fly", index=latest.exit))
    return await finish(flown=True)
