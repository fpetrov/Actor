"""Explicit local studies. No implicit access to remote models or public rooms."""
from __future__ import annotations

import argparse
from pathlib import Path

from .artifacts import read_json, verify


def main(argv=None):
    p = argparse.ArgumentParser(prog="actor-research")
    sub = p.add_subparsers(dest="command", required=True)
    relay = sub.add_parser("relay", help="run a paired Relay study on CPU")
    relay.add_argument("--config", type=Path, required=True)
    relay.add_argument("--output", type=Path, required=True)
    check = sub.add_parser("verify", help="verify a completed directory against its checksums")
    check.add_argument("path", type=Path)
    args = p.parse_args(argv)
    if args.command == "verify":
        check = verify(args.path)
        print(f"Verified {len(check['files_sha256'])} files")
    if args.command == "relay":
        from .competition import execute
        execute(read_json(args.config), args.output)
        verify(args.output)
        print(f"Verified {args.output / 'report.json'}")


if __name__ == "__main__":
    main()
