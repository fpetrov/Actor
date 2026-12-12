"""Relay v1, an independent simultaneous-action supply race for two crews.

No rendering, Unity objects, protobufs, remote services or global random state.
Coordinates are intentionally abstract. One trip has a high-level contract
and two separate route choices with a public, imperfect forecast.
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from actor_autonomy import Effect, Frame, Operation, Progress

VERSION = "relay.v1"
GOODS = ("oil", "bread")
CONTRACTS = ("take.oil", "take.bread")
PATHS = ("express", "shelter")
ACTIONS = CONTRACTS + PATHS + ("collect", "deliver")
Policy = Callable[[Frame], str]
MASK = (1 << 64) - 1


def draw(seed: int, *coordinates: int) -> int:
    """Addressed SplitMix64 variates. Taking a detour cannot shift another seat's draws."""
    x = seed & MASK
    for coordinate in coordinates:
        x = (x + 0x9E3779B97F4A7C15 + coordinate) & MASK
        x = ((x ^ (x >> 30)) * 0xBF58476D1CE4E5B9) & MASK
        x = ((x ^ (x >> 27)) * 0x94D049BB133111EB) & MASK
        x ^= x >> 31
    return x


@dataclass(frozen=True, slots=True)
class Map:
    seed: int
    horizon: int = 32
    forecast: Literal["normal", "reversed", "calm"] = "normal"

    def __post_init__(self):
        if type(self.seed) is not int or not 0 <= self.seed < 2**53:
            raise ValueError("Expected an integer seed")
        if type(self.horizon) is not int or not 1 <= self.horizon <= 120:
            raise ValueError("Invalid race deadline")
        if self.forecast not in ("normal", "reversed", "calm"):
            raise ValueError("Unknown weather regime")

    @property
    def demand(self) -> tuple[int, int]:
        oil = 2 + draw(self.seed, 10) % 3
        return oil, 6 - oil

    def speciality(self, seat: int):
        return (seat + self.seed) % 2

    def load_cost(self, seat: int, trip: int, good: int):
        return 1 + int(self.speciality(seat) != good) + draw(self.seed, 11, seat % 2, trip, good) % 3

    def storm(self, seat: int, trip: int, good: int, homeward: bool):
        return bool(draw(self.seed, 12, seat % 2, trip, good, int(homeward)) % 2)

    def delay(self, seat: int, trip: int, good: int, homeward: bool):
        storm = self.storm(seat, trip, good, homeward)
        if self.forecast == "reversed":
            storm = not storm
        probability = 0 if self.forecast == "calm" else 72 if storm else 8
        rain = draw(self.seed, 13, seat % 2, trip, good, int(homeward)) % 100 < probability
        return (4 if good == int(homeward) else 2) if rain else 0


@dataclass(slots=True)
class _Courier:
    stage: str = "home"
    good: int = -1
    trips: int = 0
    ready: int = 0
    pending: str = ""
    delivered: int = 0
    wasted: int = 0
    delays: int = 0


@dataclass(frozen=True, slots=True)
class Transition:
    """One owner's decision interval. Only the evaluator sees the final team result."""
    before: Frame
    action: str
    after: Frame
    ticks: int
    delivered: int
    wasted: int


class Relay:
    """Advance four autonomous seats atomically. Busy seats receive no scheduling turn."""
    def __init__(self, level: Map, *, coordination=(False, False)):
        if len(coordination) != 2 or not all(type(c) is bool for c in coordination):
            raise ValueError("Choose communication access for each crew")
        self.level, self.coordination = level, tuple(coordination)
        self.need = [list(level.demand), list(level.demand)]
        self._runners = [_Courier() for _ in range(4)]
        self.tick = 0
        self.done = self.truncated = False
        self.winner = None
        self._decisions = {}
        self.history: list[tuple[int, Transition]] = []
        self._changed = asyncio.Event()

    def score(self, crew: int) -> int:
        return 6 - sum(self.need[crew])

    def _legal(self, seat: int) -> tuple[str, ...]:
        runner = self._runners[seat]
        if self.done or runner.pending:
            return ()
        match runner.stage:
            case "home":
                return tuple(op for op, amount in zip(CONTRACTS, self.need[seat // 2]) if amount)
            case "outbound" | "inbound":
                return PATHS
            case "store":
                return ("collect",)
            case "gate":
                return ("deliver",)
        raise RuntimeError("Invalid courier stage")

    @property
    def ready(self):
        return tuple(i for i in range(4) if self._legal(i))

    def _bids(self, seat):
        runner = self._runners[seat]
        return {kind: self.level.load_cost(seat, runner.trips, g) for g, kind in enumerate(GOODS)}

    def observe(self, seat: int) -> Frame:
        if type(seat) is not int or not 0 <= seat < 4:
            raise ValueError("Unknown courier")
        runner, crew = self._runners[seat], seat // 2
        g = runner.good
        facts = {
            "role": GOODS[self.level.speciality(seat)], "seat": seat % 2,
            "stage": runner.stage, "cargo": GOODS[g] if g >= 0 else "none",
            "trip": runner.trips, "ticks_left": self.level.horizon - self.tick,
            "delivered": runner.delivered, "wasted": runner.wasted, "delays": runner.delays,
            "score": self.score(crew), "rival_score": self.score(1 - crew),
            "coordinating": self.coordination[crew],
        }
        for i, good in enumerate(GOODS):
            facts["need." + good] = self.need[crew][i]
        if runner.stage == "home":
            for good, bid in self._bids(seat).items():
                facts["cost." + good] = bid
        if runner.stage in ("outbound", "inbound"):
            facts["storm"] = self.level.storm(seat, runner.trips, g, runner.stage == "inbound")
        if self.coordination[crew]:
            # This game explicitly permits crew bids and current commitments.
            partner = self._runners[seat ^ 1]
            reservation = partner.good
            if partner.pending in CONTRACTS:
                reservation = CONTRACTS.index(partner.pending)
            facts["partner.reserved"] = GOODS[reservation] if reservation >= 0 else "none"
            if partner.stage == "home" and not partner.pending:
                for good, bid in self._bids(seat ^ 1).items():
                    facts["partner.cost." + good] = bid
        outcome = None
        if self.done and not self.truncated:
            outcome = "draw" if self.winner is None else "win" if self.winner == crew else "loss"
        status = "truncated" if self.truncated else "terminated" if self.done else "playing"
        return Frame(f"courier-{seat}", f"{VERSION}-{self.level.seed}", "race", self.tick,
                     facts, self._legal(seat), status, outcome)

    def _duration(self, seat, action):
        runner = self._runners[seat]
        if action == "express":
            delay = self.level.delay(seat, runner.trips, runner.good, runner.stage == "inbound")
            return 1 + delay
        if action == "shelter":
            return 2
        if action == "collect":
            return self.level.load_cost(seat, runner.trips, runner.good)
        return 1

    def _resolve(self, seat):
        runner = self._runners[seat]
        action, runner.pending = runner.pending, ""
        if action in CONTRACTS:
            runner.good, runner.stage = CONTRACTS.index(action), "outbound"
        elif action in PATHS:
            if action == "express":
                runner.delays += self.tick - self._decisions[seat][0].sequence - 1
            runner.stage = "store" if runner.stage == "outbound" else "gate"
        elif action == "collect":
            runner.stage = "inbound"
        elif action == "deliver":
            need = self.need[seat // 2]
            if need[runner.good]:
                need[runner.good] -= 1
                runner.delivered += 1
            else:
                runner.wasted += 1
            runner.good, runner.stage = -1, "home"
            runner.trips += 1

    def _flush(self):
        for seat in sorted(tuple(self._decisions)):
            if self._runners[seat].pending and not self.done:
                continue
            before, action = self._decisions.pop(seat)
            after = self.observe(seat)
            self.history.append((seat, Transition(before, action, after, self.tick - before.sequence,
                after.facts["delivered"] - before.facts["delivered"], after.facts["wasted"] - before.facts["wasted"])))
        self._changed.set()
        self._changed = asyncio.Event()

    def step(self, actions: Mapping[int, str]):
        """Every ready actor chooses from the same pre-step board. Reject invalid batches atomically."""
        if (self.done or set(actions) != set(self.ready) or any(type(i) is not int
                or a not in self._legal(i) for i, a in actions.items())):
            raise ValueError("Expected exactly one legal action from every ready courier")
        for i in self.ready:
            self._decisions[i] = self.observe(i), actions[i]
        for i, action in actions.items():
            runner = self._runners[i]
            runner.pending = action
            runner.ready = self.tick + self._duration(i, action)
        self.tick += 1
        # Both teams finish this tick before a winner is determined. Rotate
        # local tie order by seed so duplicate delivery credit has no fixed seat.
        for crew in (0, 1):
            for side in (0, 1):
                i = 2 * crew + ((side + draw(self.level.seed, 14, self.tick)) % 2)
                runner = self._runners[i]
                if runner.pending and runner.ready == self.tick:
                    self._resolve(i)
        a, b = self.score(0), self.score(1)
        if max(a, b) == 6 or self.tick == self.level.horizon:
            self.done = True
            self.winner = 0 if a > b else 1 if b > a else None
        self._flush()

    def truncate(self):
        if not self.done:
            self.done = self.truncated = True
            self._flush()

    def play(self, policies: tuple[Policy, Policy, Policy, Policy]):
        while not self.done:
            self.step({i: policies[i](self.observe(i)) for i in self.ready})
        return self


class RelayPort:
    """Control one seat from ordinary Actor jobs while three other policies keep playing."""
    def __init__(self, race: Relay, seat: int, others: Mapping[int, Policy]):
        if set(others) != set(range(4)) - {seat} or seat not in race.ready:
            raise ValueError("Choose one ready seat and three other policies")
        self._race, self._seat, self._others = race, seat, dict(others)

    def read(self):
        return self._race.observe(self._seat)

    def validate(self, operation: Operation):
        if operation.name not in ACTIONS or operation.arguments:
            raise ValueError("Relay operations have one registered name and no arguments")

    async def wait_newer(self, after):
        while self._race.tick <= after.sequence and not self._race.done:
            await self._race._changed.wait()
        return self.read()

    async def dispatch(self, operation: Operation, expected: Frame, progress: Progress) -> Effect:
        self.validate(operation)
        before = self.read()
        if before != expected or operation.name not in before.legal:
            return Effect(False, "unavailable", before.sequence, retryable=True)
        race = self._race
        while True:
            batch = {i: self._others[i](race.observe(i)) for i in race.ready if i != self._seat}
            if race.tick == before.sequence:
                batch[self._seat] = operation.name
            race.step(batch)
            if race.done or self._seat in race.ready:
                break
        after = self.read()
        ticks = after.sequence - before.sequence
        if race._runners[self._seat].pending:
            return Effect(False, "horizon", after.sequence, duration_ticks=ticks)
        if after.facts["wasted"] > before.facts["wasted"]:
            return Effect(False, "duplicate", after.sequence, duration_ticks=ticks)
        progress(1)
        return Effect(True, "completed", after.sequence, duration_ticks=ticks)
