"""A short, revocable agreement to keep a visible neighbour in whisper range."""
from __future__ import annotations

from actor_runtime.skills import SkillError

from .clarification import DIRECT
from .dialogue import PARTINGS, SAYINGS, Lexicon, normalize, vocabulary
from .handbook import VOICE_RANGE
from .neighbours import OPEN, WALK_SECONDS
from .play import BEAST, distance
from .requests import listen
from .street import invitation


WINDOW = WALK_SECONDS
CLOSE = VOICE_RANGE["whisper"]
REACH = VOICE_RANGE["talk"]
ARRIVE = 32.
_WORDS = vocabulary({})


def acceptance(view, peer):
    """Require both halves in this guest's bounded receipt window.

    A private or overheard offer alone cannot bind its listener. Most recent
    directed words take precedence over an older invitation for the same pair.
    """
    w = view.watch
    b = w.earshot
    if (peer == b.self or not peer or peer not in {p.ref for p in b.participants}
            or w.role != "villager" or view.phase not in ("day", "night")):
        return None
    echo = None
    withdrawn = False
    roster = None
    for row in reversed(b.recent):
        if row.day != w.stamp.day or row.kind not in DIRECT:
            continue
        intent = ""
        if row.person == peer and row.target in (0, b.self):
            if roster is None:
                roster = Lexicon({p.ref: p.name for p in b.participants})
            spoken = invitation(row.words, roster, row.target, peer)
            if spoken:
                note, called = spoken
                intent = note.intent if called in (0, b.self) else "unknown"
            else:
                intent = listen(row.words, _WORDS).intent
        part = intent == "part" or normalize(row.words) in PARTINGS
        if {row.person, row.target} == {b.self, peer} and part:
            return None
        if row.person == peer and not row.target and row.kind in OPEN and part:
            withdrawn = True
        if echo is None:
            if row.person != b.self or not row.target:
                continue
            response = listen(row.words, _WORDS).intent
            if response == "accept_meet" and row.target == peer:
                # An acknowledged route to a landmark supersedes tracking
                # a person. The earlier walk cannot be replayed later.
                return None
            if response == "along":
                if row.target != peer or not 0 <= row.age < WINDOW:
                    return None
                echo = row
        elif row.person == peer and (row.target == b.self or (
                not row.target and row.kind in OPEN and intent == "stay")):
            if not row.target and (withdrawn or row.kind != echo.kind):
                return None
            if row.number < echo.number and 0 <= row.age - echo.age <= WINDOW and intent == "stay":
                return echo
            return None
        elif row.person == b.self and row.target == peer:
            return None
    return None


def safe_distance(view, peer):
    """Return no destination on a partial danger signal or lost visual contact."""
    w = view.watch
    p = view.person(peer)
    if (p is None or p.wounded or p.flying or view.nearby.partial or not w.can_move
            or w.out or w.wounded or w.bleeding or w.changing or w.flight_remaining > 0
            or view.patient() is not None or view.person(BEAST) is not None):
        return None
    gap = distance(w.position, p.at)
    return gap if gap <= REACH else None


def card(view):
    """A consent receipt records an exchange. It is never a movement instruction."""
    book = view.watch.earshot
    accepted = None
    for row in reversed(book.recent):
        if row.person != book.self or not row.target or row.kind not in DIRECT:
            continue
        if listen(row.words, _WORDS).intent != "along":
            continue
        if echo := acceptance(view, row.target):
            person = view.person(row.target)
            band = "unseen"
            if person is not None:
                gap = distance(view.watch.position, person.at)
                band = "near" if gap <= CLOSE else "apart" if gap <= REACH else "far"
            accepted = dict(target=row.target, companion_receipt=echo.number,
                            secondsLeft=WINDOW - echo.age, contact=band)
        break
    return dict(accepted=accepted, voices=list(DIRECT), windowSeconds=WINDOW,
                nearPixels=CLOSE, reachPixels=REACH, arrivalPixels=ARRIVE,
                invite=SAYINGS["stay"][0], accept=SAYINGS["along"][0], part="Разойдёмся.",
                rules="Invite a single target or ask nearby in talk or whisper. Accept to one target. "
                      "Either person can end the walk with part. "
                      "Accepted needs your own recent reply to their invitation. "
                      "Check danger, injuries and trust separately. If safe and apart, use vigil.navigate "
                      "with place person, target, companion_receipt and within set to arrivalPixels. "
                      "Keep watch when near. Never pursue a far or unseen companion. Review new speech.")


def commitment(view, book, facts, now):
    """Select only the consenting volunteer. Never schedule both ends to follow."""
    if (not book or book.cursed or book.assignment != "stay" or not book.companion
            or facts["heard_request"] or facts["heard_danger"] or facts["return_id"]):
        return None
    peer = book.companion
    if (book.risk(peer) >= .5 or book.trust(peer) < .45
            or book.sponsors.get(book.me) != peer
            or book.volunteers.get(peer) == "stay" and book.sponsors.get(peer) == book.me and book.me < peer):
        return None
    gap = safe_distance(view, peer)
    echo = acceptance(view, peer) if gap is not None else None
    if echo is None:
        return None
    turn = next((r for r in reversed(book.turns) if r.number == echo.number), None)
    if turn is None or not 0 <= now - turn.when < WINDOW:
        return None
    return echo.number, peer, gap, turn.when + WINDOW


class Follow:
    """Recheck local visibility on every step. Any new receipt triggers review."""
    def __init__(self, view, peer, number, clock):
        w = view.watch
        echo = acceptance(view, peer)
        if echo is None or echo.number != number:
            raise SkillError("agreement_missing", "Expected your recent acceptance to this neighbour")
        self.peer = peer
        self.clock = clock
        self.until = clock() + WINDOW - echo.age
        self.scope = (w.stamp.round, w.stamp.day, view.phase, w.earshot.self, w.earshot.recent[-1].number)

    def __call__(self, view):
        w = view.watch
        rows = w.earshot.recent
        return (self.clock() < self.until and w.role == "villager" and bool(rows)
                and self.scope == (w.stamp.round, w.stamp.day, view.phase, w.earshot.self, rows[-1].number)
                and safe_distance(view, self.peer) is not None)
