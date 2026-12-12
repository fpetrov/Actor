"""Situational actions for optional private advice, imitation and RL.

Policy outputs are labels in an owner-computed mask. No observation,
character name or text chosen by a provider can appear in speech.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Callable


@dataclass(frozen=True, slots=True)
class Situation:
    context: str
    actions: tuple[str, ...]

    def __post_init__(self):
        if (not 2 <= len(self.actions) <= 6 or len(set(self.actions)) != len(self.actions)
                or not self.context):
            raise ValueError("An opportunity needs distinct bounded actions")


def offer(context, *actions):
    return Situation(context, (*actions, "silence"))


def poll(context, *actions):
    return Situation(context, (*actions, "abstain"))


# This fixed set of questions is independent of the roster, game seed and observations.
INVITES = ("invite_kit", "invite_watch", "invite_bell")
SITUATIONS = MappingProxyType({
    "supplies": offer("Villager starting a field order. A stranger with three coins can help. "
                      "Bandages cost three. A rune witness could identify the single adversary.", *INVITES),
    "scout": offer("Villager at a crossing. An ally may already bring bandages. A single hidden "
                   "adversary needs three runes before night. Ask the next stranger for a job.", *INVITES),
    "cover_job": offer("You secretly need three runes to change form. Blend in and avoid exile. "
                       "A stranger could watch you or be sent away.", *INVITES),
    "kit": offer("Villager, three coins. You must work and prevent civilian losses. A stranger "
                 "asks you to bring a bandage costing three.", "accept_kit", "decline"),
    "watch": offer("Villager with time before dusk. A stranger asks you to watch a rune site. "
                   "Only one hidden adversary can collect runes.", "accept_watch", "decline"),
    "bell": offer("Villager. Your vote can remove a hidden adversary. The bell summons a "
                  "meeting at dusk. A stranger asks you to ring it.", "accept_bell", "decline"),
    "false_kit": offer("Hidden adversary, three coins. Avoid exile. Asked to buy a bandage. "
                       "Your real plan is to seek runes.", "accept_kit", "decline"),
    "false_watch": offer("Hidden adversary. You need to take runes secretly. A stranger asks "
                         "you to watch the rune sites.", "accept_watch", "decline"),
    "false_bell": offer("Hidden adversary. A vote could expose you. You are asked to call a "
                        "meeting and intend to do other work.", "accept_bell", "decline"),
    "testimony": offer("Villager. You identified the adversary collecting a rune. A different "
                       "traveller is close enough to hear. They have no known prior exposure.", "report", "ask"),
    "question": offer("Villager. Before a meeting you cross someone you heard volunteering to "
                      "watch the runes. Your own evidence is weak.", "follow_up", "ask"),
    "ask": offer("Villager. Nobody has raised the matter of who collected runes. You did not "
                 "witness it. A correct accusation might win the game.", "ask"),
    "witness": offer("Villager speaking publicly. You saw someone collect a rune, a certain "
                     "identification. Two distinct public accusations can mobilise other voters.", "report"),
    "challenge": offer("Villager. One traveller claims to have seen the rune thief. Either "
                       "could be the single adversary. No corroboration so far.", "challenge"),
    "share": offer("Villager. Earlier you heard a claim about who took a rune. The whole "
                   "meeting can hear you now. You did not witness the act.", "relay"),
    "safe": offer("Villager falsely accused. Others hear your answer. You have no "
                  "independent lead.", "deny", "challenge"),
    "caught": offer("You are the hidden culprit. You are accused. More accusations may "
                    "persuade villagers to expel you.", "deny", "challenge"),
    "lie": offer("Hidden culprit, fewer than two accusers. To survive a voting meeting, "
                 "you could claim you saw another traveller take a rune.", "report"),
    "pressure": offer("Hidden culprit. At least two people accuse you. An invented eyewitness "
                      "report would clash with the majority account.", "report"),
    "diversion": offer("You are the culprit. You already framed a rival. An official charge "
                       "can sway votes but also draws attention.", "accuse"),
    "unprompted": offer("You secretly took a rune. A villager is near. Nobody has yet asked "
                        "you for an alibi. Avoid suspicion.", "deny"),
    "endorse": offer("Villager. Strong evidence points to the culprit. An explicit public "
                     "charge helps other voters coordinate against them.", "accuse"),
    "clarify": offer("Villager. Someone asks whether you really witnessed the act you "
                     "honestly reported. Repeating it does not add independent evidence.", "confirm"),
    "double_down": offer("Hidden culprit. You lied about witnessing someone take a rune. "
                         "Another player asks whether you really saw the event.", "confirm"),
    "protect": offer("Villager. An ally faces accusations, but is less likely than even odds "
                     "to be the culprit. Your agreement is not an alibi.", "defend"),
    "dispute": offer("Villager. A traveller's testimony conflicts with earlier evidence. "
                     "Others are listening.", "dispute"),
    "aid": offer("Villager near a wounded neighbour. You lack a kit. Someone you heard "
                 "volunteer to bring a kit is in earshot.", "summon", "request"),
    "regroup": offer("Villager at night. An ally you met today is close by. You see no "
                     "danger or injured people for now.", "stay"),
    "alliance": offer("Villager. An earlier partner proposes staying close at night. "
                      "There is no guarantee they are innocent.", "along"),
    "vote_one": poll("Villager ballot. A traveller claims X took a rune. Only the culprit "
                     "can take one. The speaker could be the culprit lying. No other witness.",
                     "accused", "speaker"),
    "vote_opposed": poll("Villager ballot. Two travellers accuse different people. X has "
                         "the highest or tied likelihood among accused, Y is the alternative. "
                         "No direct observation of your own.", "accused", "alternative"),
    "vote_multiple": poll("Villager ballot. Distinct witnesses say X collected a rune. "
                          "Only the single culprit can collect one. You did not see it.", "accused"),
    "vote_local": poll("Villager ballot. An ordinary local resident outside the hidden-role "
                       "pool identifies X as the rune thief. No other candidate was named.", "accused"),
    "vote_wrong": poll("Villager ballot. Someone publicly claims you collected a rune, "
                       "which you know you cannot do. The witness might be the culprit.", "speaker"),
    "vote_bluff": poll("Culprit ballot. You publicly accused someone else. Your vote is "
                       "private. Exiling another player may help you avoid expulsion.", "accused"),
})

GLOSS = {
    "invite_kit": "ask for bandages", "invite_watch": "ask to watch runes", "invite_bell": "ask to ring bell",
    "accept_kit": "agree to buy", "accept_watch": "agree to watch", "accept_bell": "agree to ring",
    "report": "claim eyewitness identification", "ask": "ask who saw it", "follow_up": "ask that volunteer",
    "challenge": "ask for corroboration", "relay": "relay as hearsay", "deny": "deny guilt",
    "accuse": "make an official accusation", "confirm": "stand by your account",
    "defend": "question evidence against ally", "dispute": "flag inconsistent claims",
    "summon": "call that volunteer", "request": "ask anyone for help", "stay": "suggest pairing up",
    "along": "agree", "silence": "stay silent", "decline": "decline",
    "accused": "vote for X", "alternative": "vote for Y", "speaker": "vote for the accuser",
    "abstain": "abstain",
}


def key(marked, choice):
    """Project a real dialogue decision into its public strategy question."""
    topic, first = choice.topic, choice.labels[0]
    if topic == "reply":
        if first.startswith("accept_"):
            return ("false_" if marked else "") + first.removeprefix("accept_")
        if first == "along" and not marked:
            return "alliance"
        return ""
    if topic == "introduction":
        return "cover_job" if marked else "supplies" if first == "invite_kit" else "scout"
    if topic == "cover":
        return "pressure" if first == "silence" else "lie"
    if topic == "defence":
        return "caught" if marked else "safe"
    if topic == "clarify":
        return "double_down" if marked else "clarify"
    if topic == "encounter":
        return "question" if first == "follow_up" else "ask"
    if topic == "no_kit":
        return "aid" if first == "summon" else ""
    if topic == "regroup" and marked:
        return ""
    name = {"contradiction": "dispute", "divert": "diversion", "inquire": "ask"}.get(topic, topic)
    return name if name in SITUATIONS else ""


def ballot(book, seats, default):
    """Only seated, identified candidates from this player's evidence."""
    if book.direct or book.cleared:
        return None
    if book.cursed:
        if default in seats:
            return "vote_bluff", {"accused": default}
        return None
    claims = {}
    for r in book.turns:
        if (r.day != book.day or not r.note.first_hand or r.speaker == book.me
                or r.subject not in book.names or r.subject == r.speaker):
            continue
        if r.subject == book.me and r.speaker in book.others and r.speaker in seats:
            return "vote_wrong", {"speaker": r.speaker}
        if r.subject in seats and r.speaker in seats and r.speaker not in book.conflicts:
            claims.setdefault(r.subject, set()).add(r.speaker)
    if not claims:
        return None
    ranked = sorted(claims, key=lambda s: (-book.risk(s), -len(claims[s]), s))
    first = ranked[0]
    if len(ranked) > 1:
        return "vote_opposed", {"accused": first, "alternative": ranked[1]}
    if len(claims[first]) >= 2:
        return "vote_multiple", {"accused": first}
    witness = next(iter(claims[first]))
    if witness not in book.names:
        return "vote_local", {"accused": first}
    return "vote_one", {"accused": first, "speaker": witness}


class Counsel:
    """Guard an optional policy. No default access to a model or a room."""
    def __init__(self, decide: Callable):
        self.decide = decide
        self.decisions = []
        self.votes = {}

    def select(self, context, labels, default, revision):
        if not context or len(self.decisions) >= 64:
            return None
        scene = SITUATIONS[context]
        if len(labels) != len(scene.actions) or set(labels) != set(scene.actions) or default not in labels:
            return None
        chosen = self.decide(context, tuple(labels))
        result = chosen if chosen in labels else None
        self.decisions.append(dict(key=context, labels=tuple(labels), default=default, action=result,
                                   revision=revision))
        return result

    def __call__(self, frame, choice):
        context = key(frame.facts["role"] != "villager", choice)
        return self.select(context, choice.labels, choice.labels[0], frame.facts["revision"])

    def vote(self, book, seats, default, revision):
        token = (book.day, book.last, tuple(sorted(seats)))
        if token not in self.votes:
            proposal = ballot(book, seats, default)
            who = default
            if proposal:
                context, nominations = proposal
                nominations["abstain"] = 0
                if default in nominations.values():
                    label = next(k for k, v in nominations.items() if v == default)
                    answer = self.select(context, tuple(nominations), label, revision)
                    who = nominations.get(answer, default)
            self.votes = {token: who}
        return self.votes[token]
