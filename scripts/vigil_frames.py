"""Measure a real rendered Vigil guest receiving two bursts from eight speakers."""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
import re
from statistics import fmean
import sys
from uuid import uuid4

from actor_research import artifacts as files, stats
from actor_runtime.skills import SkillRegistry, SkillScheduler
from actor_vigil import actions
import vigil_learning
import vigil_room
import vigil_study


PLAN = Path(__file__).resolve().parents[1] / "experiments/vigil-social/frames.json"
METRICS = ("gap_p95_ms", "gap_p99_ms", "over_25_fraction", "over_50_fraction", "label_mean_us",
           "label_p95_us", "label_p99_us", "collections")
WARMUP = 3


class Checkpoints:
    """Only a completed trace from the same script, plan and binary may resume."""
    def __init__(self, root, cfg, resume):
        if root.is_symlink():
            raise ValueError("Use a private diagnostics directory")
        self.root = root
        modules = (sys.modules[__name__], stats, files, actions, vigil_room, vigil_learning, vigil_study)
        self.plan = dict(config=cfg, code={m.__name__: files.checksum(m.__file__) for m in modules})
        plan = root / "measurement.json"
        if resume:
            if plan.is_symlink() or files.read_json(plan) != self.plan:
                raise ValueError("Measurement configuration or source changed")
        else:
            root.mkdir(parents=True, exist_ok=False, mode=0o700)
            files.save(plan, self.plan)

    def fresh(self, name):
        path = self.root / name
        return path if not path.exists() else self.root / f"{name}-{uuid4().hex}"

    def publish(self, name, dest, record):
        target = self.root / (name + ".json")
        if target.exists():
            raise FileExistsError(target)
        stage = self.root / (uuid4().hex + ".partial")
        item = dict(plan=files.digest(self.plan), room=name, directory=dest.name, record=record)
        files.save(stage, dict(item=item, checksum=files.digest(item)))
        stage.rename(target)

    def read(self, name):
        path = self.root / (name + ".json")
        if not path.exists():
            return None
        stored = files.read_json(path, 4_000_000)
        item = stored["item"]
        if (path.is_symlink() or files.digest(item) != stored["checksum"]
                or item["plan"] != files.digest(self.plan) or item["room"] != name
                or not re.fullmatch(re.escape(name) + r"(-[0-9a-f]{32})?", item["directory"])):
            raise ValueError("Invalid room checkpoint")
        dest = self.root / item["directory"]
        trace = dest / "frames/paints.tsv"
        if (dest.is_symlink() or trace.is_symlink() or trace.stat().st_size > 2_000_000
                or item["record"]["lines"] != trace.read_text(encoding="utf-8-sig").splitlines()):
            raise ValueError("Changed display evidence")
        vigil_room.check_native_logs(dest, len(self.plan["config"]["plan"]["trades"]), False)
        return item["record"]


def order(plan, pilot):
    # A/B, B/A, B/A, A/B. The pilot only exercises the busy case.
    if pilot:
        return [(plan["pilot"][0], "busy")]
    conditions = ("quiet", "busy")
    return [(seed, condition) for i, seed in enumerate(plan["seeds"])
            for condition in (conditions[::-1] if i in (1, 2) else conditions)]


def numbers(row, size, *, display=False):
    fields = row.split()
    # Unity sets Application.targetFrameRate to -1 for the platform default.
    if len(fields) != size or any(not (display and i == 2 and f == "-1")
                                  and not re.fullmatch("[0-9]{1,14}", f) for i, f in enumerate(fields)):
        raise ValueError("Invalid frame row")
    return tuple(map(int, fields))


def summary(lines, expected):
    if not 3 <= len(lines) <= 16_385 or not lines[0].startswith("v1\t") or not 0 <= expected <= 24:
        raise ValueError("Unsupported frame trace")
    width, height, target, sync, hz = numbers(lines[0][3:], 5, display=True)
    if not (320 <= width <= 8192 and 240 <= height <= 8192 and 1_000 <= hz <= 10**12):
        raise ValueError("Missing display or timer")
    rows = [numbers(row, 7) for row in lines[1:]]
    if rows[0][:2] != (0, 0) or rows[-1][1] < 46 * hz or rows[-1][3] != expected:
        raise ValueError("Short trace or missing delivery")
    first, waiting, residence = {}, {}, [0] * expected
    run, longest, appearances = ([0] * expected for _ in range(3))
    times, work, peak, pending = [], [], 0, 0
    for row, after in zip(rows, rows[1:]):
        tick, t, cost, serial, mask, queue, collections = row
        duration = after[1] - t
        if (tick >= after[0] or duration <= 0 or cost > duration or serial > after[3]
                or collections > after[6] or mask >= (1 << serial)
                or mask.bit_count() > 4 or queue + mask.bit_count() > serial):
            raise ValueError("Invalid duration, order or display")
        if t >= WARMUP * hz:
            times.append(duration * 1_000 / hz)
            work.append(cost * 1_000_000 / hz)
        peak, pending = max(peak, mask.bit_count()), max(pending, queue)
        for index in range(serial):
            first.setdefault(index, t)
            if mask & (1 << index):
                waiting.setdefault(index, (t - first[index]) / hz)
                residence[index] += duration
                if not run[index]:
                    appearances[index] += 1
                run[index] += duration
                longest[index] = max(longest[index], run[index])
            else:
                run[index] = 0
    if (not times or len(first) != expected or rows[-1][4] >= 1 << expected
            or rows[-1][4].bit_count() > 4 or rows[-1][5] + rows[-1][4].bit_count() > expected):
        raise ValueError("No stable window or unmatched deliveries")
    work.sort()
    times.sort()
    return dict(width=width, height=height, target=target, vsync=sync,
                samples=len(times), skipped=rows[-1][0] - (len(rows) - 1),
                gap_mean_ms=fmean(times), gap_p50_ms=stats.quantile(times, .50),
                gap_p95_ms=stats.quantile(times, .95), gap_p99_ms=stats.quantile(times, .99),
                gap_max_ms=max(times), over_25_fraction=fmean(dt > 25 for dt in times),
                over_50_fraction=fmean(dt > 50 for dt in times), label_mean_us=fmean(work),
                label_p95_us=stats.quantile(work, .95), label_p99_us=stats.quantile(work, .99),
                label_max_us=max(work), collections=rows[-1][6] - rows[-len(times)-1][6],
                received=expected, displayed=len(waiting), simultaneous=peak, pending=pending,
                arrivals_s=[first[i] / hz for i in range(expected)],
                first_display_s=[waiting.get(i) for i in range(expected)],
                appearances=appearances, continuous_s=[value / hz for value in longest],
                on_screen_s=[value / hz for value in residence])


def report(cfg, records):
    plan = files.read_json(PLAN)
    if (set(cfg) != {"study", "build", "plan", "order", "pilot", "display"}
            or set(cfg["build"]) != {"assembly", "executable"}
            or not all(re.fullmatch("[0-9a-f]{64}", h) for h in cfg["build"].values())
            or plan != cfg["plan"] or cfg["study"] != plan["study"] or type(cfg["pilot"]) is not bool
            or cfg["order"] != [list(row) for row in order(plan, cfg["pilot"])]):
        raise ValueError("Different measurement plan")
    traces, starts, modes, points = {}, {}, set(), {"quiet": {}, "busy": {}}
    for seed, condition in cfg["order"]:
        name = f"{seed}-{condition}"
        record = records[name]
        if (set(record) != {"lines", "setup", "copies"} or not re.fullmatch("[0-9a-f]{64}", record["setup"])
                or starts.setdefault(seed, record["setup"]) != record["setup"]):
            raise ValueError("Inconsistent starting conditions")
        expected = sum(len(b["lines"]) for b in plan["bursts"]) if condition == "busy" else 0
        if record["copies"] != expected * len(plan["trades"]):
            raise ValueError("Incomplete recipient confirmation")
        row = summary(record["lines"], expected)
        if expected:
            times = [burst["second"] for burst in plan["bursts"] for _ in burst["lines"]]
            if any(abs(a-b) > 2 for a, b in zip(row["arrivals_s"], times, strict=True)):
                raise ValueError("Missing scheduled burst on the displayed guest")
        modes.add(tuple(row[k] for k in ("width", "height", "target", "vsync")))
        traces[name] = points[condition][seed] = row
    if traces.keys() != records.keys() or len(modes) != 1:
        raise ValueError("Unexpected runs or display change")
    differences = {}
    if not cfg["pilot"]:
        for metric in METRICS:
            def values(label):
                return {seed: row[metric] for seed, row in points[label].items()}
            a, b = values("busy"), values("quiet")
            differences[metric] = dict(busy=fmean(a.values()), quiet=fmean(b.values()), **stats.paired(a, b))
    return stats.rounded(dict(rooms=traces, busy_minus_quiet=differences))


def save(output, cfg, records):
    result = report(cfg, records)
    run = files.Run(output, cfg)
    files.save(output / "frames.json", records)
    run.finish(dict(config_sha256=run.config, **result),
               [sys.modules[__name__], stats, files, actions, vigil_room, vigil_learning, vigil_study])
    files.verify(output)
    for key, m in result["rooms"].items():
        print(key, {k: m[k] for k in ("samples", "gap_p95_ms", "label_p95_us", "displayed", "simultaneous")})


async def collect(player, dest, seed, display, plan, busy):
    n = len(plan["trades"])
    async with vigil_room.room(player, dest, seats=n, seed=seed, channels="personal",
                               display=display, time_frames=True) as sessions:
        await vigil_learning.ready(sessions, plan["trades"])
        setup = vigil_study.setup(sessions)
        registry = SkillRegistry.discover()
        seats = [SkillScheduler(s, registry) for s in sessions]
        roster = {vigil_room.state(s).earshot.self for s in sessions}
        if len(roster) != n:
            raise RuntimeError("Incomplete study roster")
        sent = 0
        async def speak(i, mode, line):
            result = await seats[i].run("vigil.say", dict(voice=mode, text=line))
            if result.status != "succeeded":
                raise RuntimeError(f"Speech rejected in slot {i}")
        for burst in plan["bursts"]:
            clock = .30 + burst["second"] / 180.
            current = await vigil_room.wait_watch(sessions[0], lambda w: w.clock >= clock, timeout=32)
            if current.clock > clock + .009 or current.stamp.phase != "day":
                raise RuntimeError("Missed scheduled window")
            if busy:
                await asyncio.gather(*(speak(i, burst["mode"], text) for i, text in enumerate(burst["lines"])))
                sent += n
                for session in sessions:
                    w = await vigil_room.wait_watch(session, lambda w: len(w.earshot.recent) >= sent)
                    rows = w.earshot.recent[-n:]
                    if (len(w.earshot.recent) != sent or {r.person for r in rows} != roster
                            or [r.number for r in rows] != list(range(sent - n + 1, sent + 1))
                            or {r.words for r in rows} != set(burst["lines"])
                            or any(r.kind != burst["mode"] for r in rows)):
                        raise RuntimeError("Missing or extra receipts in burst")
        path = dest / "frames/paints.tsv"
        await vigil_room.wait_until(path.is_file, 43, "frame probe")
        if any(len(vigil_room.state(s).earshot.recent) != sent for s in sessions):
            raise RuntimeError("Unplanned communication during measurement")
        if path.stat().st_size > 2_000_000:
            raise RuntimeError("Oversize timing trace")
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        summary(lines, sent)
    return dict(setup=setup, copies=sent*n, lines=lines)


async def measure(args):
    plan = files.read_json(PLAN)
    for burst in plan["bursts"]:
        if len(set(burst["lines"])) != len(plan["trades"]):
            raise ValueError("Need one distinct utterance per speaker")
        for line in burst["lines"]:
            actions.Utterance(voice=burst["mode"], text=line)
    schedule = order(plan, args.pilot)
    cfg = dict(study=plan["study"], build=vigil_study.identify(args.player), plan=plan,
               order=list(map(list, schedule)), pilot=args.pilot, display=args.display)
    if args.output.exists():
        raise FileExistsError(args.output)
    private = args.output.with_name(args.output.name + "-logs")
    checkpoints = Checkpoints(private, cfg, args.resume)
    records = {}
    for seed, arm in schedule:
        name = f"{seed}-{arm}"
        previous = checkpoints.read(name)
        if previous is not None:
            records[name] = previous
            print("Verified", name, flush=True)
            continue
        dest = checkpoints.fresh(name)
        print("Starting", name, flush=True)
        records[name] = await collect(args.player, dest, seed, args.display, plan, arm == "busy")
        checkpoints.publish(name, dest, records[name])
    save(args.output, cfg, records)


def replay(path, output):
    if "frames.json" not in files.verify(path)["files_sha256"]:
        raise ValueError("Missing verified traces")
    save(output, files.read_json(path / "config.json"), files.read_json(path / "frames.json", 16_000_000))
    files.match(path, output, include=("frames.json",))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="mode", required=True)
    live = modes.add_parser("measure")
    live.add_argument("--player", type=Path, required=True)
    live.add_argument("--display", default="1280x720")
    live.add_argument("--pilot", action="store_true")
    live.add_argument("--resume", action="store_true", help="verify completed rooms and retain failed launches")
    live.add_argument("--output", type=Path, required=True)
    read = modes.add_parser("replay")
    read.add_argument("--path", type=Path, required=True)
    read.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    if args.mode == "measure":
        asyncio.run(measure(args))
    else:
        replay(args.path, args.output)
