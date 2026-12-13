"""Volunteering on a village street. All decisions use one personal view."""
from __future__ import annotations

from collections import Counter
import math

from . import discussion
from .dialogue import LANDMARKS, MILL
from .handbook import VOICE_RANGE
from .play import distance


OPEN = ("talk", "whisper")
FIRST_REPLY = .38
VOLUNTEER_STEP = .63
# Give a controller a complete 400 ms observation period to respond,
# then another to hear a reply. The small margin covers tick rounding.
TURN_SECONDS = .81
DELIVERY_GAP = .40
STALE_AFTER = 6.
OFFERS = {"stay": "along", "invite_kit": "accept_kit", "invite_bell": "accept_bell", "invite_meet": "accept_meet",
          "invite_watch": "accept_watch", "invite_order": "accept_order"}
SMALL_TALK = discussion.INVITATIONS | {"greeting", "ask_work", "ask"}
DIRECT_REQUESTS = (SMALL_TALK - {"ask"}) | {"invite_order", "invite_meet"}
ACTIVITY = {"order": "doing_order", "pledged_order": "doing_order",
            "finish": "doing_work", "craft": "doing_work", "earn": "doing_work", "supplies": "doing_work",
            "provision": "doing_trade", "pledged_kit": "doing_trade", "reserve": "doing_trade",
            "lamp": "doing_trade", "survey": "doing_patrol", "rounds": "doing_patrol"}
RESPONSES = frozenset(OFFERS.values()) | frozenset(ACTIVITY.values()) | discussion.REPLIES | {
    "hello", "about_orders", "about_kit", "about_bell", "about_watch", "nothing",
    "unidentified", "veiled", "report", "change", "recognize", "mirror", "ready"}


def destination(v, place):
    if place == "mill":
        return MILL
    if place in LANDMARKS and v.work.HasField(place):
        at = getattr(v.work, place)
        return at.x, at.y
    return None


def opportunity(book, nearby, now, *, include_direct=False):
    """Do not turn an overheard aside, a shout or a stale greeting into a personal request."""
    if not book:
        return None
    busy, answered, ours = set(), set(), set()
    for row in reversed(book.turns):
        if row.day != book.day or not 0 <= now - row.when <= STALE_AFTER:
            continue
        if row.target and (row.intent in RESPONSES or row.intent == "decline"):
            # A delivered reply can be in the first frame after a reconnect.
            # Do not wait for its receipt again, even without a local draft.
            if row.speaker == book.me:
                ours.add((row.target, row.mode))
            elif row.speaker in book.others and row.intent != "decline":
                answered.add((row.target, row.mode))
        if row.speaker in busy or row.speaker not in nearby or row.speaker not in book.others:
            continue
        if row.mode not in (*OPEN, "aside") or row.target not in (0, book.me):
            continue
        busy.add(row.speaker)
        if ((row.speaker, row.mode) in ours or row.number in book.replied
                or row.subject or row.called not in (0, book.me)
                or not row.target and row.mode not in OPEN):
            continue
        if row.target:
            # Existing directed invitations have their own higher-priority path.
            if row.intent not in DIRECT_REQUESTS and not (include_direct and row.intent in OFFERS):
                continue
        elif (row.intent not in OFFERS and row.intent not in SMALL_TALK) or (row.speaker, row.mode) in answered:
            continue
        if row.mode in nearby[row.speaker].addressable:
            return row
    return None


CHAT_SECONDS = 5.
WALK_SECONDS = 12.
ERRAND_SECONDS = 12.
LOOKOUT_SECONDS = 3.5


def in_company(view):
    """The two hidden roles may travel with a neighbour in their ordinary daylight form."""
    w = view.watch
    if w.out or w.changing or w.transformed or w.flight_remaining:
        return False
    return (w.role == "villager" and view.phase in ("day", "night")
            or w.role in ("werewolf", "vampire") and view.phase == "day")


def willing(book, who, phase, *, travel=False):
    """For a short daylight favour, distinguish small-table priors from evidence."""
    if who not in book.others or who in book.direct or who in book.conflicts:
        return False
    if book.trust(who) >= .45 and (not travel or book.risk(who) < .5):
        return True
    # With just one or two other seats the uniform prior alone would
    # prevent all joint walks. Do not lower the threshold at night, after
    # testimony or for any other decision (in particular, voting).
    return (phase == "day" and len(book.others) <= 2
            and not (book.current or book.direct or book.cleared)
            and math.isclose(book.risk(who), 1 / len(book.others))
            and not any(r.note.concern and r.subject == who for r in book.turns))


def _exchange(book, echo, request):
    """Check both delivered turns. A private greeting cannot reserve the public floor."""
    for r in reversed(book.turns):
        if (r.number < echo.number and r.day == echo.day and r.mode == echo.mode
                and r.speaker == echo.target):
            return (r.intent == request and r.target in (0, echo.speaker) and r.called in (0, echo.speaker)
                    and 0 <= echo.when - r.when <= 6)
    return False


def _continuation(book, row):
    if row.intent not in OFFERS and row.intent not in ("ask_work", "ask", "ask_where"):
        return 0
    for r in reversed(book.turns):
        if (r.number >= row.number or r.day != row.day or r.mode != row.mode
                or row.speaker not in (r.speaker, r.target)):
            continue
        if (r.intent == "hello" and r.target == row.speaker
                and 0 <= row.when - r.when <= CHAT_SECONDS and _exchange(book, r, "greeting")):
            return r.speaker
        if (row.intent == "invite_meet" and r.intent == "along" and r.target == row.speaker
                and 0 <= row.when - r.when < WALK_SECONDS and _exchange(book, r, "stay")):
            return r.speaker
        break
    return 0


def _audience(book, view, row):
    """Estimate possible co-listeners locally, with no global list of actual recipients."""
    origin = view.person(row.speaker)
    if origin is None:
        return []
    # Use a stable tie break even as two neighbours cross paths.
    peers = {p.ref for p in view.nearby.people if p.ref in book.others and not p.wounded
             and p.ref != row.speaker and distance(p.at, origin.at) <= VOICE_RANGE[row.mode]}
    # Leave room for a quieter neighbour on the next question. Freeze
    # the comparison at the invitation. A private aside cannot bias it.
    turns = Counter(r.speaker for r in book.turns if r.day == row.day and r.mode == "talk"
                    and r.number < row.number and 0 <= row.when - r.when <= 18)
    first = _continuation(book, row)
    return sorted(peers | {book.me}, key=lambda ref: (ref != first, turns[ref], ref))


def delay(book, view, row):
    """Time for movement to yield to a conversation or a new errand offer."""
    if row.target or row.called:
        return .35
    order = _audience(book, view, row)
    return FIRST_REPLY + VOLUNTEER_STEP * order.index(book.me) if order else STALE_AFTER


def reply_turn(book, view, row, now):
    """Let missed turns expire when several listeners wake up together."""
    age = now - row.when
    if row.mode != "talk" or row.target or row.called or row.intent not in SMALL_TALK:
        return age >= delay(book, view, row)
    order = _audience(book, view, row)
    if not order or not FIRST_REPLY <= age <= STALE_AFTER:
        return False
    if len(order) == 1:
        return True
    # Use the original receipt time, including any pre-observation delay.
    # Leave the next speaker time to hear the reply. The final turn can
    # use the rest of the existing freshness window without extending it.
    # The message age crosses the wire as a float32. Quantize before
    # assigning a tick on a boundary such as 1.8 s plus 200 ms.
    age = round(age, 6)
    slot = math.floor((age - FIRST_REPLY) / TURN_SECONDS)
    next_start = FIRST_REPLY + (slot + 1) * TURN_SECONDS
    return (order[slot % len(order)] == book.me
            and (next_start > STALE_AFTER or age < next_start - DELIVERY_GAP))


def may_decline(book, view, row, now):
    """Let willing neighbours volunteer first. Never treat a refusal as a promise."""
    if row.target or row.called:
        return True
    if any(r.day == row.day and r.number > row.number and r.mode == row.mode
           and r.target == row.speaker and r.speaker in book.others and r.intent == "decline"
           for r in reversed(book.turns)):
        return False
    order = _audience(book, view, row)
    if len(order) < 2:
        return True
    # Give even the last possible volunteer a delivery interval. A refusal
    # may expire unheard if everyone moves apart or is busy. No one stops
    # or postpones a task to wait for this extra window.
    return now - row.when >= FIRST_REPLY + VOLUNTEER_STEP * (len(order) + order.index(book.me))


def engaged(book, peer, now, *, since=0., pair=None):
    """Stagger unsolicited introductions in a crowd. Never reserve movement."""
    offset = .86 * pair if pair is not None else 0.
    if now - since < offset:
        return True
    for row in reversed(book.turns):
        # Even the timing of public introductions must not signal a private turn.
        if row.day != book.day or row.mode not in ("talk", "call") or row.when > now:
            continue
        if peer in (row.speaker, row.target, row.called) and now - row.when < 2.6:
            return True
        if pair is not None and now - row.when < .8 + offset:
            return True
    return False


def can_ask(book, group, since, now):
    """Stagger unsolicited questions. A silent neighbour cannot hold the floor forever."""
    delay = .65 * sum(ref < book.me for ref in group)
    if now - since < delay:
        return False
    for r in reversed(book.turns):
        if r.day != book.day or r.mode not in ("talk", "call") or r.speaker not in group:
            continue
        if 0 <= now - r.when <= delay + (14 if r.intent in ("ask", "follow_up") else 7):
            return False
    return True


def waiting(book, view, now):
    """Give a passing neighbour a brief chance to speak. Never follow on an invitation alone."""
    if not book or not book.turns or now - book.turns[-1].when > 1.5:
        return False
    nearby = {p.ref: p for p in view.nearby.people if p.ref in book.others and p.addressable}
    row = opportunity(book, nearby, now, include_direct=True)
    if not row:
        # The speech lane submitted our answer. Give its acknowledgement
        # a delivery interval before dispatching unrelated work. This wait
        # cannot reserve a partner or start a new trip.
        latest = book.turns[-1]
        if (latest.number in book.replied and (latest.intent == "greeting" or latest.intent in OFFERS)
                and latest.target in (0, book.me) and latest.called in (0, book.me)
                and latest.speaker in nearby and latest.mode in nearby[latest.speaker].addressable):
            row = latest
    if not row or not willing_to_chat(view, row):
        return False
    grace = .55 if row.intent == "greeting" or row.intent in OFFERS else .2
    return 0 <= now - row.when < min(1.5, delay(book, view, row) + grace)


def willing_to_chat(view, row):
    # Walkers on opposite sides may both hear a greeting but no longer
    # hear one another. Prefer closer contact for a passing pleasantry.
    if (row.intent not in ("greeting", "ask_work") or row.mode != "talk" or row.target or row.called
            or not view.watch.route_remaining):
        return True
    speaker = view.person(row.speaker)
    return speaker is not None and distance(view.watch.position, speaker.at) <= 2 * VOICE_RANGE["whisper"]


def may_repeat(book, response, row):
    """Let a released volunteer take a fresh request, subject to the daily voice budget."""
    if not book.sent[response]:
        return True
    if response not in OFFERS.values() or book.sent[response] >= 2 or book.assignment:
        return False
    return not any(r.day == book.day and r.speaker == book.me and r.intent == response
                   and row.when - r.when < 5 for r in book.turns)


def response(book, view, x, row, now):
    """A true offer to help requires capacity. A refusal needs no explanation of hidden goals."""
    if not reply_turn(book, view, row, now):
        return None
    if x["danger"] or x["patient"] or x["heard_request"] or x["heard_danger"] or x["wounded"]:
        return None
    kind = row.intent
    if kind in SMALL_TALK:
        if not willing_to_chat(view, row):
            return None
        if kind == "greeting":
            return "hello"
        if kind == "ask_where":
            if book.stop.place:
                return "last_stop"
            return "no_stop" if row.target or row.called else None
        if kind == "ask_work":
            if book.assignment == "bell":
                return "about_bell"
            if book.activity:
                return book.activity
            if x["item.bandage"]:
                return "about_kit"
            if x["orders"]:
                return "about_orders"
            return "about_watch"
        if kind == "ask":
            if book.direct:
                return None  # The eyewitness path controls when to confide in another traveller.
            sight = book.recent(now, "sight_beast", "sight_veiled", within=45.)
            return {"sight_beast": "unidentified", "sight_veiled": "veiled"}.get(
                sight.intent if sight else "", "nothing")
        if kind == "break_silence":
            return "listening"
        if kind == "open_floor":
            return "compare"
        return None if book.direct or book.declared else "uncertain"

    return offer_response(book, view, x, row)


def offer_response(book, view, x, row):
    """Use the same cost and capacity checks whether addressed or overhearing an offer."""
    who, kind = row.speaker, row.intent
    if (kind not in OFFERS or x["danger"] or x["patient"] or x["wounded"]
            or x["heard_request"] or x["heard_danger"]):
        return None
    # Whispered requests never produce an answer on a wider channel.
    # A partner may suggest where to go during an accepted walk.
    # A new route still requires a separate offer and an echoed answer.
    walk = book.volunteered if book.assignment == "stay" else None
    together = (kind == "invite_meet" and walk and walk.target == who and walk.mode == row.mode
                and x.get("companion_receipt") == walk.number and book.companion == who
                and (book.group_invitation or row.target == book.me))
    busy = book.assignment and not together and not (book.assignment == "kit" and x["item.bandage"])
    if (not in_company(view) or busy or not willing(book, who, view.phase, travel=kind in ("stay", "invite_meet"))
            or x["bench"] or x["busy"] or x["bleeding"] or not x["can_move"]
            or view.nearby.partial or view.person(who).wounded or (book.cursed and x["clock"] >= .54)):
        return "decline"
    if kind == "stay":
        return "along" if view.phase == "night" or x["clock"] < .55 else "decline"
    if view.phase != "day":
        return "decline"
    if kind == "invite_meet":
        point = destination(view, row.note.place)
        possible = point and math.dist((x["x"], x["y"]), point) <= 620 and x["clock"] < .56
    elif kind == "invite_kit":
        if x["item.bandage"]:
            return "ready"
        possible = x["coins"] >= 3 and x["clock"] < .66 and x["free"] > 0 and view.work.HasField("shop")
    elif kind == "invite_watch":
        possible = x["clock"] < .46 and 0 <= x["near.rune"] <= 460 and not book.direct
    elif kind == "invite_bell":
        possible = not x.get("met_today") and x["clock"] < .66 and view.work.HasField("belfry")
    else:
        possible = x["clock"] < .53 and view.work.order.HasField("destination")
    return OFFERS[kind] if possible else "decline"


def completion(book, view, x, nearby, now):
    """Share one verified result with the sponsor, only if still true and in reach."""
    if not book.finished or view.phase != "day" or not in_company(view):
        return None
    echo, at = book.finished
    peer = nearby.get(echo.target)
    if (not peer or peer.wounded or not .55 <= now - at <= 16 or now - book.last_send < 1.6
            or echo.day != book.day or echo.mode not in peer.addressable
            or echo.mode not in view.watch.earshot.available or x["danger"] or x["wounded"]
            or x["patient"] or x["heard_request"] or x["heard_danger"]):
        return None
    if echo.intent == "accept_kit" and x["item.bandage"]:
        return "kit_done", echo
    if echo.intent == "accept_order" and x["orders"]:
        return "order_done", echo
    return None


class Conversation:
    """Give a neighbour time to type after our own question, at most once per day."""

    def __init__(self):
        self.last = 0
        self.echo = None
        self.until = 0.

    def listening(self, now):
        return self.echo is not None and self.echo.when <= now < self.until

    def observe(self, book, view, now, free):
        began = False
        ears = view.watch.earshot
        cooling = ears.cooldown > 0 and not ears.available
        if book and book.last > self.last:
            for row in book.turns:
                if row.number <= self.last:
                    continue
                if self.echo and (row.speaker in (book.me, self.echo.target) or row.target == book.me):
                    if (cooling and row.speaker == self.echo.target and row.mode == self.echo.mode
                            and row.target in (0, book.me) and row.called in (0, book.me)
                            and not row.subject and _continuation(book, row) == book.me):
                        # A fast follow-up can arrive during the last part
                        # of our cooldown. Keep the floor only long enough
                        # to reconsider it with a fresh delivery mask.
                        self.until = min(self.until, now + ears.cooldown + .4)
                    else:
                        self.echo = None
                if (row.intent == "hello" and row.speaker == book.me and row.target in book.others
                        and row.mode in (*OPEN, "aside") and _exchange(book, row, "greeting")):
                    self.echo, began = row, True
                    self.until = row.when + CHAT_SECONDS
            self.last = book.last
        if not self.echo:
            return False
        peer = view.person(self.echo.target)
        # VigilNearby suppresses every addressable mode during our own
        # cooldown. A still-visible neighbour can wait with us, but only
        # an actual fresh addressable mode can authorise another reply.
        radius = min(2 * VOICE_RANGE["whisper"], VOICE_RANGE[self.echo.mode])
        if (not free or not book or book.day != self.echo.day or not self.listening(now)
                or view.phase != "day" or view.watch.clock >= .54 or view.nearby.partial
                or book.assignment or book.direct or not willing(book, self.echo.target, view.phase)
                or peer is None or peer.wounded or peer.flying or self.echo.mode not in ears.channels
                or (not cooling and self.echo.mode not in peer.addressable)
                or distance(view.watch.position, peer.at) > radius):
            self.echo = None
            return False
        return began


class Rendezvous:
    """One voluntary walk to a fixed public landmark, scoped to the accepted words."""
    def __init__(self):
        self.receipt = self.on_route = 0
        self.until = 0.
        self.arrived = False

    def observe(self, book, view, x, extra, now):
        echo = book and book.volunteered
        before, self.on_route = self.on_route, 0
        if not echo or book.assignment != "meet":
            return bool(before)
        point = destination(view, echo.note.place)
        if echo.number != self.receipt:
            self.receipt = echo.number
            self.until = echo.when + 14
            self.arrived = False
        if (point and view.phase == "day" and echo.day == book.day and echo.when <= now < self.until
                and x["clock"] < .62 and in_company(view) and x["can_move"]
                and not (x["wounded"] or x["out"] or x["bleeding"] or x["bench"] or x["busy"]
                         or x["danger"] or x["patient"] or extra["heard_danger"] or extra["heard_request"]
                         or extra["return_id"] or view.nearby.partial)
                and willing(book, echo.target, view.phase, travel=True)):
            gap = math.dist((x["x"], x["y"]), point)
            if gap <= 40 and not self.arrived:
                self.arrived = True
                self.until = min(self.until, now + 3.5)
            if gap <= 660 and (not self.arrived or gap <= 52):
                extra.update(meeting=echo.number, meeting_x=point[0], meeting_y=point[1],
                             at_meeting=self.arrived, escort=0)
                if not self.arrived:
                    self.on_route = echo.number
        # Revoke a superseded or unsafe journey. A normal arrival does
        # not require cancelling its last few steps.
        return before != self.on_route and not (before == echo.number and self.arrived)
