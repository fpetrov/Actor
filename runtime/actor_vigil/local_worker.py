"""Isolated optional scorer. Only known situations and eight flags cross the pipe."""
from __future__ import annotations

from pathlib import Path
import sys

from actor_autonomy.inference import Cue
from .counsel import SITUATIONS

FIELDS = ("field", "marked", "work", "aid", "partners", "sight", "suspicion", "conflict")
MAX_INPUT = 1024
CALLS = 6
MAX_LINE = 80


def request(cue):
    scene = SITUATIONS.get(cue.task)
    if (not scene or cue.options != scene.actions or set(cue.facts) != set(FIELDS)
            or any(type(v) is not bool for v in cue.facts.values())):
        raise ValueError("Invalid local situation")
    flags = "".join("1" if cue.facts[field] else "0" for field in FIELDS)
    return f"{cue.task} {flags}\n".encode("ascii")


def parse(line):
    if not line.endswith(b"\n") or len(line) > MAX_LINE:
        raise ValueError("Invalid line")
    task, flags = line[:-1].decode("ascii").split(" ")
    if task not in SITUATIONS or len(flags) != len(FIELDS) or set(flags) - set("01"):
        raise ValueError("Invalid situation or flags")
    return Cue(task, SITUATIONS[task].actions,
               {k: v == "1" for k, v in zip(FIELDS, flags, strict=True)})


def score(engine, line):
    from actor_research.live import question
    from actor_research.strategy import decode

    cue = parse(line)
    case = question(cue, 3371)
    reply = engine.answer([case], "evidence")
    if (reply.status != "completed" or reply.tools != 0 or set(reply.choices) != {"q00"}
            or reply.choices["q00"] not in tuple("ABCDEF"[:len(cue.options)])):
        raise ValueError("Invalid local choice")
    choice = cue.options.index(decode(case, reply.choices["q00"]))
    tokens = reply.usage["input_tokens"]
    if type(tokens) is not int or not 1 <= tokens <= MAX_INPUT or tokens != reply.usage["total_tokens"]:
        raise ValueError("Invalid local usage")
    return f"{choice} {tokens}\n".encode("ascii")


def response(cue, line):
    if len(line) > MAX_LINE or not line.endswith(b"\n"):
        raise ValueError("Incomplete local decision")
    choice, cost = line[:-1].split(b" ")
    if (len(choice) != 1 or not choice.isdigit() or int(choice) >= len(cue.options)
            or not cost.isdigit() or not 1 <= int(cost) <= MAX_INPUT):
        raise ValueError("Invalid local decision")
    return cue.options[int(choice)], int(cost)


def serve(engine, reader, writer, *, seats=None):
    if seats is not None and (type(seats) is not int or not 1 <= seats <= 8):
        raise ValueError("Use one to eight participants")
    # A room-scoped worker echoes a strictly increasing request number.
    # It does not receive seat IDs or keep state between the prompts.
    version = "v1" if seats is None else "v2"
    writer.write(f"{version} {engine.device}\n".encode("ascii"))
    writer.flush()
    for step in range(1, CALLS * (seats or 1) + 1):
        line = reader.readline(MAX_LINE + 1)
        if not line:
            break
        tag = b"" if seats is None else f"{step} ".encode("ascii")
        if not line.startswith(tag) or len(line) > MAX_LINE:
            raise ValueError("Unexpected local request number or length")
        writer.write(tag + score(engine, line[len(tag):]))
        writer.flush()


def main(folder, seats=None):
    import torch
    from actor_research.providers import LocalChoice

    device = "mps" if torch.backends.mps.is_available() else "cpu"
    # LocalChoice verifies the pinned snapshot before either tokenizer or model
    # construction. Loading weights is never charged as a game inference.
    engine = LocalChoice(Path(folder), threads=2, device=device)
    serve(engine, sys.stdin.buffer, sys.stdout.buffer, seats=seats)


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3) or len(sys.argv) == 3 and sys.argv[2] not in tuple("12345678"):
        raise SystemExit("Expected a local model directory and optional participant count")
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) == 3 else None)
