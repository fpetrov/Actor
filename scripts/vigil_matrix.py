"""Interleave, resume and regrade bounded native Vigil social experiments."""
from __future__ import annotations

import argparse
import asyncio
from collections import defaultdict
from pathlib import Path
import random
import sys
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from actor_research import artifacts as files, bells, care, conversations, morning, repair, standby, stats, stock, verdict
from actor_research import alerts, council_time, markets, positions, recovery, supplements, visits
from actor_vigil import visits as meetings, warnings
import vigil_guides
import vigil_room
import vigil_social
import vigil_study

Name = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,31}$")]
Seed = Annotated[int, Field(ge=0, lt=2**31)]


class Arm(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    channels: Literal["meeting", "local", "both", "personal"]
    memory: Literal["evidence", "direct", "recent", "mixture"] = "evidence"
    silent: bool = False
    stock: bool = Field(default=False, exclude_if=lambda value: not value)
    aid_window: bool = Field(default=False, exclude_if=lambda value: not value)
    bell_window: bool = Field(default=False, exclude_if=lambda value: not value)
    trade_cycle: bool = Field(default=False, exclude_if=lambda value: not value)
    endorsement: Literal["formal", "village", "monster", "both"] | None = Field(
        default=None, exclude_if=lambda value: value is None)
    discussion_seconds: int | None = Field(
        default=None, ge=council_time.SECONDS, le=council_time.SECONDS, exclude_if=lambda value: value is None)
    guide: Name | None = Field(default=None, exclude_if=lambda value: value is None)
    witness: Literal["shadow", "guarded"] | None = Field(default=None, exclude_if=lambda value: value is None)
    conduct: Literal["standard", "audience", "partners", "combined", "early", "purchase", "frugal", "express",
                     "signal", "greedy", "total", "pledges", "sharing", "monitor", "attentive",
                     "equipped", "standby", "notice", "heed", "delayed", "stay", "visit", "linger", "visit_late"] = Field(
        default="standard", exclude_if=lambda value: value == "standard")
    routes: Literal["both", "neither", "village", "monster"] = Field(
        default="both", exclude_if=lambda value: value == "both")
    dialogue: Literal["original", "literal", "expanded", "passing", "pause"] | None = Field(
        default=None, exclude_if=lambda value: value is None)
    first_jobs: list[Literal["order", "search", "provision"]] | None = Field(
        default=None, min_length=6, max_length=6, exclude_if=lambda value: value is None)


class Panel(BaseModel):
    model_config = Arm.model_config
    study: Literal["vigil.panel.v1"]
    seats: int = Field(ge=2, le=8)
    seconds: int = Field(ge=10, le=900)
    order_seed: Seed
    seeds: list[Seed] = Field(min_length=2, max_length=32)
    reference: Name
    arms: dict[Name, Arm] = Field(min_length=2, max_length=16)
    lobby_retries: int = Field(default=0, ge=0, le=2, exclude_if=lambda v: v == 0)
    opening_fit: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$", exclude_if=lambda v: v is None)
    team_fit: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$", exclude_if=lambda v: v is None)
    witness_profile: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$", exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def checked(self):
        if (len(set(self.seeds)) != len(self.seeds) or self.reference not in self.arms
                or len(self.seeds) * len(self.arms) > 144):
            raise ValueError("Require distinct seeds, a reference arm and at most 144 games")
        if (any(a.dialogue for a in self.arms.values())
                and any(not a.dialogue or a.silent or a.channels == "meeting" for a in self.arms.values())):
            raise ValueError("A wording comparison requires dialogue enabled in all arms")
        if len({a.stock for a in self.arms.values()}) > 1:
            raise ValueError("Record availability equally across treatments")
        if (any(a.conduct in warnings.DELAYS for a in self.arms.values()) and
                any(a.conduct not in warnings.DELAYS or a.channels == "meeting" or a.silent
                    for a in self.arms.values())):
            raise ValueError("Measure warnings in every arm with local speech enabled")
        if len({a.trade_cycle for a in self.arms.values()}) > 1:
            raise ValueError("Rotate professions equally across treatments")
        if (any(a.conduct in meetings.MODES for a in self.arms.values()) and
                (self.seats != 4 or any(a.conduct not in meetings.MODES or not a.trade_cycle
                 or a.channels != "personal" or a.silent for a in self.arms.values()))):
            raise ValueError("Measure visits throughout a four-person panel with rotating professions")
        if len({a.aid_window for a in self.arms.values()}) > 1:
            raise ValueError("Collect rescue delays equally across treatments")
        if len({a.bell_window for a in self.arms.values()}) > 1:
            raise ValueError("Collect bell observations equally across treatments")
        if (any(a.endorsement for a in self.arms.values())
                and any(not a.endorsement or a.silent or a.channels == "local" for a in self.arms.values())):
            raise ValueError("Endorsement testing requires council speech and verdicts in every arm")
        if (len({a.discussion_seconds for a in self.arms.values()}) > 1
                or any(a.discussion_seconds and not a.endorsement for a in self.arms.values())):
            raise ValueError("Require the same discussion clock and verdicts in every arm")
        if any((a.first_jobs is None) != (self.opening_fit is None) for a in self.arms.values()):
            raise ValueError("Opening prescriptions and training archive must apply to the full panel")
        if self.team_fit is not None and self.opening_fit is None:
            raise ValueError("Group rewards require an opening archive")
        if self.witness_profile or any(a.witness for a in self.arms.values()):
            expected = {mode: Arm(channels="personal", endorsement="formal", witness=mode)
                        for mode in supplements.MODES}
            if self.seats != 4 or not self.witness_profile or self.reference != "shadow" or self.arms != expected:
                raise ValueError("Compare observed and applied votes with the same four-person evidence policy")
        return self

    def order(self):
        rng = random.Random(self.order_seed)
        for seed in self.seeds:
            order = sorted(self.arms)
            rng.shuffle(order)
            for name in order:
                yield seed, name

    def settings(self, seed, arm, build, guides=None):
        routes = self.arms[arm].routes
        expected = dict(study="vigil.social.v2", seats=self.seats, seconds=self.seconds, seeds=[seed],
                        convene=True, renew=routes != "neither", build=build,
                        **self.arms[arm].model_dump(exclude={"guide", "routes"}))
        if routes in ("village", "monster"):
            expected["routes"] = routes
        if self.lobby_retries:
            expected["lobby_retries"] = self.lobby_retries
        if self.witness_profile:
            expected["witness_profile"] = self.witness_profile
        guide = self.arms[arm].guide
        if guide is not None:
            if not guides or guides.get(arm, {}).get("guide") != guide:
                raise ValueError("Missing or unexpected advisory policy")
            expected["strategy"] = guides[arm]
        return expected


def source():
    # Cover adapter helpers, Runtime, generated contracts, policy and broker
    # even when not listed individually in the entry point's run manifest.
    base = vigil_room.ROOT
    code = [base / "scripts" / n for n in ("vigil_room.py", "vigil_study.py", "vigil_learning.py",
                                          "vigil_social.py", "vigil_matrix.py", "vigil_guides.py")]
    code.append(base / "deploy/ford/room_broker.py")
    code.append(base / "runtime/actor_vigil/rules.json")
    code.extend((base / "generated/python/extensions/vigil/metadata").glob("vigil.v1.*"))
    for folder in ("runtime/actor_runtime", "runtime/actor_autonomy", "runtime/actor_vigil",
                   "runtime/actor_research", "generated/python/extensions/vigil"):
        code.extend((base / folder).rglob("*.py"))
    return files.digest({str(path.relative_to(base)): files.checksum(path) for path in code})


def trajectories(folder, expected):
    """Recompute the match grade independently of the aggregate report format."""
    meta = files.verify(folder)
    seed, = expected["seeds"]
    if meta["config_sha256"] != files.digest(expected):
        raise ValueError("Unexpected treatment, build or seed")
    match, participants = checked_game(folder, meta, expected, seed)
    return match, participants, meta


def check_setup(folder, meta, expected, seed):
    if expected.get("lobby_retries") and f"lobby-{seed}.json" not in meta["files_sha256"]:
        raise ValueError("Missing checksum for lobby journal")
    vigil_social.check_lobby(folder, seed, expected["seats"], expected.get("lobby_retries", 0))


def checked_game(folder, meta, expected, seed):
    """Regrade one game from a verified single-room or multi-start capture."""
    check_setup(folder, meta, expected, seed)
    names = (f"private-{seed}.json", f"match-{seed}.json")
    if not set(names) <= meta["files_sha256"].keys():
        raise ValueError("No checksummed trajectories to regrade")
    participants, match = (files.read_json(folder / name, 16_000_000) for name in names)
    if any("care" in p and p["care"] != expected.get("conduct", "standard") for p in participants):
        raise ValueError("Unexpected conduct in aid log")
    if any(p.get("dialogue") != expected.get("dialogue") for p in participants):
        raise ValueError("Dialogue treatment mismatch")
    if any(("stock" in p) != expected.get("stock", False) for p in participants):
        raise ValueError("Stock instrumentation mismatch")
    if any(("warning" in p) != (expected.get("conduct") in warnings.DELAYS) for p in participants):
        raise ValueError("Missing or unexpected warning measurements")
    if any(("aid_window" in p) != expected.get("aid_window", False) for p in participants):
        raise ValueError("Missing or unexpected rescue timings")
    if any(("bell_window" in p) != expected.get("bell_window", False) for p in participants):
        raise ValueError("Missing or unexpected bell observations")
    morning.check_assignment(participants, seed, expected.get("first_jobs"))
    markets.check_assignment(participants, seed, expected.get("trade_cycle", False))
    visits.check_assignment(participants, expected.get("conduct"))
    verdict.check_assignment(participants, expected.get("endorsement"))
    council_time.check_assignment(participants, expected.get("discussion_seconds"))
    supplements.check_assignment(participants, expected.get("witness"), expected.get("witness_profile"))
    if "routes" in expected or any("routes" in p for p in participants):
        # The scorer alone joins the owner's private allegiance and the
        # intervention. No agent learns who else has renewal enabled.
        for p in participants:
            team = "village" if p["summary"]["role"] == "villager" else "monster"
            enabled = expected["renew"] and expected.get("routes", "both") in ("both", team)
            if p.get("routes", {}).get("enabled") is not enabled:
                raise ValueError("Unexpected per-seat route treatment")
    if (len(participants) != expected["seats"] or type(match["seed"]) is not int or match["seed"] != seed
            or match["winner"] != participants[0]["summary"]["result"]):
        raise ValueError("Unexpected seats, winner or start")
    guide = expected.get("strategy", {}).get("guide")
    for player in participants:
        vigil_guides.check_scope(guide, player)
    active = guide in vigil_guides.LOCAL
    if active:
        vigil_guides.live_spec(expected["strategy"])
    if active != (match.get("meter") is not None):
        raise ValueError("Missing or unexpected runtime measurement")
    grade = conversations.grade(participants, meter=match.get("meter"))
    if any(match[k] != grade[k] for k in grade):
        raise ValueError("Match grade differs from trajectories")
    return match, participants


def nonfirst(participants, guide):
    """Reconstruct the displayed order separately from the planner's default."""
    if guide not in (None, "rules", "first_choice") and guide not in vigil_guides.LOCAL:
        raise ValueError("Position control requires the same local choice interface")
    decisions = [positions.counts(p, first_only=guide == "first_choice") for p in participants]
    if guide in (None, "rules") and any(row["used"] for row in decisions):
        raise ValueError("Unexpected advice in the rules control")
    return sum(row["used"] - row["first"] for row in decisions)


def cell(folder, expected, *, order_control=False, group_opening=False):
    """Reject incomplete manifests, configuration drift and nonreproducible scores."""
    match, participants, meta = trajectories(folder, expected)
    report = files.read_json(folder / "report.json")
    if report != dict(study=expected["study"], config_sha256=files.digest(expected),
                      **conversations.summary([match])):
        raise ValueError("Cell report differs from trajectories")
    if order_control:
        match = dict(match, nonfirst=nonfirst(participants, expected.get("strategy", {}).get("guide")))
    if group_opening:
        match = dict(match, opening_purchases=sum(p["morning"]["chosen"] == "provision" for p in participants))
    return match, files.digest(meta["source_sha256"]), files.checksum(folder / "manifest.json")


def cohort(rows):
    result = conversations.summary(list(rows.values()))
    metrics = {}
    for seed, row in rows.items():
        c = row["counts"]
        metrics[seed] = {
            "village_win": c["village_wins"], "belief_brier": c["role_brier_sum"] / c["villagers"],
            "civilian_survival": c["civilian_survivors"] / c["villagers"],
            "correct_ballots_per_civilian": c.get("correct_ballots", 0) / c["villagers"],
            "initiated": c.get("initiated", 0), "lines": c.get("lines", 0),
            "overheard_used": c.get("overheard_used", 0), "rescues": c["rescues"],
            "agreements": c["agreements"], "orders": c["village_orders"],
            "work_share": c["active_s"] / c["seconds"],
            "alternatives": c.get("altered", 0), "adjusted_ballots": c.get("ballot_changes", 0),
            "speech_changes": c.get("model_changes", 0), "live_tokens": c.get("worker_total_tokens", 0),
            "mistaken_ballots_per_civilian": (c.get("civilian_ballots", 0) - c.get("abstain", 0)
                                               - c.get("correct_ballots", 0)) / c["villagers"],
            "abstentions_per_civilian": c.get("abstain", 0) / c["villagers"],
            "marked_switches": c.get("deceived_into_switch", 0),
        }
        if "nonfirst" in row:
            metrics[seed]["nonfirst"] = row["nonfirst"]
        if c.get("profiled"):
            metrics[seed].update({
                "retired_share": c.get("pause_retired", 0.) / c["seconds"],
                "no_goal_share": c.get("pause_no_goal", 0.) / c["seconds"],
                "ineligible_share": c.get("pause_ineligible", 0.) / c["seconds"],
                "mean_longest_rest": c["longest_rest_sum"] / c["profiled"],
                "interruptions": c["interruptions"], "covert_claims": c.get("covert_claims", 0),
                "audience_forecasts": c.get("audience_forecasts", 0),
                "avoided": c.get("identified_avoidance", 0),
                "confirmed_per_minute": 60 * c["confirmed"] / c["seconds"],
                "local_lines": sum(row["voices"].get(k, 0) for k in ("aside", "whisper", "call", "talk")),
                "ballot_successes": c.get("correct_ballots", 0),
                "suspect_switches": c.get("switched", 0),
                "belief_errors": c.get("deceived_into_switch", 0),
            })
        if c.get("warning_games"):
            metrics[seed].update({k: c[k] for k in alerts.METRICS})
        if c.get("standby_games"):
            metrics[seed].update({k: c[k] for k in standby.METRICS})
        if c.get("bell_games"):
            metrics[seed].update({k: c[k] for k in bells.METRICS})
            metrics[seed].update({k: c.get(k, 0.) for k in ("wait_delegate", "bell_delegated_s", "backup_due_s")})
            metrics[seed].update({k: c.get(k, 0) for k in (
                "model_requested", "model_accepted", "model_expired", "model_stale",
                "worker_computed", "worker_cached_input_tokens", "worker_failed", "response_s",
                "startup_tokens", "startup_calls", "startup_s")})
        if c.get("care_games"):
            metrics[seed].update({k: c[k] for k in care.COUNTS})
        if c.get("timed_aid_games"):
            metrics[seed].update({k: c[k] for k in care.DELAYS})
        if c.get("stock_games"):
            metrics[seed].update({k: c[k] for k in stock.COUNT})
        if c.get("verdict_games"):
            metrics[seed].update({k: c[k] for k in verdict.METRICS})
        if c.get("clock_games"):
            metrics[seed].update({k: c[k] for k in council_time.METRICS})
        if c.get("witness_games"):
            metrics[seed].update({k: c[k] for k in supplements.COUNTS})
        if c.get("profession_games"):
            metrics[seed].update({k: c[k] for k in (*markets.METRICS, *markets.TRADES)})
        if c.get("visit_games"):
            metrics[seed].update({k: c[k] for k in visits.METRICS})
        if c.get("rest_profiles"):
            if c["rest_profiles"] != c["profiled"]:
                raise ValueError("Mixed rest schemas within a watch")
            metrics[seed].update(field_no_goal_share=c["field_no_goal_s"] / c["seconds"],
                                 rest_periods=c["rest_periods"], wake_timer=c.get("wake_timer", 0),
                                 wake_signal=c.get("wake_signal", 0))
        if c.get("morning_seats"):
            if c["morning_seats"] != c["villagers"]:
                raise ValueError("Each civilian belongs in the preparation denominator")
            metrics[seed]["opening_choices"] = c["morning_eligible"]
            if "opening_purchases" in row:
                metrics[seed]["opening_purchases"] = row["opening_purchases"]
            for measure in ("work", "kit", "ready"):
                metrics[seed]["morning_" + measure + "_s"] = c["morning_" + measure] / (10 * c["villagers"])
        if c.get("reword_games"):
            metrics[seed].update({k: c[k] for k in repair.COUNTS})
        if c.get("economy"):
            for k in ("mirrors", "mirror_coins", "mirror_checks", "mirror_marks", "mirror_clear",
                      "mirror_witness", "mirror_alibi", "mirror_trades", "mirror_before_vote"):
                metrics[seed][k] = c[k]
        if "mirror_attempts" in c:
            for k in ("mirror_attempts", "mirror_unconfirmed", "mirror_unconfirmed_coins",
                      "mirror_unconfirmed_items", "mirror_unchanged", "mirror_unexplained"):
                metrics[seed][k] = c[k]
        if c.get("routed"):
            row_values = metrics[seed]
            row_values["successful_attacks"] = c.get("successful_attacks", 0)
            for team, seats in (("civilian", c["villagers"]), ("marked", 1)):
                for k in ("eligible", "retried", "finished"):
                    row_values[team + "_" + k] = c[team + "_" + k]
                for k in ("retired_s", "recovery_s", "waiting_s"):
                    row_values[team + "_" + k] = c[team + "_" + k] / seats
                row_values[team + "_confirmed_per_minute"] = 60 * c[team + "_confirmed"] / c[team + "_seconds"]
    return result, metrics


def check_opening(panel, build, folder):
    if panel.opening_fit is not None:
        if panel.team_fit is not None:
            from vigil_steward import transfer
        else:
            from vigil_morning import transfer
        if folder is None or transfer(folder, build) != panel.model_dump():
            raise ValueError("Use the complete frozen opening plan with the matching training archive")
    elif folder is not None:
        raise ValueError("Unexpected opening archive")


async def run(panel, root, player, shard, shards, limit, *, decisions=None, fitted=None, local=None, device="cpu",
              opening=None):
    if not (0 <= shard < shards <= len(panel.seeds) and 1 <= limit <= 144):
        raise ValueError("Invalid seed shard or game limit")
    build = vigil_study.identify(player)
    check_opening(panel, build, opening)
    if panel.witness_profile and panel.witness_profile != vigil_social.witness_profile().sha256:
        raise ValueError("The live witness profile differs from the registered study")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    config = {"panel": panel.model_dump(), "build": build, "source": source()}
    engine = vigil_guides.model([arm.guide for arm in panel.arms.values()], local, device)
    bundles = {name: vigil_guides.Bundle(arm.guide, decisions=decisions, fitted=fitted, test=panel.seeds,
                                         build=build, seats=panel.seats, engine=engine)
               for name, arm in panel.arms.items() if arm.guide}
    if bundles:
        config["guides"] = {name: b.identity for name, b in bundles.items()}
    files.pin_plan(root / "panel.json", config)
    new, reference, setups = 0, None, {}
    for seed, name in panel.order():
        if panel.seeds.index(seed) % shards != shard:
            continue
        folder = root / f"{seed}-{name}"
        if not folder.exists():
            if new == limit:
                break
            args = argparse.Namespace(seats=panel.seats, seconds=panel.seconds, seeds=[seed], output=folder,
                lobby_retries=panel.lobby_retries,
                player=player, no_bell=False, locked=False, offset=panel.seeds.index(seed),
                **panel.arms[name].model_dump())
            print("Starting", seed, name, flush=True)
            await vigil_social.run(args, bundle=bundles.get(name))
            new += 1
        match, signature, _ = cell(folder, panel.settings(seed, name, build, config.get("guides")))
        reference = reference or signature
        if signature != reference or setups.setdefault(seed, match["fingerprint"]) != match["fingerprint"]:
            raise ValueError("Manifests or seeded initial conditions diverged")
        print("Verified", seed, name, flush=True)


def factorial_effects(panel, reports, attribute, off, first, second, both):
    """Only form a factorial comparison when all other settings match."""
    base = panel.arms[panel.reference]
    if getattr(base, attribute) != off:
        return {}
    names = {}
    for name, arm in panel.arms.items():
        level = getattr(arm, attribute)
        if level == off or arm.model_copy(update={attribute: off}) != base:
            continue
        if level in names:
            return {}
        names[level] = name
    if set(names) != {first, second, both}:
        return {}
    order = (panel.reference, names[first], names[second], names[both])

    def column(group, key):
        return {index: data[key] for index, data in reports[group][1].items()}

    columns = next(iter(reports[panel.reference][1].values()))
    results = {key: stats.factorial(*(column(arm, key) for arm in order)) for key in columns}
    return {attribute: {"first": first, "second": second, "arms": order, "contrasts": results}}


def timing_effects(panel, reports):
    """Cross the listener's memory with the marked player's opportunity to bluff."""
    base = panel.arms[panel.reference]
    if (base.memory != "evidence" or base.conduct != "standard" or base.silent
            or base.channels == "local" or len(panel.arms) != 4):
        return {}
    order = []
    for memory, conduct in (("evidence", "standard"), ("recent", "standard"),
                            ("evidence", "early"), ("recent", "early")):
        required = base.model_copy(update=dict(memory=memory, conduct=conduct))
        matches = [key for key, arm in panel.arms.items() if arm == required]
        if len(matches) != 1:
            return {}
        order.append(matches[0])

    def column(name, key):
        return {seed: row[key] for seed, row in reports[name][1].items()}

    keys = next(iter(reports[panel.reference][1].values()))
    contrasts = {}
    for k in keys:
        a, b, c, d = [column(name, k) for name in order]
        contrasts[k] = {**stats.factorial(a, b, c, d),
                        "late": stats.paired(b, a), "early": stats.paired(d, c),
                        "within_evidence": stats.paired(c, a), "within_recent": stats.paired(d, b)}
    return {"timing": {"first": "recent", "second": "early", "arms": order, "contrasts": contrasts}}


def conduct_effects(panel, reports):
    return factorial_effects(panel, reports, "conduct", "standard", "audience", "partners", "combined")


def sharing_effects(panel, reports):
    """Cross permission to exchange items with access to private speech."""
    base = panel.arms[panel.reference]
    if (base.channels != "both" or base.conduct != "standard" or not base.stock
            or base.silent or len(panel.arms) != 4):
        return {}
    order = []
    for channel in ("both", "personal"):
        for mode in ("standard", "sharing"):
            arm = base.model_copy(update=dict(channels=channel, conduct=mode))
            names = [k for k, a in panel.arms.items() if a == arm]
            if len(names) != 1:
                return {}
            order.extend(names)

    contrasts = {}
    for k in next(iter(reports[panel.reference][1].values())):
        a, b, c, d = [{seed: row[k] for seed, row in reports[name][1].items()} for name in order]
        contrasts[k] = {**stats.factorial(a, b, c, d),
                        "open": stats.paired(b, a), "personal": stats.paired(d, c),
                        "sharing": stats.paired(d, b)}
    return {"exchange": {"first": "sharing", "second": "personal", "arms": order, "contrasts": contrasts}}


def route_effects(panel, reports):
    return factorial_effects(panel, reports, "routes", "neither", "village", "monster", "both")


def endorsement_effects(panel, reports):
    return factorial_effects(panel, reports, "endorsement", "formal", "village", "monster", "both")


def transfer_effects(panel, reports):
    return factorial_effects(panel, reports, "guide", "rules", "transfer_speech", "transfer_ballot", "transfer_both")


def conduct_pair(panel, reports, first, second):
    left, right = panel.arms.get(first), panel.arms.get(second)
    if (not left or not right or left.conduct != first or right.conduct != second
            or left.model_copy(update={"conduct": second}) != right):
        return {}
    def column(name, key):
        return {i: data[key] for i, data in reports[name][1].items()}
    columns = next(iter(reports[first][1].values()))
    return {first + "_minus_" + second: {
        k: stats.paired(column(first, k), column(second, k)) for k in columns}}


def cost_effects(panel, reports):
    return conduct_pair(panel, reports, "frugal", "express")


def aid_effects(panel, reports):
    direct = {}
    for first, second in (("greedy", "signal"), ("total", "signal"), ("total", "greedy"), ("pledges", "total"),
                          ("attentive", "monitor")):
        direct.update(conduct_pair(panel, reports, first, second))
    return {"aid": direct} if direct else {}


def repair_effects(panel, reports):
    if not all(name in panel.arms and panel.arms[name].dialogue == name for name in repair.MODES):
        return {}
    if any(arm.model_copy(update={"dialogue": "original"}) != panel.arms["original"]
           for arm in panel.arms.values()):
        return {}
    def column(name, key):
        return {i: data[key] for i, data in reports[name][1].items()}
    return {"clarification": {
        left + "_minus_" + right: {
            k: stats.paired(column(left, k), column(right, k)) for k in next(iter(reports[left][1].values()))}
        for left, right in (("expanded", "literal"), ("passing", "expanded"),
                            ("pause", "passing"), ("pause", "original"))}}


def score(panel, root, output, *, opening=None):
    if (root / "panel.json").is_symlink():
        raise ValueError("Expected the original study plan")
    config = files.read_json(root / "panel.json")
    check_opening(panel, config["build"], opening)
    if (files.canonical(config["panel"]) != files.canonical(panel.model_dump())
            or config["source"] != source()):
        raise ValueError("Run the scorer from the recorded code and configuration")
    arms, setups, hashes = defaultdict(dict), {}, {}
    signature = None
    order_control = any(arm.guide == "first_choice" for arm in panel.arms.values())
    for seed, name in panel.order():
        path = root / f"{seed}-{name}"
        row, sha, origin = cell(path, panel.settings(seed, name, config["build"], config.get("guides")),
                                order_control=order_control, group_opening=panel.team_fit is not None)
        if (signature and signature != sha) or setups.setdefault(seed, row["fingerprint"]) != row["fingerprint"]:
            raise ValueError("Cannot compare different code or different initial conditions")
        signature = sha
        hashes[path.name] = origin
        arms[name][seed] = row
    reports = {name: cohort(rows) for name, rows in arms.items()}
    baseline = reports[panel.reference][1]
    comparison = {}
    def values(group, key):
        return {seed: d[key] for seed, d in group.items()}
    for name, (_, points) in reports.items():
        if name != panel.reference:
            comparison[name] = {k: stats.paired(values(points, k), values(baseline, k))
                                for k in next(iter(baseline.values()))}
    out = files.Run(output, config)
    files.save(out.path / "cells.json", stats.rounded({
        "manifest_sha256": hashes, "starts": setups, "values": {k: v[1] for k, v in reports.items()}}))
    out.finish(stats.rounded({"config_sha256": out.config, "paired": comparison, **conduct_effects(panel, reports),
                              **endorsement_effects(panel, reports),
                              **route_effects(panel, reports), **cost_effects(panel, reports),
                              **repair_effects(panel, reports), **transfer_effects(panel, reports),
                              **factorial_effects(panel, reports, "conduct", "stay", "visit", "linger", "visit_late"),
                              **aid_effects(panel, reports), **timing_effects(panel, reports),
                              **sharing_effects(panel, reports), **conduct_pair(panel, reports, "standby", "equipped"),
                              **conduct_pair(panel, reports, "heed", "delayed"),
                              "totals": {k: v[0] for k, v in reports.items()}}),
               [sys.modules[__name__], bells, conversations, stats, files, standby, positions, alerts, warnings, recovery,
                *([sys.modules["vigil_steward"], sys.modules["vigil_morning"], morning]
                  if panel.team_fit is not None else []),
                *([council_time] if panel.arms[panel.reference].discussion_seconds else []),
                *([visits, meetings] if panel.arms[panel.reference].conduct in meetings.MODES else [])])
    files.verify(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "score"))
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--player", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--limit", type=int, default=144)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--decisions", type=Path)
    parser.add_argument("--fitted", type=Path)
    parser.add_argument("--opening", type=Path, help="Checked opening study with held-out starts")
    parser.add_argument("--local", type=Path, help="model directory, or parent containing both pinned model folders")
    parser.add_argument("--device", choices=("cpu", "mps"), default="cpu")
    args = parser.parse_args()
    panel = Panel.model_validate(files.read_json(args.config))
    if args.mode == "run" and args.player:
        asyncio.run(run(panel, args.root, args.player, args.shard, args.shards, args.limit,
                        decisions=args.decisions, fitted=args.fitted, local=args.local, device=args.device,
                        opening=args.opening))
    elif args.mode == "score" and args.output:
        score(panel, args.root, args.output, opening=args.opening)
    else:
        parser.error("Supply --player to run or --output to score")


if __name__ == "__main__":
    main()
