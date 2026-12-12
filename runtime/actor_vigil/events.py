"""Install owner-only retention and urgency rules independently of the Brain."""
import math

from google.protobuf.descriptor import FieldDescriptor

from actor_runtime.classifiers import EventAssessment, EventHints, EventRule
from actor_runtime.extensions import type_url

from . import CHANGE, COUNCIL, NEARBY, WATCH, WORK, pb
from .handbook import handbook

FIELD = frozenset(("day", "night"))
PHASES = FIELD | {"lobby", "ringing", "discussion", "voting", "verdict",
                  "patrol_ringing", "patrol_briefing", "ended"}
URGENT = frozenset(("phase", "ended", "wounded"))
REASONS = URGENT | {"order", "recovered"}


def _finite(message):
    for field, value in message.ListFields():
        if field.type == FieldDescriptor.TYPE_FLOAT and not math.isfinite(value):
            return False
        if field.type == FieldDescriptor.TYPE_MESSAGE:
            if not all(_finite(v) for v in (value if field.is_repeated else (value,))):
                return False
    return True


def _accept(session, entry):
    if session.manifest.game_id != "vigil" or entry.entity_id != session.world.self_actor_id:
        return False
    session.privacy.private_activity = True
    value = entry.payload
    stamp = value.stamp
    if (stamp.phase not in PHASES or stamp.round < 0 or stamp.day < 0 or stamp.revision < 1
            or not _finite(value)):
        return False
    previous = session.world.observations.get((entry.entity_id, WATCH))
    if previous is not None:
        old = previous.payload.stamp
        if (stamp.round, stamp.revision) < (old.round, old.revision):
            return False
    if entry.capability_id == CHANGE:
        return value.reason in REASONS
    if entry.capability_id == WATCH:
        return (value.role in {"unassigned", "villager", "werewolf", "vampire"}
                and (stamp.phase == "ended") == bool(value.result)
                and value.result in {"", "village", "monster"}
                and 0 <= value.trade < len(handbook().trades) and value.HasField("position")
                and 0 <= value.selected <= handbook().pockets and 0 <= value.runes <= 3
                and len({p.slot for p in value.inventory}) == len(value.inventory)
                and all(1 <= p.slot <= handbook().pockets and p.count > 0 and p.item
                        for p in value.inventory))
    if entry.capability_id == NEARBY:
        return (len(value.people) <= 24 and len(value.sites) <= 44
                and all(p.ref > 0 and p.HasField("at") for p in value.people)
                and all(s.HasField("at") for s in value.sites))
    if entry.capability_id == COUNCIL:
        numbers = {s.number for s in value.seats}
        return (len(value.seats) <= 64 and len(numbers) == len(value.seats)
                and all(s.number > 0 and (stamp.phase == "verdict" or s.votes == 0)
                        for s in value.seats)
                and (not value.seats or value.self in numbers)
                and (value.own_choice == 0 or value.voted and value.own_choice in numbers))
    return entry.capability_id == WORK


def _hints(event):
    payload = event.entry.payload
    if event.entry.capability_id != CHANGE:
        return EventHints()
    stamp = payload.stamp
    urgent = payload.reason in URGENT
    return EventHints(priority=100 if urgent else 10, potentially_critical=urgent,
        semantic_id=f"{stamp.round}:{stamp.revision}:{payload.reason}", tags=("vigil",))


def _assess(context, event):
    reason = event.entry.payload.reason if event.entry.capability_id == CHANGE else "observation"
    urgent = reason in URGENT
    return EventAssessment(relevance="relevant", urgency="critical" if urgent else "routine",
        should_interrupt_skill=urgent, should_request_brain_review=urgent or reason == "recovered",
        confidence=1, reason_code=f"vigil_{reason}")


def event_rules():
    return tuple(EventRule(cap, "vigil", type_url(cls), _hints, _assess,
                           accept=_accept, data_policy="session_only")
                 for cap, cls in ((WATCH, pb.WatchObservation), (NEARBY, pb.NearbyObservation),
                                  (WORK, pb.WorkObservation), (COUNCIL, pb.CouncilObservation),
                                  (CHANGE, pb.ChangeEvent)))
