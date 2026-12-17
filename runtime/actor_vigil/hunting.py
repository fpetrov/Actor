"""Night hunting based on one villager's gear, public agreement and sight."""
from __future__ import annotations

from .dialogue import normalize
from .handbook import MEETING_LETTERS
from .play import BEAST, distance


GEAR = {"AshSeal": "с печатью", "Crossbow": "с заряженным арбалетом"}
OTHER = {"AshSeal": "Crossbow", "Crossbow": "AshSeal"}
OFFERS = {
    "AshSeal": "У меня печать. Кто с арбалетом? Предлагаю охоту у звонницы.",
    "Crossbow": "У меня арбалет с болтами. Кто с печатью? Встречаемся у звонницы.",
}
OFFER_BY_TEXT = {normalize(text): item for item, text in OFFERS.items()}
PARTNER_RANGE = 95
BOW_DISTANCE = 64


def equipped_for_hunt(view):
    w = view.watch
    if not w.monster_removal_required or w.role != "villager" or w.out or w.wounded or w.bleeding:
        return ""
    if view.total("AshSeal"):
        return "AshSeal"
    if view.total("Crossbow") and view.total("Bolt"):
        return "Crossbow"
    return ""


def visible_partner(view, weapon):
    if not weapon or view.nearby.partial:
        return None
    roster = {p.ref for p in view.watch.earshot.participants}
    possible = [(distance(view.watch.position, person.at), person.ref, person)
                for person in view.prey() if person.ref in roster and person.in_hand == OTHER[weapon]]
    gap, _, person = min(possible, default=(float("inf"), 0, None))
    return person if gap <= PARTNER_RANGE else None


def can_cover(view, peer):
    partner = visible_partner(view, equipped_for_hunt(view))
    beast = view.person(BEAST)
    return (equipped_for_hunt(view) == "AshSeal" and partner is not None and partner.ref == peer
            and (beast is None or distance(view.watch.position, beast.at) > BOW_DISTANCE)
            and (view.patient() is None or not view.total("Bandage")))


def finish_opening(view):
    beast = view.person(BEAST)
    if equipped_for_hunt(view) != "AshSeal" or beast is None or not beast.restrained or beast.flying:
        return False
    reach = 100 if visible_partner(view, "AshSeal") else 60
    return distance(view.watch.position, beast.at) <= reach


def can_close_with_bow(view, peer):
    beast = view.person(BEAST)
    partner = visible_partner(view, equipped_for_hunt(view))
    active = view.pocket(view.watch.selected)
    return (equipped_for_hunt(view) == "Crossbow" and active is not None and active.item == "Crossbow"
            and partner is not None and partner.ref == peer and beast is not None and not (beast.flying or beast.wounded or beast.restrained)
            and distance(beast.at, view.watch.position) <= 165
            and not any(site.kind == "patrol" and distance(view.watch.position, site.at) <= 42
                        for site in view.nearby.sites))


def acceptance(name, item):
    return f"{name}, я {GEAR[item]}. Иду на охоту к звоннице."


def agreements(book):
    """Pair only after both public lines arrive. A receipt is never proof of a weapon."""
    offers, pairs = {}, {}
    replies = {normalize(acceptance(name, item)): (ref, wanted)
               for ref, name in book.names.items() for wanted, item in OTHER.items()}
    for row in book.turns:
        if row.mode != "council" or row.day != book.day or row.speaker not in book.names or row.target:
            continue
        text = normalize(row.words)
        if item := OFFER_BY_TEXT.get(text):
            offers[row.speaker] = item
        elif (reply := replies.get(text)) is not None:
            inviter, expected = reply
            if inviter != row.speaker and offers.get(inviter) == expected and not (
                    inviter in pairs or row.speaker in pairs):
                pairs[inviter] = row.speaker
                pairs[row.speaker] = inviter
    return offers, pairs


def council_line(view, book, now):
    weapon = equipped_for_hunt(view)
    if not weapon or view.phase != "discussion" or view.watch.phase_seconds_left < 4:
        return None
    offers, pairs = agreements(book)
    if book.me in pairs or now - book.last_send < 2.4:
        return None
    seated = {seat.person_ref for seat in view.council.seats}
    for peer, item in offers.items():
        if peer != book.me and peer in seated and peer not in pairs and item == OTHER[weapon]:
            reply = acceptance(book.names[peer], weapon)
            if len(reply) <= MEETING_LETTERS:
                return reply
    elapsed = view.discussion_seconds - view.watch.phase_seconds_left
    if elapsed >= 10 + 1.25 * (book.me % 6) and book.me not in offers and seated - {book.me}:
        return OFFERS[weapon]
    return None
