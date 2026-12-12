"""A bounded data language for a sequence of registered operations.

There are no source strings, imports, eval, file paths, arbitrary loops, network
calls or shell primitives. Installed adapters are trusted application code.
"""
from __future__ import annotations

import json
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .port import Environment, Frame, Operation, Scalar, identifier, scalar

MAX_BYTES = 16_384
MAX_CALLS = 64


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, allow_inf_nan=False,
                              revalidate_instances="always")


class Check(Strict):
    fact: str
    test: Literal["eq", "ne", "lt", "le", "gt", "ge"] = "eq"
    value: Scalar

    @model_validator(mode="after")
    def valid(self) -> Self:
        identifier(self.fact)
        scalar(self.value)
        if self.test not in ("eq", "ne") and type(self.value) not in (float, int):
            raise ValueError("Ordered comparisons require numeric values")
        return self

    def holds(self, frame: Frame) -> bool:
        actual = frame.facts.get(self.fact)
        if actual is None:
            return False
        number = type(actual) in (int, float) and type(self.value) in (int, float)
        if not number and type(actual) is not type(self.value):
            return False
        if self.test == "eq":
            return actual == self.value
        if self.test == "ne":
            return actual != self.value
        if not number:
            return False
        return {"lt": actual < self.value, "le": actual <= self.value,
                "gt": actual > self.value, "ge": actual >= self.value}[self.test]


Checks = Annotated[tuple[Check, ...], Field(max_length=8)]


class Invoke(Strict):
    name: str
    arguments: dict[str, Scalar] = Field(default_factory=dict, max_length=32)

    @model_validator(mode="after")
    def valid(self) -> Self:
        self.operation()
        return self

    def operation(self):
        return Operation(self.name, self.arguments)


class Call(Strict):
    kind: Literal["call"] = "call"
    action: Invoke
    when: Checks = ()
    expect: Checks = ()
    attempts: int = Field(default=1, ge=1, le=3)
    fallback: Invoke | None = None
    timeout: float = Field(default=30, gt=0, le=300)
    stall: float = Field(default=8, gt=0, le=300)
    retry_delay: float = Field(default=.1, ge=.01, le=10)


class Wait(Strict):
    kind: Literal["wait"] = "wait"
    reason: str
    until: Annotated[tuple[Check, ...], Field(min_length=1, max_length=8)]
    timeout: float = Field(gt=0, le=120)

    @model_validator(mode="after")
    def valid(self) -> Self:
        identifier(self.reason)
        return self


Step = Annotated[Call | Wait, Field(discriminator="kind")]


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate script field")
        result[key] = value
    return result


class Recipe(Strict):
    spec: Literal["actor.recipe.v1"] = "actor.recipe.v1"
    name: str
    steps: tuple[Step, ...] = Field(min_length=1, max_length=32)
    prerequisite: Checks = ()
    goal: Checks = ()
    lifetime: float = Field(default=120, gt=0, le=900)

    @model_validator(mode="after")
    def valid(self) -> Self:
        identifier(self.name)
        calls = sum(s.attempts + int(s.fallback is not None) for s in self.steps if isinstance(s, Call))
        if calls > MAX_CALLS:
            raise ValueError("Worst-case call budget exceeded")
        if len(self.encode()) > MAX_BYTES:
            raise ValueError("Recipe exceeds its size budget")
        return self

    def encode(self) -> bytes:
        return json.dumps(self.model_dump(mode="json"), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False).encode("utf-8")

    @classmethod
    def decode(cls, source: bytes | str) -> Self:
        if type(source) not in (str, bytes) or len(source) > MAX_BYTES:
            raise ValueError("Invalid or oversized recipe")
        data = source.encode("utf-8") if isinstance(source, str) else source
        if len(data) > MAX_BYTES:
            raise ValueError("Recipe exceeds its size budget")
        try:
            raw = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
            if raw.get("spec") != "actor.recipe.v1":
                raise ValueError("A versioned recipe is required")
        except (AttributeError, RecursionError, UnicodeDecodeError) as error:
            raise ValueError("Malformed recipe document") from error
        return cls.model_validate_json(data)

    def checked(self, env: Environment) -> Self:
        # Detach the recipe from caller-owned argument dictionaries. Check every
        # branch, even a fallback which the current state would never execute.
        owned = Recipe.decode(self.encode())
        for step in owned.steps:
            if isinstance(step, Call):
                env.validate(step.action.operation())
                if step.fallback:
                    env.validate(step.fallback.operation())
        return owned
