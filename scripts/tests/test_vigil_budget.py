"""Check prepared, repeated, late, dropped and unmetered work. No provider required."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
from actor_research import qwen, usage
import vigil_budget as b


RESULTS = Path(__file__).parents[2] / "docs/research/results"
DECISIONS = RESULTS / "counsel-v1"


def sample():
    modes = dict(rules=None, cached="cached", ask="live", group="ensemble", hybrid="hybrid")
    arms = {name: dict(channels="personal", guide=mode) for name, mode in modes.items()}
    identity = {a: b.guides.Bundle(modes[a], decisions=DECISIONS).identity for a in ("cached", "group")}
    identity["hybrid"] = dict(identity["group"], guide="hybrid")
    identity["ask"] = dict(guide="live", weights=qwen.REVISION, calls=6)
    cfg = dict(guides=identity,
               panel=dict(study="vigil.panel.v1", seats=4, seconds=260, order_seed=2,
                          seeds=[2, 3], reference="cached", arms=arms))
    cells = dict(starts={"2": "3"*64, "3": "1"*64},
                 manifest_sha256={f"{s}-{a}": "c"*64 for a in arms for s in [2, 3]},
                 values={k: {str(s): dict(village_win=int(s == 2 and k != "rules"),
                            correct_ballots_per_civilian=.333333, live_tokens=48 if k == "ask" else 0)
                            for s in [2, 3]} for k in arms})
    totals = {k: dict(counts=dict(games=2, villagers=6, village_wins=int(k != "rules"), correct_ballots=2))
              for k in arms}
    totals["ask"]["counts"].update(worker_input_tokens=96, worker_cached_input_tokens=10, worker_total_tokens=96,
                                   worker_computed=2, worker_scheduled=3, worker_skipped=1, model_used=1,
                                   model_accepted=1, model_requested=3)
    return cfg, cells, dict(totals=totals, paired={k: {} for k in arms if k != "cached"})


def test_once_per_unique_batch_and_all_completed_work_even_after_timeout():
    rates = usage.Prices(spec="actor.prices.v1", currency="EUR", per_million={
        qwen.REPO: {"input": "1", "cached": "0", "output": "2"}})
    data = b.account(*sample(), decisions=DECISIONS, prices=rates)
    panel, arms = data["panel"], data["standalone"]
    assert panel["preparation"] == usage.audit(DECISIONS, probes=b.guides.TEACHERS,
                                               matches=10, prices=rates)["usage"]
    assert panel["combined"]["all"]["calls"] == 6
    assert panel["combined"]["all"]["estimated_amount"] is None
    assert panel["combined"]["local"]["estimated_amount"] is not None
    assert arms["group"] == arms["hybrid"]
    assert arms["cached"]["combined"]["all"]["calls"] == 1
    assert arms["cached"]["play"]["total_tokens"] == 0
    assert arms["ask"]["play"]["calls"] == 2
    assert arms["ask"]["play"]["estimated_per_match"] == "0.000043"
    assert arms["ask"]["change_vs_rules_per_1000_tokens"] == {"correct_ballots": 0, "village_wins": 10.416667}
    assert "change_vs_rules_per_1000_tokens" not in arms["rules"]


def test_worker_failure_invalidates_bill_and_yield_but_preserves_measured_work():
    cfg, cells, report = sample()
    report["totals"]["ask"]["counts"].update(worker_failed=1, worker_skipped=0)
    data = b.account(cfg, cells, report, decisions=DECISIONS)
    ask = data["standalone"]["ask"]
    assert ask["play"]["unmetered_calls"] == 1 and ask["play"]["total_tokens"] == 96
    assert "change_vs_rules_per_1000_tokens" not in ask


@pytest.mark.parametrize("modify", [
    lambda c, i, r: c["guides"]["ask"].update(weights="other"),
    lambda c, i, r: c["guides"]["group"].update(policies_sha256="0" * 64),
    lambda c, i, r: c["guides"]["cached"].update(prompts_sha256="1" * 64),
    lambda c, i, r: c["guides"].pop("ask"),
    lambda c, i, r: i["values"]["ask"]["3"].pop("live_tokens"),
    lambda c, i, r: i["values"]["rules"]["2"].update(live_tokens=42),
    lambda c, i, r: i["values"]["rules"]["2"].update(correct_ballots_per_civilian=.5),
    lambda c, i, r: r["totals"]["ask"]["counts"].update(worker_input_tokens=42),
    lambda c, i, r: r["totals"]["ask"]["counts"].update(worker_computed=3),
    lambda c, i, r: r["totals"]["ask"]["counts"].update(model_requested=49),
    lambda c, i, r: r["totals"]["ask"]["counts"].update(model_accepted=2),
    lambda c, i, r: r["totals"]["ask"]["counts"].update(correct_ballots=1),
    lambda c, i, r: r["totals"]["group"]["counts"].update(worker_scheduled=True)
])
def test_reject_misattribution(modify):
    args = sample()
    modify(*args)
    with pytest.raises((KeyError, ValueError)):
        b.account(*args, decisions=DECISIONS)


def test_no_implied_progress_vs_another_channel():
    cfg, *rest = sample()
    cfg["panel"]["arms"]["rules"]["channels"] = "meeting"
    arms = b.account(cfg, *rest, decisions=DECISIONS)["standalone"]
    assert not any("change_vs_rules_per_1000_tokens" in row for row in arms.values())


def test_no_model_panel_has_zero_usage_and_needs_no_decisions():
    panel = b.audit(RESULTS / "vigil-channels")["panel"]
    assert panel["probes"] == [] and panel["combined"]["all"]["total_tokens"] == 0
