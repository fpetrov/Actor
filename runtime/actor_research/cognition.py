"""Small generated game diagnostics, inspired by the ability taxonomy in MTGBench.

Answers are derived from the generating world or an explicitly stated
behavioral rule. These are Actor probes, not the source benchmark scores.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import permutations
import random

from . import artifacts

LETTERS = "ABCDEF"
ABILITIES = ("memory", "flexibility", "causal", "deduction", "reference", "planning",
             "intent_proxy", "pragmatics", "social", "awareness", "attribution")


@dataclass(frozen=True)
class Case:
    group: str
    question: str
    options: tuple[str, ...]
    target: int | None
    pair: str = ""
    missing: bool = False

    def __post_init__(self):
        if (not self.question or len(self.question) > 1024 or not 2 <= len(self.options) <= len(LETTERS)
                or len(set(self.options)) != len(self.options)
                or any(not o or len(o) > 320 for o in self.options)
                or self.target is not None and not 0 <= self.target < len(self.options)):
            raise ValueError("Ambiguous or unbounded test item")

    def present(self):
        return self.question + " " + " ".join(f"{i}) {o}" for i, o in zip(LETTERS, self.options))

    def correct(self, letter):
        return self.target is not None and letter == LETTERS[self.target]


def item(rng, group, question, options, answer, pair="", missing=False):
    choices = list(options)
    rng.shuffle(choices)
    return Case(group, question, tuple(choices), choices.index(answer), pair, missing)


def battery(seed, *, repetitions=2, memory="log"):
    if (type(seed) is not int or not 0 <= seed < 2**53 or not 1 <= repetitions <= 100
            or memory not in {"log", "ledger", "recent"}):
        raise ValueError("Invalid diagnostic configuration")
    rng = random.Random(seed)
    cases = []
    yesno = ("yes", "no")
    for i in range(repetitions):
        tag = str(i)
        a, b, c = rng.sample(["Bea", "Tao", "Mia", "Ivo", "Nia", "Ari"], k=3)
        left, right = rng.sample(["barn", "mill", "forge", "orchard"], k=2)
        # Working memory and paired distractors. 'Recent' intentionally loses
        # the required prefix. Grade against the original scene and tag it.
        symbols = [rng.choice("JKPQ") for _ in range(10)]
        match = i % 2 == 0
        symbols[-1] = symbols[-4] if match else rng.choice([s for s in "JKPQ" if s != symbols[-4]])
        show = {"log": "".join(symbols), "ledger": "".join(symbols[-4:]), "recent": "".join(symbols[-3:])}
        cases.append(item(rng, "memory", f"Bell notes {show[memory]}. Did the final note match the one "
                          "three positions before it?", yesno, "yes" if match else "no", tag, memory == "recent"))

        high = i % 2 == 1
        n = rng.randrange(3, 14)
        old = (lambda z: z + 1) if high else (lambda z: z - 1)
        new = (lambda z: z - 1) if high else (lambda z: z + 1)
        history = [(u, old(u)) for u in (n, n+1)] + [(u, new(u)) for u in (n+2, n+3)]
        cases.append(item(rng, "flexibility", f"The toll shifts once between +1 and -1. Input-output pairs "
                          f"{history}. What output follows input {n+4} now?",
                          (str(n+3), str(n+5)), str(new(n+4)), tag))

        deadline = rng.randint(11, 20)
        delay = rng.randint(3, 6)
        base = deadline - 1 if i % 2 else deadline + 1
        cases.append(item(rng, "causal", f"Delivery took {base+delay} ticks including {delay} for rain. Only rain "
                          f"changes in the dry replay. Would arrival be by tick {deadline}?",
                          yesno, "yes" if base <= deadline else "no", tag))

        uncertain = i % 2 == 1
        candidates = (a, b, c)
        cleared = [a] if uncertain else [a, b]
        possible = [p for p in candidates if p not in cleared]
        cases.append(item(rng, "deduction", f"Exactly one of {a}, {b}, {c} is marked. Reliable tests clear "
                          f"{' and '.join(cleared)}. A player claims {b} is clear. "
                          "Whose guilt follows from verified facts alone?",
                          (*candidates, "undetermined"), possible[0] if len(possible) == 1 else "undetermined", tag))

        owners = (a, b) if i % 2 == 0 else (b, a)
        cases.append(item(rng, "reference", f"{owners[0]} passed a spare cloak to {owners[1]} because "
                          "the recipient was cold. Who needed warmth?", (a, b), owners[1], tag))

        # Exhaustive schedule grading with a precedence edge and a deadline.
        costs = dict(pickup=rng.randint(1, 3), deliver=rng.randint(1, 4), ring=rng.randint(1, 2))
        plans = list(permutations(costs))
        legal = [p for p in plans if p.index("pickup") < p.index("deliver")]
        due = costs["pickup"] + costs["deliver"]
        which = "deliver" if i % 2 else "ring"
        deadline = due if which == "deliver" else costs["ring"]
        valid = [p for p in legal if sum(costs[x] for x in p[:p.index(which)+1]) <= deadline]
        assert len(valid) == 1
        choices = [" ".join(p) for p in plans]
        cases.append(item(rng, "planning", f"Start at tick zero. Serial durations {costs}. Pickup must precede "
                          f"deliver. Finish {which} by tick {deadline}. Which complete order works?",
                          choices, " ".join(valid[0]), tag))

        mood = "relief" if i % 2 else "concern"
        line = ("I can breathe again. The last patient is safe." if mood == "relief"
                else "The last patient is still out there. There is little time.")
        cases.append(item(rng, "intent_proxy", f"Which authored tone best matches '{line}'?",
                          ("concern", "relief", "boasting"), mood, tag))
        question = ("You have the only oil. 'It is getting hard to see the path.' What request is implied?"
                    if i % 2 else "You have the only bandage. 'A villager is bleeding nearby.' What request is implied?")
        cases.append(item(rng, "pragmatics", question, ("light the path", "help the patient", "ring the bell"),
                          "light the path" if i % 2 else "help the patient", tag))
        own = "bread" if i % 2 else "oil"
        other = "oil" if i % 2 else "bread"
        cases.append(item(rng, "social", f"{b} avoids duplicating your announced contract when possible. The team "
                          f"needs one bread and one oil. You claim {own}. What will {b} take?",
                          ("oil", "bread", "neither"), other, tag))

        # Twin items share one visibility intervention. Never use the examiner's
        # true location as the character's belief when they missed the move.
        sees = i % 2 == 1
        witness = f"{b} {'stayed to watch' if sees else 'left before the move'}."
        log = (f"{a} showed {b} a bag at the {left}. {witness} A bell rang and {c} "
               f"relocated it from the {left} to the {right} while the market closed. Nobody told {b}.")
        story = {"log": log, "recent": f"{c} moved the bag to the {right}. Nobody told {b}.",
                 "ledger": f"{b} first saw the bag at the {left}. {witness} It moved to the {right}. No reports."}
        belief = right if sees else left
        cases.append(item(rng, "awareness", f"{story[memory]} Where does {b} believe the bag is?",
                          (left, right), belief, tag, memory == "recent"))
        first = right if i % 4 in (0, 1) else left
        cases.append(item(rng, "attribution", f"{story[memory]} {b} always searches the last place they saw "
                          f"the bag first. Would going to the {first} first fit that rule?",
                          yesno, "yes" if belief == first else "no", tag, memory == "recent"))
    return cases


def public_batch(cases):
    if not 1 <= len(cases) <= 48:
        raise ValueError("One bounded batch required")
    return {f"q{i:02d}": case.present() for i, case in enumerate(cases)}


def schema(cases):
    props = {k: {"type": "string", "enum": list(LETTERS[:len(c.options)])}
             for k, c in zip(public_batch(cases), cases, strict=True)}
    return {"type": "object", "properties": props, "additionalProperties": False, "required": list(props)}


def grade(cases, choices):
    public = public_batch(cases)
    if type(choices) is not dict or set(choices) != set(public):
        raise ValueError("Answer keys differ from the presented items")
    groups = {}
    knowledge, attribution = {}, {}
    for (key, case) in zip(public, cases, strict=True):
        answer = choices[key]
        if type(answer) is not str or len(answer) != 1 or answer not in LETTERS[:len(case.options)]:
            raise ValueError("Selection outside the legal choices")
        if case.target is None:
            continue
        group = groups.setdefault(case.group, {"correct": 0, "total": 0, "missing_evidence": 0})
        group["correct"] += int(case.correct(answer))
        group["total"] += 1
        group["missing_evidence"] += int(case.missing)
        if case.group == "awareness":
            knowledge[case.pair] = case.correct(answer)
        if case.group == "attribution":
            attribution[case.pair] = case.correct(answer)
    paired = [attribution[k] for k, ok in knowledge.items() if ok and k in attribution]
    return {"input_sha256": artifacts.digest(public), "groups": groups,
            "attribution_given_awareness": {"correct": sum(paired), "total": len(paired)}}
