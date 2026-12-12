"""First-day readiness, extracted from one participant's observations only."""
from __future__ import annotations

from actor_vigil.morning import ACTIONS, TRADES, FirstJob, Opening

END = 450  # 45 game seconds, 0.30 to 0.55 of a 180-second cycle.
MAX_GAP = 10
ROLES = ("villager", "werewolf", "vampire")


def trade(seed, seat):
    return (seed + seat) % TRADES


def score(record, policy: Opening):
    """Reintegrate the state held between consecutive tenth-second samples."""
    if (not isinstance(record, dict) or set(record) != {"trade", "role", "chosen", "samples"}
            or type(record["trade"]) is not int or not 0 <= record["trade"] < TRADES
            or record["role"] not in ROLES or type(record["samples"]) is not list
            or not 2 <= len(record["samples"]) <= END + 1):
        raise ValueError("Invalid morning record")
    choice = record["chosen"]
    if choice is not None and (record["role"] != "villager" or choice != policy.choices[record["trade"]]):
        raise ValueError("Unassigned opening")
    previous = mask = kit = work = ready = 0
    for idx, row in enumerate(record["samples"]):
        if type(row) is not list or len(row) != 2 or any(type(i) is not int for i in row):
            raise ValueError("Malformed readiness sample")
        tick, current = row
        if (not 0 <= tick <= END or not 0 <= current <= 3 or
                idx == 0 and current != 0 or idx and tick <= previous or tick - previous > MAX_GAP):
            raise ValueError("Incomplete or unordered opening window")
        delta = tick - previous
        kit += delta if mask & 1 else 0
        work += delta if mask & 2 else 0
        ready += delta if mask == 3 else 0
        previous, mask = tick, current
    if previous != END:
        raise ValueError("Missing morning endpoint")
    return dict(kit=kit, work=work, ready=ready)


class Window:
    """Bounded observer. Recording stops at the endpoint, even during a full game."""
    def __init__(self, policy: Opening):
        self.controller = FirstJob(policy)
        self.samples = []
        self.identity = None
        self.last_sequence = -1
        self.closed = False

    def observe(self, frame, _view):
        if self.closed:
            return
        x = frame.facts
        identity = frame.boundary[:2], x["role"], x["trade"]
        if self.identity is None:
            self.identity = identity
        if (frame.status != "playing" or self.identity != identity or frame.sequence < self.last_sequence
                or x["day"] != 1 or x["phase"] != "day" or not .29999 <= x["clock"] < .57):
            raise ValueError("Morning interrupted or owner changed")
        if frame.sequence == self.last_sequence:
            return
        self.last_sequence = frame.sequence
        tick = min(END, round((x["clock"] - .30) * 1800))
        current = int(x["item.bandage"] > 0) + 2 * int(x["works"] >= 2 and not x["need_field"])
        if self.samples and tick < self.samples[-1][0]:
            raise ValueError("Nonmonotone game clock")
        if self.samples and tick == self.samples[-1][0]:
            self.samples[-1][1] = current
        else:
            self.samples.append([tick, current])
        self.closed = tick == END

    def export(self):
        if not self.closed:
            raise ValueError("Opening observations not complete")
        _, role, trade = self.identity
        row = dict(role=role, trade=trade, chosen=self.controller.chosen, samples=self.samples)
        score(row, self.controller.policy)
        return row


def counts(players, policy):
    """All villagers are in the denominator, even when a pledge took priority."""
    total = dict(morning_eligible=0, morning_seats=0, morning_ready=0, morning_work=0, morning_kit=0)
    for player in players:
        row = player["morning"]
        scores = score(row, policy)
        if row["role"] != player["summary"]["role"]:
            raise ValueError("Morning role mismatch")
        if row["role"] == "villager":
            total["morning_seats"] += 1
            if row["chosen"] is not None:
                first = player["learn"]["transitions"][0]
                if (first["action"] != row["chosen"] or tuple(first["legal"]) != ACTIONS
                        or player["actions"][0]["goal"] != row["chosen"]
                        or player["learn"]["decisions"][0]["source"] != "local"):
                    raise ValueError("Chosen opening and executed goal differ")
                total["morning_eligible"] += 1
            for key, value in scores.items():
                total["morning_" + key] += value
    return total


def check_assignment(players, seed, choices):
    for slot, player in enumerate(players):
        if choices is None:
            if "morning" in player or "first_jobs" in player:
                raise ValueError("Unscheduled opening policy")
        elif (player.get("first_jobs") != choices or
              player.get("morning", {}).get("trade") != trade(seed, slot)):
            raise ValueError("First-job assignment or profession mismatch")
