"""Install owner-only retention and urgency rules independently of the Brain."""
import math

from google.protobuf.descriptor import FieldDescriptor

from actor_runtime.classifiers import EventAssessment, EventHints, EventRule
from actor_runtime.extensions import type_url

from . import CHANGE, COUNCIL, NEARBY, WATCH, WORK, pb
from .actions import printable
from .handbook import LOCAL_LETTERS, MEETING_LETTERS, handbook
from .supplies import valid_stack

FIELD = frozenset(("day", "night"))
PHASES = FIELD | {"lobby", "ringing", "discussion", "voting", "verdict",
                  "patrol_ringing", "patrol_briefing", "ended"}
URGENT = frozenset(("phase", "ended", "wounded"))
REASONS = URGENT | {"order", "recovered", "heard"}
VOICES = frozenset(("talk", "whisper", "call", "aside"))
ANONYMOUS = frozenset(("sight_beast", "sight_veiled"))
IDENTIFIED = frozenset(("sight_change", "sight_attack", "sight_rune", "sight_marked"))
SIGHTS = ANONYMOUS | IDENTIFIED | {"sight_clear"}


def _personal(watch):
    if not watch.HasField("earshot"):
        return pb.ACTION_KIND_SAY not in watch.available
    book = watch.earshot
    participants = {p.ref for p in book.participants}
    channels = set(book.channels)
    if (watch.out or watch.stamp.phase in {"lobby", "ended"} or not 1 <= book.self <= 64
            or not 1 <= len(participants) == len(book.participants) <= 8 or book.self not in participants
            or any(not 1 <= p.ref <= 64 or len(p.name) > 64 for p in book.participants)
            or len(book.recent) > 24 or book.cooldown < 0 or len(book.channels) > 5
            or not channels <= VOICES | {"council"} or not set(book.available) <= (channels & VOICES)
            or bool(book.available) != (pb.ACTION_KIND_SAY in watch.available)
            or book.available and (book.cooldown > 0 or watch.stamp.phase not in FIELD)):
        return False
    previous = 0
    for row in book.recent:
        if (row.number <= previous or not 1 <= row.day <= watch.stamp.day or row.age < 0
                or not 0 <= row.person <= 64 or not 0 <= row.target <= 64 or len(row.name) > 64):
            return False
        previous = row.number
        if row.kind in SIGHTS:
            if row.words or row.target or (row.kind in ANONYMOUS) != (row.person == 0):
                return False
            if (not row.person and row.name or row.person == book.self
                    and row.kind in {"sight_clear", "sight_marked"}):
                return False
        elif (row.kind not in channels or not row.person or row.person == row.target
              or not printable(row.words) or len(row.words) > (MEETING_LETTERS if row.kind == "council" else LOCAL_LETTERS)
              or row.kind == "council" and row.target
              or row.kind == "aside" and (not row.target or book.self not in (row.person, row.target))):
            return False
    return True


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
                and 0 <= value.trade < len(handbook().trades) and value.HasField("position") and _personal(value)
                and 0 <= value.selected <= handbook().pockets and 0 <= value.runes <= 3
                and len({p.slot for p in value.inventory}) == len(value.inventory)
                and all(valid_stack(p) for p in value.inventory))
    if entry.capability_id == NEARBY:
        return (len(value.people) <= 24 and len(value.sites) <= 44
                and all(p.ref > 0 and p.HasField("at") and set(p.addressable) <= VOICES
                        and (not p.addressable or p.ref <= 64) for p in value.people)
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
        should_interrupt_skill=urgent, should_request_brain_review=urgent or reason in {"recovered", "heard"},
        confidence=1, reason_code=f"vigil_{reason}")


def event_rules():
    return tuple(EventRule(cap, "vigil", type_url(cls), _hints, _assess,
                           accept=_accept, data_policy="session_only")
                 for cap, cls in ((WATCH, pb.WatchObservation), (NEARBY, pb.NearbyObservation),
                                  (WORK, pb.WorkObservation), (COUNCIL, pb.CouncilObservation),
                                  (CHANGE, pb.ChangeEvent)))
