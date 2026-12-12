from decimal import Decimal
import json
from pathlib import Path

import pytest

from actor_research import cli, usage as u


RESULTS = Path(__file__).parents[2] / "docs/research/results"
RATE = {"input": "1.2", "cached": "0.3", "output": "3.3"}
PRICES = {"spec": "actor.prices.v1", "currency": "EUR", "per_million": {"test": RATE}}
UNITS = dict(input_tokens=500, cached_input_tokens=300, output_tokens=40, total_tokens=540)


def test_failure_with_known_usage_is_counted_and_cache_is_part_of_input():
    unit = u.batch("test", False, "failed", UNITS)
    values = u.groups([unit, unit], prices=u.Prices.model_validate(PRICES), matches=4)
    row = values["remote"]
    assert row == values["all"] and values["local"]["calls"] == 0
    assert row["total_tokens"] == 1080 and row["measured_tokens_per_match"] == 270
    assert Decimal(row["estimated_amount"]) == Decimal("0.000924")
    assert Decimal(row["estimated_per_match"]) == Decimal("0.000231")


def test_unknown_coverage_does_not_become_a_zero_charge():
    unit = u.batch("test", False, "completed", UNITS)
    assert u.summary([unit])["estimated_amount"] is None
    prices = u.Prices.model_validate(PRICES)
    partial = u.groups([unit, u.batch("other", True, "completed", UNITS)], prices=prices)
    assert partial["all"]["estimated_amount"] is None
    assert partial["local"]["unpriced_models"] == ["other"]
    assert partial["remote"]["estimated_amount"] is not None
    missing = u.summary([unit, u.batch("test", False, "failed", {})], prices=prices)
    assert missing["unmetered_calls"] == 1 and missing["estimated_per_match"] is None
    assert missing["total_tokens"] == 540


@pytest.mark.parametrize("bad", ["-1", " 1", "1e50", "NaN", "1,2", True, 1.2, None, "0.1234567892"])
def test_rates_are_explicit_nonnegative_decimal_strings(bad):
    with pytest.raises(ValueError):
        u.Rates(**dict(RATE, cached=bad))


@pytest.mark.parametrize("status,change", [
    ("unlisted", {}), ("bill_later", {}), ("completed", {"total_tokens": 541}),
    ("completed", {"cached_input_tokens": 501}), ("failed", {"input_tokens": True}),
    ("completed", {"total_tokens": -1}), ("completed", {"cost": 1})
])
def test_inconsistent_measurements_do_not_receive_a_price(status, change):
    with pytest.raises(ValueError):
        u.batch("test", False, status, {**UNITS, **change})


def test_verified_remote_totals_can_be_rebuilt_without_a_model_or_pricing(capsys):
    cli.main(["usage", str(RESULTS / "counsel-v1"), "--matches", "8"])
    doc = json.loads(capsys.readouterr().out)
    remote = doc["usage"]["remote"]
    assert remote["calls"] == 7 and remote["total_tokens"] == 46_063
    assert remote["input_tokens"] == 40_489 and remote["cached_input_tokens"] == 3072
    assert remote["estimated_amount"] is None and remote["measured_tokens_per_match"] == 5757.875
    assert all(doc["probes"][k]["calls"] == 0 for k in ("astra_63", "sol_62"))
    assert u.audit(RESULTS / "language-v1")["usage"]["remote"]["total_tokens"] == 43_740


def test_explicit_model_selection():
    chosen = ["terra_low", "astra_low", "qwen"]
    groups = u.audit(RESULTS / "counsel-v1", probes=chosen)["usage"]
    assert groups["remote"]["calls"] == 2 and groups["local"]["calls"] == 1
    assert groups["all"]["total_tokens"] == 6033 + 6400 + 6461
    for names in ([], ["missing"], ["qwen", "qwen"]):
        with pytest.raises(ValueError):
            u.audit(RESULTS / "counsel-v1", probes=names)
