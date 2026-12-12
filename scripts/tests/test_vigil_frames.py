from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_frames as paints


def samples(busy=True):
    lines = ["v1\t1280\t720\t60\t1\t1000"]
    # First visible for 4 s, second briefly queued then visible for 3 s,
    # third never shown. A missing repaint must not disappear from the gap.
    for i, t in enumerate([0, 3000, 5000, 9000, 12000, 46000]):
        n = 3 if t >= 5000 and busy else 0
        seen = {5000: 1, 9000: 2}.get(t, 0) if busy else 0
        lines.append(f"{i + (t > 5000)} {t} {int(bool(seen))} {n} {seen} {int(bool(seen))} {int(t>=9000)}")
    return lines


def test_measure_per_receipt_and_count_a_missing_label():
    result = paints.summary(samples(), 3)
    assert result["received"] == 3 and result["displayed"] == 2
    assert result["first_display_s"] == [0., 4., None]
    assert result["on_screen_s"] == [4., 3., 0.]
    assert result["collections"] == result["skipped"] == 1
    assert result["label_mean_us"] == 500
    assert result["gap_max_ms"] == 34000
    assert paints.summary(samples(False), 0)["first_display_s"] == []


def test_real_platform_default_target_is_allowed_only_in_the_header_field():
    rows = samples()
    rows[0] = "v1\t1280\t720\t-1\t1\t1000"
    assert paints.summary(rows, 3)["target"] == -1
    for i, bad in [(0, "v1\t1280 720 -2 1 1000"), (0, "v1\t1280 720 120 -1 1000"),
                   (1, "0 0 -1 0 0 0 0")]:
        invalid = rows.copy()
        invalid[i] = bad
        with pytest.raises(ValueError):
            paints.summary(invalid, 3)


def test_time_hidden_never_counts_towards_a_continuous_read():
    rows = samples()
    rows[5] = "5 12000 1 3 1 0 1"
    result = paints.summary(rows, 3)
    assert result["appearances"] == [2, 1, 0]
    assert result["continuous_s"] == [34., 3., 0.]
    assert result["on_screen_s"] == [38., 3., 0.]


@pytest.mark.parametrize("index,change", [
    (0, "v1\t0 0 0 1 1000"), (2, "0 3000 1 0 0 0 0"), (2, "1 3000 1 0 1 0 0"),
    (3, "2 5000 1 3 8 2 0"), (3, "2 5000 1 3 1 3 0"),
    (3, "2 5000 1 3 1 1 0 injected"), (4, "4 9000 1 2 2 0 1"),
    (5, "5 12000 1 3 0 0 0"), (6, "6 43000 0 3 0 0 1"),
])
def test_invalid_masks_clocks_and_non_numeric_payloads_fail_closed(index, change):
    lines = samples()
    lines[index] = change
    with pytest.raises(ValueError):
        paints.summary(lines, 3)


def fixture():
    plan = paints.files.read_json(paints.PLAN)
    order = paints.order(plan, False)
    cfg = dict(study=plan["study"], plan=plan, pilot=False, display="1280x720",
               build=dict(assembly="a"*64, executable="b"*64), order=list(map(list, order)))
    cases = {}
    for seed, name in order:
        busy = name == "busy"
        rows = ["v1\t1280\t720\t60\t1\t1000"]
        for i, t in enumerate([0, 3000, 5000, 21000, 46000]):
            n = (8 * int(t >= 5000) + 8 * int(t >= 21000)) if busy else 0
            rows.append(f"{i} {t} {int(busy)} {n} 0 0 0")
        cases[f"{seed}-{name}"] = dict(copies=128 if busy else 0, setup="a"*64, lines=rows)
    return cfg, cases


def test_starts_are_the_independent_units_and_incomplete_pairs_fail(tmp_path):
    cfg, cases = fixture()
    out = paints.report(cfg, cases)
    assert out["busy_minus_quiet"]["label_p95_us"] == {
        "blocks": 4, "quiet": 0., "busy": 1000., "delta": 1000., "ci95": [1000., 1000.]}
    paints.save(tmp_path / "data", cfg, cases)
    paints.replay(tmp_path / "data", tmp_path / "replay")
    cases["1462-busy"]["setup"] = "c"*64
    with pytest.raises(ValueError, match="starting conditions"):
        paints.report(cfg, cases)


def test_unequal_deliveries_or_arbitrary_attachments_rejected():
    cfg, cases = fixture()
    case = cases["1462-quiet"]
    case["copies"] = 1
    with pytest.raises(ValueError, match="confirmation"):
        paints.report(cfg, cases)
    case.update(copies=0, words="hello")
    with pytest.raises(ValueError):
        paints.report(cfg, cases)
