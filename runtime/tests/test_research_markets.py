"""Check the rotating-seat diagnostic without opening a room."""
from types import SimpleNamespace

import pytest

from actor_vigil import pb
from actor_research import markets


def fixture(coins=13, deal="buy.2"):
    watch = pb.WatchObservation(coins=coins, stamp=dict(revision=32, day=1), clock=.4,
                                inventory=[dict(slot=3, item="Glass", count=1)])
    probe = markets.FirstOffer()
    frame = SimpleNamespace(facts={})
    view = SimpleNamespace(watch=watch)
    probe(frame, view)
    assert probe.first is None
    frame.facts["procure"] = deal
    probe(frame, view)
    view.watch.coins = 0
    view.watch.ClearField("inventory")
    frame.facts["procure"] = "other"
    probe(frame, view)
    assert probe.first["coins"] == coins and probe.first["deal"] == deal
    return probe.first


def test_cost_and_visit_rules_disagree_given_glass_and_enough_to_buy_direct():
    sample = fixture()
    score = markets.inspect(sample, "frugal")
    assert score["component_offers"] and score["cheaper_than_visits"] and score["different_first"]
    assert not score["direct_unavailable"] and not score["late_offers"]
    assert markets.inspect(fixture(deal="buy.13"), "express") == score
    with pytest.raises(ValueError, match="differs"):
        markets.inspect(sample, "express")
    alternative = markets.inspect(fixture(10), "express")
    assert alternative["direct_unavailable"] and not alternative["different_first"]
    with pytest.raises(ValueError, match="differs"):
        markets.inspect(fixture(10), "purchase")


@pytest.mark.parametrize("change", [
    dict(inventory=[dict(slot=1, item="Glass", count=5)] * 2),
    dict(selected=2), dict(coins=True), dict(inventory=[dict(slot=1, item="MirrorCharm", count=1)]),
    dict(clock=float("nan")), dict(day=0), dict(unknown="untrusted"), dict(deal="buy.15"),
])
def test_private_probe_rejects_invalid_or_changed_inputs(change):
    with pytest.raises(ValueError):
        markets.inspect(dict(fixture(), **change), "frugal")


def test_frozen_sample_reconciles_plans_at_the_right_seat_and_tracks_abandoned_expenses():
    p = dict(summary={"role": "villager"}, profile={"quotes": 2}, care="frugal",
             market_sample=dict(trade=0, first=fixture()), actions=[
                 dict(goal="order", incident="card.0.4", ok=True),
                 dict(goal="procure", revision=33, day=1, deal="buy.2", ok=True),
                 dict(goal="procure", revision=55, day=1, deal="buy.4", ok=False, reason="cancelled"),
                 dict(goal="vote", day=1)])
    markets.check_assignment([p], 12, True)
    counts = markets.counts([p])
    assert counts["component_cards"] == counts["different_first"] == counts["cancelled_to_vote"] == 1
    assert counts["funding_trade_0"] == 1 and counts["ingredient_attempts"] == 2
    with pytest.raises(ValueError, match="trade"):
        markets.check_assignment([p], 13, True)
    with pytest.raises(ValueError, match="Unexpected"):
        markets.check_assignment([p], 12, False)
    p["actions"][1]["revision"] = 20
    with pytest.raises(ValueError, match="before"):
        markets.counts([p])
