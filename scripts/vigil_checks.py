"""Repeatable acceptance checks for a built Vigil client, its broker and installed controllers.

All launches go through vigil_room with a loopback room and a fresh private directory.
Each successful case has a restartable receipt. Only allowlisted measurements leave it.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from dataclasses import asdict, dataclass
from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys

from actor_research import artifacts as files, qwen
from actor_runtime.reactions import AdviceUsage
from actor_vigil import strategy

import play_vigil
import vigil_audit
import vigil_matrix
import vigil_room
import vigil_study


@dataclass(frozen=True)
class Case:
    scenario: str
    seats: int
    seed: int
    channels: str = "personal"
    brain: str = "vigil-pilot"
    profile: str = ""
    lineup: str = ""

    @property
    def launcher(self):
        return self.scenario == "actorctl"

    def controls(self, base):
        if self.lineup == "varied":
            return ["--varied"]
        if self.lineup == "mixed":
            return ["--lineup", *(str(base / "examples/vigil" / (name + ".json"))
                                  for name in ("ensemble", "hybrid", "ensemble"))]
        if self.profile:
            return ["--model", str(base / "examples/vigil" / (self.profile + ".json"))]
        return []


CONTROLS = {
    "start": Case("smoke", 4, 652),
    "field": Case("field_order", 6, 653),
    "workshops": Case("craft", 6, 654),
    "jobs": Case("macro", 6, 655),
    "runes": Case("runes", 4, 410),
    "shop": Case("economy", 3, 657),
    "crossing": Case("crossing", 4, 662),
    "full": Case("speech", 8, 663),
    "meeting": Case("speech", 4, 663, "meeting"),
    "broadcast": Case("speech", 4, 663, "both"),
    "council": Case("council", 4, 665),
    "discretion": Case("discretion", 4, 683),
    "reasons": Case("reasons", 4, 685, "meeting"),
    "quiet": Case("council", 4, 665, "local"),
    "callers": Case("callers", 4, 677),
}
TRAVEL = {f"{mode}-{seed}": Case(mode, 4, seed) for seed in (411, 413) for mode in ("flight", "flight_walk")}
BRAINS = {
    "pilot": Case("match", 4, 667),
    "join": Case("actorctl", 3, 668),
    "company": Case("actorctl", 4, 656, brain="vigil-company"),
    "ensemble": Case("actorctl", 4, 658, brain="vigil-company", profile="ensemble"),
    "hybrid": Case("actorctl", 4, 659, brain="vigil-company", profile="hybrid"),
    "listener": Case("actorctl", 4, 1116, brain="vigil-company", profile="listener"),
    "witness": Case("actorctl", 4, 2497, brain="vigil-company", profile="witness"),
    "visit": Case("actorctl", 4, 2795, brain="vigil-company", profile="visit"),
    "morning": Case("actorctl", 4, 1750, brain="vigil-company", profile="morning"),
    "steward": Case("actorctl", 4, 2951, brain="vigil-company", profile="steward"),
}
LOCAL = {
    "local-cli": Case("actorctl", 4, 660, brain="vigil-local"),
    "local-peer": Case("match", 4, 661, brain="vigil-local"),
}
SHARED = {
    "shared-watch": Case("watch", 4, 679, brain="vigil-local"),
    "shared-human": Case("human", 4, 680, brain="vigil-local"),
    "shared-eight": Case("watch", 8, 681, brain="vigil-local"),
}
PLAY = {
    "watch": Case("watch", 4, 675, brain="vigil-company", profile="hybrid"),
    "human": Case("human", 4, 676, brain="vigil-company"),
    "varied": Case("watch", 4, 677, brain="vigil-company", lineup="varied"),
    "mixed": Case("human", 4, 678, brain="vigil-company", lineup="mixed"),
}
GROUPS = dict(controls=CONTROLS, travel=TRAVEL, brains=BRAINS, local=LOCAL, play=PLAY, shared=SHARED)
CASES = {k: c for group in GROUPS.values() for k, c in group.items()}


def check_runtime(base, *, isolated=False):
    modules = ("actor_runtime", "actor_autonomy", "actor_vigil", "actor_research", "extensions.vigil")
    if isolated:
        # The lobby CLI drops PYTHONPATH. The inference worker runs with -I.
        # An installed older wheel here could invalidate an otherwise clean run.
        probe = ("from importlib.util import find_spec; import json, sys; "
                 "print(json.dumps([find_spec(m).origin for m in sys.argv[1:]]))")
        origins = json.loads(subprocess.check_output([sys.executable, "-I", "-c", probe, *modules]))
    else:
        origins = [find_spec(m).origin for m in modules]
    for module, path in zip(modules, origins, strict=True):
        rel = "generated/python/extensions/vigil" if module == "extensions.vigil" else "runtime/" + module
        def signature(folder):
            return {str(f.relative_to(folder)): files.checksum(f) for f in folder.rglob("*")
                    if f.is_file() and f.suffix in {".py", ".pb", ".json"}}
        if signature(base / rel) != signature(Path(path).parent):
            raise ValueError(f"Installed {module} differs from the checkout")


def plan(group, player):
    base = vigil_room.ROOT
    cases = GROUPS[group]
    check_runtime(base)
    if any(c.launcher or c.brain == "vigil-local" for c in cases.values()):
        check_runtime(base, isolated=True)
    profiles = {c.profile: strategy.load(base / "examples/vigil" / (c.profile + ".json")).sha256
                for c in cases.values() if c.profile}
    for c in cases.values():
        if c.lineup == "varied":
            profiles[c.lineup] = [p.sha256 for p in strategy.varied(c.seats)]
        if c.lineup == "mixed":
            profiles[c.lineup] = [strategy.load(p).sha256 for p in c.controls(base)[1:]]
    return dict(study="vigil.checks.v1", group=group, cases={n: asdict(c) for n, c in cases.items()},
                profiles=profiles, weights=qwen.REVISION if group in ("local", "shared") else None,
                recipe=files.checksum(base / "examples/vigil/provision.json") if group == "controls" else None,
                seconds=340, build=vigil_study.identify(player), source=vigil_matrix.source(),
                runner=files.checksum(__file__),
                **({"table": files.checksum(play_vigil.__file__)} if group in ("play", "shared") else {}))


def require(allowed):
    if not allowed:
        raise ValueError("Vigil acceptance check failed")


def numbers(row, *keys):
    selected = {k: row[k] for k in keys}
    require(all(type(x) in (float, int) and 0 <= x < 1e9 for x in selected.values()))
    return selected


def participation(c, row, profiles):
    agents = c.seats - int(c.scenario == "human")
    require(row["schema"] == "vigil.participation.v1" and row["brain"] == c.brain
            and row["terminal"] == row["timed_players"] == agents
            and row["winner"] in ("village", "monster") and row["reasons"] == {"watch_result": agents}
            and row["decisions"] >= agents and row["elapsed"] > 0)
    data = numbers(row, "terminal", "decisions", "elapsed")
    data["winner"] = row["winner"]
    data["wall_person_seconds"] = numbers(row["wall_person_seconds"], "waiting", "suspended", "restart",
                                           "decision", "command", "read_only", "episode_other", "between")
    data["overlap_seconds"] = numbers(row["parallel_person_seconds"], "continuation", "reaction")
    data["active_completions"] = sum(numbers(row["completed_with_commands"], *row["completed_with_commands"]).values())
    require(data["active_completions"] > 0)
    if c.launcher:
        require(row["actorctl"] == "completed" and row["cleanup"] is True)
        data["launcher_cleanup"] = True
    if c.profile:
        require(row["strategies"] == {profiles[c.profile]: agents})
        if c.profile == "listener":
            n = row.get("conversation_waits")
            require(type(n) is int and 0 < n <= row["decisions"])
            data["conversation_waits"] = n
        if c.profile == "visit":
            # A conversation or a full agenda can legitimately pre-empt a trip.
            n = row.get("visit_plans", 0)
            require(type(n) is int and 0 <= n <= row["decisions"])
            data["visit_plans"] = n
        if c.profile == "morning":
            chosen = row.get("opening_choices")
            # The released profile chose provision for every trade. A legal
            # but different first action would fail to test this installation.
            require(type(chosen) is dict and chosen.keys() == {"provision"}
                    and type(chosen["provision"]) is int and 1 <= chosen["provision"] < agents)
            data["opening_choices"] = dict(chosen)
        if c.profile == "steward":
            chosen = row.get("opening_choices")
            # The room has at most one Lamplighter and it may be the marked seat.
            require(type(chosen) is dict and chosen.keys() <= {"order", "provision"}
                    and all(type(n) is int and n > 0 for n in chosen.values())
                    and chosen.get("provision", 0) <= 1 and 1 <= sum(chosen.values()) < agents)
            data["opening_choices"] = dict(chosen)
        data["proposals"] = numbers(row["proposals"], *(k for k in ("ensemble", "q", "rules", "outside_scope")
                                                       if k in row["proposals"]))
        if c.profile == "witness":
            seen, suggested = (row["proposals"].get("witness_" + k, 0) for k in ("considered", "suggested"))
            require(type(seen) is int and type(suggested) is int and 0 <= suggested <= seen < agents)
            data["proposals"].update(witness_considered=seen, witness_suggested=suggested)
    elif c.lineup:
        assigned = Counter(profiles[c.lineup])
        require(assigned.total() == agents and len(assigned) >= 2 and row["strategies"] == dict(assigned))
        data["different_strategies"] = len(assigned)
    elif c.brain == "vigil-local":
        usage = AdviceUsage(**row["advice"])
        require(usage.ready_ms > 0 and not usage.failures)
        if c.scenario in ("watch", "human"):
            model = row["shared_model"]
            counters = ("starts", "ready", "served", "used", "most_requests", "sent", "completed", "tokens")
            require(all(type(model[k]) is int for k in counters)
                    and model["closed"] is True and model["failed"] is False and model["starts"] == 1
                    and row["advised_players"] == model["ready"] == agents
                    and 2 <= model["served"] <= min(usage.computed, agents)
                    and 1 <= model["used"] <= min(model["served"], usage.accepted)
                    and 1 <= model["most_requests"] <= min(6, usage.requested)
                    and model["sent"] == model["completed"] == usage.computed
                    and usage.computed <= usage.requested <= min(usage.computed + usage.abandoned,
                                                                 model["most_requests"] * agents)
                    and 0 < model["tokens"] == usage.input_tokens == usage.total_tokens <= 1024 * usage.computed)
            data["shared_model"] = {k: model[k] for k in (*counters, "closed", "failed")}
        else:
            require(row["peers"] == "vigil-company" and row["local_entrant"] == ("cli" if c.launcher else "first")
                    and row["advised_players"] == 1 and usage.computed == usage.requested <= 6
                    and usage.total_tokens <= 6144)
        data["advice"] = asdict(usage)
    if c.scenario in ("watch", "human"):
        data["agents"] = agents
        data["reactions"] = numbers(row["reactions"], "attempts", "completed", "during_work", "commands")
        require(row["reactions"]["attempts"] >= row["reactions"]["completed"] > 0)
    return data


def assess(c, row, profiles):
    """Check the independent readbacks again, exporting only bounded fields."""
    s, n = c.scenario, c.seats - int(c.scenario == "human")
    require(row["seed"] == c.seed and row["channels"] == c.channels and (s == "crossing" or row["players"] == n)
            and row.get("passed", s == "smoke") is True)
    if s in ("match", "actorctl", "watch", "human"):
        return participation(c, row, profiles)
    if s == "smoke":
        require(row["schema"] == "vigil.smoke.v1" and row["private_roles"] is True and row["empty_start"] is True
                and row["expected_rejections"] == 3 and row["observed_motion"] > 7 and row["expiry_drift"] <= 2)
        return dict(empty_start=True, private_roles=True,
                    **numbers(row, "observed_motion", "expiry_drift", "expected_rejections"))
    if s == "discretion":
        expected = dict(private_copies=2, public_answers=1, journals=4, named=0)
        require(row["schema"] == "vigil.discretion.v1" and row["own_vote"] is True
                and all(type(row[k]) is int and row[k] == v for k, v in expected.items())
                and type(row["public_statements"]) is int and 1 <= row["public_statements"] <= 4)
        return dict(**expected, own_vote=True, public_statements=row["public_statements"])
    if s == "reasons":
        expected = dict(witnesses=2, questions=2, explanations=1, journals=4)
        left = row["answer_left"]
        require(row["schema"] == "vigil.reasons.v1" and row["own_vote"] is True
                and all(type(row[k]) is int and row[k] == v for k, v in expected.items())
                and type(left) in (int, float) and 17 < left <= 35)
        return dict(**expected, own_vote=True, answer_left=left)
    if s == "speech":
        require(row["schema"] == "vigil.speech.v1")
        if c.channels == "meeting":
            require(row["local_rejected"] == n)
            return numbers(row, "local_rejected")
        require(row["burst_deliveries"] == n * n and row["overheard"] == n - 2
                and row["personal"] == (2 if c.channels == "personal" else 0)
                and row["away_pixels"] > 260 and row["warning_received"] == n - 1)
        return numbers(row, "burst_deliveries", "burst_ms", "overheard", "personal", "away_pixels", "warning_received")
    if s == "crossing":
        require(row["schema"] == "vigil.crossing.v1" and row["overlap"] is True and row["distance"] > 260
                and row["speech_commands"] == 1 and row["out_of_range"] == "listener_missing")
        return dict(overlap=True, stale_target_rejected=True, **numbers(row, "distance", "route_commands"))
    if s in ("flight", "flight_walk"):
        walk = s == "flight_walk"
        require(row["schema"] == "vigil.travel.v1" and row["private_views"] is True
                and row["mode"] == ("walk" if walk else "transfer") and (row["cooldown"] == 0) == walk
                and (row["from_roost"], row["to_roost"]) == (2, 3) and row["final_gap"] <= 14)
        return dict(private_views=True, **numbers(row, "initial_gap", "final_gap", "elapsed", "commands", "cooldown"))
    if s == "callers":
        require(row["schema"] == "vigil.callers.v1" and row["attempts"] == n - 1 and row["observed"] == n
                and row["credits"] == row["owners"] == 1 and row["confirmed_jobs"] == 0)
        return numbers(row, "attempts", "credits", "owners", "confirmed_jobs", "observed")
    if s in ("economy", "council"):
        require(row["schema"] == "vigil.exercise.v1" and row["scenario"] == s)
        confirmed = row["confirmed"]
        times = {}
        if s == "economy":
            require(confirmed["select"] in (1, 2))
            expected = dict(market=2, swap=1, drop=1, pickup=1, use=1, select=confirmed["select"],
                            consult=5, navigate=2, make=1)
        else:
            expected = dict(navigate=1, ring=1, vote=n, consult=5)
            times = numbers(row, "discussion", "voting")
            require(times == dict(discussion=60, voting=18))
            if c.channels != "local":
                times.update(numbers(row, "defence_left", "agent_statements", "answer_left", "opinion_left"))
                require(0 < times["defence_left"] <= 5 and 23 < times["answer_left"] <= 39
                        and 6 < times["opinion_left"] <= 22
                        and type(times["agent_statements"]) is int and 3 <= times["agent_statements"] <= 4)
                expected["speak"] = 4
                expected["consult"] += 2
            else:
                require(not {"defence_left", "agent_statements", "answer_left", "opinion_left"}.intersection(row))
        require(confirmed == expected)
        return dict(confirmed=numbers(confirmed, *expected), **times)
    attempts = row["attempts"]
    require(len(attempts) == (1 if s == "runes" else n) and all(x["status"] == "succeeded" for x in attempts))
    if s == "macro":
        require(row["schema"] == "vigil.macro.v1"
                and all(x["recipe"] == "vigil.provision" and x["confirmed"] >= 3 for x in attempts))
        for x in attempts:
            require(all(type(x[k]) is int for k in ("progress_steps", "progress_reports", "signals"))
                    and 1 <= x["progress_steps"] <= 4
                    and x["progress_steps"] <= x["progress_reports"] < x["signals"] <= 4096)
        return dict(completed=len(attempts), verified=sum(numbers(x, "confirmed")["confirmed"] for x in attempts),
                    progress_reports=sum(x["progress_reports"] for x in attempts),
                    progress_steps=sum(x["progress_steps"] for x in attempts),
                    slowest=max(numbers(x, "elapsed")["elapsed"] for x in attempts))
    require(row["schema"] == "vigil.activity.v1" and row["scenario"] == s
            and all(x["skill"] == s and x["commands"] > 0 for x in attempts))
    return dict(completed=len(attempts), commands=sum(numbers(x, "commands")["commands"] for x in attempts),
                slowest=max(numbers(x, "seconds")["seconds"] for x in attempts))


def verify_case(root, config, name):
    path = root / name
    case = GROUPS[config["group"]][name]
    require(not path.is_symlink() and not (path / "summary.json").is_symlink())
    data = assess(case, files.read_json(path / "summary.json"), config["profiles"])
    audit = vigil_audit.inspect([(name, path, case.seats, case.launcher, case.channels,
                                  files.checksum(path / "summary.json"))])
    require(audit["totals"]["affected_rooms"] == 0)
    return dict(plan=files.digest(config), logs=audit["logs_sha256"], measures=data)


async def play_case(c, player, path, seconds, *, weights=None):
    """Exercise the seat and lobby paths unattended. No keystrokes, camera or fabricated player actions."""
    class Unattended(vigil_room.Window):
        def render(self, number, seats):
            return ["-batchmode", "-nographics", "-disableaudio"]

    mode = ["--watch"] if c.scenario == "watch" else ["--name", "Иней"]
    controls = ["--local", str(weights)] if c.brain == "vigil-local" else c.controls(vigil_room.ROOT)
    args = play_vigil.options(["--player", str(player), "--mute", "--seats", str(c.seats), "--output", str(path),
                               "--seconds", str(seconds), *mode, *controls])
    args.window = Unattended(args.window.human, mute=True)
    async with vigil_room.room(args.player, path, c.seats, seed=c.seed, channels=c.channels,
                               window=args.window) as sessions:
        require(len(sessions) == c.seats - int(not args.watch) and args.window.process is not None)
        result = await play_vigil.follow(sessions, args)
        require(result and result["passed"])
    files.save(path / "summary.json", dict(result, seed=c.seed, channels=c.channels))


async def run(root, group, player, select, weights):
    cases = GROUPS[group]
    if not select or not set(select) <= cases.keys() or len(set(select)) != len(select):
        raise ValueError("Choose distinct cases in the requested group")
    config = plan(group, player)
    root.mkdir(exist_ok=True, parents=True, mode=0o700)
    files.pin_plan(root / "plan.json", config)
    for name in select:
        c, path = cases[name], root / name
        receipt = path / "verified.json"
        if not receipt.exists():
            model = c.controls(vigil_room.ROOT)
            if name == "council":
                model.append("--interview")
            if c.brain == "vigil-local":
                if weights is None:
                    raise ValueError("Supply the pinned local model with --weights")
                model = ["--model", str(weights)]
            print("Starting", name, flush=True)
            if group in ("play", "shared"):
                await play_case(c, player, path, config["seconds"], weights=weights)
            else:
                await vigil_room.main(["--player", str(player), "--output", str(path), "--brain", c.brain,
                                      "--scenario", c.scenario, "--channels", c.channels, "--seed", str(c.seed),
                                      "--seats", str(c.seats), "--seconds", str(config["seconds"]), *model])
            require(plan(group, player) == config)
            files.save(receipt, verify_case(root, config, name))
        require(not receipt.is_symlink() and files.read_json(receipt) == verify_case(root, config, name))
        print("Verified", name, flush=True)


def score(root, group, player, output):
    config = plan(group, player)
    files.check_plan(root / "plan.json", config)
    cases = GROUPS[group]
    rows, seals = {}, []
    for name in cases:
        path = root / name / "verified.json"
        receipt = verify_case(root, config, name)
        require(not path.is_symlink() and files.read_json(path) == receipt)
        rows[name] = receipt["measures"]
        seals.append(receipt["logs"])
    out = files.Run(output, config)
    out.finish(dict(config_sha256=out.config, rooms=len(cases), guests=sum(c.seats for c in cases.values()),
                    affected_rooms=0, logs_sha256=files.digest(seals), checks=rows),
               [sys.modules[__name__], vigil_audit, vigil_matrix, vigil_room, vigil_study, strategy, files,
                *([play_vigil] if group in ("play", "shared") else [])])
    files.verify(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["run", "score"])
    p.add_argument("--group", required=True, choices=GROUPS)
    p.add_argument("--root", required=True, type=Path, help="Private per-group directory")
    p.add_argument("--player", required=True, type=Path)
    p.add_argument("--case", choices=CASES, action="append", help="Run only the named cases in this group")
    p.add_argument("--weights", type=Path, help="Offline Qwen3 directory for the local and shared groups")
    p.add_argument("--output", type=Path, help="New directory for the complete public scores")
    args = p.parse_args()
    if args.mode == "run" and not args.output:
        asyncio.run(run(args.root, args.group, args.player, args.case or list(GROUPS[args.group]), args.weights))
    elif args.mode == "score" and args.output and not args.case and not args.weights:
        score(args.root, args.group, args.player, args.output)
    else:
        p.error("Use run with optional --case and --weights, or score with --output")
