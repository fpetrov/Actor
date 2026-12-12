"""Explicit local studies. No implicit access to remote models or public rooms."""
from __future__ import annotations

import argparse
from pathlib import Path

from .artifacts import read_json, verify


def main(argv=None):
    p = argparse.ArgumentParser(prog="actor-research")
    sub = p.add_subparsers(dest="command", required=True)
    for command, description in [("relay", "run a paired Relay study on CPU"),
                                 ("induce", "learn, validate and reload portable delivery recipes"),
                                 ("robust", "repeat Relay against a bidding team with CPU neural policies"),
                                 ("testimony", "measure the impact of correlated and misleading reports"),
                                 ("language", "compare frozen language guidance on Relay and generated items")]:
        study = sub.add_parser(command, help=description)
        study.add_argument("--config", type=Path, required=True)
        study.add_argument("--output", type=Path, required=True)
        if command == "language":
            study.add_argument("--allow-remote", action="store_true", help="enable bounded Codex choices")
            study.add_argument("--local", type=Path, help="use verified offline Qwen weights")
            study.add_argument("--replay", type=Path, help="score a previous run without providers")
    check = sub.add_parser("verify", help="verify a completed directory against its checksums")
    check.add_argument("path", type=Path)
    args = p.parse_args(argv)
    if args.command == "verify":
        check = verify(args.path)
        print(f"Verified {len(check['files_sha256'])} files")
    else:
        if args.command == "relay":
            from .competition import execute
        elif args.command == "testimony":
            from .testimony import execute
        elif args.command == "induce":
            import asyncio
            from . import induction
            def execute(config, output):
                return asyncio.run(induction.execute(config, output))
        elif args.command == "language":
            import asyncio
            from . import language
            def execute(config, output):
                return asyncio.run(language.execute(config, output, allow_remote=args.allow_remote,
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
