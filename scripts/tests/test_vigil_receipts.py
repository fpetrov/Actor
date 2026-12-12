"""The development log can detect net changes but cannot recover a receipt."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
from vigil_receipts import progress


def test_net_changes_without_success_are_separate_from_incomplete_journeys():
    card = dict(goal="order", ok=True, incident="card.1.0")
    payment = dict(goal="procure", deal="buy.13", ok=False, spent=13, mirrors=1)
    def observer(*rows, events=()):
        return dict(profile=dict(quotes=3), actions=rows, events=events)
    records = [observer(card, payment), observer(card, {**payment, "spent": 0, "mirrors": 0}),
               observer({**card, "ok": False}), observer(card, events=[dict(voice="sight_rune")]),
               observer(card), observer({**payment, "ok": True}), dict(profile={})]
    assert progress(records) == dict(interested=6, orders_started=5, orders_completed=4,
        no_visit_other=1, no_visit_and_interrupted_order=1, no_visit_and_sighting=1,
        attempts=3, acknowledged=1, no_net_change=1, mirror_without_success=1, cost_without_success=13)
