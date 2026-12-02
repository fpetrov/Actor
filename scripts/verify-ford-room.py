#!/usr/bin/env python3
"""Exercise real Ford clients against one room and keep independent receipts."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import time


def options():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=["motion", "craft", "game"])
    parser.add_argument("output", type=Path, help="New directory for per-player logs, JSON and optional screenshots")
    parser.add_argument("--player", type=Path, required=True, help="Path to the built player executable")
    parser.add_argument("--api", required=True, help="Room broker URL, including its path prefix")
    parser.add_argument("--room-name", default="Ford verification")
    parser.add_argument("--seats", type=int, default=2, choices=range(2, 9))
    parser.add_argument("--seconds", type=int, default=24, help="Duration of movement sampling")
    parser.add_argument("--timeout", type=int, default=210, help="Maximum seconds after all clients launch")
    parser.add_argument("--draw", action="store_true", help="Show the first player's Metal window and capture eight bearings")
    parser.add_argument("--dtls-ca", type=Path, help="CA for a separately configured private broker")
    args = parser.parse_args()
    if args.scenario != "motion" and args.seats != 2:
        parser.error("Craft and game fixtures expect exactly two players")
    if args.seconds < 1 or args.timeout <= args.seconds:
        parser.error("Use a positive sample duration and a longer timeout")
    args.player = args.player.resolve(strict=True)
    args.output = args.output.resolve()
    if args.dtls_ca:
        args.dtls_ca = args.dtls_ca.resolve(strict=True)
    return args


def launch(args, number, code):
    log = args.output / f"client-{number}.log"
    receipt = args.output / f"client-{number}.json"
    command = [str(args.player), "-job-worker-count", "1", "-logFile", str(log)]
    if args.draw and number == 1:
        command.extend(["-screen-width", "1280", "-screen-height", "720", "-screen-fullscreen", "0",
                        "--ford-screen-proof", str(args.output / "frames")])
    else:
        command.extend(["-batchmode", "-nographics"])
    command.extend(["--ford-api", args.api, "--ford-name", f"Путник {number}", "--ford-capacity", str(args.seats)])
    if args.dtls_ca:
        command.extend(["--ford-dtls-ca", str(args.dtls_ca)])
    command.extend(["--ford-join", code] if code else ["--ford-create", args.room_name])
    command.extend([f"--ford-{args.scenario}-proof", str(receipt)])
    if args.scenario == "motion":
        command.extend(["--ford-motion-quorum", str(args.seats), "--ford-motion-seconds", str(args.seconds)])
    return subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def wait_for_owner(directory, owner):
    log = directory / "client-1.log"
    until = time.monotonic() + 85
    while time.monotonic() < until:
        if owner.poll() is not None:
            raise RuntimeError(f"Owner exited before admission. See {log}")
        if log.exists():
            match = re.search(r"FORD_ADMITTED seat=\d+ code=([A-Z2-9]{6})", log.read_text(errors="replace"))
            if match:
                return match.group(1)
        time.sleep(.25)
    raise TimeoutError(f"Owner did not reach admission. See {log}")


def collect_results(args, clients):
    until = time.monotonic() + args.timeout
    receipts = [args.output / f"client-{n}.json" for n in range(1, len(clients) + 1)]
    while time.monotonic() < until:
        for process, path in zip(clients, receipts):
            if process.poll() is not None and not path.is_file():
                raise RuntimeError(f"Client exited without its receipt. See {path.with_suffix('.log')}")
        if all(path.is_file() for path in receipts):
            try:
                return [json.loads(path.read_text()) for path in receipts]
            except json.JSONDecodeError:
                pass  # A peer may still be flushing its last receipt.
        time.sleep(.3)
    raise TimeoutError(f"Missing receipts in {args.output}")


def main():
    args = options()
    args.output.mkdir(parents=True, exist_ok=False)
    clients = []
    try:
        clients.append(launch(args, 1, None))
        code = wait_for_owner(args.output, clients[0])
        print(f"Admitted to room {code}", flush=True)
        for number in range(2, args.seats + 1):
            clients.append(launch(args, number, code))
            time.sleep(.15)
        results = collect_results(args, clients)
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return 0 if all(r.get("passed") is True for r in results) else 1
    finally:
        for client in clients:
            if client.poll() is None:
                client.terminate()
        for client in clients:
            try:
                client.wait(timeout=5)
            except subprocess.TimeoutExpired:
                client.kill()
                client.wait()


if __name__ == "__main__":
    raise SystemExit(main())
