from collections import Counter
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vigil_projection as v


def test_fixed_shape_permutation_changes_each_row_and_all_neighbours():
    layouts = []
    for repeat in (False, True):
        layout = {k: (pos, set(group) - {k}) for group in v.groups(repeat) for pos, k in enumerate(group)}
        assert set(layout) == set(range(328))
        layouts.append(layout)
    for k, (pos, peers) in layouts[0].items():
        other, alternative = layouts[1][k]
        assert other != pos and len(peers) == 3 and peers.isdisjoint(alternative)


def test_every_rotation_uses_each_method_and_order_equally():
    counts = Counter((method, i % 4, tasks[0]) for i, (_, method, tasks) in enumerate(v.design()))
    assert len(counts) == 64 and set(counts.values()) == {1}


def record(case):
    return dict(raw=[5.] + [0.] * (len(case.options) - 1), tokens=125)


def burst(method, tasks):
    scale = {"original": .26, "public": .19, "single": .25, "joint": .15}[method]
    return dict(method=method, tasks=list(tasks), rows=list(map(record, v.offered(tasks))),
                release=[scale * k for k in ([4] * 4 if method == "joint" else range(1, 5))])


@pytest.fixture
def data():
    cases = v.vigil_margin.inputs()
    return dict(header=37, runs=[dict(block=b, **burst(m, tasks)) for b, m, tasks in v.design()],
                warmups=[burst(m, v.vigil_local.CASES) for m in v.METHODS],
                audit=[{method: record(case) for method in (*v.METHODS, "repeat")} for case in cases],
                padding=[record(cases[0]), record(cases[0])])


def test_exposes_the_tradeoff_at_first_and_last_seat(data):
    report = v.summary(data, "cpu")
    assert report["control"] == "public"
    results = report["methods"]
    assert results["public"]["cached"] == 37 * 64
    assert results["original"]["by_position"] == [16, 16, 16, 0]
    assert results["joint"]["padding"] == (192 - 125) * 64
    assert results["joint"]["candidate"] and not results["single"]["candidate"]
    assert results["joint"]["last_delta_s"]["ci95"] == [-.16, -.16]
    assert results["joint"]["first_delta_s"]["delta"] == .41


def test_no_promotion_for_a_changed_choice_or_neighbour_effect(data):
    data["audit"][75]["repeat"]["raw"][:2] = [0., 5.]
    report = v.summary(data, "mps")
    assert report["challenge"]["neighbour_swaps"] == 1
    assert not report["methods"]["joint"]["candidate"]


def test_ambiguous_public_metal_choice_charged_twice(data):
    item = data["audit"][25]["public"]
    item["raw"][1] = 4.8
    with pytest.raises(ValueError, match="recheck"):
        v.summary(data, "mps")
    item["full"] = item["raw"]
    report = v.summary(data, "mps")
    assert report["challenge"]["costs"]["public"]["tokens"] == 328 * 125


@pytest.mark.parametrize("damage", [
    lambda d: d["runs"].pop(),
    lambda d: d["audit"].pop(),
    lambda d: d["audit"][3]["joint"]["raw"].append(9.),
    lambda d: d["audit"][3]["repeat"]["raw"].__setitem__(0, float("nan")),
    lambda d: d["runs"][3].update(release=[.1, .2, .6, .3]),
    lambda d: d["runs"][0].update(tasks=list(reversed(v.vigil_local.CASES))),
    lambda d: d["runs"][1]["rows"][1].update(tokens=11),
])
def test_rejects_dropped_and_malformed_rows(data, damage):
    damage(data)
    with pytest.raises(ValueError):
        v.summary(data, "cpu")
