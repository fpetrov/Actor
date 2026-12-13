"""Post-game counters for a private local table. No transcript or trajectory on disk."""
from __future__ import annotations

import asyncio
from collections import Counter, defaultdict
from contextlib import asynccontextmanager
import json
import math

from actor_runtime.skills import SkillError
from actor_vigil.clarification import DIRECT
from actor_vigil.dialogue import interpret, vocabulary
from actor_vigil.discussion import INVITATIONS, REPLIES
from actor_vigil.neighbours import ACTIVITY, OFFERS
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
        number, speaker = self.pending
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
            outcome = "reply" if intent in REPLIES else "other"
        self.outcomes[speaker][outcome] += 1
        self.pending = None

    def turn(self, recent, row, note):
        self.advance(recent, row, note.intent)
        if not row.target and not note.subject and note.intent in INVITATIONS:
            self.pending = row.number, row.person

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
        **dict.fromkeys(INVITATIONS, REPLIES),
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
            if note.intent not in self.ANSWERS and note.intent not in OFFERS:
                return
            counts["requests" if note.intent in OFFERS else "openings"] += 1
            self.pending[row.person] = row.number, row.day, row.kind, note.intent, note.place
            return

        if row.target not in self.pending:
            return
        number, day, voice, intent, place = self.pending[row.target]
        if day != row.day or voice != row.kind:
            return
        original = next((r for r in book.recent if r.number == number), None)
        if original is None or not 0 <= original.age - row.age <= 6:
            return
        reply = interpret(row.words, lexicon)
        if reply.intent in self.ANSWERS.get(intent, ()):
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

    def counts(self, player):
        return {key: self.heard.get(player, {}).get(key, 0) for key in self.KEYS}


class Seat:
    """Consume one traveller's personal receipt sequence, independent of the other seats."""

    def __init__(self):
        self.me = self.last = self.sequence = 0
        self.roster = set()
        self.councils = defaultdict(Counter)
        self.exchanges = defaultdict(Exchanges)
        self.street = Street()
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
            return
        book = w.earshot
        if not self.me:
            self.me = book.self
            self.roster = {p.ref for p in book.participants}
        if book.self != self.me or {p.ref for p in book.participants} != self.roster:
            self.gaps.add(day)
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
            self.last = row.number
            if row.kind == "sight_rune":
                self.runes += 1
                self.witnessed.add(row.person)
            note = None
            if row.kind in DIRECT and row.person in self.roster:
                self.street.observe(row, book, self.words(book))
            if row.kind == "council":
                self.councils[row.day][row.person] += 1
                if row.person in self.roster:
                    note = interpret(row.words, self.words(book))
                    self.exchanges[row.day].turn(book.recent, row, note)
            if row.person == self.me and not row.kind.startswith("sight_"):
                self.outside += int(row.kind != "council")
                if self.witnessed:
                    note = note or interpret(row.words, self.words(book))
                    if note.intent == "report" and note.subject in self.witnessed:
                        self.told += 1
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
                    incomplete=bool(self.gaps or not self.me), near_beast=self.close.counts(),
                    near_workshop=self.at_workshop.counts())


def summary(seats, human):
    """Public speech reaches every seated listener. Never sum copies from separate ears."""
    owners = {s.me for s in seats}
    known = (bool(seats) and 0 not in owners and len(owners) == len(seats)
             and all(s.roster == seats[0].roster for s in seats)
             and owners <= seats[0].roster and len(seats[0].roster - owners) == int(human))
    player = next(iter(seats[0].roster - owners)) if human and known else None
    rows, exchanges = [], []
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
        if player is not None:
            copies = [s.exchanges[day].counts(player) for s in complete]
            agree = confirmed and all(c == copies[0] for c in copies)
            exchanges.append(dict(day=day, confirmed=agree, **(copies[0] if agree else {})))
    return dict(schema="vigil.local-debrief.v1", councils=rows, exchanges=exchanges,
                agents=[s.counts(player) for s in seats])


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
        return result, summary(seats, human)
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
