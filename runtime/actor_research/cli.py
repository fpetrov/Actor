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
                                 ("robust", "repeat Relay against a bidding team with CPU neural policies")]:
        study = sub.add_parser(command, help=description)
        study.add_argument("--config", type=Path, required=True)
        study.add_argument("--output", type=Path, required=True)
    check = sub.add_parser("verify", help="verify a completed directory against its checksums")
    check.add_argument("path", type=Path)
    args = p.parse_args(argv)
    if args.command == "verify":
        check = verify(args.path)
        print(f"Verified {len(check['files_sha256'])} files")
    else:
        if args.command == "relay":
            from .competition import execute
        elif args.command == "induce":
            import asyncio
            from . import induction
            def execute(config, output):
                return asyncio.run(induction.execute(config, output))
        elif args.command == "robust":
            import torch
            from .robustness import execute
            torch.set_num_threads(1)
        execute(read_json(args.config), args.output)
        verify(args.output)
        print(f"Verified {args.output / 'report.json'}")


if __name__ == "__main__":
    main()
