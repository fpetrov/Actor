"""Project a participant's delivered speech and sightings into working knowledge."""
import re
from functools import lru_cache

from .clarification import DIRECT
from .dialogue import PARTINGS, Statement, interpret, normalize, vocabulary
from .events import IDENTIFIED
from .neighbours import OFFERS
from .requests import listen
from .street import invitation


WATCH_MEMORY_SECONDS = 4 * 60 * 60
_ATTRIBUTION = re.compile(r"(?:со слов (.+?),? |(.+?) (?:сказал[аи]?|говорил[аи]?),? что |(.+?) said (?:that )?)(.+)")
_ACCEPTANCES = frozenset(OFFERS.values())


@lru_cache(maxsize=8)
def _lexicon(roster):
    return vocabulary(dict(roster))


def sightings(row, owner, round_number):
    return {
        "memory_type": "observation", "kind": row.kind, "person": row.person,
        "number": row.number, "day": row.day, "observer": owner,
        "round": round_number, "historical": True,
    }


def _origin(text, lexicon):
    match = _ATTRIBUTION.fullmatch(normalize(text))
    if not match:
        return
    *authors, statement = match.groups()
    author = next(name for name in authors if name is not None)
    return lexicon.names.get(author, 0), statement


def _original_claim(records, row, quoted, lexicon, origin):
    # Match an exact quote or a recognised paraphrase of an eyewitness report.
    # A vague accusation about the same person need not describe the same event.
    paraphrase = interpret("Я видел, как " + quoted, lexicon)
    for record in reversed(records):
        info = record.content
        if (record.kind != "player_claim" or info.get("account") == "relay" or info.get("person") != origin
                or info.get("day") != row.day or not info.get("words")):
            continue
        if (normalize(info["words"]) == quoted or paraphrase.first_hand
                and info.get("intent") == paraphrase.intent and info.get("subject") == paraphrase.subject):
            return record.id


def _accepted_offer(records, row, note, received_ms, now):
    for record in reversed(records):
        info = record.content
        if (info.get("day") != row.day or info.get("kind") != row.kind
                or info.get("person") != row.target or info.get("target") != row.person):
            continue
        if (info.get("intent") == "part" or info.get("intent") in OFFERS):
            if (OFFERS.get(info["intent"]) == note.intent and record.expires_at_unix_ms > now
                    and 0 <= received_ms - record.observed_at_unix_ms <= 12_000
                    and (note.intent != "accept_meet" or note.place and note.place == info.get("place"))):
                return record
            break


def speech(row, owner, participants, records, received_ms, now):
    """Recognise limited typed claims and explicit replies to directed offers."""
    lexicon = _lexicon(tuple((p.ref, p.name) for p in participants))
    addressed = invitation(row.words, lexicon, row.target, row.person) if row.kind in DIRECT else None
    if row.kind in DIRECT and normalize(row.words) in PARTINGS:
        note = Statement("part")
    else:
        note = addressed[0] if addressed else listen(row.words, lexicon)
    content = {
        "memory_type": "claim", "kind": row.kind, "number": row.number,
        "day": row.day, "person": row.person, "target": row.target,
        "words": row.words, "untrusted": True,
    }
    for field in ("intent", "subject", "place"):
        value = getattr(note, field)
        if value and value != "unknown":
            content[field] = value
    if attribution := _origin(row.words, lexicon):
        origin, quoted = attribution
        content["account"] = "relay"
        if origin:
            content["reported_source"] = origin
            original = _original_claim(records, row, quoted, lexicon, origin)
            if original:
                content["original_claim_id"] = original
                return content, .48, 300, (original,)
        return content, .48, 300, ()
    if note.intent == "relay":
        content["account"] = "relay"
        return content, .48, 300, ()

    if row.target and row.kind in DIRECT and note.intent in _ACCEPTANCES:
        offer = _accepted_offer(records, row, note, received_ms, now)
        if offer and owner in (row.person, row.target):
            content.update(memory_type="agreement", agreement=offer.content["intent"].removeprefix("invite_"))
            return content, .9, min(180, max(1, (offer.expires_at_unix_ms - now) // 1000)), (offer.id,)

    if note.first_hand:
        content["account"] = "claimed_witness"
        return content, .85, WATCH_MEMORY_SECONDS, ()
    if note.intent in ("defend", "alibi", "deny"):
        return content, .78, WATCH_MEMORY_SECONDS, ()
    if note.intent == "last_stop" and note.place:
        return content, .7, 420, ()
    if (note.intent in OFFERS or note.intent == "part") and row.target and row.kind in DIRECT:
        return content, .72, 240, ()
    if row.person == owner:
        # Keep our own offers and testimony for provenance; skip ordinary echoes.
        return None, 0., 0, ()
    return content, .64 if row.target == owner else .58, 90, ()


def sight_priority(kind):
    return .98 if kind in IDENTIFIED else .86
