"""Recheck a named casualty as soon as a new private observation arrives."""
from __future__ import annotations

from actor_runtime.skills import SkillError

from . import pb
from .actions import Action
from .play import Destination, Player, View, identified


def patient(view: View, ref: int):
    person = view.person(ref)
    if person is None or not identified(ref) or person.flying:
        raise SkillError("patient_missing", "The injured person left sight")
    if not person.wounded:
        raise SkillError("patient_recovered", "This person is no longer down")
    return person


def direct(view, ref):
    # The generic hotkey can resolve to the helper or a different patient.
    # At a fire it can remain available while pocket selection is locked.
    return (identified(ref) and not view.nearby.partial and not view.watch.bleeding
            and view.available(pb.ACTION_KIND_RESCUE)
            and [p.ref for p in view.nearby.people if p.wounded] == [ref])


async def confirm(player, action, ref):
    current = player.view()
    patient(current, ref)
    if action.operation == "rescue" and not direct(current, ref):
        raise SkillError("aid_ambiguous", "Cannot identify the only available recipient")
    before = await player.act(action.kind, **action.fields(current))

    def completed(view):
        if view.sequence <= before.sequence:
            return False
        target = view.person(ref)
        spent = before.total("Bandage") - view.total("Bandage")
        if target is not None and not target.wounded and spent == 1:
            return True
        if spent:
            raise SkillError("healing_unconfirmed", "Bandage spent without seeing this patient recover")
        # A healthy target with unchanged stock can be another helper's work.
        # Losing sight cannot count as a recovery either. No automatic retry.
        patient(view, ref)
        return False

    return await player.until(completed, 2)


async def attend(player: Player, ref: int) -> View:
    """One irreversible treatment at most. Never follow a visibly recovered patient."""
    start = player.view()
    patient(start, ref)
    if direct(start, ref):
        return await confirm(player, Action(operation="rescue"), ref)
    view = await player.walk(Destination(place="person", target=ref, within=16),
                             guard=lambda v: patient(v, ref).wounded, early=lambda v: direct(v, ref))
    if direct(view, ref):
        return await confirm(player, Action(operation="rescue"), ref)
    slot = next((p.slot for p in view.watch.inventory if p.item == "Bandage"), None)
    if slot is None:
        raise SkillError("supply_needed", "A bandage is required")
    if view.watch.selected != slot:
        select = Action(operation="select", slot=slot, item="Bandage")
        await player.act(select.kind, **select.fields(view))

    def selected(v):
        target = patient(v, ref)
        return direct(v, ref) or v.watch.selected == slot and target.targetable

    ready = await player.until(selected, 1)
    if direct(ready, ref):
        return await confirm(player, Action(operation="rescue"), ref)
    return await confirm(player, Action(operation="use", slot=slot, item="Bandage", target=ref), ref)
