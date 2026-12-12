"""Project the negotiated Vigil guest into the portable job queue."""
from __future__ import annotations

import math
import time

from actor_autonomy import Effect, Frame, Invoke
from actor_runtime.job_port import SkillPort
from actor_runtime.skills import SkillRegistry, SkillScheduler

from . import pb
from .actions import indexed_choices
from .handbook import handbook
from .match import scope
from .play import OBSERVATIONS, View
from .skills import ready_in, skill_package

MODELS = {d.skill_id: d.input_model for d in skill_package() if d.owned_command_capabilities}


def read_view(session):
    world = session.world
    entries = [world.latest_entry(msg, capability_id=cap) for cap, msg in OBSERVATIONS]
    v = View.assemble(entries)
    stale = session.closed.is_set() or time.monotonic() - entries[0].received_at >= 1
    return from_view(v, world.self_actor_id, scope(session, v.watch.stamp), stale=stale), v


def project(session) -> Frame:
    return read_view(session)[0]


def indexed_operations(session) -> tuple[Frame, tuple[Invoke, ...]]:
    """For a policy requesting explicit menu entries, without expanding every movement frame."""
    frame, view = read_view(session)
    if "vigil.interact" not in frame.legal:
        return frame, ()
    options = indexed_choices(view)
    return frame, tuple(Invoke(name="vigil.interact", arguments={"operation": op, "index": i})
                        for op, indices in options.items() for i in indices)


def from_view(v: View, owner: str, episode: str, *, stale=False) -> Frame:
    w, order = v.watch, v.work.order
    status = "playing"
    result = None
    if v.phase == "ended" and w.result:
        status, result = "terminated", w.result
    elif stale:
        status = "truncated"
    facts = {"revision": w.stamp.revision, "phase": v.phase, "day": w.stamp.day,
             "clock": w.clock, "role": w.role, "trade": w.trade, "wounded": w.wounded,
             "bleeding": w.bleeding, "out": w.out, "can_move": w.can_move,
             "x": w.position.x, "y": w.position.y, "distance": w.route_remaining,
             "coins": w.coins, "selected": w.selected, "fed": w.fed > 0,
             "works": w.works, "orders": order.completed_today, "offer": order.offer,
             "stage": order.stage, "measuring": order.measuring, "bench": v.work.HasField("puzzle"),
             "puzzle": v.work.puzzle.stage, "grist": v.work.puzzle.progress, "runes": w.runes,
             "night_form": w.transformed, "bell": w.bell_open,
             "called_by_self": v.called_by_self,
             # Keep even anonymous wounds here. The unaddressed rescue key
             # may choose a different recipient when two wounds are visible.
             "patients": sum(p.wounded for p in v.nearby.people)}
    facts.update({"item." + i.id.lower(): v.total(i.id) for i in handbook().items})
    facts.update({f"pocket.{i}": p.item if (p := v.pocket(i)) else "" for i in range(1, 6)})
    for value in pb.ActionKind.values():
        facts["can." + pb.ActionKind.Name(value).removeprefix("ACTION_KIND_").lower()] = v.available(value)
    legal = tuple(name for name, model in MODELS.items() if ready_in(model, v)) if status == "playing" else ()
    generation = f"{w.stamp.day}:{v.phase}:{int(w.out)}:{int(w.wounded)}"
    return Frame(owner, episode, generation, v.sequence, facts, legal,
                 status=status, outcome=result)


def verify(operation, before, after, result):
    if result.status != "succeeded":
        # Only known pre-dispatch conditions can be retried. Never infer that
        # a timed-out remote interaction did not take place.
        safe = result.commands_sent == 0 and result.reason in {
            "skill_unavailable", "action_unavailable", "missing_material", "supply_needed",
            "command_ownership_conflict", "workshop_cooling"}
        return Effect(False, result.reason if result.reason in {
            "route_blocked", "supply_needed", "missing_material", "workshop_cooling",
            "dispatch_rejected", "observation_timeout", "watch_changed", "action_unavailable", "destination_changed",
            "patient_missing", "patient_recovered", "healing_unconfirmed", "aid_ambiguous"
        } else "skill_failed", after.sequence, retryable=safe)
    observed = result.output.get("revision", 0)
    if observed <= before.facts["revision"] or observed > after.facts["revision"]:
        return Effect(False, "unverified_revision", after.sequence)
    return Effect(True, result.output["effect"], after.sequence,
                  duration_ticks=max(1, math.ceil(result.duration_seconds * 30)))


def progress(operation, before, current):
    """Progress comes from observed route, order or workbench changes, never the clock."""
    old, now = before.facts, current.facts
    if now["orders"] > old["orders"]:
        return 1.0
    route = 1 / (1 + now["distance"] / 400) if now["distance"] else 0.0
    # Map each remainder into a disjoint stage interval. Acquisition by
    # purchase/workshop can precede a fresh route within the same card.
    progress = max(0, now["stage"] - old["stage"]) + .4 * (now["measuring"] and not old["measuring"])
    progress += max(0, now["runes"] - old["runes"])
    if now["bench"]:
        progress += .55 + .1 * now["puzzle"] + .15 * now["grist"]
    if now["coins"] != old["coins"]:
        progress += 1
    return min(.99, (progress + .35 * route) / 7)


def port(session, scheduler=None):
    if scheduler is None:
        scheduler = SkillScheduler(session, SkillRegistry.discover())
    if scheduler.session is not session:
        raise ValueError("Skill scheduler belongs to another session")
    return SkillPort(scheduler, operations=tuple(MODELS), project=project, verify=verify, progress=progress)
