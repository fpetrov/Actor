"""Bounded macOS Vigil process sampling. No arguments, messages or process IDs in the archive."""
from __future__ import annotations

import argparse
from collections import Counter
import math
from pathlib import Path
import re
import subprocess
import sys
import time

from actor_research import artifacts
import vigil_study


SPEC = "vigil.footprint.v1"
INTERVAL = 2


def seconds(clock):
    m = re.fullmatch(r"(?:(\d+)-)?(?:(\d+):)?(\d+):(\d\d)(?:\.(\d\d))?", clock)
    if not m or int(m[4]) >= 60:
        raise ValueError("Unknown time format")
    d, h, minute, s, cs = map(int, m.groups("0"))
    return ((d * 24 + h) * 60 + minute) * 6000 + 100 * s + cs


def match_lines(lines, player):
    found = {}
    for line in lines:
        pid, age, cpu, rss, binary = line.strip().split(maxsplit=4)
        if binary == str(player):
            if pid in found or not pid.isdecimal():
                raise ValueError("Unexpected process identifier")
            found[pid] = [seconds(age) // 100, seconds(cpu), int(rss)]
    return found


def query(*args):
    p = subprocess.run(args, text=True, capture_output=True, timeout=2, env={"LC_ALL": "C"})
    if p.returncode not in (0, 1) or p.stderr:
        raise ValueError("Cannot read Vigil process statistics")
    return p.stdout.splitlines()


def sample(player):
    ids = query("/usr/bin/pgrep", "-x", "Vigil")
    if not ids:
        return {}
    if len(ids) > 64 or any(not pid.isdecimal() for pid in ids):
        raise ValueError("Unexpected process list")
    return match_lines(query("/bin/ps", "-p", ",".join(ids), "-o", "pid=,etime=,time=,rss=,comm="), player)


def capture(player, intervals):
    rows, previous, n = [], {}, 0
    start = time.monotonic()
    for index in range(intervals + 1):
        due = start + INTERVAL * index
        if due > time.monotonic():
            time.sleep(max(0., due - time.monotonic()))
        current = sample(player)
        elapsed = round(1000 * (time.monotonic() - start))
        clients = []
        for pid, values in current.items():
            if pid not in previous:
                previous[pid] = n
                n += 1
            clients.append([previous[pid], *values])
        previous = {pid: previous[pid] for pid in current}
        rows.append([elapsed, sorted(clients)])
    return rows


def summary(cfg, rows):
    intervals = cfg["intervals"]
    if (cfg["study"] != SPEC or cfg["interval_s"] != INTERVAL or type(intervals) is not int
            or not 5 <= intervals <= 450 or len(rows) != intervals + 1):
        raise ValueError("Incomplete capture")
    prior, seen, first, peaks, counts = {}, set(), set(), [], Counter()
    cpu, overlap, last = 0, 0, -1
    for i, (elapsed, entries) in enumerate(rows):
        if (type(elapsed) is not int or elapsed <= last or not 0 <= elapsed - i * INTERVAL * 1000 <= 1500
                or len(entries) > 64):
            raise ValueError("Irregular samples")
        current = {}
        for slot, age, centis, rss in entries:
            if (not all(type(n) is int and 0 <= n <= 10**11 for n in (slot, age, centis, rss))
                    or slot in current or (slot not in prior and slot != len(seen))):
                raise ValueError("Unexpected process sample")
            if slot in prior:
                before, used, _ = prior[slot]
                if age < before or abs(1000 * (age - before) - (elapsed - last)) > 1500 or centis < used:
                    raise ValueError("Nonmonotone process counter")
                cpu += centis - used
                overlap += elapsed - last
            current[slot] = age, centis, rss
            seen.add(slot)
        if i == 0:
            first = set(current)
        counts[len(current)] += 1
        peaks.append(sum(rss for _, _, rss in current.values()))
        prior, last = current, elapsed
    duration = last - rows[0][0]
    if not seen or not overlap:
        raise ValueError("No ongoing Vigil process")
    rss = sorted(peaks)
    return dict(config_sha256=artifacts.digest(cfg), samples=len(rows), duration_ms=duration,
                active={str(n): counts[n] for n in sorted(counts)}, seen=len(seen), first=len(first),
                last=len(prior), throughout=len(first & prior.keys()), departed=len(seen) - len(prior),
                peak_processes=max(counts), rss_kib_median=rss[(len(rss) - 1) // 2],
                rss_kib_p95=rss[math.ceil(.95 * len(rss)) - 1], rss_kib_peak=rss[-1],
                common_cpu_cs=cpu, observed_process_ms=overlap, mean_cores=round(cpu * 10 / duration, 5))


def run(output, player=None, intervals=180, replay=None):
    if replay is not None:
        if player is not None or "blocks.json" not in artifacts.verify(replay)["files_sha256"]:
            raise ValueError("Need one archived capture")
        cfg = artifacts.read_json(replay / "config.json")
        rows = artifacts.read_json(replay / "blocks.json")
    else:
        if (sys.platform != "darwin" or player is None or player.name != "Vigil"
                or type(intervals) is not int or not 5 <= intervals <= 450):
            raise ValueError("Use an existing macOS Vigil executable and 5 to 450 two-second intervals")
        player = player.resolve(strict=True)
        cfg = dict(study=SPEC, build=vigil_study.identify(player), interval_s=INTERVAL, intervals=intervals)
        rows = capture(player, intervals)
        if vigil_study.identify(player) != cfg["build"]:
            raise ValueError("Game changed during sampling")
    report = summary(cfg, rows)
    out = artifacts.Run(output, cfg)
    artifacts.save(output / "blocks.json", rows)
    out.finish(report, [sys.modules[__name__], artifacts, vigil_study])
    artifacts.verify(output)
    if replay is not None:
        artifacts.match(replay, output, include=("blocks.json",))
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--player", type=Path)
    source.add_argument("--replay", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--intervals", type=int, default=180)
    run(**vars(parser.parse_args()))
