from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_followthrough as audit


def example(civil=True):
    identity = dict(incident="patient.17.1", patient=17) if civil else dict(incident=None, patient=0)
    walk, act = ("approach", "rescue") if civil else ("pursue", "lunge")
    step = dict(segment=3, generation="night", day=1, phase="night", **identity)
    return dict(summary=dict(role="villager" if civil else "vampire", jobs=3, pause_causes={}, waits={},
                             waiting_s=0., confirmed=1, seconds=25., effects={act: 1}),
                routes=dict(enabled=True, eligible=1, retried=1, finished=0),
                actions=[
                    dict(step, job=1, goal=walk, revision=8, ok=False, reason="cancelled", can_renew=True,
                         renews=None),
                    dict(step, job=3, goal=walk, revision=12, ok=False, reason="cancelled", can_renew=False,
                         renews=1),
                    dict(step, job=4, goal=act, revision=12, ok=True, reason="completed", can_renew=False,
                         renews=None)])


@pytest.mark.parametrize("civil,goal", [(True, "approach"), (False, "pursue")])
def test_confirmed_followup_to_a_cancelled_renewal_does_not_require_a_completed_walk(civil, goal):
    assert audit.checked_player(example(civil)) == {
        goal + ".initial.cancelled.different": 1,
        goal + ".renewed.cancelled.next_confirmed": 1,
    }


@pytest.mark.parametrize("change,category", [
    (dict(patient=18, incident="patient.18.1"), "different"),
    (dict(incident="patient.17.2"), "different"),
    (dict(goal="shelter"), "different"),
    (dict(segment=4), "unobserved"),
    (dict(ok=False, reason="timeout"), "next_failed"),
])
def test_only_immediate_same_phase_same_patient_same_wound_counts(change, category):
    p = example()
    p["actions"][-1].update(change)
    assert audit.checked_player(p)["approach.renewed.cancelled." + category] == 1


@pytest.mark.parametrize("change", [
    lambda a: a[1].update(renews=2),
    lambda a: a[0].update(patient=0),
    lambda a: a[1].update(goal="pursue"),
    lambda a: a[-1].update(day=2),
    lambda a: a[-1].update(revision=9),
    lambda a: a[-1].update(reason="cancelled"),
])
def test_fail_closed_on_broken_owner_or_outcome_links(change):
    p = example()
    change(p["actions"])
    with pytest.raises(ValueError):
        audit.checked_player(p)


def test_partition_and_agreement_with_independent_scores():
    plan = SimpleNamespace(arms=["both"], seeds=[981])
    row = audit.checked_player(example())
    row["marked_other.renewed.completed"] = 1
    blocks = {"both": {"981": row}}
    scores = dict(civilian_retried=1, civilian_finished=0, marked_retried=1, marked_finished=1)
    cells = {"both": {"981": scores}}
    assert audit.report(plan, blocks, cells) == dict(arms=dict(both=row))
    for invalid in ({}, {"both": {}}, {"both": {"981": dict(row, stranger=1)}}):
        with pytest.raises(ValueError):
            audit.report(plan, invalid, cells)
    scores["civilian_finished"] = 1
    with pytest.raises(ValueError):
        audit.report(plan, blocks, cells)
