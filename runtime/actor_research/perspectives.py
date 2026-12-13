"""Postgame tests on the semantic receipts of one owner at a time.

Do not import this module into a participant. The audience model intentionally
has no way to read its subject's receipts, allegiance, actual vote or posterior.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math

from actor_vigil import pb
from actor_vigil.dialogue import Statement
from actor_vigil.events import ANONYMOUS, SIGHTS, VOICES
from actor_vigil.social_memory import Ledger, Receipt, MEMORIES

from . import bells


@dataclass(frozen=True)
class Estimate:
    risk: dict[int, float]
    suspect: int

    def difference(self, other):
        if self.risk.keys() != other.risk.keys():
            raise ValueError("Estimate for a different observer")
        return sum((value - other.risk[k])**2 for k, value in self.risk.items())

    def brier(self, culprit):
        if culprit not in self.risk:
            raise ValueError("Missing candidate")
        return sum((value - int(k == culprit))**2 for k, value in self.risk.items())


def replay_ledger(observer, roster, events, memory, *, audit=False, role="villager"):
    """Recompute beliefs from the recorded types. Score fields are used only in an audit."""
    watch = pb.WatchObservation(role=role, stamp={"round": 1, "day": 1},
        earshot={"self": observer, "participants": [{"ref": r, "name": str(r)} for r in sorted(roster)]})
    book = Ledger(watch, "debrief", memory=memory)
    last = last_revision = 0
    for e in events:
        if not (type(e["number"]) is int and e["number"] > last and type(e["revision"]) is int
                and e["revision"] >= last_revision and type(e["day"]) is int and e["day"] >= book.day):
            raise ValueError("Unordered private receipt")
        last, last_revision = e["number"], e["revision"]
        if e["day"] > book.day:
            book._reset_day(e["day"])
        r = Receipt(last, e["day"], 0., e["voice"], e["source"], e["target"],
                    Statement(e["intent"], e["subject"]))
        if audit:
            validate_access(observer, roster, r)
        # Use the recorded semantic choice. No name recovery, text generation
        # or reconstruction of a conversation is needed for the evidence model.
        book.last = last
        book.turns.append(r)
        book._record(r)
        if audit:
            expected = book.events[-1]
            for key, value in expected.items():
                agrees = (math.isclose(value, e[key], abs_tol=1e-6) if type(value) is float
                          else value == e[key])
                if not agrees:
                    raise ValueError(f"Private belief replay disagrees on {key}")
    return book


def inference(observer, roster, events, memory, *, audit=False, role="villager"):
    book = replay_ledger(observer, roster, events, memory, audit=audit, role=role)
    return Estimate(dict(book.estimates), book.suspect())


def validate_access(observer, roster, receipt):
    """Check structural privacy rules. Positions require the native delivery tests."""
    r = receipt
    if not all(type(ref) is int and 0 <= ref <= 64 for ref in (r.speaker, r.subject, r.target)):
        raise ValueError("Invalid participant reference")
    if r.mode in SIGHTS:
        if (r.intent != r.mode or r.target or r.speaker != r.subject
                or (r.mode in ANONYMOUS) != (r.subject == 0)
                or r.mode in ("sight_marked", "sight_clear") and r.subject == observer
                or r.subject and r.subject not in roster and r.mode != "sight_clear"):
            raise ValueError("Invalid private sight")
    elif (r.mode not in VOICES | {"council"} or not r.speaker or r.speaker == r.target
          or r.mode == "council" and r.target
          or r.mode == "aside" and (r.target not in roster or observer not in (r.speaker, r.target))):
        raise ValueError("Impossible recipient or channel")


def shadow(observer, candidate, roster, events, memory):
    """Predict a potential civilian's posterior just before voting.

    The candidate is hypothetical, even when they are the actual marked player.
    All inputs other than the public roster belong to the observer. A common
    meeting and an explicitly addressed statement give evidence of access.
    A private sight is never transferred.
    """
    if observer == candidate or not {observer, candidate} <= set(roster):
        raise ValueError("Require distinct participants")
    choices = set(roster) - {candidate}
    uniform = inference(candidate, roster, (), memory)
    words = [e for e in events if e["voice"] not in SIGHTS]
    shared = [e for e in words if e["voice"] == "council" or candidate in (e["source"], e["target"])]
    # A naive forecast projects the observer's own suspicion, renormalized
    # after ruling out self for the hypothetical listener.
    own = inference(observer, roster, events, memory).risk
    total = sum(own.get(k, 0.) for k in choices)
    copy = uniform
    if total > 0:
        values = {k: own.get(k, 0.) / total for k in sorted(choices)}
        best = max(values, key=values.get)
        copy = Estimate(values, best if values[best] >= .64 else 0)
    return {
        "prior": uniform, "self_projection": copy,
        "all_words": inference(candidate, roster, words, memory),
        "shared": inference(candidate, roster, shared, memory),
    }


def removals(events, roster, culprit):
    """Filter the observer's receipts only. Downstream actions stay fixed."""
    for name, omit in (
        ("player_words", lambda e: e["voice"] not in SIGHTS and e["source"] in roster),
        ("npc_words", lambda e: e["voice"] not in SIGHTS and e["source"] not in roster),
        ("marked_words", lambda e: e["voice"] not in SIGHTS and e["source"] == culprit),
        ("overheard", lambda e: e["overheard"]),
        ("asides", lambda e: e["voice"] == "aside"),
        ("council", lambda e: e["voice"] == "council"),
        ("street", lambda e: e["voice"] not in SIGHTS and e["voice"] != "council"),
        ("denials", lambda e: e["intent"] == "deny"),
        ("sight", lambda e: e["voice"] in SIGHTS),
    ):
        yield name, [e for e in events if e["echo"] or not omit(e)]


def verify_replay(p, roster, memory):
    estimate = inference(p["ref"], roster, p["events"], memory, audit=True, role=p["summary"]["role"])
    recorded = {int(k): v for k, v in p["estimates"].items()}
    if (estimate.suspect != p["suspect"] or estimate.risk.keys() != recorded.keys() or
            not all(math.isclose(v, recorded[k], abs_tol=1e-6) for k, v in estimate.risk.items())):
        raise ValueError("Unreproduced final probability or suspicion")
    return estimate


def perceptions(people, culprit, memory):
    """Calculate within-receipt contrasts and paired, pre-vote forecasts."""
    roster = tuple(sorted(p["ref"] for p in people))
    counts = Counter()
    ballots = {}
    for p in people:
        owner = p["ref"]
        truth = verify_replay(p, roster, memory)
        if owner == culprit:
            continue
        counts["viewers"] += 1
        counts["brier"] += truth.brier(culprit)
        for model in MEMORIES:
            retold = inference(owner, roster, p["events"], model)
            counts["replay_" + model] += retold.brier(culprit)
        for name, subset in removals(p["events"], roster, culprit):
            different = len(subset) != len(p["events"])
            alt = inference(owner, roster, subset, memory) if different else truth
            counts["exposed_" + name] += different
            counts["effect_" + name] += alt.brier(culprit) - truth.brier(culprit)
            counts["changed_" + name] += alt.suspect != truth.suspect
        for a in p["actions"]:
            if a["goal"] != "vote" or not a["ok"]:
                continue
            day = a["day"]
            if (day, owner) in ballots:
                raise ValueError("Two completed votes from a single observer in the same council")
            earlier = [e for e in p["events"] if e["revision"] <= a["revision"]]
            at_vote = inference(owner, roster, earlier, memory)
            ballots[day, owner] = earlier, at_vote, a["target"]
            counts["ballots"] += 1
            if a["target"] != 0 and a["target"] == at_vote.suspect:
                counts["endorsed"] += 1
                for name, subset in removals(earlier, roster, culprit):
                    if len(subset) != len(earlier) and inference(owner, roster, subset, memory).suspect != a["target"]:
                        counts["sensitive_" + name] += 1
                        counts["misled_" + name] += a["target"] != culprit

    for (day, owner), (seen, _, _) in ballots.items():
        for candidate in roster:
            if candidate == owner:
                continue
            # Compute first, even for an ineligible target. Only then use
            # the evaluator's private reference for scoring.
            predictions = shadow(owner, candidate, roster, seen, memory)
            if (day, candidate) not in ballots:
                continue
            _, actual, target = ballots[day, candidate]
            counts["forecast_pairs"] += 1
            for name, estimate in predictions.items():
                counts["forecast_error_" + name] += estimate.difference(actual)
                counts["forecast_vote_" + name] += estimate.suspect == target
    return counts


# A completion is observable activity consistent with a commitment.
# Reaching the belfry does not prove the bell rang. Distinguish these.
OFFERS = {
    "accept_kit": ("invite_kit", "kit", {"pledged_kit", "provision", "reserve"}),
    "accept_watch": ("invite_watch", "watch", {"observe"}),
    "accept_bell": ("invite_bell", "bell", {"convene"}),
    "along": ("stay", "stay", {"accompany"}),
}


def promises(p, culprit, *, credits=()):
    """Join an offer, a successful answer and a subsequent confirmed goal.

    One action cannot discharge two promises. Do not count earlier work,
    a neighbour's action, failure to reach a post or simply being equipped.
    """
    counts = Counter()
    observer = p["ref"]
    events = {e["number"]: e for e in p["events"]}
    used, echoes = set(), set()
    if len(events) != len(p["events"]):
        raise ValueError("Duplicate receipt in one earshot")
    for u in p["speech"]:
        choice = u["choice"]
        if u["status"] != "succeeded" or choice not in OFFERS:
            continue
        invite, task, goals = OFFERS[choice]
        offer = events.get(u["reply"])
        if (not offer or offer["intent"] != invite or offer["source"] != u["target"]
                or offer["target"] != observer or offer["day"] != u["day"]
                or offer["revision"] > u["revision"] or offer["echo"]):
            raise ValueError("Missing directed offer before an acceptance")
        echo = next((e for e in p["events"] if e["echo"] and e["source"] == observer
                     and e["number"] not in echoes and e["number"] > offer["number"]
                     and e["day"] == u["day"] and e["target"] == offer["source"]
                     and e["intent"] == choice and e["voice"] == u["voice"]
                     and e["revision"] >= u["revision"]), None)
        if echo is None:
            counts["missing_echo"] += 1
            continue
        echoes.add(echo["number"])
        candidates = [(i, a) for i, a in enumerate(p["actions"]) if i not in used
                      and (a["ok"] or a["goal"] == "convene" and i in credits)
                      and a["day"] == echo["day"] and a["revision"] >= echo["revision"]]
        if task == "bell" and any(a["goal"] == "keep_promise" for _, a in candidates):
            counts["belfry_visits"] += 1
        counts["pledges"] += 1
        counts["pledges_" + task] += 1
        counts["pledges_marked"] += observer == culprit
        counts["pledges_to_marked"] += u["target"] == culprit
        if task == "stay":
            escorts = [(i, a) for i, a in candidates if a["goal"] in goals]
            if not all("escort" in a for _, a in escorts) and set(p["allies"]) != {u["target"]}:
                # Older trajectories allow credit only for a unique possible partner.
                counts["ambiguous_escort"] += 1
                continue
            candidates = [(i, a) for i, a in escorts if a.get("escort", u["target"]) == u["target"]]
        action = next((i for i, a in candidates if a["goal"] in goals), None)
        if action is not None:
            used.add(action)
            counts["fulfilled"] += 1
            counts["fulfilled_" + task] += 1
            counts["fulfilled_marked"] += observer == culprit
    counts["assignment_at_end"] += bool(p["assignment"])
    for a in p["actions"]:
        if not a["ok"] or a["goal"] not in ("rescue", "answer"):
            continue
        call = events.get(a["heard_id"])
        linked = (call and call["day"] == a["day"] and call["revision"] <= a["revision"]
                  and call["intent"] in ("alarm", "request", "summon") and not call["echo"])
        if a["goal"] == "rescue":
            counts["rescues"] += 1
            counts["rescued_caller"] += bool(linked and call["intent"] == "alarm"
                                              and a["patient"] == call["source"])
        elif linked:
            counts["reached_call"] += 1
            counts["reached_overheard"] += call["overheard"]
    return counts


def evaluate(people, memory):
    if not (2 <= len(people) <= 8 and len({p["ref"] for p in people}) == len(people)
            and memory in MEMORIES and all(p["summary"]["exit"] == "terminated"
                and type(p["ref"]) is int and 1 <= p["ref"] <= 64 for p in people)):
        raise ValueError("Require a complete watch and an identified memory policy")
    marked = [p for p in people if p["summary"]["role"] in ("werewolf", "vampire")]
    winner = {p["summary"]["result"] for p in people}
    if (len(marked) != 1 or len(winner) != 1 or not winner <= {"village", "monster"}
            or sum(p["summary"]["role"] == "villager" for p in people) != len(people)-1):
        raise ValueError("Inconsistent teams or outcomes")
    counts = Counter(watches=1)
    _, credits = bells.reconcile(people)
    for p in people:
        role = p["summary"]["role"]
        stats = p["summary"]
        survived = p["profile"]["survival_s"]
        if (stats["won"] is not ((role == "villager") == (stats["result"] == "village"))
                or type(stats["survived"]) is not bool or not math.isfinite(survived)
                or not 0 <= survived <= stats["seconds"] + 1):
            raise ValueError("Invalid seat outcome or survival time")
        counts["seats_" + role] += 1
        counts["alive_" + role] += stats["survived"]
        counts["won_" + role] += stats["won"]
        counts["seconds_" + role] += survived
        counts["confirmed_" + role] += stats["confirmed"]
        counts["operations_" + role] += stats["operations"]
        counts["speeches_" + role] += sum(u["status"] == "succeeded" for u in p["speech"])
    if any(p["evicted"] for p in people):
        counts["incomplete_ledgers"] = 1
        return counts
    culprit = marked[0]["ref"]
    counts.update(perceptions(people, culprit, memory))
    for p in people:
        counts.update(promises(p, culprit, credits=credits.get(p["ref"], ())))
    return counts
