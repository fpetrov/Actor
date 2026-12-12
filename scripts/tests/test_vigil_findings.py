from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_findings as study


def marked(revision):
    return dict(voice="sight_marked", intent="sight_marked", subject=4, source=4, target=0, day=1,
                revision=revision, number=1, echo=False)


def test_mirror_excludes_information_after_the_ballot_and_distinguishes_hearsay():
    p = dict(ref=1, events=[marked(9)])
    row = study.compare(p, [1, 2, 3, 4], 4, dict(revision=8), "evidence")
    assert row == dict(ballots=1)
    row = study.compare(p, [1, 2, 3, 4], 4, dict(revision=9), "evidence")
    assert row["private_seen"] == row["private_lost"] == 1
    assert row["private_without"] > row["private_error"] == 0 and not row["testimony_seen"]
    p["events"] = [dict(marked(9), source=3, voice="council", intent="mirror")]
    row = study.compare(p, [1, 2, 3, 4], 4, dict(revision=9), "evidence")
    assert row["testimony_seen"] == 1 and not row["private_seen"]


def test_separate_unfinished_contract_from_money_spent_without_receiving_the_mirror():
    p = dict(ref=1, actions=[dict(goal="order", incident="card.0.1", ok=False, seconds=12.)],
             events=[], speech=[], profile={"quotes": 2})
    row = study.progress(p, 4)
    assert row["no_attempt"] == 1 and row["interrupted_seconds"] == 12
    p["actions"].append(dict(goal="procure", spent=2, mirrors=0, ok=True, deal="buy.0"))
    row = study.progress(p, 4)
    assert row["no_mirror"] == 1 and row["stranded_coins"] == 2 and not row["no_attempt"]
    p["profile"] = {}
    with pytest.raises(ValueError, match="without a quote"):
        study.progress(p, 4)


def test_public_replay_requires_the_same_purchase_totals_and_population():
    plan = SimpleNamespace(arms=["arm"], seeds=[1], seats=4)
    row = {k: 0 for k in study.COLUMNS}
    blocks = {"arm": {"1": row}}
    cells = {"arm": {"1": {k: 0 for k in study.MONEY}}}
    assert study.aggregate(plan, blocks, cells) == {"arm": row}
    row["mirror_attempts"] = 1
    with pytest.raises(ValueError):
        study.aggregate(plan, blocks, cells)
    cells["arm"]["1"]["mirror_attempts"] = 1
    row["private_seen"] = 1
    with pytest.raises(ValueError):
        study.aggregate(plan, blocks, cells)


def test_declared_trade_uses_lobby_seat_instead_of_the_speakers_public_number():
    p = dict(ref=6, profile={"quotes": 1}, actions=[
        dict(goal="order", ok=True, incident="card.0.4"),
        dict(goal="procure", deal="buy.13", reason="cancelled", ok=False, day=1),
        dict(goal="vote", day=1)])
    result = study.opportunities(p, 0)
    assert result["trade_Lamplighter"] == result["component_cards"] == 1
    assert result["direct_purchases_attempted"] == result["cancel_to_vote"] == 1
    assert study.opportunities(p, 1)["component_cards"] == 0


def test_follow_up_distinguishes_affordability_replanning_and_receipts():
    first = dict(coins=13, selected=0, deal="buy.2", clock=.4, day=1, revision=32,
                 inventory=[dict(slot=3, item="Glass", count=1)])
    p = dict(care="frugal", market_sample=dict(first=first), actions=[])
    outcome = study.Counter()
    assert study.first_steps(p, outcome)["different_offered"] == 1
    p["actions"].extend([dict(goal="procure", deal="buy.2", ok=False),
                         dict(goal="procure", deal="buy.13", ok=True)])
    outcome.update(mirrors=1, timely=1, mirror_attempts=2)
    assert study.first_steps(p, outcome) == dict(
        different_offered=1, different_attempted=1, different_followed=1,
        different_confirmed=0, different_obtained=1, different_timely=1)
    p["actions"].pop(0)
    assert not study.first_steps(p, outcome)["different_followed"]
    first["coins"] = 10
    assert study.first_steps(p, outcome)["same_offered"] == 1
    p["market_sample"]["first"] = None
    with pytest.raises(ValueError, match="Missing initial offer"):
        study.first_steps(p, outcome)


def test_rotating_counts_must_preserve_profession_and_first_offer_outcomes():
    plan = SimpleNamespace(arms=["arm"], seeds=[2263], seats=4)
    row = dict.fromkeys(study.COLUMNS + study.FLOW, 0)
    row.update(queried=1, no_mirror=1, mirror_attempts=1, different_offered=1, different_attempted=1,
               different_followed=1, **{study.TRADES[1]: 1})
    cell = dict.fromkeys(study.MONEY + study.markets.METRICS + study.markets.TRADES, 0)
    cell.update(quote_holders=1, first_offers=1, different_first=1, mirror_attempts=1, mirror_trades=0, funding_trade_1=1)
    cells = {"arm": {"2263": cell}}

    def check(**changes):
        blocks = {"arm": {"2263": dict(row, **changes)}}
        return study.aggregate(plan, blocks, cells, "professions")

    assert check() == {"arm": row}
    for change in ({study.TRADES[0]: 1, study.TRADES[1]: 0}, {"different_confirmed": 2}, {"different_confirmed": 1},
                   {"different_obtained": 1}, {"different_attempted": 0}, {"different_offered": 2}):
        with pytest.raises(ValueError, match="offer progression|Offer outcomes"):
            check(**change)


def test_shared_replay_binds_the_named_panel_and_its_log_audit(tmp_path):
    data = Path(__file__).resolve().parents[2] / "docs/research/results"
    scores, logs = data / "vigil-inquiry", data / "vigil-inquiry-logs"
    public = data / "vigil-findings"
    study.run(scores, logs, tmp_path / "ok", replay=public)
    with pytest.raises(ValueError, match="panel"):
        study.run(scores, logs, tmp_path / "mismatch", panel="professions", replay=public)
    with pytest.raises(ValueError):
        study.run(scores, data / "vigil-routes-logs", tmp_path / "wrong-logs", replay=public)
    for root, replay in [(tmp_path, public), (None, None)]:
        with pytest.raises(ValueError, match="private trajectories or public blocks"):
            study.run(scores, logs, tmp_path / "origin", root=root, replay=replay)
