"""Council arithmetic from public totals and isolated, consenting test participants.

The recorder for a single seat only stores its own observation. Nothing here
feeds back into speech, voting or course selection.
"""
from __future__ import annotations

from collections import Counter
from itertools import combinations
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator


MODES = ("formal", "village", "monster", "both")

# Exact terminal strings for this adapter. A change to the official rules
# or language requires an explicit mapping before accepting the new run.
ENDINGS = {
    "Дозор остановил монстра": ("village", "stopped"),
    "Дозор дважды остановил монстра": ("village", "repelled"),
    "В деревне не осталось мирных жителей": ("monster", "fallen"),
    "Заказы готовы, утром нет новых погибших от ран": ("village", "ready"),
    "К рассвету в деревне остались неперевязанные раны": ("monster", "fallen"),
    "Заказы готовы, все жители пережили ночь": ("village", "ready"),
    "На сходе изгнали монстра": ("village", "expelled"),
    "После изгнания деревня потеряла перевес голосов": ("monster", "parity"),
    # Earlier clients named a werewolf regardless of the actual hidden form.
    "На сходе изгнали оборотня": ("village", "expelled"),
    "Оборотень сравнялся с деревней числом голосов": ("monster", "parity"),
}
WINNER = {reason: winner for winner, reason in ENDINGS.values()}
METRICS = (
    "verdicts", "winner_ties", "no_exile", "correct_exile", "innocent_exile",
    "council_size", "resident_votes", "resident_correct", "resident_mistakes", "resident_abstain",
    "controlled_correct", "controlled_mistakes", "controlled_abstain", "unverified_choices",
    "civilian_endorsements", "marked_endorsements", "formal_correct", "formal_mistakes",
    "informal_correct", "informal_mistakes", "all_correct", "all_correct_no_exile",
    "already_guaranteed", "one_switch", "several_switches", "at_best_tie", "outvoted",
    "ready_at_loss", *("ending_" + key for key in WINNER),
)
Handle = Annotated[int, Field(ge=1, le=255)]
Target = Annotated[int, Field(ge=0, le=255)]


def informal(mode, team):
    if mode not in MODES or team not in ("village", "monster"):
        raise ValueError("Unknown endorsement treatment")
    return mode in ("both", team)


def leaders(votes):
    """Index zero is the abstention count. Ties with abstention keep everyone."""
    highest = max(votes)
    return () if votes[0] == highest else tuple(i for i, n in enumerate(votes) if n == highest)


class Ballot(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")
    seats: list[Handle] = Field(min_length=2, max_length=255)
    votes: list[Target] = Field(min_length=2, max_length=255)
    self_ref: Handle
    own: Target
    expelled: Target
    tied: bool

    @property
    def tally(self):
        return [len(self.seats) - sum(self.votes), *self.votes]

    @model_validator(mode="after")
    def check(self):
        if (len(set(self.seats)) != len(self.seats) or len(self.seats) != len(self.votes)
                or self.self_ref not in self.seats or self.own == self.self_ref
                or self.own and self.own not in self.seats
                or sum(self.votes) > len(self.seats) or max(self.votes) >= len(self.seats)):
            raise ValueError("Invalid first council roster or ballots")
        eligible = tuple(self.seats[i-1] for i in leaders(self.tally))
        if self.tied != (len(eligible) > 1) or self.expelled not in (eligible or (0,)):
            raise ValueError("Verdict incompatible with vote totals")
        return self


class Record(BaseModel):
    model_config = Ballot.model_config
    informal: bool
    ballot: Ballot | None
    ending: str
    day: int = Field(ge=1)
    works: int = Field(ge=0, le=2)


class Observer:
    """One first council and one final result. Never persist names, words or locations."""

    def __init__(self, plain):
        self.plain = plain
        self.scope = None
        self.ballot = self.final = None
        self.voting = False

    def __call__(self, frame, view):
        if self.scope is None:
            self.scope = frame.boundary[:2]
        if frame.boundary[:2] != self.scope:
            raise ValueError("Mixed verdict owners or watches")
        w = view.watch
        if frame.status == "terminated":
            if (w.stamp.phase != "ended" or w.result_text not in ENDINGS
                    or ENDINGS[w.result_text][0] != frame.outcome):
                raise ValueError("Missing or unknown official terminal reason")
            final = (ENDINGS[w.result_text][1], w.stamp.day, w.works)
            if self.final is not None and self.final != final:
                raise ValueError("Changed ending")
            self.final = final
        elif w.stamp.day == 1 and view.phase in ("voting", "verdict"):
            self.voting = True
            if view.phase == "voting" or self.ballot is not None:
                return
            council = view.council
            seats = [s.person_ref for s in council.seats]
            if (not council.voted or not 1 <= council.self <= len(seats)
                    or not 0 <= council.condemned <= len(seats) or not 0 <= council.own_choice <= len(seats)
                    or any(s.number != i for i, s in enumerate(council.seats, 1))):
                raise ValueError("First council record unavailable")
            self.ballot = Ballot(seats=seats, votes=[s.votes for s in council.seats],
                                 self_ref=seats[council.self-1], own=([0]+seats)[council.own_choice],
                                 expelled=([0]+seats)[council.condemned], tied=council.tied)

    def export(self):
        if self.final is None or self.voting and self.ballot is None:
            raise ValueError("Incomplete watch or council judgment")
        reason, day, works = self.final
        return Record(informal=self.plain, ballot=self.ballot, ending=reason, day=day, works=works).model_dump()


def bound(tally, controlled, marked):
    """Fewest changed civilian decisions guaranteeing exclusion with other ballots fixed."""
    candidates = [i for i in controlled if i != marked]
    possible = False
    for n in range(len(candidates) + 1):
        for changed in combinations(candidates, n):
            after = tally.copy()
            after[marked] += n
            for previous in changed:
                after[previous] -= 1
            top = leaders(after)
            if top == (marked,):
                return "already_guaranteed" if not n else "one_switch" if n == 1 else "several_switches"
            possible |= marked in top
    return "at_best_tie" if possible else "outvoted"


def check_assignment(players, mode):
    for player in players:
        if mode is None:
            if "verdict" in player:
                raise ValueError("Unscheduled council measurement")
            continue
        team = "village" if player["summary"]["role"] == "villager" else "monster"
        if player.get("verdict", {}).get("informal") is not informal(mode, team):
            raise ValueError("Unexpected endorsement assignment")


def counts(players, monster):
    """Subtract controlled votes only after all guests have finished the watch."""
    records = [Record.model_validate(p["verdict"]) for p in players]
    result = Counter(dict.fromkeys(METRICS, 0))
    first = records[0]
    if (len({(r.ending, r.day, r.works) for r in records}) != 1
            or first.ending == "ready" and first.works != 2
            or any(WINNER.get(r.ending) != p["summary"]["result"] for p, r in zip(players, records, strict=True))):
        raise ValueError("Inconsistent server ending")
    result["ending_" + first.ending] = 1
    result["ready_at_loss"] = int(first.ending == "fallen" and first.works == 2)
    base = first.ballot
    public = None if not base else (base.seats, base.votes, base.expelled, base.tied)
    remaining = base.tally if base else []
    marked = 0 if not base else base.seats.index(monster) + 1
    civilians = []
    for p, record in zip(players, records, strict=True):
        me, ballot = p["ref"], record.ballot
        for s in p["speech"]:
            if s["choice"] != "accuse" or s["status"] != "succeeded" or s["day"] != 1:
                continue
            if (s.get("informal") is not record.informal or s["voice"] != "council" or s["subject"] == me
                    or not base or s["subject"] not in base.seats):
                raise ValueError("Invalid endorsement or missing public vote")
            result["marked_endorsements" if me == monster else "civilian_endorsements"] += 1
            form = "informal" if record.informal else "formal"
            result[form + ("_correct" if s["subject"] == monster else "_mistakes")] += 1
        attempts = [a for a in p["actions"] if a["day"] == 1 and a["goal"] == "vote"]
        if base is None and ballot is None and not attempts:
            continue
        if not ballot or ballot.self_ref != me or (ballot.seats, ballot.votes, ballot.expelled, ballot.tied) != public:
            raise ValueError("Incomplete or inconsistent public verdict")
        receipts = [a["target"] for a in attempts if a["ok"]]
        if receipts and receipts != [ballot.own]:
            raise ValueError("First ballot differs from confirmed command")
        result["unverified_choices"] += int(not receipts)
        position = ballot.seats.index(ballot.own) + 1 if ballot.own else 0
        remaining[position] -= 1
        if me != monster:
            civilians.append(position)
    if base is None:
        if first.day == 1 and first.ending in ("parity", "expelled"):
            raise ValueError("Council ended the watch but verdict is missing")
        return dict(result)
    participants = {p["ref"] for p in players}
    residents = len(base.seats) - len(players)
    if (min(remaining) < 0 or sum(remaining) != residents
            or any(remaining[i+1] > residents - int(ref not in participants)
                   for i, ref in enumerate(base.seats))):
        raise ValueError("Public totals cannot account for private votes")
    if ((base.expelled == monster) != (first.day == 1 and first.ending == "expelled")
            or first.day == 1 and first.ending == "parity" and (not base.expelled or len(base.seats) > 3)):
        raise ValueError("Council expulsion inconsistent with terminal cause")
    correct = civilians.count(marked)
    result.update(verdicts=1, council_size=len(base.seats), winner_ties=int(base.tied),
                  no_exile=int(not base.expelled), correct_exile=int(base.expelled == monster),
                  innocent_exile=int(base.expelled not in (0, monster)),
                  resident_votes=residents, resident_abstain=remaining[0], resident_correct=remaining[marked],
                  resident_mistakes=residents - remaining[0] - remaining[marked],
                  controlled_correct=correct, controlled_abstain=civilians.count(0),
                  controlled_mistakes=len(civilians) - correct - civilians.count(0),
                  all_correct=int(correct == len(civilians)),
                  all_correct_no_exile=int(correct == len(civilians) and base.expelled != monster))
    result[bound(base.tally, civilians, marked)] = 1
    return dict(result)
