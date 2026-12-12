"""Engine-independent player port. Public API uses immutable scalar records."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
import math
import re
from types import MappingProxyType
from typing import Literal, Protocol, TypeAlias, runtime_checkable

Scalar: TypeAlias = bool | int | float | str
Progress: TypeAlias = Callable[[float], None]
NAME = re.compile(r"[a-z][a-z0-9_.-]{0,95}")


def identifier(value: str) -> str:
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise ValueError("Expected a short operation or feature identifier")
    return value


def _key(value):
    if type(value) is not str or not 1 <= len(value) <= 160 or not value.isprintable():
        raise ValueError("Expected a nonempty, bounded identity")
    return value


def scalar(value: Scalar) -> Scalar:
    if type(value) is bool:
        return value
    if type(value) is int and -(2**53 - 1) <= value < 2**53:
        return value
    if type(value) is float and math.isfinite(value):
        return value
    if type(value) is str and len(value.encode("utf-8")) <= 512:
        return value
    raise ValueError("Expected a bounded scalar")


def freeze(values: Mapping[str, Scalar], limit: int):
    if not isinstance(values, Mapping) or len(values) > limit:
        raise ValueError("Feature or argument budget exceeded")
    return MappingProxyType({identifier(k): scalar(v) for k, v in values.items()})


@dataclass(frozen=True, slots=True)
class Frame:
    """Projected information for one seat. Sequence increases within an episode."""
    owner: str
    episode: str
    generation: str
    sequence: int
    facts: Mapping[str, Scalar]
    legal: tuple[str, ...]
    status: Literal["playing", "terminated", "truncated"] = "playing"
    outcome: str | None = None

    def __post_init__(self):
        for key in self.boundary:
            _key(key)
        if type(self.sequence) is not int or self.sequence < 0:
            raise ValueError("Invalid sequence")
        object.__setattr__(self, "facts", freeze(self.facts, 256))
        if (type(self.legal) is not tuple or len(self.legal) > 128
                or len(set(self.legal)) != len(self.legal)):
            raise ValueError("Expected unique legal operation IDs")
        for op in self.legal:
            identifier(op)
        if self.status not in ("playing", "terminated", "truncated"):
            raise ValueError("Unknown transition status")
        if self.status != "playing" and self.legal:
            raise ValueError("No further actions are available after termination or truncation")
        if self.status == "terminated":
            _key(self.outcome)
        elif self.outcome is not None:
            raise ValueError("Only a terminal frame may declare an outcome")

    @property
    def boundary(self) -> tuple[str, str, str]:
        return self.owner, self.episode, self.generation


@dataclass(frozen=True, slots=True)
class Operation:
    name: str
    arguments: Mapping[str, Scalar] = field(default_factory=dict)

    def __post_init__(self):
        identifier(self.name)
        object.__setattr__(self, "arguments", freeze(self.arguments, 32))


@dataclass(frozen=True, slots=True)
class Effect:
    """An adapter attests to an observed change or explains a failure.

    A failed request is replayable only if the adapter knows it had no effect.
    Unknown outcomes (including ambiguous timeouts) must not be retried.
    """
    confirmed: bool
    code: str
    sequence: int
    retryable: bool = False
    duration_ticks: int = 1

    def __post_init__(self):
        identifier(self.code)
        if type(self.confirmed) is not bool or type(self.retryable) is not bool or self.confirmed and self.retryable:
            raise ValueError("Invalid confirmation or retry flag")
        if (type(self.sequence) is not int or self.sequence < 0
                or type(self.duration_ticks) is not int or self.duration_ticks < 1):
            raise ValueError("Invalid sequence or elapsed ticks")


@runtime_checkable
class Environment(Protocol):
    """Trusted adapter for one owner. No game, network or model dependencies.

    read and validate must be quick and side-effect free. dispatch rechecks
    ownership, generation and legality before issuing any command. It must
    stop and release actuators on cancellation, including before returning
    from an exception. wait_newer must also wake on disconnect or shutdown.
    """
    def read(self) -> Frame: ...
    def validate(self, operation: Operation) -> None: ...
    async def wait_newer(self, after: Frame) -> Frame: ...
    async def dispatch(self, operation: Operation, expected: Frame, progress: Progress) -> Effect: ...
