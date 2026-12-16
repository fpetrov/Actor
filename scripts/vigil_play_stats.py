"""Post-game counters and public speech timing for a private local table."""
from __future__ import annotations

import asyncio
from collections import Counter, defaultdict
from contextlib import asynccontextmanager
import json
import math

from actor_runtime.skills import SkillError
from actor_vigil.clarification import DIRECT
from actor_vigil import companion, sharing
from actor_vigil.dialogue import PARTINGS, interpret, normalize, vocabulary
from actor_vigil.discussion import INVITATIONS, RESPONSES
from actor_vigil.neighbours import ACTIVITY, OFFERS, destination
from actor_vigil.play import BEAST, OBSERVATIONS, View, distance


class Stillness:
    """Measure a continuous stop, never bridging a missing stretch of observations."""

    def __init__(self):
        self.previous = self.anchor = None
        self.total = self.longest = 0.

    def sample(self, now, point, eligible):
        if not eligible:
            self.previous = None
            return
        xy = point.x, point.y
        if self.previous is None or not 0 <= now - self.previous <= .5:
            self.anchor, self.since = xy, now
        else:
            self.total += now - self.previous
            if math.dist(self.anchor, xy) > 2:
                self.anchor, self.since = xy, now
            self.longest = max(self.longest, now - self.since)
        self.previous = now

    def counts(self):
        return dict(observed_s=round(self.total, 3), longest_still_s=round(self.longest, 3))


class Exchanges:
    """One listener, one discussion. Never compare receipt IDs or ages across ears."""

    def __init__(self):
        self.pending = None
        self.outcomes = defaultdict(Counter)

    def advance(self, recent, row=None, intent=None):
        if self.pending is None:
            return
        number, speaker, question = self.pending
        age = next((r.age for r in recent if r.number == number), None)
        # Only two ages in a single snapshot share the same reference time.
        # A truncated discussion or missing receipt is not evidence of silence.
        lag = (age - (row.age if row else 0)) if age is not None else math.nan
        if not math.isfinite(lag) or lag < 0:
            outcome = "unknown"
        elif lag > 9:
            outcome = "quiet"
        elif row is None:
            return
        elif row.person == speaker:
            outcome = "continued"
        else:
            outcome = "reply" if intent in RESPONSES[question] else "other"
        self.outcomes[speaker][outcome] += 1
        self.pending = None

    def turn(self, recent, row, note):
        self.advance(recent, row, note.intent)
        if not row.target and not note.subject and note.intent in INVITATIONS:
            self.pending = row.number, row.person, note.intent

    def counts(self, speaker):
        seen = self.outcomes.get(speaker, Counter()).copy()
        if self.pending and self.pending[1] == speaker:
            seen["unknown"] += 1
        return dict(invitations=seen.total(), next_within_9s=seen["reply"] + seen["other"],
                    reply_phrases=seen["reply"], continued=seen["continued"],
                    quiet=seen["quiet"], unknown=seen["unknown"])


class Street:
    """Pair only a listener's own replies with the neighbour they actually reached."""

    ANSWERS = {
        "greeting": {"hello"},
        "ask_work": {"about_orders", "about_kit", "about_bell", "about_watch", *ACTIVITY.values()},
        "ask": {"unidentified", "veiled", "nothing", "report", "change", "recognize", "mirror"},
        **RESPONSES,
    }
    KEYS = ("heard", "openings", "answers", "requests", "accepted", "declined", "ready")

    def __init__(self):
        self.heard = defaultdict(Counter)
        self.pending = {}

    def observe(self, row, book, lexicon):
        from actor_vigil.requests import listen
        from actor_vigil.street import invitation

        if row.person != book.self:
            self.pending.pop(row.person, None)
            counts = self.heard[row.person]
            counts["heard"] += 1
            if row.target not in (0, book.self) or (not row.target and row.kind == "aside"):
                return
            explicit = invitation(row.words, lexicon, row.target, row.person)
            note, called = explicit or (listen(row.words, lexicon), 0)
            if called not in (0, book.self) or note.subject not in (0, book.self):
                return
            spare = note.intent == "spare" and row.target == book.self and normalize(row.words) in sharing.REQUEST
            if note.intent not in self.ANSWERS and note.intent not in OFFERS and not spare:
                return
            counts["requests" if spare or note.intent in OFFERS else "openings"] += 1
            self.pending[row.person] = row.number, row.day, row.kind, note.intent, note.place
            return

        if row.target not in self.pending:
            return
        number, day, voice, intent, place = self.pending[row.target]
        spare = intent == "spare"
        matches = DIRECT.index(row.kind) <= DIRECT.index(voice) if spare else voice == row.kind
        if day != row.day or not matches:
            return
        original = next((r for r in book.recent if r.number == number), None)
        if original is None or not 0 <= original.age - row.age <= (3 if spare else 6):
            return
        reply = interpret(row.words, lexicon)
        if spare and reply.intent in ("lay", "no_spare"):
            outcome = "accepted" if reply.intent == "lay" else "declined"
        elif reply.intent in self.ANSWERS.get(intent, ()):
            outcome = "answers"
        elif intent in OFFERS and reply.intent == OFFERS[intent] and place == reply.place:
            outcome = "accepted"
        elif intent in OFFERS and reply.intent == "decline":
            outcome = "declined"
        elif intent == "invite_kit" and reply.intent == "ready":
            outcome = "ready"
        else:
            return
        self.heard[row.target][outcome] += 1
        del self.pending[row.target]
        if outcome == "accepted":
            return original, reply

    def counts(self, player):
        return {key: self.heard.get(player, {}).get(key, 0) for key in self.KEYS}


def xy(point):
    return point.x, point.y


def near_altar(view):
    return any(site.kind == "rune" and distance(site.at, view.watch.position) <= 50 for site in view.nearby.sites)


class AfterAcceptance:
    """Count observations after an agreement. Never infer a route from the chat alone."""

    KEYS = ("walked", "at_place", "bandage", "laid", "order", "altar", "bell")

    def __init__(self):
        self.totals = defaultdict(Counter)
        self.peer = 0

    def hear(self, row, agreed, view, lexicon):
        me = view.watch.earshot.self
        if self.peer and self.intent in ("along", "accept_meet") and normalize(row.words) in PARTINGS:
            if ({row.person, row.target} == {me, self.peer}
                    or self.public and row.person == self.peer and not row.target):
                self.peer = 0
        if row.person != me:
            return
        # Even an unmatched second promise invalidates attribution to this one.
        if not agreed:
            if self.peer and interpret(row.words, lexicon).intent in (*OFFERS.values(), "lay"):
                self.peer = 0
            return
        original, reply = agreed
        w = view.watch
        self.peer = 0
        if view.phase not in ("day", "night") or not 0 <= row.age <= .5 or row.day != w.stamp.day:
            return
        self.public = not original.target
        self.intent, self.number = reply.intent, row.number
        self.scope = w.stamp.round, row.day
        self.point = xy(w.position)
        if self.intent == "along":
            peer = view.person(row.target)
            if peer is None or view.nearby.partial:
                return
            self.leader = xy(peer.at)
        elif self.intent == "accept_meet":
            self.place = destination(view, reply.place)
            if not self.place or math.dist(self.point, self.place) <= 40:
                return
        elif self.intent == "accept_kit":
            if view.total("Bandage") or w.coins < 3:
                return
            self.coins = w.coins
        elif self.intent == "lay":
            call = sharing.offer(view)
            if not call or call.operation != "give" or call.receipt != row.number or call.target != row.target:
                return
            self.stock = call.stock
        elif self.intent == "accept_order":
            self.orders = view.work.order.completed_today
        elif self.intent == "accept_watch" and (view.nearby.partial or near_altar(view)):
            return
        self.peer = row.target

    def check(self, view):
        if not self.peer:
            return
        w, job = view.watch, self.intent
        direct = next((r for r in w.earshot.recent if r.number == self.number), None)
        if (not direct or w.out or self.scope != (w.stamp.round, w.stamp.day)
                or job not in ("along", "accept_bell", "lay") and view.phase != "day"):
            self.peer = 0
            return
        outcome = None
        if job == "along":
            echo = companion.acceptance(view, self.peer)
            gap = companion.safe_distance(view, self.peer)
            if not echo or echo.number != self.number or gap is None:
                self.peer = 0
                return
            if (gap <= companion.CLOSE and math.dist(self.point, xy(w.position)) >= 24
                    and math.dist(self.leader, xy(view.person(self.peer).at)) >= 48):
                outcome = "walked"
        elif job == "accept_meet" and 0 <= direct.age < 14 and math.dist(xy(w.position), self.place) <= 40:
            outcome = "at_place"
        elif job == "accept_kit" and view.total("Bandage") and w.coins <= self.coins - 3:
            outcome = "bandage"
        elif job == "lay":
            peer = view.person(self.peer)
            if (not sharing.safe(view) or not peer or peer.flying or distance(w.position, peer.at) > sharing.CONTACT
                    or sharing.agreement(view) != (direct, self.peer)):
                self.peer = 0
                return
            # Stock and ground may arrive in separate observations. A later
            # pickup cannot tell the donor who actually got the bandage.
            piles = sharing.piles(view, peer)
            if (view.total(sharing.ITEM) == self.stock - 1 and len(piles) == 1
                    and piles[0].item == sharing.ITEM and piles[0].quantity == 1
                    and distance(piles[0].at, w.position) <= sharing.DROP):
                outcome = "laid"
        elif job == "accept_order" and view.work.order.completed_today > self.orders:
            outcome = "order"
        elif job == "accept_watch" and w.clock < .48 and near_altar(view):
            outcome = "altar"
        elif job == "accept_bell" and view.called_by_self:
            outcome = "bell"
        if outcome:
            self.totals[self.peer][outcome] += 1
            self.peer = 0

    def counts(self, player):
        return {key: self.totals.get(player, {}).get(key, 0) for key in self.KEYS}


class Seat:
    """Consume one traveller's personal receipt sequence, independent of the other seats."""

    def __init__(self):
        self.me = self.last = self.sequence = 0
        self.roster = set()
        self.councils = defaultdict(Counter)
        self.council_times = defaultdict(list)
        self.exchanges = defaultdict(Exchanges)
        self.street = Street()
        self.after = AfterAcceptance()
        self.lexicon = None
        self.started, self.finished, self.gaps = set(), set(), set()
        self.witnessed = set()
        self.runes = self.told = self.outside = 0
        self.close, self.at_workshop = Stillness(), Stillness()

    def see(self, view, now):
        if view.sequence <= self.sequence:
            return
        self.sequence = view.sequence
        w = view.watch
        day = w.stamp.day
        beast = view.person(BEAST)
        mobile = (view.phase == "night" and w.can_move and not (w.wounded or w.out or w.changing)
                  and not view.work.HasField("puzzle"))
        self.close.sample(now, w.position, mobile and beast is not None and not (
            beast.wounded or beast.flying or beast.restrained) and distance(w.position, beast.at) <= 130)
        self.at_workshop.sample(now, w.position, mobile and view.work.HasField("workshop")
                                and distance(w.position, view.work.workshop) <= 45)
        if not w.HasField("earshot"):
            self.after.peer = 0
            return
        book = w.earshot
        if not self.me:
            self.me = book.self
            self.roster = {p.ref for p in book.participants}
        if book.self != self.me or {p.ref for p in book.participants} != self.roster:
            self.gaps.add(day)
            self.after.peer = 0
            return
        if view.phase == "discussion":
            self.started.add(day)
            self.councils.setdefault(day, Counter())
        if view.phase in ("voting", "verdict") and day in self.started:
            self.finished.add(day)
        for row in book.recent:
            if row.number <= self.last:
                continue
            if row.number != self.last + 1:
                self.gaps.update((day, row.day))
                self.after.peer = 0
            self.last = row.number
            if row.kind == "sight_rune":
                self.runes += 1
                self.witnessed.add(row.person)
            note = None
            if row.kind in DIRECT and row.person in self.roster:
                agreed = self.street.observe(row, book, self.words(book))
                self.after.hear(row, agreed, view, self.words(book))
            if row.kind == "council":
                self.councils[row.day][row.person] += 1
                if view.phase == "discussion" and row.day == day and not row.target:
                    duration, remaining = w.phase_duration_seconds, w.phase_seconds_left
                    if 0 <= remaining <= duration and 0 < duration <= 120 and 0 <= row.age <= duration:
                        seconds = round(max(0., duration - remaining - row.age), 2)
                        self.council_times[day].append((row.person, seconds))
                if row.person in self.roster:
                    note = interpret(row.words, self.words(book))
                    self.exchanges[row.day].turn(book.recent, row, note)
            if row.person == self.me and not row.kind.startswith("sight_"):
                self.outside += int(row.kind != "council")
                if self.witnessed:
                    note = note or interpret(row.words, self.words(book))
                    if note.intent == "report" and note.subject in self.witnessed:
                        self.told += 1
        self.after.check(view)
        if view.phase == "discussion" and day in self.exchanges:
            self.exchanges[day].advance(book.recent)

    def words(self, book):
        if self.lexicon is None:
            self.lexicon = vocabulary({p.ref: p.name for p in book.participants})
        return self.lexicon

    async def listen(self, session):
        world = session.world
        async with world.changed:
            while not session.closed.is_set():
                entries = [world.latest_entry(msg, capability_id=cap) for cap, msg in OBSERVATIONS]
                try:
                    view = View.assemble(entries)
                except SkillError:
                    pass  # A partial update cannot be joined to an earlier snapshot.
                else:
                    self.see(view, entries[0].received_at)
                    if view.phase == "ended":
                        break
                await world.changed.wait()

    def counts(self, player=None):
        return dict(outside=self.outside, rune_sights=self.runes, rune_reports=self.told,
                    street=self.street.counts(player) if player is not None else None,
                    after_accepting=self.after.counts(player) if player is not None else None,
                    incomplete=bool(self.gaps or not self.me), near_beast=self.close.counts(),
                    near_workshop=self.at_workshop.counts())


def summary(seats, human):
    """Public speech reaches every seated listener. Never sum copies from separate ears."""
    owners = {s.me for s in seats}
    known = (bool(seats) and 0 not in owners and len(owners) == len(seats)
             and all(s.roster == seats[0].roster for s in seats)
             and owners <= seats[0].roster and len(seats[0].roster - owners) == int(human))
    player = next(iter(seats[0].roster - owners)) if human and known else None
    rows, exchanges, timeline = [], [], []
    speaker_numbers = {s.me: i for i, s in enumerate(seats, 1)}
    for day in sorted({d for s in seats for d in s.councils}):
        # Receipt numbers are local to each ear. Reconcile by speaker
        # multiplicity, even if the same words occurred twice.
        counts = Counter()
        complete = []
        for s in seats:
            heard = s.councils.get(day, Counter())
            counts |= heard
            if day in s.finished and day not in s.gaps:
                complete.append(s)
        confirmed = known and bool(complete) and all(s.councils.get(day, Counter()) == counts for s in complete)
        rows.append(dict(day=day, confirmed=confirmed,
                         human=counts[player] if player else None,
                         agents=[counts[s.me] if s.me else None for s in seats],
                         residents=sum(n for ref, n in counts.items() if ref not in seats[0].roster) if known else None))
        if confirmed and counts:
            source = max(complete, key=lambda s: len(s.council_times[day]))
            times = source.council_times[day]
            seen = {ref for ref, _ in times}
            # Relative times come from a single listener, without merging
            # differently timed copies of the same utterance.
            if times and len(times) == counts.total() and seen <= set(counts):
                turns = [dict(speaker="human", at_s=at) if ref == player
                         else dict(speaker="agent", agent=speaker_numbers[ref], at_s=at) if ref in owners
                         else dict(speaker="resident", at_s=at) for ref, at in times]
                timeline.append(dict(day=day, turns=turns))
        if player is not None:
            copies = [s.exchanges[day].counts(player) for s in complete]
            agree = confirmed and all(c == copies[0] for c in copies)
            exchanges.append(dict(day=day, confirmed=agree, **(copies[0] if agree else {})))
    report = dict(schema="vigil.local-debrief.v1", councils=rows, exchanges=exchanges,
                  agents=[s.counts(player) for s in seats])
    if timeline:
        report["council_timeline"] = timeline
    return report


@asynccontextmanager
async def listening(sessions):
    """Collect in memory. No data flow back into the game."""
    seats = [Seat() for _ in sessions]
    tasks = [asyncio.create_task(s.listen(session)) for s, session in zip(seats, sessions)]
    try:
        yield seats
    finally:
        for task in tasks:
            task.cancel()
        status = await asyncio.gather(*tasks, return_exceptions=True)
        if any(isinstance(e, Exception) for e in status):
            seats.clear()


async def observe(sessions, human, play):
    async with listening(sessions) as seats:
        result = await play
    if result and result.get("passed"):
        if not seats:
            print("Часть наблюдений недоступна. Сводка не сохранена.", flush=True)
            return result, None
        report = summary(seats, human)
        if result.get("winner") in ("village", "monster"):
            report["outcome"] = dict(winner=result["winner"], elapsed_s=result["elapsed"])
            if reason := result.get("result_text"):
                report["outcome"]["reason"] = reason
        return result, report
    return result, None


def save(directory, report):
    """Only called after the authority and all native logs have passed validation."""
    path = directory / "debrief.json"
    try:
        with path.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
    except OSError:
        print("Не удалось сохранить сводку дозора.", flush=True)
    for row in report["councils"]:
        label = "Реплики" if row["confirmed"] else "Неполный подсчёт"
        own = f"вы {row['human']}, " if row["human"] is not None else ""
        group = ", ".join("?" if n is None else str(n) for n in row["agents"])
        others = "?" if row["residents"] is None else row["residents"]
        print(f"{label} на сходе {row['day']}. {own}агенты по порядку входа [{group}], жители {others}.",
              flush=True)
    for row in report.get("exchanges", ()):
        if row["confirmed"] and row["invitations"]:
            print(f"На сходе {row['day']} после ваших общих вопросов за 9 секунд другой игрок "
                  f"заговорил в {row['next_within_9s']} из {row['invitations']} случаев. "
                  f"Вы продолжили сами {row['continued']} раз, неполных наблюдений {row['unknown']}.",
                  flush=True)
    for i, agent in enumerate(report.get("agents", ()), 1):
        counts = agent.get("street")
        observed = agent.get("after_accepting")
        if not counts or not counts["heard"] or not observed:
            continue
        actions = ", ".join(f"{label} ×{observed[key]}" for key, label in (
            ("walked", "прошёл рядом"), ("at_place", "дошёл до места встречи"), ("bandage", "получил повязку"),
            ("laid", "положил повязку рядом"), ("order", "выполнил заказ"), ("altar", "подошёл к алтарю"),
            ("bell", "созвал сход")) if observed.get(key))
        note = " Наблюдения неполные." if agent["incomplete"] else ""
        print(f"Агент {i} услышал в деревне {counts['heard']} ваших реплик. "
              f"Ответов на вопросы и приветствия {counts['answers']}, согласий {counts['accepted']}, "
              f"отказов {counts['declined']}, ответов о наличии повязки {counts['ready']}.{note}", flush=True)
        if actions:
            print(f"После согласия агент {i} {actions}.", flush=True)
