"""A shuffled prompt has its own first action, independent of planner order."""
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_position as audit


def speaker():
    labels = audit.positions.options("ask")
    order = list(labels[1:]) + [labels[0]]
    return dict(summary=dict(role="villager"), inference=dict(accepted=1),
                speech=[dict(options=order, choice=labels[0], topic="ask", source="policy",
                             status="withheld" if labels[0] == "silence" else "succeeded")])


def test_a_always_refers_to_the_question_in_the_model_prompt():
    table = audit.vigil_guides.first_table()
    assert table == audit.strategy.load(audit.ROOT / "docs/research/results/counsel-v1", "qwen")
    counts = audit.positions.counts(speaker(), first_only=True)
    assert counts["first"] == counts["changed"] == counts["used"] == counts["changed_first"] == 1
    assert counts["first_default"] == 0
    audit.check(counts, "first_choice", 4)
    assert audit.vigil_guides.required("first_choice") == ()


@pytest.mark.parametrize("change", [
    lambda p: p["inference"].update(accepted=0),
    lambda p: p["speech"][0].update(choice=p["speech"][0]["options"][0]),
    lambda p: p["speech"][0].update(source="rules"),
    lambda p: p["speech"][0].update(topic="unknown"),
    lambda p: p["speech"][0]["options"].append("silence"),
])
def test_scope_and_advice_counters_must_match_the_real_mask(change):
    p = speaker()
    change(p)
    with pytest.raises(ValueError):
        audit.vigil_guides.check_scope("first_choice", p)


async def test_first_action_uses_the_same_deadline_and_disjoint_budgets():
    group = audit.vigil_guides.Bundle("first_choice")
    assert group.worker(4) is None and group.prepare() is None
    seats = [group.controls(0, n, None)["speaker"] for n in range(2)]
    assert seats[0].gate is not seats[1].gate
    for advisor in seats:
        assert advisor.gate.budget == 6 and advisor.gate.seconds == .9
        assert await advisor.gate.select(SimpleNamespace(task="ask")) == audit.positions.options("ask")[0]
        await advisor.close()


@pytest.mark.parametrize("bad", [
    dict(changed_first=0), dict(first=0), dict(used=True), dict(first_default=1),
    dict(failed=1), dict(width_6=1), dict(withheld=-1),
])
def test_derived_counts_preserve_both_positions_and_denominators(bad):
    counts = audit.positions.counts(speaker())
    with pytest.raises(ValueError):
        audit.check(dict(counts, **bad), "first_choice", 4)


def test_room_nonfirst_count_uses_only_accepted_advice_and_the_displayed_order():
    p = speaker()
    count = audit.vigil_matrix.nonfirst
    assert count([p], "first_choice") == 0
    with pytest.raises(ValueError):
        count([p], None)
    p["speech"][0].update(choice=p["speech"][0]["options"][0])
    p["speech"][0].update(status="withheld" if p["speech"][0]["choice"] == "silence" else "succeeded")
    assert count([p], "smol_prefix_brief") == 1
    with pytest.raises(ValueError):
        count([p], "first_choice")
    with pytest.raises(ValueError):
        count([p], "random")
