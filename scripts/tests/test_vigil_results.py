"""The static viewer sees only measured quantities on matched starts."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_results as viewer
from actor_research.stats import paired


def fixture():
    plan = viewer.Panel.model_validate(dict(study="vigil.panel.v1", order_seed=0, seats=4, seconds=285,
        seeds=[2, 3], reference="control", arms={"control": {"channels": "meeting"},
                                                "more": {"channels": "both"}}))
    cells = dict(starts={"2": "a"*64, "3": "b"*64},
        manifest_sha256={f"{i}-{a}": "d"*64 for i in plan.seeds for a in plan.arms},
        values={a: {str(i): {**dict.fromkeys(viewer.COMMON, int(a == "more" and i == 3)),
                              "private": "untrusted"} for i in plan.seeds} for a in plan.arms})
    delta = paired({2: 0, 3: 1}, {2: 0, 3: 0})
    report = dict(totals={a: dict(counts=dict(games=2)) for a in plan.arms},
                  paired=dict(more={k: dict(delta) for k in viewer.COMMON}))
    return plan, cells, report


def test_untrusted_fields_omitted_and_seed_order_preserved():
    sample = viewer.project("channels", *fixture())
    assert sample["metrics"]["village_win"]["more"] == dict(points=[0, 1], delta=.5, ci=[0., 1.])
    assert "untrusted" not in json.dumps(sample)
    assert viewer.archive_name("reword") != "vigil-reword"


@pytest.mark.parametrize("change", [
    lambda c, r: c["starts"].pop("3"),
    lambda c, r: c["manifest_sha256"].pop("3-more"),
    lambda c, r: c["values"]["more"].update({"4": {}}),
    lambda c, r: r["paired"]["more"]["village_win"].update(delta=.6),
    lambda c, r: r["paired"]["more"]["village_win"].update(ci95=[0., .9]),
    lambda c, r: c["values"]["more"]["3"].update(village_win=True),
    lambda c, r: c["values"]["more"]["3"].update(village_win=float("nan")),
    lambda c, r: c["starts"].update({"3": "</script>"}),
])
def test_reject_missing_or_changed_blocks_and_malformed_metrics(change):
    plan, cells, report = fixture()
    change(cells, report)
    with pytest.raises(ValueError):
        viewer.project("channels", plan, cells, report)


def test_failed_or_partial_run_is_not_published(tmp_path):
    with pytest.raises(ValueError, match="No complete"):
        viewer.render(tmp_path)
    out = tmp_path / "vigil-channels"
    out.mkdir()
    (out / "manifest.json").write_text("{}")
    with pytest.raises((KeyError, ValueError)):
        viewer.render(tmp_path)
