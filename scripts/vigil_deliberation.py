"""Measure foreground work and voice responsiveness during a scripted minute at the fire."""
from __future__ import annotations

import argparse
import asyncio
from hashlib import sha256
from importlib.resources import files
import json
from pathlib import Path
import sys
import time

from actor.core.v1 import actor_pb2 as core, bridge_pb2 as wire
from actor_research import artifacts
from actor_runtime import brains, episodes, extensions, objectives, reactions, session, skills
from actor_vigil import ACT, CHANGE, COUNCIL, NEARBY, VOICE, WATCH, WORK, pb
from actor_vigil import dialogue, events, guidance, initiative, match, social, social_brain

NAMES = dict(enumerate(("Иней", "Марта", "Лев", "Луна", "Ян", "Ива", "Влас", "Тим"), 1))
LEXICON = dialogue.vocabulary(NAMES)
ROSTER = [dict(ref=i, name=name) for i, name in NAMES.items()]
DENSITIES = (0, 12, 36)
WAITS = (150, 2000)
QUESTION = "Кто что видел?"
CHARGE = "Думаю, что Иней — волк."
CASES = tuple((delay, side) for delay in WAITS for side in (False, True))


def schedule(density):
    if density not in DENSITIES:
        raise ValueError("Unsupported traffic")
    return [(0, 2, QUESTION), *[(i * 54 / density, 3 + (i - 1) % 6, f"Был у мельницы в {i} минут.")
                                  for i in range(1, density + 1)], (55, 2, CHARGE)]


def design():
    return dict(study="vigil.council.monitor.v1", rounds=2, hz=10, seats=8, cooldown_ms=1600,
                waits_ms=list(WAITS), discussion_s=60, voting_s=18, accusation_s=55,
                schedules={str(k): artifacts.digest(schedule(k)) for k in DENSITIES})


class OriginalListener(social_brain.CompanyBrain):
    """Reconstruct the former foreground wait, leaving the installed candidate untouched."""
    async def decide(self, context):
        action = await super().decide(context)
        if (isinstance(action, brains.SkillCall) and action.skill_id == "vigil.monitor"
                and action.arguments["reason"] == "council" and self.seat is not None
                and self.seat.view.phase == "discussion"):
            args = dict(action.arguments)
            if args.pop("parallel_voice", False) is not True:
                raise ValueError("The proposed listener no longer delegates council speech")
            return brains.SkillCall(skill_id=action.skill_id, arguments=args)
        return action


class Meeting:
    def __init__(self, density):
        self.script = schedule(density)
        self.index = self.cursor = self.revision = 0
        self.owner = session.RuntimeSession(extensions.ExtensionRegistry.discover())
        self.roster = {p: dict(number=p, name=name, person_ref=p) for p, name in NAMES.items()}
        self.lines, self.sent, self.votes = [], [], []
        self.phase = self.accused = self.opened = self.last_time = None
        self.max_gap = self.voice_ready = 0.
        self.started = None

    async def send(self, **body):
        await self.owner.accept(wire.GameToRuntime(session_id="council", **body,
                                                  sequence=self.owner.last_received_sequence + 1))

    async def hello(self):
        identity = dict(game_id="vigil", game_version="0.14.0", self_actor_id="one",
                        protocol_version=core.ProtocolVersion(major=1))
        doc = json.loads(files("extensions.vigil.metadata").joinpath("vigil.v1.json").read_bytes())
        self.version = doc["extension_version"]
        manifest = core.CapabilityManifest(**identity)
        manifest.extensions.add(**{k: doc[k] for k in ("extension_id", "extension_version",
                                                        "supported_protocol_major", "schema_hash")}, required=True)
        for entry in doc["capabilities"]:
            entry["kind"] = {"observation": 1, "command": 2, "event": 3}[entry["kind"]]
            entry["command_delivery"] = {"latest": 2, "ordered": 1}.get(entry.get("command_delivery"), 0)
            manifest.capabilities.add(**entry)
        await self.send(hello=core.GameHello(**identity))
        await self.send(manifest=manifest)

    def publish(self, now, speaker, words):
        self.lines.append((now, dict(day=1, number=len(self.lines) + 1, kind="council",
                                     person=speaker, name=NAMES[speaker], words=words)))
        self.roster[speaker]["words"] = words
        if words == CHARGE and speaker == 2:
            self.accused = now

    def pack(self, cls, cap, message, **kwargs):
        env = cls(capability_id=cap, extension_id="vigil", entity_id="one",
                  extension_version=self.version, **kwargs)
        env.payload.Pack(message)
        return env

    async def snapshot(self, now, phase):
        if self.last_time is not None:
            self.max_gap = max(self.max_gap, now - self.last_time)
        self.revision += 1
        self.last_time = now
        stamp = pb.Stamp(phase=phase, revision=self.revision, day=1, round=1)
        watch = pb.WatchObservation(stamp=stamp, players=8, coins=3, clock=.65, role="villager",
                                    position=pb.Point(x=100, y=100))
        vote = pb.CouncilObservation(stamp=stamp)
        if phase == "ended":
            watch.result = "village"
        else:
            recent = [dict(row, age=now-at) for at, row in self.lines[-24:]]
            watch.earshot.CopyFrom(type(watch.earshot)(self=1, participants=ROSTER, channels=["council"],
                                                        recent=recent))
            vote.self = 1
            for seat in self.roster.values():
                vote.seats.add(**seat)
            if phase == "discussion":
                watch.phase_duration_seconds, watch.phase_seconds_left = 60, max(0., 60-now)
                if now >= self.voice_ready:
                    watch.available.append(pb.ACTION_KIND_SPEAK)
            elif phase == "voting":
                if self.opened is None:
                    self.opened = now
                watch.phase_duration_seconds, watch.phase_seconds_left = 18, max(0., 18-now+self.opened)
                if self.votes:
                    vote.voted, vote.own_choice = True, self.votes[0][1]
                else:
                    watch.available.append(pb.ACTION_KIND_VOTE)
        fields = ((WATCH, watch), (NEARBY, pb.NearbyObservation(stamp=stamp)),
                  (WORK, pb.WorkObservation(stamp=stamp)), (COUNCIL, vote))
        obs = [self.pack(core.ObservationEnvelope, cap, msg) for cap, msg in fields]
        await self.send(observation=core.ObservationFrame(revision=self.revision, observations=obs))
        if self.owner.world.latest(pb.WatchObservation, capability_id=WATCH) != watch:
            raise ValueError("Rejected scripted watch")
        if self.phase is not None and (phase != self.phase or self.cursor != len(self.lines)):
            reason = "ended" if phase == "ended" else "phase" if phase != self.phase else "heard"
            change = pb.ChangeEvent(stamp=stamp, reason=reason)
            await self.send(event=self.pack(core.GameEventEnvelope, CHANGE, change, revision=self.revision))
        self.phase, self.cursor = phase, len(self.lines)

    async def drive(self):
        self.started = time.monotonic()
        tick = 0
        while True:
            now = time.monotonic() - self.started
            while self.index < len(self.script) and self.script[self.index][0] <= now:
                _, person, text = self.script[self.index]
                self.publish(now, person, text)
                self.index += 1
            phase = "discussion" if now < 60 else "voting"
            if self.opened is not None and (now - self.opened >= 18 or
                    self.votes and now - self.opened >= 2 and now - self.votes[0][0] >= .2):
                phase = "ended"
            await self.snapshot(now, phase)
            if phase == "ended":
                return
            tick += 1
            await asyncio.sleep(max(0., self.started + tick/10 - time.monotonic()))

    async def respond(self):
        async for packet in self.owner.outgoing():
            if not packet.HasField("command"):
                continue
            now = time.monotonic() - self.started
            command = packet.command
            talk, action = pb.VoiceCommand(), pb.ActionCommand()
            if (command.capability_id == VOICE and command.payload.Unpack(talk) and talk.voice == "council"
                    and not talk.target and self.phase == "discussion" and self.voice_ready <= now < 60):
                note = dialogue.interpret(talk.text, LEXICON)
                self.sent.append((now, note.intent))
                self.publish(now, 1, talk.text)
                self.voice_ready = now + 1.6
            elif (command.capability_id == ACT and command.payload.Unpack(action) and not self.votes
                  and self.phase == "voting" and action.kind == pb.ACTION_KIND_VOTE
                  and action.index in (0, *range(2, 9))):
                self.votes.append((now, action.index))
            else:
                raise ValueError("Unexpected, late or duplicate command")
            await self.send(command_result=core.CommandResult(command_id=command.command_id,
                                                              status=core.COMMAND_STATUS_ACCEPTED))

    async def run(self, delay, side):
        async with asyncio.timeout(85):
            await self.hello()
            controller = episodes.MatchEpisodeController(
                self.owner, skills.SkillRegistry.discover(),
                social_brain.CompanyBrain if side else OriginalListener, match.VigilMatchPolicy(),
                limits=episodes.EpisodeLimits(duration_seconds=82, restart_cooldown_seconds=delay / 1000))
            try:
                async with asyncio.TaskGroup() as group:
                    group.create_task(self.drive())
                    replies = group.create_task(self.respond())
                    result = await controller.run()
                    replies.cancel()
                    if result.status != "completed" or not result.authoritative_terminal:
                        raise ValueError(f"Participation failed: {result.reason}")
            finally:
                self.owner.close()
        report = controller.report()
        lane = report["reactions"]
        if self.index != len(self.script) or self.accused is None or self.opened is None or report["cleanup_errors"]:
            raise ValueError("Incomplete meeting")
        return dict(delay=delay, parallel=side, lines=self.index, frames=self.revision,
                    gap_ms=round(self.max_gap * 1000, 3), restarts=result.episodes - 1,
                    restart_ms=round(report["activity"]["wall_seconds"]["restart"] * 1000, 3),
                    decisions=result.decisions - lane["attempts"], attempts=lane["attempts"],
                    confirmed=lane["completed"], sent=len(self.sent),
                    defence_ms=[round((t-self.accused)*1000, 3) for t, intent in self.sent if intent == "deny"],
                    ballot=self.votes[0][1] if self.votes else None,
                    vote_ms=round((self.votes[0][0]-self.opened)*1000, 3) if self.votes else None)


def evaluate(rows):
    """Pair by input stream and cooldown. Never pool distinct clocks for the gate."""
    def numeric(x):
        return type(x) in (int, float) and 0 <= x <= 90_000

    grouped = {}
    for r in rows:
        if (set(r) != set("turn lines delay parallel frames gap_ms restarts restart_ms decisions attempts "
                          "confirmed sent defence_ms ballot vote_ms".split())
                or type(r["parallel"]) is not bool or type(r["turn"]) is not int or r["turn"] not in (0, 1)
                or any(type(r[k]) is not int or r[k] < 0 for k in
                       ("frames", "lines", "delay", "restarts", "decisions", "attempts", "confirmed", "sent"))
                or not 600 <= r["frames"] <= 783 or not numeric(r["gap_ms"]) or r["gap_ms"] >= 1000
                or not numeric(r["restart_ms"]) or r["restarts"] >= 32 or not 1 <= r["decisions"] <= 160
                or not isinstance(r["defence_ms"], list) or not all(numeric(t) for t in r["defence_ms"])
                or not len(r["defence_ms"]) <= r["sent"] <= r["attempts"] <= 4
                or r["confirmed"] > r["sent"] or r["ballot"] is not None and
                (type(r["ballot"]) is not int or r["ballot"] not in (0, *range(2, 9)))
                or (r["vote_ms"] is None) != (r["ballot"] is None)
                or r["vote_ms"] is not None and not numeric(r["vote_ms"])):
            raise ValueError("Invalid timing row")
        key = (r["turn"], r["lines"] - 2, r["delay"], r["parallel"])
        if key in grouped:
            raise ValueError("Duplicate run")
        grouped[key] = r
    if set(grouped) != {(i, d, t, a) for i in (0, 1) for d in DENSITIES for t, a in CASES}:
        raise ValueError("Incomplete design")

    def verified(r):
        return (r["attempts"] == r["confirmed"] == r["sent"] == len(r["defence_ms"]) == 1
                and r["defence_ms"][0] < 5000 and r["vote_ms"] is not None and r["vote_ms"] < 18000)

    eligible, cells = True, []
    for count in DENSITIES:
        for delay in WAITS:
            for turn in range(2):
                ref, trial = (grouped[turn, count, delay, side] for side in (False, True))
                gain = ref["decisions"] - trial["decisions"]
                passed = (verified(trial) and (ref["ballot"] is None or trial["ballot"] == ref["ballot"])
                          and gain >= (1 if count else 0))
                eligible &= passed
                cells.append(dict(turn=turn, neutral=count, delay=delay, saved=gain, passed=passed))
    summary = {}
    for side in (False, True):
        records = [r for r in rows if r["parallel"] == side]
        summary["side" if side else "both"] = dict(
            tested=len(records), valid=sum(verified(r) for r in records),
            decisions=sum(r["decisions"] for r in records), restarts=sum(r["restarts"] for r in records),
            restart_ms=round(sum(r["restart_ms"] for r in records), 3),
            largest_gap_ms=max(r["gap_ms"] for r in records))
    return dict(study=design()["study"], eligible=eligible, totals=summary, cells=cells)


async def gather():
    rows = []
    for turn in (0, 1):
        order = CASES[::-1] if turn else CASES
        for density in DENSITIES:
            async with asyncio.TaskGroup() as group:
                tasks = [group.create_task(Meeting(density).run(delay, side)) for delay, side in order]
            batch = [dict(turn=turn, **x.result()) for x in tasks]
            print("Heard", density, "neutral lines", [(r["delay"], r["parallel"], r["decisions"],
                  r["defence_ms"], r["vote_ms"]) for r in batch], flush=True)
            rows.extend(batch)
    return rows


def checked(folder, *, allow_legacy=False):
    """Verify both the timing capture and the score, including the two original recordings."""
    manifest = artifacts.verify(folder)
    if artifacts.read_json(folder / "config.json") != design():
        raise ValueError("Changed discussion schedules")
    rows = artifacts.read_json(folder / "rows.json")
    result = evaluate(rows)
    report = artifacts.read_json(folder / "report.json")
    if allow_legacy and report == result:
        if set(manifest["files_sha256"]) != {"config.json", "rows.json", "report.json"}:
            raise ValueError("Unexpected files in original measurement")
        return rows, manifest
    if report != dict(config_sha256=manifest["config_sha256"], **result):
        raise ValueError("Discussion score differs from the measured rows")
    if "measurement.json" not in manifest["files_sha256"]:
        return rows, None
    capture = artifacts.read_json(folder / "measurement.json")
    raw_result = json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
    if (capture.get("spec") != "actor.study.v1" or not capture.get("source_sha256")
            or capture.get("config_sha256") != manifest["config_sha256"]
            or capture.get("files_sha256") != {
                "config.json": manifest["files_sha256"]["config.json"],
                "rows.json": manifest["files_sha256"]["rows.json"],
                "report.json": sha256(raw_result.encode()).hexdigest()}):
        raise ValueError("Timing measurements differ from the original recording")
    return rows, capture


def main(output, replay=None):
    config = design()
    rows, capture = checked(replay, allow_legacy=True) if replay is not None else (None, None)
    out = artifacts.Run(output, config)
    if rows is None:
        rows = asyncio.run(gather())
    if capture is not None:
        artifacts.save(output / "measurement.json", capture)
    report = dict(config_sha256=out.config, **evaluate(rows))
    artifacts.save(output / "rows.json", rows)
    out.finish(report, [sys.modules[__name__], episodes, objectives, reactions, skills, session,
                        dialogue, guidance, events, match, social_brain, social, initiative, artifacts])
    checked(output)
    print(report["totals"], "passes", report["eligible"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--replay", type=Path)
    main(**vars(parser.parse_args()))
