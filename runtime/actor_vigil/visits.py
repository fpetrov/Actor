"""Use an empty daytime agenda to look for a possible conversation."""
from __future__ import annotations

from dataclasses import dataclass
from .handbook import VOICE_RANGE, handbook
from .play import distance


MODES = ("stay", "visit", "linger", "visit_late")
WALK = frozenset(("visit", "visit_late"))
LATE = frozenset(("linger", "visit_late"))
BELL = -1
BUDGET = 8.


@dataclass(frozen=True, slots=True)
class Window:
    after: int
    late: bool


def end(late):
    return handbook().bellStart if late else .56


def tick(clock):
    # Export whole millionths. Ordinary float rounding can turn the
    # last instant before closing into an apparently invalid choice.
    return int(clock * 1_000_000)


def latest(w):
    return w.earshot.recent[-1].number if w.earshot.recent else 0


def eligible(v, owner, window):
    w = v.watch
    if (owner <= 0 or w.earshot.self != owner or w.stamp.day != 1 or v.phase != "day"
            or w.role not in ("vampire", "werewolf") or w.runes != 3
            or not .33 <= w.clock < end(window.late) or not w.can_move
            or w.transformed or w.changing):
        return False
    return (not (w.wounded or w.bleeding or w.out or w.flight_remaining > 0)
            and v.patient() is None and latest(w) == window.after
            and bool({"aside", "whisper"}.intersection(w.earshot.channels)))


def possible(v, owner, target, window):
    """Read only the current owner and public destinations. No remembered position."""
    if not eligible(v, owner, window):
        return False
    if target == BELL:
        return v.work.HasField("belfry")
    person = v.person(target)
    return (target != owner and person is not None and not person.wounded and not person.flying
            and any(person.ref == traveller.ref for traveller in v.watch.earshot.participants))


def fields(v, initiative, late):
    if not initiative or initiative.audience is None:
        return {}
    b, a, w = initiative.book, initiative.audience, v.watch
    if (not b.cursed or len(b.others) < 2 or w.runes != 3 or b.declared or initiative.cover
            or b.accusers(b.me) or (b.day, "covert", 0) in initiative.handled
            or len(initiative.log) >= initiative.max_choices):
        return {}
    window = Window(after=latest(w), late=late)
    if not eligible(v, b.me, window):
        return {}
    visible = {p.ref: p for p in v.nearby.people if p.ref in b.others and not p.wounded and not p.flying}
    # A positive forecast can justify a visit. It never authorises sending
    # anything. The speech lane must independently recheck the listener.
    choices = []
    for listener in a.prospects(visible):
        person = visible[listener]
        if b.trust(listener) < .45:
            continue
        gain = max((a.gain(listener, other) for other in b.others
                    if other != listener and other not in b.allies), default=0.)
        if gain <= 0.:
            continue
        gap = distance(w.position, person.at)
        if gap <= VOICE_RANGE["whisper"]:
            return {}
        if gap <= VOICE_RANGE["call"]:
            choices.append((gain, -gap, -listener))
    if choices:
        target = -max(choices)[2]
    elif v.work.HasField("belfry") and distance(w.position, v.work.belfry) > 64:
        target = BELL
    else:
        return {}
    return dict(visit_target=target, visit_after=window.after, visit_late=late)
