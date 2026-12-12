"""Wording intervention for a controlled Vigil cohort. No in-game intent tags."""
from __future__ import annotations

# The procedure changes only the wording of already chosen directed local
# questions. At the first sunrise the two pairs get different challenges.
FORMS = {
    "invite_kit": ("Можешь принести нам пару повязок?", "Could you fetch a few bandages?"),
    "invite_watch": ("Watch the runes while the light is on?", "Ты присмотришь за рунами до сумерек?"),
    "invite_bell": ("Позвонишь в колокол?", "Could you ring the bell at sunset?"),
    "ask": ("Has anybody seen the beast?", "Ты не знаешь, куда девалась руна?"),
    "stay": ("Can we stick together?", "Побудешь со мной, пока не рассветёт?"),
}


def regional(intent, variation):
    return FORMS[intent][variation % 2]

MODES = ("original", "literal", "expanded", "passing", "pause")
COUNTS = ("addressed_turns", "unaligned", "first_questions", "understood", "misread", "not_understood",
          "repeats", "rephrased", "recovered", "answered_questions", "pledges", "listening_s")
WIDTH = ("aside", "whisper", "talk")
ANSWERS = {"invite_watch": "accept_watch", "invite_kit": "accept_kit", "invite_bell": "accept_bell",
           "stay": "along"}


def settings(mode):
    if mode not in MODES:
        raise ValueError("Unknown dialogue treatment")
    return dict(wording=None if mode == "original" else regional,
                reading="literal" if mode == "literal" else "requests",
                clarify=mode if mode in ("passing", "pause") else "off")


def exchanges(players):
    """Align *addressed* speech on both ends, after the watch.

    Speech commands of one participant are serial. Within a day use the order
    for that directed pair, regardless of how the words were interpreted.
    Missing receipts exclude that whole pair-day, never count as unknown.
    """
    from collections import defaultdict

    sent, heard = defaultdict(list), defaultdict(list)
    evicted = {p["ref"] for p in players if p["evicted"]}
    refs = {p["ref"] for p in players}
    for p in players:
        ref = p["ref"]
        for u in p["speech"]:
            if u["status"] == "succeeded" and u["target"] in refs and u["voice"] in WIDTH:
                sent[ref, u["target"], u["day"]].append(u)
        for e in p["events"]:
            if not e["echo"] and e["source"] in refs and e["target"] == ref and e["voice"] in WIDTH:
                heard[e["source"], ref, e["day"]].append(e)
    pairs, missed = [], 0
    for key in sorted(set(sent) | set(heard)):
        a, b = sent[key], heard[key]
        owner, listener, day = key
        if (listener in evicted or [u["voice"] for u in a] != [e["voice"] for e in b]
                or any(y["number"] <= x["number"] for x, y in zip(b, b[1:]))):
            missed += max(len(a), len(b))
            continue
        for u, e in zip(a, b, strict=True):
            pairs.append((owner, listener, day, u, e))
    return pairs, missed


def measure(players):
    mode = players[0].get("dialogue")
    if mode not in MODES or any(p.get("dialogue") != mode for p in players):
        raise ValueError("Mixed or missing dialogue treatments")
    counts = dict.fromkeys(COUNTS, 0)
    pairs, missed = exchanges(players)
    counts.update(reword_games=1, addressed_turns=len(pairs), unaligned=missed,
                  listening_s=sum(p["summary"]["waits"].get("conversation", 0.) for p in players))
    replies = {}
    for s, t, day, u, e in pairs:
        if u["reply"]:
            key = s, t, day, u["reply"]
            if key in replies:
                raise ValueError("Duplicate directed reply to one receipt")
            replies[key] = u, e

    for s, t, day, u, heard in pairs:
        original = u["choice"]
        if original not in FORMS or u["topic"] == "restate":
            continue
        if bool(u.get("alternate")) != (mode != "original"):
            raise ValueError("Spoken question does not match the prescribed treatment")
        counts["first_questions"] += 1
        answer = replies.get((t, s, day, heard["number"]))
        if heard["intent"] == original:
            counts["understood"] += 1
        elif heard["intent"] != "unknown":
            counts["misread"] += 1
            continue
        else:
            counts["not_understood"] += 1
            if not answer or answer[0]["choice"] != "repeat":
                continue
            if WIDTH.index(answer[0]["voice"]) > WIDTH.index(u["voice"]):
                raise ValueError("A clarification widened the conversation")
            counts["repeats"] += 1
            retry = replies.get((s, t, day, answer[1]["number"]))
            if not retry:
                continue
            if (retry[0]["topic"] != "restate" or retry[0]["choice"] != original
                    or WIDTH.index(retry[0]["voice"]) > WIDTH.index(answer[0]["voice"])):
                raise ValueError("The restatement changed the meaning or audience")
            counts["rephrased"] += 1
            if retry[1]["intent"] != original:
                continue
            counts["recovered"] += 1
            answer = replies.get((t, s, day, retry[1]["number"]))
        if answer and answer[0]["choice"] not in ("repeat", "silence"):
            counts["answered_questions"] += 1
            counts["pledges"] += answer[0]["choice"] == ANSWERS.get(original)
    return counts
