"""Reconcile model work for completed Vigil panels using only public aggregates."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from actor_research import artifacts as files, qwen, strategy, usage
import vigil_guides as guides
from vigil_matrix import Panel
from vigil_results import check_blocks


def count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Expected a nonnegative integer counter")
    return value


def in_game(counts, cells, seats, identity):
    """Charge work even when the speaker no longer needs the answer."""
    worker = {k.removeprefix("worker_"): count(v) for k, v in counts.items() if k.startswith("worker_")}
    tokens = usage.Tokens(**{k: worker.get(k, 0) for k in usage.Tokens.model_fields})
    local = identity.get("guide") in guides.LOCAL
    if not local and any(worker.values()):
        raise ValueError("Unexpected model work in a static arm")
    spec = guides.live_spec(identity) if local else None
    if local and (tokens.output_tokens or not spec.reuse and tokens.cached_input_tokens):
        raise ValueError("Live model work differs from the assigned scoring method")
    per_room = sum(count(cell["live_tokens"] if local else cell.get("live_tokens", 0)) for cell in cells)
    computed, failed, skipped = (worker.get(k, 0) for k in ("computed", "failed", "skipped"))
    scheduled = worker.get("scheduled", 0)
    if (scheduled != computed + failed + skipped or per_room != tokens.total_tokens
            or local and not (count(counts.get("model_used", 0)) == count(counts.get("model_accepted", 0))
                              <= computed <= scheduled <= count(counts.get("model_requested", 0))
                              <= 6 * seats * len(cells))):
        raise ValueError("Live counters disagree with the panel")
    return usage.Meter(model=spec.repository if spec else qwen.REPO, local=True,
                       calls=computed + failed, missing=failed, tokens=tokens)


def preparation(counts, cells, identity):
    """Charge the one public warmup at each model load to the first following room."""
    calls, tokens = 0, 0
    for row in cells:
        n = count(row.get("startup_calls", 0))
        value = count(row.get("startup_tokens", 0))
        if n > 1 or not n <= value <= n * 1024:
            raise ValueError("Invalid room warmup budget")
        calls += n
        tokens += value
    if (count(counts.get("startup_calls", 0)) != calls or count(counts.get("startup_tokens", 0)) != tokens
            or calls and identity.get("guide") not in guides.LOCAL):
        raise ValueError("Unaccounted preparation")
    if not calls:
        return []
    return [usage.Meter(model=guides.live_spec(identity).repository, local=True, calls=calls, tokens=usage.Tokens(
        input_tokens=tokens, total_tokens=tokens, output_tokens=0, cached_input_tokens=0))]


def outcomes(counts, cells, seats):
    victories, correct = 0, 0
    for cell in cells:
        victory = count(cell["village_win"])
        ballots = cell["correct_ballots_per_civilian"]
        if victory > 1 or type(ballots) not in (int, float) or not 0 <= ballots <= 1000:
            raise ValueError("Invalid outcome")
        votes = ballots * (seats - 1)
        if abs(round(votes) - votes) > .00001:
            raise ValueError("Non-integral voting outcome")
        victories += victory
        correct += round(votes)
    if (count(counts["villagers"]) != (seats - 1) * len(cells)
            or count(counts["village_wins"]) != victories or count(counts.get("correct_ballots", 0)) != correct):
        raise ValueError("Outcome totals disagree with the starting blocks")
    return dict(village_wins=victories, correct_ballots=correct)


def account(cfg, cells, report, *, decisions=None, prices=None):
    plan = Panel.model_validate(cfg["panel"])
    check_blocks(plan, cells, report)
    identities = cfg.get("guides", {})
    if identities.keys() != {a for a, spec in plan.arms.items() if spec.guide}:
        raise ValueError("Missing or unexpected recorded guide")
    names = sorted({n for spec in plan.arms.values() for n in guides.required(spec.guide)})
    if names and decisions is None:
        raise ValueError("Supply the verified decisions used to prepare this panel")
    study = usage.recorded(decisions) if names else None
    tables = {k: strategy.load(decisions, k) for k in names}
    teachers = {k: study.meters[k] for k in names}

    def cost(probes, workers, matches, loads):
        batches = [teachers[key] for key in probes] + loads
        return dict(preparation=usage.groups(batches, matches=matches, prices=prices),
                    play=usage.summary(workers, matches=matches, prices=prices),
                    combined=usage.groups([*batches, *workers], matches=matches, prices=prices))

    n = len(plan.seeds)
    arms, work, warmups = {}, [], []
    for name, spec in plan.arms.items():
        identity = identities.get(name, {})
        probes = guides.required(spec.guide)
        if identity.get("guide") != spec.guide:
            raise ValueError("Strategy differs from the planned treatment")
        if spec.guide == "first_choice" and identity != guides.Bundle("first_choice").identity:
            raise ValueError("Different option order or budget")
        if probes:
            if (identity.get("policies_sha256") != files.digest({k: tables[k] for k in probes})
                    or identity.get("prompts_sha256") != study.config):
                raise ValueError("Mismatched language decisions")
        elif {"prompts_sha256", "policies_sha256"}.intersection(identity):
            raise ValueError("Unaccounted language guide")
        counts = report["totals"][name]["counts"]
        rows = list(cells["values"][name].values())
        worker = in_game(counts, rows, plan.seats, identity)
        loaded = preparation(counts, rows, identity)
        warmups.extend(loaded)
        work.append(worker)
        arms[name] = dict(probes=list(probes), outcomes=outcomes(counts, rows, plan.seats),
                          **cost(probes, [worker], n, loaded))

    # Descriptive yield for spending the whole setup on one treatment.
    # Only compare against rules with the same non-model interventions.
    rules = plan.arms.get("rules")
    if rules and rules.guide in (None, "rules"):
        controls = arms["rules"]["outcomes"]
        for name, row in arms.items():
            measured = row["combined"]["all"]
            total = measured["total_tokens"]
            if (total and not measured["unmetered_calls"]
                    and plan.arms[name].model_copy(update={"guide": None}) == rules.model_copy(update={"guide": None})):
                row["change_vs_rules_per_1000_tokens"] = {
                    k: round(1000 * (row["outcomes"][k] - v) / total, 6) for k, v in controls.items()}

    return dict(study="vigil.budget.v1", answers_sha256=study.answers if study else None,
                panel_sha256=files.digest(cfg), prices_sha256=files.digest(prices.model_dump()) if prices else None,
                panel=dict(probes=names, **cost(names, work, n * len(arms), warmups)), standalone=arms)


def audit(folder, *, decisions=None, prices=None):
    meta = files.verify(folder)
    if "cells.json" not in meta["files_sha256"]:
        raise ValueError("Missing checksummed scores")
    cfg = files.read_json(folder / "config.json")
    report = files.read_json(folder / "report.json", 8_000_000)
    cells = files.read_json(folder / "cells.json", 8_000_000)
    if report["config_sha256"] != meta["config_sha256"]:
        raise ValueError("Mismatched panel report")
    return dict(cells_sha256=meta["files_sha256"]["cells.json"], report_sha256=meta["files_sha256"]["report.json"],
                **account(cfg, cells, report, decisions=decisions, prices=prices))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--panel", type=Path, required=True)
    p.add_argument("--decisions", type=Path, help="counsel archive used to prepare one or more strategies")
    p.add_argument("--prices", type=Path, help="optional actor.prices.v1 rate sheet")
    args = p.parse_args()
    rates = usage.Prices.model_validate(files.read_json(args.prices)) if args.prices else None
    print(json.dumps(audit(args.panel, decisions=args.decisions, prices=rates), sort_keys=True, indent=2))
