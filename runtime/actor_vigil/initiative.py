"""Situational speech choices. The proposal and the spoken words are separate."""
from __future__ import annotations

from dataclasses import dataclass
import math
import os

from actor_autonomy.inference import PENDING

from . import appeals, clarification, conversation, discussion, neighbours, pb, visits
from .actions import Utterance
from .audience import Audience
from .counsel import INVITES
from .duties import BEAST
from .handbook import VOICE_RANGE
from .dialogue import IDENTIFICATIONS, LANDMARKS, MILL, Proposal, SIGHT_CLAIM, Statement
from .play import distance


def landmark(v, point):
    points = {k: (getattr(v.work, k).x, getattr(v.work, k).y) for k in LANDMARKS
              if k != "mill" and v.work.HasField(k)}
    points["mill"] = MILL
    d, name = min((math.hypot(point.x - x, point.y - y), k) for k, (x, y) in points.items())
    return name if d <= 85 else ""


@dataclass(frozen=True, slots=True)
class Choice:
    topic: str
    trigger: int
    options: tuple[Proposal | None, ...]

    @property
    def labels(self):
        return tuple(p.statement.intent if p else "silence" for p in self.options)


def propose(intent, voice="council", *, subject=0, target=0, reply=0, place=""):
    return Proposal(Statement(intent, subject, place), voice, target, reply)


def missing_identity(book, now):
    sight = book.recent(now, "sight_beast", "sight_veiled", within=45.)
    return {"sight_beast": "unidentified", "sight_veiled": "veiled"}[sight.intent] if sight else "nothing"


def public_basis(floor, me, seated, question):
    """Explain the last public statement, using only earlier council words.

    No posterior, role, local report, private sight, vote or model output
    enters this function. Even a bluff can be reaffirmed as a public story.
    """
    own = next((r for r in reversed(floor) if r.speaker == me), None)
    if (not own or own.target or own.number >= question or me not in seated
            or own.subject == me or own.subject not in seated):
        return None
    if own.note.first_hand:
        return "confirm"
    if own.intent != "accuse":
        return None
    prior = [r for r in floor if r.number < own.number and not r.target]
    last = next((r for r in reversed(prior) if r.speaker == me and r.note.concern), None)
    if last and last.note.first_hand and last.subject == own.subject:
        return "confirm"
    accounts = [r for r in prior if r.speaker != me and r.note.first_hand]
    if any(r.speaker == own.subject and r.subject == me for r in accounts):
        return "basis_dispute"
    if any(r.subject == own.subject for r in accounts):
        return "basis_public"
    return "basis_guess"


def expected_audience(v, plan, others):
    """Ex ante first-order exposure estimate, never a delivery receipt."""
    if plan.voice == "aside":
        return [plan.target]
    if plan.voice == "council":
        return sorted({s.person_ref for s in v.council.seats} & set(others))
    return sorted(p.ref for p in v.nearby.people if p.ref in others and plan.voice in p.addressable)


class Initiative:
    """Choose at most once per opportunity. No provider waits in this loop."""
    def __init__(self, ledger, *, select=None, max_choices=48, audience=False,
                 clarify="passing", wording=None, early_cover=False, informal=False, late_visit=False,
                 follow_up=False):
        if clarify not in clarification.MODES:
            raise ValueError("Unknown clarification strategy")
        self.clarify, self.wording = clarify, wording
        self.book, self.select = ledger, select
        self.audience = Audience(ledger) if audience else None
        self.max_choices = max_choices
        self.handled = set()
        self.log = []
        self.last_try = -math.inf
        self.index = sorted(ledger.names).index(ledger.me)
        self.cover = 0
        self.encounter_group = ()
        self.encounter_since = 0.
        self.opening_day = None
        self.opening_since = 0.
        self.early_cover, self.informal = early_cover, informal
        self.follow_up = follow_up
        self.visit_end = visits.end(late_visit)
        self.chat = None
        if os.environ.get("VIGIL_COUNCIL_CHAT") == "1":
            from .council_chat import CouncilChat
            from .council_model import configured

            model = configured()
            if model:
                model.prepare()
            self.chat = CouncilChat(ledger, model)

    def _opportunities(self, frame, v, now):
        b, w = self.book, v.watch
        if (len(self.log) >= self.max_choices or frame.status != "playing"
                or w.out or w.changing or w.transformed or w.flight_remaining > 0
                or not w.HasField("earshot") or now - self.last_try < .45):
            return
        at_fire = v.phase == "discussion" and v.available(pb.ACTION_KIND_SPEAK)
        outside = v.phase in ("day", "night") and v.available(pb.ACTION_KIND_SAY)
        local_lines = sum(b.channels_used.values()) - b.channels_used["council"]
        if ((at_fire and b.channels_used["council"] < 8) or (outside and local_lines < 12)) and now - b.last_send >= 2.4:
            if answer := conversation.reply(b, v, now):
                yield Choice("addressed_reply", answer.reply, (answer,))
                return
            if at_fire and v.discussion_seconds >= 100:
                pending = {r.number for r in b.turns if r.day == b.day and r.mode == "council"
                           and r.intent in ("ask", "ask_where", "ask_basis", "ask_opinion", "challenge")
                           and r.subject == b.me and r.speaker in b.others and not r.target
                           and r.number not in b.replied and 0 <= now - r.when <= 8}
                if pending:
                    for choice in self.at_fire(v, now):
                        response = next((p for p in choice.options if p and p.reply in pending), None)
                        if response:
                            yield Choice("addressed_reply", response.reply, (response,))
                            return
        if at_fire:
            if b.channels_used["council"] >= 4 or now - b.last_send < 2.4:
                return
            paced = self.follow_up and v.discussion_seconds >= 55
            if paced and not discussion.ready(b, {s.person_ref for s in v.council.seats}, now,
                                              w.phase_seconds_left):
                return
            for choice in self.at_fire(v, now):
                if paced and choice.topic in ("basis", "opinion"):
                    question = next((r for r in reversed(b.turns)
                                     if r.number == choice.options[0].reply), None)
                    if question and now - question.when < 1.1 + .15 * (self.index % 3):
                        return
                # In a longer discussion leave room for a late accusation
                # or a question from a player still composing their point.
                if v.discussion_seconds >= 45:
                    response = (choice.topic in ("clarify", "defence", "alibi", "contradiction", "protect",
                                                 "answer", "opinion", "basis", "open_reply", "where")
                                or choice.topic == "witness" and choice.options[0].reply)
                    if not response and (now - b.last_send < 5 or
                                         b.channels_used["council"] >= 3 and w.phase_seconds_left > 12):
                        continue
                yield choice
            if (self.follow_up and b.channels_used["council"] <= 2 and now - b.last_send >= 5
                    and (b.day, "follow_up", 0) not in self.handled):
                length = v.discussion_seconds
                proposal = discussion.follow_up(b, {s.person_ref for s in v.council.seats}, now,
                                                length - w.phase_seconds_left, length)
                if proposal:
                    question, link = proposal
                    yield Choice("follow_up", 0, (Proposal(question, "council", reply=link), None))
        elif outside:
            if local_lines >= 9:
                return
            yield from self.outside(frame, v, now)

    def voice(self, frame, v, now):
        b, w = self.book, v.watch
        if (frame.status == "playing" and v.available(pb.ACTION_KIND_SPEAK)
                and now - self.last_try >= 1.5):
            from .hunting import council_line

            if text := council_line(v, b, now):
                self.last_try = now
                self.log.append({"day": b.day, "phase": v.phase, "topic": "hunt_agreement",
                                 "revision": w.stamp.revision, "status": "proposed",
                                 "voice": "council", "text": text})
                return {"voice": "council", "text": text}
        if self.chat:
            if v.phase == "discussion":
                if frame.status != "playing" or not v.available(pb.ACTION_KIND_SPEAK):
                    return None
                line = self.chat.turn(v, now)
                if line is not None:
                    self.chat.sent(line, now)
                    self.log.append({
                        "day": b.day, "phase": v.phase, "topic": "council_" + line.topic,
                        "revision": w.stamp.revision, "status": "proposed", "reply": line.reply,
                        "voice": "council", "text": line.text,
                        "discussion_ms": round(1000 * (v.discussion_seconds - w.phase_seconds_left)),
                    })
                    return {"voice": "council", "text": line.text}
                return None
            self.chat.close()
        if v.phase == "day" and self.opening_day != b.day:
            self.opening_day, self.opening_since = b.day, now
        # Keep the contact clock running through a cooldown, but not
        # across a departure, change of neighbours or phase transition.
        group = ()
        if v.phase == "day" and w.clock >= .53:
            group = tuple(sorted(p.ref for p in v.nearby.people
                                 if p.ref in b.others and "talk" in p.addressable and not p.wounded))
        if group != self.encounter_group:
            self.encounter_group, self.encounter_since = group, now
        for choice in self._opportunities(frame, v, now):
            key = (b.day, choice.topic, choice.trigger)
            if key in self.handled:
                continue
            offers = choice.labels
            label = self.select(frame, choice) if self.select and choice.topic != "addressed_reply" else None
            if label is PENDING:
                return
            self.handled.add(key)
            source = "policy" if label in offers else "rules"
            i = offers.index(label) if label in offers else 0
            plan = choice.options[i]
            self.last_try = now
            record = {"day": b.day, "phase": v.phase, "topic": choice.topic, "trigger": choice.trigger,
                      "options": offers, "choice": offers[i], "source": source, "revision": w.stamp.revision,
                      "status": "withheld", "subject": 0, "target": 0, "reply": 0, "voice": ""}
            if choice.topic == "covert":
                record["cover_tick"] = visits.tick(w.clock)
            if v.phase == "discussion":
                # Log the decision snapshot, before any wait for a receipt.
                duration = v.discussion_seconds
                record.update(duration_ms=round(1000 * duration),
                              discussion_ms=round(1000 * (duration - w.phase_seconds_left)))
            self.log.append(record)
            if plan is None:
                return
            note = plan.statement
            record.update(subject=note.subject, target=plan.target, reply=plan.reply, voice=plan.voice,
                          audience=expected_audience(v, plan, b.others))
            if plan.reply:
                b.replied.add(plan.reply)
            try:
                variation = self.index + b.day + b.sent[note.intent]
                informal = self.informal or choice.topic == "opinion"
                words = plan.speak(b.names, self.index, b.day, b.sent["alarm"], informal=informal)
                if note.intent == "accuse" and plan.voice == "council":
                    record["informal"] = informal
                if choice.topic in ("restate", "request_repeat"):
                    turn = next(t for t in reversed(b.turns) if t.number == plan.reply)
                    if choice.topic == "restate":
                        words["text"] = clarification.SIMPLE[note.intent][int(turn.english)]
                    else:
                        words = plan.render(b.names, int(turn.english))
                elif (self.wording and plan.target and plan.voice in clarification.DIRECT
                      and note.intent in clarification.SIMPLE):
                    alternate = self.wording(note.intent, variation)
                    if alternate:
                        words["text"] = alternate
                        Utterance(**words)
                        record["alternate"] = True
                b.remember(plan, words["text"], now, choice.topic == "restate")
            except ValueError:
                # A long or unsupported name must not become a different
                # accusation by truncation or substitution.
                record["status"] = "unrenderable"
                return
            record["status"] = "proposed"
            return words
        # Losing earshot for even one observed frame closes the encounter.
        # Reappearing in range must not revive the answer to the first one.
        discard = getattr(self.select, "discard", None)
        if callable(discard):
            discard()

    def outside(self, frame, v, now):
        b, x, w = self.book, frame.facts, v.watch
        nearby = {p.ref: p for p in v.nearby.people if p.ref in b.others and p.addressable}
        local = sorted((i for i in nearby if "talk" in nearby[i].addressable),
                       key=lambda i: distance(w.position, nearby[i].at))
        def voice_to(ref, preference):
            return next((mode for mode in preference if ref in nearby and mode in nearby[ref].addressable), "")
        def reply_mode(row):
            return voice_to(row.speaker, {
                "aside": ("aside",), "whisper": ("whisper", "aside"),
                "talk": ("talk", "whisper", "aside"), "call": ("talk", "whisper", "aside", "call"),
            }.get(row.mode, ()))
        def can_warn():
            return "call" in w.earshot.available and any("call" in p.addressable for p in nearby.values())
        def promised(mode, *intents):
            # An overheard commitment suggests whom to ask. The speaker
            # must still be addressable now and the claim can be false.
            return next((r for r in reversed(b.turns)
                         if r.day == b.day and r.intent in intents and r.speaker in nearby
                         and mode in nearby[r.speaker].addressable and b.trust(r.speaker) >= .45
                         and r.speaker not in b.direct), None)
        if w.wounded and not b.cursed and can_warn():
            yield Choice("wounded", int(x.get("injury", 1)), (propose("alarm", "call",
                         place=landmark(v, w.position)), None))
            return
        if not nearby:
            return
        if x.get("exchange") or (x.get("exchange_wait") and x.get("exchange_line") != "lay"):
            return
        if note := x.get("exchange_line"):
            peer = x["exchange_ref"]
            proposal = propose(note, x["exchange_voice"], target=peer, reply=x["exchange_reply"])
            yield Choice("pass_kit" if note == "lay" else note, x["exchange_reply"], (proposal, None))
            return
        if not b.cursed:
            if x["danger"] and can_warn() and not b.sent["danger"]:
                yield Choice("warning", 0, (propose("danger", "call",
                             place=landmark(v, v.person(BEAST).at)), None))
            if (x["patient"] and not x["item.bandage"] and can_warn()
                    and not b.sent["request"] and not b.sent["summon"]):
                place = landmark(v, v.person(x["patient"]).at)
                helper = promised("call", "accept_kit", "ready")
                ask = propose("request", "call", place=place)
                if helper and not nearby[helper.speaker].wounded:
                    specific = propose("summon", "call", place=place, target=helper.speaker, reply=helper.number)
                    yield Choice("no_kit", 0, (specific, ask, None))
                else:
                    yield Choice("no_kit", 0, (ask, None))
            if b.direct and next(iter(b.direct)) in b.names and not any(b.sent[k] for k in IDENTIFICATIONS):
                ref, kind = next(iter(b.direct.items()))
                intent = SIGHT_CLAIM[kind]
                candidates = [i for i in local if i != ref and not nearby[i].wounded and b.trust(i) >= .45
                              and (self.audience or not b.exposed(i, Statement(intent, ref)))]
                question = next((r for r in reversed(b.turns)
                                 if r.day == b.day and r.speaker in candidates and r.target in (0, b.me)
                                 and r.subject in (0, b.me)
                                 and r.mode != "council" and r.intent in ("ask", "follow_up")
                                 and r.number not in b.replied and now - r.when <= 6), None)
                # The witness can still see the person taking the rune.
                # Make the alarm audible even if the only close person
                # is the culprit. Do not promote a private conversation,
                # a retelling or an old recollection to a public alarm.
                if (not self.audience and not question and kind == "sight_rune"
                        and ref in nearby and not x["danger"] and not x["patient"]
                        and not x["heard_request"] and not x["heard_danger"]):
                    sight = b.recent(now, "sight_rune", within=5.)
                    if sight and sight.subject == ref and sight.mode == kind and now >= sight.when:
                        # Give another witness a chance to call first. A
                        # public alarm does not replace our own testimony
                        # at the next council or confirm anyone else's story.
                        if (now - sight.when < .55 + .26 * (self.index % 4)
                                or any(r.number > sight.number and r.mode in ("call", "talk")
                                       and r.intent == "report" and r.subject == ref for r in b.turns)):
                            return
                        others = set(nearby) - {ref}
                        close = others and others <= set(local) and "talk" in w.earshot.available
                        voice = "talk" if close else "call" if can_warn() else ""
                        if voice:
                            alarm = propose("report", voice, subject=ref)
                            yield Choice("rune_alarm", sight.number, (alarm, None))
                            return
                recipient, mode = 0, ""
                if candidates:
                    recipient = question.speaker if question else candidates[0]
                    mode = reply_mode(question) if question else voice_to(recipient, ("aside", "whisper", "talk"))
                    if self.audience:
                        plan = self.audience.delivery(
                            nearby, candidates, ref, requested=recipient if question else 0,
                            modes=(mode,) if question else ("aside", "whisper", "talk"), danger=x["danger"])
                        recipient, mode = (plan.listener, plan.mode) if plan else (0, "")
                if mode:
                    report = propose(intent, mode, subject=ref, target=recipient,
                                     reply=question.number if question else 0)
                    options = (report, propose("ask", mode, target=recipient), None) if (
                        intent == "report" and not question) else (report, None)
                    yield Choice("testimony", ref, options)
        if x.get("at_meeting") and b.volunteered:
            agreement = b.volunteered
            peer = agreement.target
            if (peer in nearby and not nearby[peer].wounded and agreement.mode in nearby[peer].addressable
                    and agreement.mode in w.earshot.available and now - b.last_send >= 2.):
                line = propose("arrived", agreement.mode, target=peer, place=agreement.note.place)
                yield Choice("arrival", agreement.number, (line, None))
        offer = neighbours.opportunity(b, nearby, now)
        if offer:
            response = neighbours.response(b, v, x, offer, now)
            if response == "decline" and not neighbours.may_decline(b, v, offer, now):
                response = None
            if response and neighbours.may_repeat(b, response, offer):
                place = (offer.note.place if response == "accept_meet" else
                         b.stop.place if response == "last_stop" else "")
                line = propose(response, offer.mode, target=offer.speaker, reply=offer.number, place=place)
                options = [line, None]
                if ((response.startswith("accept_") or response == "along")
                        and neighbours.may_decline(b, v, offer, now)):
                    options.insert(1, propose("decline", offer.mode, target=offer.speaker, reply=offer.number))
                yield Choice("street_reply", offer.number, tuple(options))
                return
            if neighbours.willing_to_chat(v, offer) and not neighbours.reply_turn(b, v, offer, now):
                return
        # Never widen an aside or whisper in order to answer it.
        for r in reversed(b.turns):
            if (r.day != b.day or r.speaker not in nearby or r.mode == "council"
                    or r.number in b.replied or now - r.when > 6):
                continue
            response = None
            if (r.note.request and x["item.bandage"] and not b.cursed and x["heard_id"] == r.number
                    and (x["patient"] or x["call_x"] or x["call_y"])):
                response = "respond"
            elif r.intent in ("invite_kit", "invite_watch", "invite_bell") and r.target == b.me:
                response = neighbours.offer_response(b, v, x, r)
            elif (r.intent == "stay" and r.target == b.me and neighbours.willing(b, r.speaker, v.phase, travel=True)
                  and neighbours.in_company(v) and (not b.cursed or x["clock"] < .54)
                  and b.offers.get((r.speaker, b.me)) == ("stay", r.when)
                  and not x["danger"] and not x["patient"]
                  and (not b.assignment or v.phase == "night")):
                response = "along"
            elif (r.intent in ("ask", "follow_up") and not b.direct
                  and r.target in (0, b.me) and r.subject in (0, b.me) and b.me in (r.target, r.subject)):
                response = missing_identity(b, now)
            elif r.note.concern and r.subject == b.me and not b.sent["deny"]:
                response = "deny"
            elif r.note.concern and r.subject in b.cleared and not b.cursed:
                response = "alibi"
            elif (r.note.first_hand and r.subject in b.names and not b.sent["challenge"]
                  and not b.direct and r.target != b.me):
                # A bystander can challenge an overheard account.
                response = "challenge"
            if not response or not neighbours.may_repeat(b, response, r):
                continue
            mode = reply_mode(r)
            if not mode:
                continue
            answer = propose(response, mode, target=r.speaker, reply=r.number,
                             subject=r.subject if response == "alibi" else 0)
            choices = [answer, None]
            if response.startswith("accept_"):
                choices.insert(1, propose("decline", mode, target=r.speaker, reply=r.number))
            yield Choice("reply", r.number, tuple(choices))
            return
        if (x.get("up_after", -1) >= 0 and not b.cursed and not x["danger"] and not x["patient"]
                and w.can_move and not w.bleeding):
            helper = appeals.response(b, x["up_after"], now)
            if helper and (mode := reply_mode(helper)):
                reply = propose("relieved", mode, target=helper.speaker, reply=helper.number)
                yield Choice("relief", x["injury"], (reply, None))
        if completed := neighbours.completion(b, v, x, nearby, now):
            result, echo = completed
            line = propose(result, echo.mode, target=echo.target)
            yield Choice("errand_done", echo.number, (line, None))
        if (x.get("aid_policy") == "pledges" and x["patients"] == 1 and x["patient"]
                and any(not (nearby[i].wounded or nearby[i].bleeding or nearby[i].restrained) for i in local)
                and not x.get("assisting") and not x["danger"] and not x["heard_request"]
                and not b.sent["attend"] and not b.sent["respond"] and not x["local_aid"]
                and x["patient_range"] <= VOICE_RANGE["talk"]):
            yield Choice("volunteer", x["patient"], (propose("attend", "talk"), None))
        if self.clarify != "off" and not x["danger"] and not x["patient"] and not w.wounded:
            for r in reversed(b.turns):
                alternative = clarification.proposal(b, r, nearby, now)
                if alternative:
                    topic, intent, mode = alternative
                    response = propose(intent, mode, target=r.speaker, reply=r.number)
                    yield Choice(topic, r.number, (response, None))
                    return
        if not local or now - b.last_send < 4:
            return
        # Form pairs from the public directory. No simultaneous address
        # stampede. A passing traveller can still find someone after spawn.
        if v.phase == "day" and w.clock < .49 and not sum(b.sent.values()):
            ids = sorted(b.names)
            if self.index % 2 == 0 and self.index + 1 < len(ids):
                peer = ids[self.index + 1]
                if (peer in local and not (self.audience and peer in self.audience.near_collection)
                        and not neighbours.engaged(b, peer, now, since=self.opening_since,
                                                   pair=self.index // 2 if len(local) >= 4 else None)):
                    preference = ("aside", "whisper", "talk") if self.index == 0 else ("whisper", "talk")
                    mode = voice_to(peer, preference)
                    # Use the same invitation order for both allegiances.
                    # With four seats, prioritise the two duties that
                    # would otherwise send several travellers to one place.
                    jobs = ("watch", "bell", "kit") if x.get("divide_work") else ("kit", "watch", "bell")
                    job = jobs[self.index // 2 % 3]
                    jobs = sorted(INVITES, key=lambda k: k != "invite_" + job)
                    choices = tuple(propose(intent, mode, target=peer) for intent in jobs)
                    yield Choice("introduction", 0, (*choices, None))
                    return
        if (self.audience and b.cursed and w.runes and not b.declared and not self.cover
                and v.phase == "day" and .33 <= w.clock < self.visit_end and not b.accusers(b.me)
                and (b.day, "covert", 0) not in self.handled):
            story = self.audience.private_bluff(nearby, local)
            if story:
                message = propose("report", story.mode, target=story.listener, subject=story.subject)
                yield Choice("covert", 0, (message, None))
        if b.cursed and w.runes and not b.sent["deny"]:
            # An unprompted denial can advertise how much I know.
            yield Choice("unprompted", 0, (None, propose("deny", "talk", target=local[0])))
            return
        if (not b.cursed and x.get("recent_recovery") and not x["patient"] and not b.sent["healed"]
                and not b.recent(now, "healed", "relieved", within=4., others=False)):
            yield Choice("recovered", 0, (propose("healed", "talk"), None))
        if (v.phase == "night" and not x["danger"] and not x["patient"]
                and not b.sent["stay"] and not b.sent["along"]):
            # Choose just one initiator in each pair. Both sides have
            # the same public references even if their clocks differ.
            ally = next((s for s in local if b.me < s and s in b.allies and s not in b.parted
                         and b.risk(s) < .45 and b.trust(s) >= .45), 0)
            if ally:
                yield Choice("regroup", ally, (propose("stay", "talk", target=ally), None))
        if (v.phase == "day" and w.clock >= .53 and not b.sent["ask"] and not b.sent["follow_up"]
                and not b.direct and not b.cursed and not x["danger"] and not x["patient"]
                and not x["heard_request"] and not x["heard_danger"] and not w.wounded
                and self.encounter_group and not v.nearby.partial
                and neighbours.can_ask(b, self.encounter_group, self.encounter_since, now)):
            scout = promised("talk", "accept_watch")
            ask = propose("ask", "talk", target=next(i for i in local if i in self.encounter_group))
            if scout and scout.speaker in self.encounter_group and (mode := reply_mode(scout)):
                follow = propose("follow_up", mode, target=scout.speaker, reply=scout.number)
                yield Choice("encounter", 0, (follow, ask, None))
            else:
                yield Choice("encounter", 0, (ask, None))

    def at_fire(self, v, now):
        b = self.book
        left = v.watch.phase_seconds_left
        seated = {s.person_ref for s in v.council.seats}
        length = v.discussion_seconds
        elapsed = length - left
        extended = length >= 45
        # Once a traveller has spoken, the public reply order replaces
        # the opening stagger. Stacking the two clocks can bunch replies.
        answered = self.follow_up and length >= 55 and any(
            r.day == b.day and r.mode == "council" and r.speaker in b.names and not r.target for r in b.turns)
        opening_delay = 3. + self.index * 1.35 if length >= 100 else .5 + (.85 if extended else .42) * self.index
        if not answered and elapsed < opening_delay:
            return
        opening = 15 if extended else 6
        def spoken_against(who):
            return [r for r in b.turns if r.day == b.day and r.mode != "aside" and r.speaker != b.me
                    and r.subject == who and r.note.concern]
        against_me = spoken_against(b.me)
        pressed = {r.speaker for r in against_me}
        public = {r.intent for r in b.turns if r.day == b.day and r.mode == "council" and r.speaker == b.me}
        def line(intent, ref=0, reply=0):
            return propose(intent, subject=ref, reply=reply)
        floor = [r for r in b.turns if r.day == b.day and r.mode == "council"]
        invitation = discussion.latest(b, floor, seated, now)
        latest = next((r for r in reversed(floor) if r.note.first_hand), None)
        check = next((r for r in reversed(floor) if r.intent == "challenge" and r.subject in (0, b.me)
                      and (not r.subject or now - r.when <= 8 and r.speaker in seated and not r.target)), None)
        if check and check.subject:
            # A vocative can return the floor to an earlier witness. Only
            # stand by a public first-hand claim, never a subsequent rumour.
            latest = next((r for r in reversed(floor) if r.speaker == b.me and r.note.concern), None)
            if latest is None:
                latest = next((r for r in reversed(b.public_accounts)
                               if r.day == b.day and r.speaker == b.me and r.note.first_hand), None)
        if (check and latest and latest.note.first_hand and latest.speaker == b.me and latest.number < check.number
                and check.speaker != b.me and "confirm" not in public):
            yield Choice("clarify", 0, (line("confirm", reply=check.number), None))
        if pressed and "deny" not in public:
            claim = against_me[-1].number
            yield Choice("defence", 0, (line("deny", reply=claim), line("challenge", reply=claim), None))
        def addressed(intent):
            return next((r.number for r in reversed(floor) if r.intent == intent and r.subject == b.me
                         and r.speaker in seated and r.speaker != b.me and not r.target
                         and r.number not in b.replied and 0 <= now - r.when <= 8), 0)

        question = addressed("ask_basis")
        if question and not public.intersection({"basis_guess", "basis_public", "basis_dispute", "confirm"}):
            if basis := public_basis(floor, b.me, seated, question):
                yield Choice("basis", 0, (line(basis, reply=question), None))
        question = addressed("ask_opinion")
        if question and not public.intersection({"accuse", "caution"}):
            # Asking about suspicion cannot force disclosure of a private
            # message. A bluff may only reuse this speaker's public story.
            if b.cursed:
                candidate = next((r.subject for r in floor if r.speaker == b.me and r.note.first_hand), 0)
            else:
                candidate = b.council_suspect()
                if candidate not in b.direct and not any(
                        r.subject == candidate and r.note.first_hand for r in floor):
                    candidate = 0
            nameable = candidate in seated and candidate in b.others and candidate not in b.cleared
            opinion = line("accuse", candidate, question) if nameable else line("caution", reply=question)
            yield Choice("opinion", 0, (opinion, None))
        question = addressed("ask_where")
        if question and not public.intersection({"last_stop", "no_stop"}):
            note = Statement("last_stop", place=b.stop.place) if b.stop.place else Statement("no_stop")
            yield Choice("where", 0, (Proposal(note, "council", reply=question), None))
        if invitation and not b.direct:
            # Reserve a pause for the next speaker, even before our own turn.
            # A simultaneous defence or a personal question takes precedence.
            answer = discussion.answer(b, floor, seated, invitation, now)
            if answer:
                yield Choice("open_reply", invitation.number,
                             (Proposal(answer, "council", reply=invitation.number), None))
            return
        if b.cursed:
            others = [i for i in b.others if i in seated]
            if not others:
                return
            # Never silently change a story to match the latest audience.
            if not self.cover:
                self.cover = b.declared or (self.audience.best_cover(others, pressed) if self.audience
                        else min(others, key=lambda p: (p in b.allies, p not in pressed, p)))
            if self.cover not in others:
                return
            # Change only when the bluff becomes eligible. Both policies
            # keep the ordinary stagger, defence, audience and silence rules.
            if "report" not in public and (self.early_cover or elapsed > opening):
                lie = line("report", self.cover)
                # More than one independent witness against me makes a
                # confident counter-accusation a poor bluff.
                choices = (None, lie) if len(pressed) >= 2 else (lie, None)
                yield Choice("cover", 0, choices)
            if "report" in public and "accuse" not in public and left < (20 if extended else 11):
                yield Choice("divert", 0, (line("accuse", self.cover), None))
            return
        question = addressed("ask")
        if b.direct:
            who, how = next(iter(b.direct.items()))
            if who in seated and who in b.names and not public.intersection(IDENTIFICATIONS):
                yield Choice("witness", 0, (line(SIGHT_CLAIM[how], who, question), None))
        elif question and not public.intersection({"nothing", "unidentified", "veiled"} | IDENTIFICATIONS):
            yield Choice("answer", 0, (line(missing_identity(b, now), reply=question), None))
        if "alibi" not in public:
            for who in sorted(b.cleared & seated):
                charges = spoken_against(who)
                if charges:
                    yield Choice("alibi", who, (line("alibi", who, charges[-1].number), None))
                    break
        suspect = b.council_suspect()
        if suspect in seated and suspect in b.names and "accuse" not in public:
            basis = next((r.number for r in reversed(b.turns)
                          if r.mode != "aside" and r.subject == suspect
                          and (r.note.first_hand or r.mode.startswith("sight_"))), 0)
            yield Choice("endorse", suspect, (line("accuse", suspect, basis), None))
        for speaker in sorted(b.council_conflicts()):
            if (speaker not in b.others or speaker not in seated
                    or b.sent["dispute"] or b.sent["object"]):
                continue
            # Falsely accusing me, or disagreeing with my own evidence,
            # is not a change of story. Never disclose an aside here.
            claims = [r for r in b.turns if r.speaker == speaker and r.mode != "aside"
                      and (r.note.first_hand or r.intent in ("deny", "alibi"))]
            if claims:
                changed = speaker in b.changed_claim and len({r.subject for r in claims if r.note.first_hand}) > 1
                intent = "dispute" if changed else "object"
                yield Choice("contradiction", speaker, (line(intent, speaker, claims[-1].number), None))
        for ally in sorted(b.allies):
            if (spoken_against(ally) and b.risk(ally) < .5 and ally != suspect and ally in seated
                    and not b.defended(ally) and "defend" not in public):
                yield Choice("protect", ally, (line("defend", ally), None))
        if suspect:
            return
        inquiry = next((r for r in reversed(b.turns) if r.day == b.day and r.note.first_hand
                        and r.subject != b.me and r.subject not in b.cleared and r.speaker != b.me), None)
        if inquiry and "challenge" not in public and left >= 6:
            if inquiry.mode == "council" and (not check or check.number < inquiry.number):
                yield Choice("challenge", 0, (line("challenge", reply=inquiry.number), None))
            elif inquiry.subject in seated and inquiry.mode in ("talk", "whisper", "call"):
                yield Choice("share", 0, (line("relay", inquiry.subject, inquiry.number), None))
        if public:
            return
        if elapsed < opening and not any(r.day == b.day and r.mode == "council"
                                   and r.intent in ("ask", "report", "change") for r in b.turns):
            yield Choice("inquire", 0, (line("ask"), None))
        # Stagger offers by the public seat order. Other speakers cancel
        # their own offer once the first accepted announcement is audible.
        if 9 < left < 14 - .56 * self.index and v.total("Bandage") and not any(
                r.mode == "council" and r.day == b.day and r.intent == "ready" for r in b.turns):
            yield Choice("available", 0, (line("ready"), None))
        if 1 < left < 5 and b.contested and self.index % 2 == 1:
            yield Choice("doubt", 0, (line("caution"), None))
