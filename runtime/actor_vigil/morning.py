"""Optional local policy for one uncommitted, ordinary opening decision."""
from __future__ import annotations

from dataclasses import dataclass

from actor_autonomy.port import Frame

ACTIONS = ("order", "provision", "search")
TRADES = 6


def eligible(frame: Frame, legal: tuple[str, ...]) -> bool:
    """The original utility order is part of the tested situation."""
    if frame.status != "playing" or legal != ACTIONS:
        return False
    x = frame.facts
    return (x["phase"] == "day" and x["day"] == 1 and .30 - 1e-6 <= x["clock"] <= .32
            and x["role"] == "villager" and not x["works"] and x["need_field"] and not x["orders"]
            and not x["item.bandage"] and x["free"] == 5 and x["coins"] == 3
            and not x["assignment"] and not x["opening"] and x["can_move"]
            and not any(x.get(k) for k in ("out", "wounded", "bleeding", "danger", "busy",
                "changing", "bench", "patient", "heard_request", "heard_danger", "exchange",
                "exchange_wait", "awaiting_reply", "contract")))


@dataclass(frozen=True, slots=True)
class Opening:
    """Six ordinary action IDs by profession. No executable steps or private traces."""
    choices: tuple[str, ...]

    def __post_init__(self):
        if (type(self.choices) is not tuple or len(self.choices) != TRADES
                or any(type(a) is not str or a not in ACTIONS for a in self.choices)):
            raise ValueError("Expected one allowed opening for each Vigil trade")

    @classmethod
    def fixed(cls, action: str):
        return cls((action,) * TRADES)

    def select(self, first_frame: Frame, legal: tuple[str, ...]) -> str | None:
        if eligible(first_frame, legal):
            trade = first_frame.facts["trade"]
            if type(trade) is int and 0 <= trade < TRADES:
                return self.choices[trade]
        return None


class FirstJob:
    """Bind one controller to one Director. Pass both select and record callbacks."""
    def __init__(self, policy: Opening):
        self.policy = policy
        self.decided = False
        self.chosen = None

    def select(self, frame: Frame, legal: tuple[str, ...]):
        if not self.decided:
            self.decided = True
            self.chosen = self.policy.select(frame, legal)
            return self.chosen
        return None

    def record(self, decision):
        # The Director calls select only if more than one job is in the
        # active tier. A sole mandatory first job also closes the opening.
        self.decided = True
