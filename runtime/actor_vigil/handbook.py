"""The Unity catalog, loaded once. Only the current card belongs in a decision."""
from __future__ import annotations

from functools import lru_cache
from importlib.resources import files
from types import MappingProxyType
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator


class Rule(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, allow_inf_nan=False)


class Item(Rule):
    id: str
    name: str
    stack: PositiveInt
    focusRadius: float = Field(ge=0)


class Ingredient(Rule):
    item: str
    count: PositiveInt


class Offer(Rule):
    item: str
    quantity: PositiveInt
    coins: PositiveInt
    ingredients: tuple[Ingredient, ...]


class Step(Rule):
    site: str
    action: Literal["Gather", "Deliver", "Light", "Inspect", "Fresh", "Supply"]
    instruction: str
    supply: str = ""


class Order(Rule):
    title: str
    reward: str
    coins: PositiveInt
    steps: tuple[Step, ...] = Field(min_length=1)


class Trade(Rule):
    id: str
    name: str
    workshop: str
    puzzle: str
    instruction: str
    orders: tuple[Order, ...] = Field(min_length=1)


class Clock(Rule):
    daySeconds: float = Field(ge=4)
    start: float
    night: float
    dawn: float
    afterCouncil: float
    bellReach: float = Field(gt=0)
    ringingSeconds: float = Field(gt=0)
    minimumVoteSeconds: float = Field(gt=0)
    verdictSeconds: float = Field(gt=0)
    patrolDusk: float
    patrolBriefingSeconds: float = Field(gt=0)
    patrolReleaseSeconds: float = Field(gt=0)

    def until_dawn(self, fraction: float) -> float:
        return (self.dawn - fraction) % 1. * self.daySeconds


class Voice(Rule):
    id: Literal["talk", "whisper", "call", "aside"]
    pixels: float = Field(gt=0)
    seconds: float = Field(gt=0)
    canTurn: bool
    addressedOnly: bool


class Speech(Rule):
    localLetters: PositiveInt
    meetingLetters: PositiveInt
    repeatSeconds: float = Field(gt=0)
    meetingSeconds: float = Field(gt=0)
    meetingDisplaySeconds: float = Field(gt=0)
    voices: tuple[Voice, ...] = Field(min_length=4, max_length=4)

    @model_validator(mode="after")
    def semantics(self) -> Self:
        if (len({v.id for v in self.voices}) != len(self.voices)
                or any(v.addressedOnly != (v.id == "aside") for v in self.voices)
                or self.meetingSeconds > self.meetingDisplaySeconds or self.localLetters > self.meetingLetters):
            raise ValueError("Inconsistent speech rules")
        return self


class Handbook(Rule):
    version: Literal[3]
    clock: Clock
    speech: Speech
    initialCoins: int = Field(ge=0)
    pockets: PositiveInt
    dailyOrders: PositiveInt
    watchWorkGoal: PositiveInt = 2
    preparationScale: float = Field(default=1., ge=1.)
    orderReach: float = Field(gt=0)
    shopReach: float = Field(gt=0)
    bellStart: float = Field(ge=0, lt=1)
    bellEnd: float = Field(gt=0, le=1)
    bellCooldown: float = Field(gt=0)
    discussionSeconds: float = Field(gt=0)
    votingSeconds: float = Field(gt=0)
    flightSeconds: float = Field(gt=0)
    flightCooldown: float = Field(gt=0)
    roostReach: float = Field(gt=0)
    walkSpeed: float = Field(gt=0)
    changedSpeed: float = Field(gt=0)
    roosts: tuple[str, ...]
    items: tuple[Item, ...]
    shop: tuple[Offer, ...]
    recipes: tuple[Offer, ...]
    trades: tuple[Trade, ...]

    @model_validator(mode="after")
    def references(self) -> Self:
        known = {item.id for item in self.items}
        if len(known) != len(self.items) or len({t.id for t in self.trades}) != len(self.trades):
            raise ValueError("Duplicate item or trade")
        clock = self.clock
        if not (0 <= clock.dawn < clock.start < self.bellStart < self.bellEnd <= clock.night
                < clock.afterCouncil < 1 and self.bellStart <= clock.patrolDusk <= clock.night
                and clock.minimumVoteSeconds <= self.votingSeconds):
            raise ValueError("Invalid watch timeline")
        if any(len({o.item for o in stock}) != len(stock) for stock in (self.shop, self.recipes)):
            raise ValueError("Duplicate item within one market")
        for offer in (*self.shop, *self.recipes):
            if offer.item not in known or any(part.item not in known for part in offer.ingredients):
                raise ValueError("Unknown market item")
        for trade in self.trades:
            for order in trade.orders:
                if order.reward not in known:
                    raise ValueError("Unknown field reward")
                for step in order.steps:
                    if step.action == "Supply":
                        if step.supply not in known:
                            raise ValueError("Unknown required item")
                    elif step.supply:
                        raise ValueError("Unexpected supply")
        return self

    def seconds_to(self, start: float, end: float) -> float:
        """Estimate elapsed seconds within one clock cycle."""
        slowed = max(0., min(end, self.bellStart) - max(start, self.clock.dawn))
        return (max(0., end - start) + slowed * (self.preparationScale - 1.)) * self.clock.daySeconds

    def order(self, trade: int, offer: int) -> Order:
        if not 0 <= trade < len(self.trades) or not 0 <= offer < len(self.trades[trade].orders):
            raise ValueError("Unknown order")
        return self.trades[trade].orders[offer]

    def card(self, trade: int, offer: int, stage: int) -> dict:
        """Short owner-facing route, including upcoming material and timing gates."""
        order = self.order(trade, offer)
        if not 0 <= stage < len(order.steps):
            raise ValueError("Unknown stage")
        return {
            "trade": self.trades[trade].id, "order": order.title, "step": stage + 1,
            "remaining": [s.model_dump(exclude_defaults=True) for s in order.steps[stage:]],
            "reward": {"coins": order.coins, "item": order.reward},
        }

    def source(self, item: str) -> tuple[tuple[str, int, Offer], ...]:
        """IDs are zero-based market indices, shared with the client."""
        if not any(kind.id == item for kind in self.items):
            raise ValueError("Unknown item")
        return tuple((op, i, row) for op, stock in (("buy", self.shop), ("make", self.recipes))
                     for i, row in enumerate(stock) if row.item == item)


@lru_cache(maxsize=1)
def handbook() -> Handbook:
    return Handbook.model_validate_json(files("actor_vigil").joinpath("rules.json").read_bytes())


# Both input schemas and received-line validation use the same public limits.
LOCAL_LETTERS = handbook().speech.localLetters
MEETING_LETTERS = handbook().speech.meetingLetters
VOICE_RANGE = MappingProxyType({v.id: v.pixels for v in handbook().speech.voices})
