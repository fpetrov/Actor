from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
from vigil_stock import observe


def test_spare_and_appeal_need_distinct_buyers_day_and_evidence():
    def person(ref, purchases=(), calls=(), role="villager"):
        return dict(ref=ref, summary=dict(role=role),
                    speech=[dict(day=d, phase="night", choice=k, status=r) for d, k, r in calls],
                    actions=[dict(day=d, phase="day", goal="reserve", ok=ok) for d, ok in purchases])
    caller = person(1, [(1, True)], [(1, "request", "succeeded"), (1, "summon", "withheld"),
                                    (1, "alarm", "succeeded")])
    stranger = person(2, [(1, True)], role="werewolf")
    party = [caller, stranger, person(3, [(1, False)])]
    assert observe(1, "a", party, {})["cooccurring_calls"] == 0
    party.append(person(4, [(2, True)]))
    row = observe(1, "a", party, {})
    assert row["cooccurring_calls"] == 1 and row["rooms_with_day_then_night"] == 0
    party.append(person(5, [(1, True)]))
    row = observe(1, "a", party, {})
    assert row["rooms_with_day_then_night"] == row["night_calls_after_daytime_purchase"] == 1
