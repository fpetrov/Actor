"""Explicit local studies. No implicit access to remote models or public rooms."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .artifacts import archive, match, read_json, verify


def main(argv=None):
    p = argparse.ArgumentParser(prog="actor-research")
    sub = p.add_subparsers(dest="command", required=True)
    for command, description in [("relay", "run a paired Relay study on CPU"),
                                 ("assignment", "measure task coverage under incomplete observations"),
                                 ("duel", "compare private control and public replies in PettingZoo"),
                                 ("simultaneous", "compare paired AEC and joint steps under policy delays"),
                                 ("frontier", "revisit public prefixes to cover unknown actions"),
                                 ("induce", "learn, validate and reload portable delivery recipes"),
                                 ("robust", "repeat Relay against a bidding team with CPU neural policies"),
                                 ("testimony", "measure the impact of correlated and misleading reports"),
                                 ("counsel", "record or replay bounded social strategies for Vigil"),
                                 ("language", "compare frozen language guidance on Relay and generated items")]:
        study = sub.add_parser(command, help=description)
        study.add_argument("--config", type=Path, required=True)
        study.add_argument("--output", type=Path, required=True)
        if command in ("language", "counsel"):
            study.add_argument("--allow-remote", action="store_true", help="enable bounded Codex choices")
            study.add_argument("--local", type=Path, help="verified model directory, or parent for multiple models")
            study.add_argument("--replay", type=Path, help="score a previous run without providers")
    intents = sub.add_parser("intents", help="compare or replay local bilingual speech classifiers")
    intents.add_argument("--data", type=Path, required=True)
    intents.add_argument("--output", type=Path, required=True)
    intents.add_argument("--mini", type=Path, help="verified bundled MiniLM model directory")
    intents.add_argument("--local", type=Path, help="verified offline Qwen3-0.6B directory")
    intents.add_argument("--device", choices=("cpu", "mps"), default="cpu")
    intents.add_argument("--replay", type=Path)
    check = sub.add_parser("verify", help="verify a completed directory against its checksums")
    check.add_argument("path", type=Path)
    publish = sub.add_parser("archive", help="copy config and report to a new local directory")
    publish.add_argument("path", type=Path)
    publish.add_argument("--output", type=Path, required=True)
    publish.add_argument("--include", action="append", default=[], metavar="FILE",
                         help="add a verified file by name, repeat for more")
    compare = sub.add_parser("match", help="compare a deterministic replay with saved checksums")
    compare.add_argument("reference", type=Path)
    compare.add_argument("replay", type=Path)
    compare.add_argument("--include", action="append", default=[], metavar="FILE",
                         help="also match this file in the replay, even if omitted in the reference")
    usage = sub.add_parser("usage", help="audit measured language work and optionally price it offline")
    usage.add_argument("path", type=Path)
    usage.add_argument("--probe", action="append", help="restrict to this named batch, repeat for an ensemble")
    usage.add_argument("--matches", type=int, default=1, help="amortise each selected batch over this many games")
    usage.add_argument("--prices", type=Path, help="explicit per-million rate sheet in one currency")
    args = p.parse_args(argv)
    if args.command == "usage":
        from .usage import Prices, audit
        prices = Prices.model_validate(read_json(args.prices)) if args.prices else None
        result = audit(args.path, probes=args.probe, matches=args.matches, prices=prices)
        print(json.dumps(result, indent=2, sort_keys=True))
    elif args.command == "verify":
        check = verify(args.path)
        print(f"Verified {len(check['files_sha256'])} files. Omitted {len(check.get('omitted_sha256', {}))}.")
    elif args.command == "archive":
        result = archive(args.path, args.output, include=args.include)
        print(f"Copied {len(result['files_sha256'])} files. Omitted {len(result['omitted_sha256'])}.")
    elif args.command == "match":
        count = match(args.reference, args.replay, include=args.include)
        print(f"Matched {count} files by SHA-256.")
    elif args.command == "intents":
        from .intents import execute
        execute(args.data, args.output, mini=args.mini, local=args.local, device=args.device,
                replay=args.replay)
        verify(args.output)
        print(f"Verified {args.output / 'report.json'}")
    else:
        if args.command == "relay":
            from .competition import execute
        elif args.command == "assignment":
            from .assignment import execute
        elif args.command == "testimony":
            from .testimony import execute
        elif args.command in ("induce", "duel", "frontier", "simultaneous"):
            import asyncio
            if args.command == "induce":
                from . import induction as task
            elif args.command == "frontier":
                from . import frontier as task
            elif args.command == "simultaneous":
                from . import simultaneous as task
            else:
                from . import duel as task
            def execute(config, output):
                return asyncio.run(task.execute(config, output))
        elif args.command in ("language", "counsel"):
            import asyncio
            if args.command == "language":
                from . import language as study_module
            else:
                from . import strategy as study_module
            def execute(config, output):
                return asyncio.run(study_module.execute(config, output, allow_remote=args.allow_remote,
                                                       local=args.local, replay=args.replay))
        elif args.command == "robust":
            import torch
            from .robustness import execute
            torch.set_num_threads(1)
        execute(read_json(args.config), args.output)
        verify(args.output)
        print(f"Verified {args.output / 'report.json'}")


if __name__ == "__main__":
    main()
