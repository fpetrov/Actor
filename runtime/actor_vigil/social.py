"""A participant in Vigil. All input is available to this one player."""
from __future__ import annotations

import asyncio
from dataclasses import replace
import math
import time

from actor_autonomy import Check
from actor_autonomy.director import Agenda, Director
from actor_runtime.skills import SkillRegistry, skill_lanes

from . import (WATCH, appeals, clarification, companion, duties, hunting, inquiry, jobs, keeper,
               neighbours, pb, sharing, triage, visits, warnings)
from .duties import action, approach, interact, objective
from .handbook import handbook
from .initiative import Initiative
from .partners import Partners
from .play import distance, identified
from .requests import READINGS
from .social_memory import Ledger

WORK = tuple(name for name in jobs.MODELS if name != "vigil.say")
CONDUCT = ("standard", "audience", "partners", "combined", "early", "sharing", "monitor", "attentive",
           "equipped", "standby", "companion", *inquiry.MODES, *triage.MODES, *warnings.DELAYS, *visits.MODES)


class Perspective(keeper.Outlook):
    def __init__(self, *, memory="evidence", select=None, clock=time.monotonic, sightings=(), conduct="standard",
                 reading="requests", clarify="passing", wording=None, informal=False, follow_up=False):
        super().__init__(clock=clock)
        if clarify not in clarification.MODES:
            raise ValueError("Unknown clarification strategy")
        self.clarify, self.wording, self.informal = clarify, wording, informal
        self.follow_up = follow_up
        if reading not in READINGS:
            raise ValueError("Unknown listening mode")
        self.reading = reading
        if conduct not in CONDUCT:
            raise ValueError("Unknown social conduct")
        self.conduct = conduct
        self.warning = warnings.Warning(conduct) if conduct in warnings.DELAYS else None
        self.partners = Partners(conduct) if conduct in ("partners", "combined", "equipped", "standby") else None
        self.inquiry = inquiry.Inquiry(conduct) if conduct in inquiry.MODES else None
        self.care = triage.Care(conduct) if conduct in triage.MODES else None
        self.exchanges = sharing.Exchange() if conduct == "sharing" else None
        self.memory, self.select = memory, select
        self.sightings = tuple(sightings)
        self.started = None
        self._follow_until = 0.
        self._cover_until = 0.
        self._altar_until = 0.
        self._accepted = 0
        self._orders_before = 0
        self.meeting = neighbours.Rendezvous()
        self.conversation = neighbours.Conversation()
        self.eliminated = None
        self.book = self.initiative = self.view = None
        self.frame = None
        self.incident = 0
        self._hurt = False
        self._hurt_after = 0
        self._up = None
        self._seen = {}
        self._recovery = None
        self._last_social = None
        self.councils = {}

    def __call__(self, session):
        # The route observer, planner and speech lane all see the same
        # immutable frame. Re-use only within the same live observation.
        w = session.world.latest_entry(pb.WatchObservation, capability_id=WATCH)
        if (w and self.frame is not None and self.frame.owner == session.world.self_actor_id
                and w.sequence == self.last and self.view.watch is w.payload
                and not session.closed.is_set() and time.monotonic() - w.received_at < 1):
            self.frame = self._expire(self.frame)
            return self.frame
        return self.observe(*jobs.read_view(session))

    def observe(self, frame, view):
        cached = frame.sequence == self.last
        value = super().observe(frame, view)
        self.view = view
        if cached:
            value = self._expire(value)
        self.frame = replace(value, legal=tuple(n for n in value.legal if n != "vigil.say"))
        return self.frame

    def _waiting(self, v, now):
        # At spawn movement and voice wake on the same observation.
        # Let a question leave the queue before walking out of earshot.
        w = v.watch
        first = (w.stamp.day == 1 and w.clock < .305 and now - self.started < .4
                 and self.initiative.index % 2 == 0 and not sum(self.book.sent.values())
                 and "talk" in w.earshot.channels and any(p.addressable for p in v.nearby.people))
        return (self.conversation.listening(now) or neighbours.waiting(self.book, v, now)
                or self.clarify == "pause" and (first or clarification.waiting(self.book, v, now)))

    def _expire(self, frame):
        # A monitor can time out before the next network observation. Release
        # the wait without replaying a receipt or sampling the same frame twice.
        x = frame.facts
        if not self.warning and not any(x.get(k) for k in (
                "awaiting_reply", "companion_receipt", "meeting", "cover_receipt", "at_altar")):
            return frame
        now = self.clock()
        changes = {}
        if self.warning and (hold := self.warning.blocked(now)) != x.get("warning_hold", False):
            changes["warning_hold"] = hold
        if x.get("awaiting_reply") and not self._waiting(self.view, now):
            changes["awaiting_reply"] = False
        if x.get("companion_receipt") and now >= self._follow_until:
            changes.update(companion_receipt=0, escort=0, together=False)
        if x.get("meeting") and now >= self.meeting.until:
            changes.update(meeting=0, at_meeting=False)
        if x.get("cover_receipt") and now >= self._cover_until:
            changes.update(cover_receipt=0, assignment="")
        if x.get("at_altar") and now >= self._altar_until:
            changes.update(at_altar=False, guard_s=0., assignment="")
        if changes:
            self._features.update(changes)
            return replace(frame, facts={**x, **changes})
        return frame

    def update(self, frame, v):
        start = time.perf_counter_ns()
        recovered = self.profile["recoveries_seen"]
        extra = super().update(frame, v)
        w, now, x = v.watch, self.clock(), frame.facts
        if v.at_council:
            first, own = self.councils.setdefault(x["day"], (x["revision"], v.called_by_self))
            if own != v.called_by_self or x["revision"] < first:
                raise ValueError("Conflicting observations of the same council")
        if self.started is None:
            self.started = now
        if w.out and self.eliminated is None:
            self.eliminated = now
        previous = self.book.last if self.book and self.book.day == w.stamp.day else 0
        self.profile["survival_s"] = (now if self.eliminated is None else self.eliminated) - self.started
        if w.HasField("earshot"):
            if self.book is None:
                self.book = Ledger(w, frame.episode, memory=self.memory, sightings=self.sightings, reading=self.reading)
                self.initiative = Initiative(self.book, select=self.select,
                    clarify=self.clarify, wording=self.wording, follow_up=self.follow_up,
                    early_cover=self.conduct == "early", informal=self.informal,
                    audience=self.conduct in ("audience", "combined", *visits.MODES),
                    late_visit=self.conduct in visits.LATE)
            self.book.observe(v, now)
            if self.initiative.audience:
                self.initiative.audience.watch(v)
        if w.wounded and not self._hurt:
            self.incident += 1
            self._hurt_after, self._up = previous, None
        if self._hurt and not w.wounded and not w.out:
            self._up = (w.stamp.day, now)
        self._hurt = w.wounded
        if self.profile["recoveries_seen"] > recovered:
            self._recovery = (now, w.stamp.day, w.position.x, w.position.y)
        recent = self._recovery
        close = (recent is not None and now - recent[0] <= 6 and w.stamp.day == recent[1]
                 and math.hypot(x["x"] - recent[2], x["y"] - recent[3]) <= 90)
        for p in v.nearby.people:
            if not identified(p.ref):
                continue
            if p.wounded:
                self._seen[p.ref] = (now, p.at.x, p.at.y)
            else:
                if (self._seen.pop(p.ref, None) and not p.bleeding and previous
                        and self.book and p.ref in self.book.others):
                    # This observer saw the same person down and then up.
                    # Keep any newer cries from the current snapshot alive.
                    self.book.recovered[p.ref] = previous
        unseen = [(math.hypot(px - x["x"], py - x["y"]), ref, px, py)
                  for ref, (t, px, py) in self._seen.items() if 0 < now - t <= 22 and not v.person(ref)]
        back = min(unseen, default=(0., 0, 0., 0.))
        up = self._up and self._up[0] == w.stamp.day and now - self._up[1] <= 6
        extra.update(injury=self.incident, recoveries_seen=self.profile["recoveries_seen"], recent_recovery=close,
                     up_after=self._hurt_after if up and not w.bleeding else -1,
                     return_x=back[2], return_y=back[3], return_id=back[1] if back[0] > 45 else 0)
        extra.update(self._social_features(v, now))
        if self.book and v.phase == "night" and x.get("hunt_weapon"):
            _, pairs = hunting.agreements(self.book)
            extra["hunt_agreement"] = pairs.get(self.book.me, 0)
        if self.meeting.observe(self.book, v, x, extra, now) and w.route_remaining and v.phase == "day":
            self.review += 1
        volunteered = self.book and self.book.volunteered
        if volunteered:
            if volunteered.number > self._accepted:
                self._accepted = volunteered.number
                self._orders_before = x["orders"]
                self._altar_until = 0.
                # Only our accepted reply can interrupt an older journey.
                # A request, a provider suggestion or a failed delivery cannot.
                if (v.phase in ("day", "night") and w.route_remaining and not x["bench"]
                        and not x["danger"] and not x["patient"] and not extra["heard_request"]
                        and self.book.assignment in ("stay", "kit", "order", "watch")):
                    self.review += 1
            job = self.book.assignment
            completed = ((job == "kit" and x["item.bandage"])
                         or (job == "order" and x["orders"] > self._orders_before))
            cover = self.book.cursed and job in ("kit", "order")
            if cover:
                self._cover_until = volunteered.when + neighbours.ERRAND_SECONDS
            # A volunteer needs time to notice a collection after arrival.
            # Start once per acceptance. Do not renew on another frame.
            release_watch = False
            if job == "watch" and not self.book.cursed:
                release_watch = (v.phase != "day" or x["clock"] >= .48 or self.book.direct
                                 or x["wounded"] or x["out"] or x["danger"] or x["bleeding"]
                                 or x["patient"] or extra["heard_danger"] or extra["heard_request"]
                                 or v.nearby.partial or not 0 <= x["near.rune"] <= 460)
                if not release_watch and not self._altar_until and x["near.rune"] <= 50:
                    self._altar_until = now + (Partners if self.partners else neighbours).LOOKOUT_SECONDS
                if self._altar_until:
                    release_watch = release_watch or x["near.rune"] > 50 or now >= self._altar_until
                    if not release_watch:
                        extra["at_altar"] = True
                        extra["guard_s"] = self._altar_until - now
            done = ((job == "meet" and not extra.get("meeting"))
                    or release_watch or completed or (cover and (now >= self._cover_until or not neighbours.in_company(v)))
                    or (job == "watch" and (x["clock"] >= .48 or self.book.direct))
                    or (job == "stay" and (now - volunteered.when >= companion.WINDOW
                                          or not neighbours.in_company(v)))
                    or (job != "stay" and v.phase != "day"))
            if (cover and not done and not (x["danger"] or x["patient"] or x["can.transform"]
                    or extra["heard_request"] or extra["heard_danger"] or extra["return_id"])):
                extra["cover_receipt"] = volunteered.number
            elif (cover and not completed and self._features.get("cover_receipt") == volunteered.number
                  and w.route_remaining and not x["bench"] and v.phase == "day"):
                # Revoke the route also on the foreground ObjectiveRunner,
                # which can be midway through a multi-step shopping trip.
                self.review += 1
            if done:
                if v.phase == "day" and completed:
                    self.book.finished = volunteered, now
                if job in ("stay", "meet"):
                    self.book.parted.add(volunteered.target)
                    self.book.companion = 0
                self.book.assignment = extra["assignment"] = ""
                self.book.volunteered = None
                self.book.volunteers.pop(self.book.me, None)
                self.book.sponsors.pop(self.book.me, None)
                extra["escort"] = 0
        if self.conduct == "companion" or self.book and self.book.assignment == "stay":
            # The volunteer follows just one agreed partner, never an
            # arbitrary ally from an earlier conversation.
            extra.update(escort=0, companion_receipt=0, together=False)
            if agreement := companion.commitment(v, self.book, extra, now):
                receipt, ref, gap, self._follow_until = agreement
                extra.update(escort=ref, companion_receipt=receipt, together=gap <= companion.CLOSE)
        free = (self.book and v.phase in ("day", "night") and not w.out and not w.wounded
                and not x["patient"] and not x["danger"] and not extra["heard_request"]
                and not extra["heard_danger"] and not w.bleeding and not x["bench"] and not x["busy"]
                and not x["changing"] and x["can_move"] and w.HasField("earshot"))
        chat = free and not (extra["return_id"] or extra["escort"] or w.transformed or w.flight_remaining)
        if self.conversation.observe(self.book, v, now, chat) and w.route_remaining:
            self.review += 1
        if free:
            extra["awaiting_reply"] = self._waiting(v, now)
        if self.inquiry:
            extra.update(self.inquiry.fields(v, self.book, x, extra))
            self.profile["quotes"] = self.inquiry.queries
        elif x["item.mirrorcharm"] and self.book and v.phase == "day":
            extra.update(inquiry.inspect(v, self.book))
        if self.partners:
            extra["divide_work"] = True
            extra.update(self.partners.fields(v, self.book, x, extra, now))
        if self.care:
            extra.update(self.care.fields(v, self.book, x, extra, self.wounds, now))
        if self.conduct in ("monitor", "attentive") and x["role"] == "villager":
            extra.update(monitor_aid=True, review_approach=self.conduct == "attentive")
        if self.exchanges:
            prior_ticket = self.exchanges.ticket
            extra.update(self.exchanges.fields(v, self.book, x, extra, now))
            # A verified promise can preempt a trip already in progress.
            # A nearby request or an undelivered reply cannot.
            if extra.get("exchange") == "give" and w.route_remaining and self.exchanges.ticket != prior_ticket:
                self.review += 1
        if self.warning:
            extra["warning_hold"] = self.warning.observe(self.book, previous, x, extra, now)
        if self.conduct in visits.WALK and x["role"] != "villager":
            extra.update(visits.fields(v, self.initiative, self.conduct in visits.LATE))
        if self._last_social:
            last, conditions = self._last_social
            for key in conditions:
                self.profile[key] += min(.5, max(0., now - last))
        observed = {"exchange_wait_s": extra.get("exchange_wait"),
                    "covering_post_s": extra.get("guard_s"),
                    "helper_visible_s": extra.get("other_helpers"),
                    "helper_heard_s": extra.get("spoken_helper"),
                    "backup_s": extra.get("assisting"),
                    "bell_delegated_s": extra.get("delegated") and x["clock"] >= .56,
                    "backup_due_s": extra.get("bell_backup"),
                    "contact_avoidance_s": extra.get("avoid_post"),
                    "request_in_reach_s": extra["heard_request"] and x["item.bandage"]
                        and (extra["call_x"] or extra["call_y"] or x["patient"])}
        self._last_social = (now, tuple(k for k, seen in observed.items() if seen))
        self.profile["projection_ns"] += time.perf_counter_ns() - start
        self.profile["projection_count"] += 1
        return extra

    def _social_features(self, v, now):
        b, w = self.book, v.watch
        fields = dict(heard_request=False, heard_danger=False, heard_id=0, call_x=0., call_y=0.,
                      receipt=0, assignment="", allies=0, escort=0, suspected=0, risk_top=0.,
                      distrust=0, vote_index=0, vote_ref=0, opening=False, alert_post="",
                      private_sighting=False, discussion=False, confirmed_report=False, guard_s=0.)
        if b is None or not w.HasField("earshot"):
            return fields
        # Only defer the actual ring. Approaching the bell and urgent work
        # remain available. The same backup interval applies as for a pair.
        if (b.group_ringer and not b.cursed and b.assignment != "bell" and v.phase == "day"
                and w.bell_open and v.available(pb.ACTION_KIND_RING)
                and handbook().bellStart <= round(w.clock, 6) < handbook().bellStart + Partners.BELL_GRACE
                and Partners.trusted_ringer(b, b.group_ringer)):
            fields["defer_ring"] = True
        by_seat = {s.person_ref: s.number for s in v.council.seats if s.number != v.council.self}
        # Suppress an unsubstantiated ballot even if the agent could cast one.
        who = b.suspect()
        if b.cursed:
            who = next((r.subject for r in reversed(b.turns) if r.speaker == b.me
                        and r.intent in ("report", "accuse") and r.day == b.day), 0)
        if (v.phase == "voting" and v.available(pb.ACTION_KIND_VOTE) and not v.council.voted
                and not b.direct and not b.cleared and callable(getattr(self.select, "vote", None))):
            proposed = self.select.vote(b, by_seat, who, w.stamp.revision)
            if type(proposed) is int and (proposed == 0 or proposed in by_seat):
                who = proposed
        aid = appeals.current(b, now)
        warning = b.recent(now, "danger", "sight_beast", "sight_veiled", within=8.)
        fields.update(receipt=b.last, assignment=b.assignment, allies=len(b.allies), met_today=b.day in self.councils,
                      suspected=who, risk_top=max(b.estimates.values(), default=0.),
                      distrust=len(b.conflicts), vote_index=by_seat.get(who, 0),
                      vote_ref=who if who in by_seat else 0, private_sighting=bool(b.direct),
                      discussion="council" in w.earshot.channels,
                      confirmed_report=bool(who and b.witnesses(who)),
                      opening=(v.phase == "day" and w.stamp.day == 1 and w.clock < .305
                               and not b.assignment and "talk" in w.earshot.channels
                               and self.initiative.index % 2 == 1 and not sum(b.sent.values())),
                      heard_danger=bool(warning))
        if aid:
            position = neighbours.destination(v, aid.note.place)
            source = v.person(aid.speaker)
            if not position and source is not None:
                position = (source.at.x, source.at.y)
            fields.update(heard_request=True, heard_id=aid.number)
            if position and math.dist(position, (w.position.x, w.position.y)) > 36:
                fields.update(call_x=position[0], call_y=position[1])
        if warning and not b.cursed:
            fields["alert_post"] = warning.note.place
        willing = b.allies - b.parted
        fields.update({f"stay.{ally}": True for ally in willing})
        for ally in sorted(willing, key=lambda i: (self.partners is not None and i != b.companion, i)):
            p = v.person(ally)
            if (p is not None and b.risk(ally) < .45 and b.trust(ally) >= .53 and not p.wounded
                    and distance(w.position, p.at) > 105):
                fields["escort"] = ally
                break
        return fields


class Company(keeper.Keeper):
    """An ordinary agenda. New evidence changes eligibility, priority and ballots."""
    def council(self, frame):
        x = frame.facts
        if x["can.vote"] and x["council"] and not x["voted"]:
            vote = objective("vote", 1, interact("vote", index=x["vote_index"]), priority=100)
            return Agenda((vote,), "council")
        return Agenda((), "council", 8.)

    @staticmethod
    def meeting(x):
        if x["at_meeting"]:
            return Agenda((), "conversation", .45)
        receipt = x["meeting"]
        step = approach("point", 36., x=x["meeting_x"], y=x["meeting_y"])
        meet = objective("meet", 6, step, priority=40, prerequisite=(Check(fact="meeting", value=receipt),))
        goal = replace(keeper.scoped(meet, f"place.{receipt}"), watch_prerequisite=True)
        return Agenda((goal,), "conversation", .45)

    @staticmethod
    def walk(x):
        if x["together"]:
            return Agenda((), "lookout", .45)
        receipt = x["companion_receipt"]
        step = approach("person", companion.ARRIVE, target=x["escort"], companion_receipt=receipt)
        goal = objective("accompany", 4, step, priority=34, cooldown=.4,
                         prerequisite=(Check(fact="companion_receipt", value=receipt),))
        reunion = replace(keeper.scoped(goal, f"ally.{receipt}"), watch_prerequisite=True)
        return Agenda((reunion,), "lookout", .25)

    @staticmethod
    def errand(frame, *, prerequisite=()):
        x = frame.facts
        if x["assignment"] == "order" and x["clock"] < .68 and "vigil.field_order" in frame.legal:
            return objective("pledged_order", 9, action("field_order"), priority=35, prerequisite=prerequisite)
        if x["assignment"] == "kit" and not x["item.bandage"] and x["coins"] >= 3:
            return objective("pledged_kit", 9, action("market", item="Bandage", max_spend=3),
                             priority=35, prerequisite=prerequisite)
        return None

    def daylight_cover(self, frame):
        # A visible commitment can further the marked player's own interests.
        # Suspend the private route only while the agreement is still live.
        x = frame.facts
        if (x["phase"] != "day" or x["night_form"] or x["can.transform"] or x["patient"]
                or x["heard_request"] or x["heard_danger"] or x["danger"] or x["return_id"]):
            return None
        if x.get("meeting"):
            return self.meeting(x)
        if x.get("companion_receipt"):
            return self.walk(x)
        # Ringing can support the cover story once the private objective
        # is complete. An unfinished objective can take precedence instead.
        if (self.convene and x["assignment"] == "bell" and x["runes"] >= 3
                and .54 <= x["clock"] < handbook().bellEnd and not x["met_today"]
                and (x["clock"] < handbook().bellStart or x["bell"])):
            if x["can.ring"]:
                return Agenda((duties.call_council(x),), "council")
            if not x["bell_near"]:
                journey = objective("keep_promise", 1, approach("belfry"), priority=52)
                return Agenda((journey,), "conversation", 1.)
            return Agenda((), "conversation", .45)
        if receipt := x.get("cover_receipt"):
            bound = (Check(fact="cover_receipt", value=receipt),)
            if job := self.errand(frame, prerequisite=bound):
                task = replace(keeper.scoped(job, f"errand.{receipt}"), watch_prerequisite=True)
                return Agenda((task,), "conversation", .45)
        return None

    def __call__(self, frame):
        x = frame.facts
        if not x["night_form"]:
            if x.get("awaiting_reply"):
                return Agenda((), "conversation", .25)
            if x.get("exchange_wait") and not x["danger"]:
                return Agenda((), "exchange", .25)
            if x["opening"]:
                return Agenda((), "listen", .35)
        agenda = super().__call__(frame)
        if (x["role"] in ("vampire", "werewolf") and not x["out"] and x["can_move"]
                and not (x["bench"] or x["busy"] or x["changing"] or x["bleeding"] or x["wounded"])):
            if cover := self.daylight_cover(frame):
                return cover
        if not agenda.goals and (peer := x.get("visit_target")):
            window = dict(visit_after=x["visit_after"], visit_late=x["visit_late"])
            step = (approach("belfry", 40., **window) if peer == visits.BELL else
                    approach("person", 22., target=peer, **window))
            return Agenda((objective("visit", 1, step, cooldown=90.),), agenda.wait_reason, 1.)
        if (x["role"] != "villager" or x["phase"] not in ("day", "night") or x["out"] or x["bench"]
                or x["busy"] or x["changing"] or x["bleeding"] or x["wounded"] or not x["can_move"]):
            return agenda
        goals = list(agenda.goals)
        if x.get("warning_hold"):
            goals = [g for g in goals if g.name != "approach"]
            agenda = Agenda(tuple(goals), "warning", .25)
        if not x["danger"] and (operation := x.get("exchange")):
            receipt = x["exchange_receipt"]
            step = action("share", operation=operation, target=x["exchange_ref"], receipt=receipt,
                          stock=x["item.bandage"])
            goal = objective("share_" + operation, 1, step, priority=56, cooldown=7.,
                             prerequisite=(Check(fact="exchange_receipt", value=receipt),))
            return Agenda((keeper.scoped(goal, f"exchange.{receipt}"),), "exchange", .25)
        if x.get("aid_policy"):
            if x["assisting"] and not x["danger"]:
                return Agenda((), "backup", .25)
            if (not x["active"] and x["can.select"] and not x["danger"]
                    and not x["patient"] and not x["heard_request"]):
                ready = interact("select", item="Bandage", slot=duties.pocket(x, "Bandage"))
                goals.append(objective("ready_kit", 1, ready, priority=18, cooldown=10.))
        if x["phase"] == "day":
            if x.get("defer_ring") and self.convene:
                goals = [g for g in goals if g.name != "convene"]
                agenda = Agenda((), "delegate", .45)
            if x.get("meeting"):
                return self.meeting(x)
            if x.get("contract"):
                goals = [g for g in goals if g.name != "order"]
            goals.extend(inquiry.goals(x))
            if errand := self.errand(frame):
                original = "order" if x["assignment"] == "order" else "provision"
                goals = [g for g in goals if g.name != original]
                goals.append(errand)
            if (x["assignment"] == "watch" and x["clock"] < .48 and not x["private_sighting"]
                    and 50 < x["near.rune"] <= 460):
                goals.append(objective("observe", 1, approach("rune", 38.), priority=32, cooldown=18.))
            if (x["assignment"] == "bell" and not x.get("met_today") and .54 <= x["clock"] < handbook().bellEnd
                    and not x["bell_near"] and not x["can.ring"]):
                goals.append(objective("keep_promise", 1, approach("belfry"), priority=52))
        if x["item.bandage"] and not x["patient"]:
            if x["return_id"] and not x["refuge"]:
                where = approach("point", 30., x=x["return_x"], y=x["return_y"])
                goals.append(keeper.scoped(objective("return", 3, where, priority=77, cooldown=8.),
                                           "patient." + str(x["return_id"])))
            if x["heard_request"] and (x["call_x"] or x["call_y"]):
                call = x["heard_id"]
                where = approach("point", 23., x=x["call_x"], y=x["call_y"], aid_receipt=call)
                route = objective("answer", 5, where, priority=79, cooldown=12.,
                                  prerequisite=(Check(fact="heard_id", value=call),))
                goals.append(replace(route, incident=f"call.{call}", watch_prerequisite=True))
        if x["phase"] == "night" and not x["patient"]:
            # Avoid the reported post. A warning cannot establish who the beast is.
            if x["heard_danger"] and x["alert_post"]:
                goals = [g for g in goals if g.name not in ("survey", "rounds") or g.incident != x["alert_post"]]
            if (not x["danger"] and x["escort"] and not x.get("companion_receipt")
                    and not x["heard_danger"] and x["item.bandage"]):
                ally = x["escort"]
                trip = objective("accompany", 4, approach("person", 34., target=ally), cooldown=22.,
                                 prerequisite=(Check(fact=f"stay.{ally}", value=True),))
                goals.append(replace(keeper.scoped(trip, f"ally.{ally}"), watch_prerequisite=True))
        if x.get("companion_receipt") and not any(g.priority >= 35 for g in goals):
            return self.walk(x)
        if x.get("partners"):
            return Partners.plan(x, goals, agenda, self.convene)
        if x.get("at_altar") and not any(g.priority > 32 for g in goals):
            return Agenda((), "lookout", .45)
        return Agenda(tuple(goals), agenda.wait_reason, agenda.reconsider)


def wake(frame):
    x = frame.facts
    return (keeper.wake(frame), x["receipt"], x["assignment"], x["escort"], x["return_id"], x["heard_id"],
            x.get("exchange_receipt"), x.get("exchange_wait"), x.get("companion_receipt"), x.get("together"),
            x.get("meeting"), x.get("at_meeting"), x.get("at_altar"),
            x["opening"], x.get("awaiting_reply", False), x["heard_danger"], x["heard_request"], x["vote_index"],
            x.get("avoid_post"), x.get("delegated"), x.get("bell_backup"), x.get("defer_ring"),
            bool(x.get("guard_s")),
            x.get("prepare_backup"), x.get("position_backup"),
            x.get("check_ref"), x.get("check_ready"), x.get("check_near"), x.get("assisting"),
            x.get("warning_hold"), x.get("visit_target"))


def urgency(frame, *, convene=True):
    x = frame.facts
    priority = keeper.urgency(frame)
    if x.get("exchange") or x.get("exchange_wait"):
        priority = max(priority, 56)
    if x.get("companion_receipt"):
        priority = max(priority, 34)
    if x.get("assignment") == "watch" and x["role"] == "villager" and x["phase"] == "day":
        priority = max(priority, 32)
    if x.get("assignment") in ("kit", "order") and x.get("phase") == "day":
        if x["assignment"] == "order" or x["assignment"] == "kit" and not x["item.bandage"] and x["coins"] >= 3:
            priority = max(priority, 35)
    if x.get("assisting"):
        return 0
    if x.get("check_ready") and x["can.use"]:
        priority = max(priority, inquiry.CHECK)
    elif x.get("check_near") and x["can.select"] and x["active"] != inquiry.MIRROR:
        priority = max(priority, inquiry.SELECT)
    if x["role"] == "villager" and x["item.bandage"] and x["heard_request"] and (x["call_x"] or x["call_y"]):
        priority = max(priority, 79)
    if x.get("avoid_post") and not x["bench"]:
        priority = max(priority, 71)
    if convene and x.get("bell_backup") and not x["bench"]:
        priority = max(priority, 50)
    return priority


async def speak_while_working(agent, view, channel):
    """One observation wakeup per new view. No conversation polling timer."""
    while True:
        frame = agent.env.read()
        if frame.status != "playing":
            return
        if view.initiative:
            args = view.initiative.voice(frame, view.view, view.clock())
            if args:
                attempt = view.initiative.log[-1]
                result = await channel.run("vigil.say", args)
                attempt.update(status=result.status, reason=result.reason, commands=result.commands_sent,
                               elapsed=result.duration_seconds)
        await agent.env.wait_newer(frame)


async def participate(session, *, seconds=340., memory="evidence", communicate=True, select=None,
                      record=None, convene=True, choice=None, renew=True, limit=256, clock=time.monotonic,
                      conduct="standard", reading="requests", clarify="passing", wording=None, observe=None,
                      informal=False, record_pause=None):
    """Run an isolated Director with a concurrent optional speech lane."""
    perspective = Perspective(memory=memory, select=choice, clock=clock, conduct=conduct, reading=reading,
                              clarify=clarify, wording=wording, informal=informal)
    registry = SkillRegistry.discover()

    def project(owner):
        frame = perspective(owner)
        observe(frame, perspective.view)
        return frame

    async with skill_lanes(session, registry, work=WORK, speech=("vigil.say",)) as lanes:
        env = duties.controller_port(session, perspective if observe is None else project, scheduler=lanes["work"])
        agent = Director(env, Company(convene=convene), wake=wake,
                         urgency=lambda frame: urgency(frame, convene=convene), select=select,
                         record=record, record_pause=record_pause, renewable=("vigil.navigate",) if renew else ())
        async with asyncio.TaskGroup() as group:
            if communicate:
                voice = group.create_task(speak_while_working(agent, perspective, lanes["speech"]))
            try:
                await agent.run(seconds=seconds, limit=limit)
            finally:
                if communicate:
                    await lanes["speech"].cancel()
                    voice.cancel()
    return agent, perspective
