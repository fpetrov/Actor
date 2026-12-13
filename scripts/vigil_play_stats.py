"""Post-game counters for a private local table. No transcript or trajectory on disk."""
from __future__ import annotations

import asyncio
from collections import Counter, defaultdict
import json
import math

from actor_runtime.skills import SkillError
from actor_vigil.dialogue import interpret, vocabulary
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


class Seat:
    """Consume one traveller's personal receipt sequence, independent of the other seats."""

    def __init__(self):
        self.me = self.last = self.sequence = 0
        self.roster = set()
        self.councils = defaultdict(Counter)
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
            if row.kind == "council":
                self.councils[row.day][row.person] += 1
            if row.person == self.me and not row.kind.startswith("sight_"):
                self.outside += int(row.kind != "council")
                if self.witnessed:
                    # Interpret only this agent's own accepted words.
                    note = interpret(row.words, vocabulary({p.ref: p.name for p in book.participants}))
                    if note.intent == "report" and note.subject in self.witnessed:
                        self.told += 1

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

    def counts(self):
        return dict(outside=self.outside, rune_sights=self.runes, rune_reports=self.told,
                    incomplete=bool(self.gaps or not self.me), near_beast=self.close.counts(),
                    near_workshop=self.at_workshop.counts())


def summary(seats, human):
    """Public speech reaches every seated listener. Never sum copies from separate ears."""
    owners = {s.me for s in seats}
    known = (0 not in owners and len(owners) == len(seats)
             and all(s.roster == seats[0].roster for s in seats)
             and owners <= seats[0].roster and len(seats[0].roster - owners) == int(human))
    player = next(iter(seats[0].roster - owners)) if human and known else None
    rows = []
    for day in sorted({d for s in seats for d in s.councils}):
        # Receipt numbers are local to each ear. Reconcile by speaker
        # multiplicity, even if the same words occurred twice.
        counts = Counter()
        complete = []
        for s in seats:
            heard = s.councils.get(day, Counter())
            counts |= heard
            if day in s.finished and day not in s.gaps:
                complete.append(heard)
        rows.append(dict(day=day, confirmed=known and bool(complete) and all(c == counts for c in complete),
                         human=counts[player] if player else None,
                         agents=[counts[s.me] if s.me else None for s in seats],
                         residents=sum(n for ref, n in counts.items() if ref not in seats[0].roster) if known else None))
    return dict(schema="vigil.local-debrief.v1", councils=rows, agents=[s.counts() for s in seats])


async def observe(sessions, human, play):
    """Collect in memory. No data flow back into the game."""
    seats = [Seat() for _ in sessions]
    tasks = [asyncio.create_task(s.listen(session)) for s, session in zip(seats, sessions)]
    try:
        result = await play
    finally:
        for task in tasks:
            task.cancel()
        status = await asyncio.gather(*tasks, return_exceptions=True)
    if result and result.get("passed"):
        if any(isinstance(e, Exception) for e in status):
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
