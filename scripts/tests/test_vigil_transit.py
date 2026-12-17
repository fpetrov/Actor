"""Check policy and evaluator separation on a tiny measured cost grid."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_transit as bench


def data():
    return dict(version=2, seed=9, hz=30, speed=94., radius=14., duration=1.8,
                points=[dict(x=x, y=0., roost=r) for x, r in [(0., 1), (1000., 3), (20., -1)]],
                ticks=[0, 322, 2, 330, 0, 320, 2, 324, 0],
                boarding=[True, True, False, True, True, False, False, True, False],
                extra=[0, 0, 0, 0, 0, 0, 4, 0, 0])


def design():
    config = Path(__file__).parents[2] / "experiments/transit/v1.json"
    return bench.Design.model_validate(bench.files.read_json(config))


@pytest.mark.parametrize("mutate", [
    lambda d: d["points"].append(d["points"][0]), lambda d: d["points"][0].update(roost=3),
    lambda d: d["boarding"].pop(), lambda d: d["ticks"].pop(),
    lambda d: d["ticks"].__setitem__(1, 0), lambda d: d["ticks"].__setitem__(0, 1),
    lambda d: d["ticks"].__setitem__(0, -2), lambda d: d["extra"].__setitem__(6, 0),
    lambda d: d["extra"].__setitem__(1, 1), lambda d: d["boarding"].__setitem__(8, True),
    lambda d: d.update(duration=.2), lambda d: d.update(radius=15.), lambda d: d.update(version=1)])
def test_matrix_must_cover_unique_physical_points_and_match_handbook(mutate):
    matrix = data()
    mutate(matrix)
    with pytest.raises(ValueError):
        bench.Matrix.model_validate(matrix)


def test_grid_has_one_row_per_directed_distinct_pair_and_preserves_first_attempts():
    world = bench.Matrix.model_validate(data())
    first = bench.evaluate(world, design())
    second = bench.evaluate(world, design(), retry=True)
    assert first["recommended"] == "walk"
    primary = first["grid"]["0/60"]
    assert primary["guard"]["inaccessible"] == 1
    assert all(row["trips"] == 6 for row in primary.values())
    assert second["grid"]["0/60"]["guard"]["inaccessible"] == 0
    assert second["grid"]["0/60"]["guard"]["flights"] == 4
    assert second["grid"]["42/60"]["guard"] == second["grid"]["42/60"]["walk"]
    original = data()
    a = bench.policies(world.points[2], world.points[1], {1: world.points[0], 3: world.points[1]},
                       design(), world.speed, 0, 60)["guard"]
    original["ticks"][7] = 466
    varied = bench.Matrix.model_validate(original)
    b = bench.policies(varied.points[2], varied.points[1], {1: varied.points[0], 3: varied.points[1]},
                       design(), varied.speed, 0, 60)["guard"]
    assert a == b and a is not None
    assert bench.evaluate(varied, design()) != first
    assert bench.evaluate(world, design()) == first


def test_time_can_run_out_or_the_actual_approach_can_end_before_cooldown():
    world = bench.Matrix.model_validate(data())
    indices = {1: 0, 3: 1}
    score = bench.measure(world, design(), 2, 1, (1, 3), indices, 2, retry=True)
    assert score == (pytest.approx((6 + 322)/30), False, False, True)
    assert bench.measure(world, design(), 2, 1, (1, 3), indices, 0, retry=False) == (50., True, False, False)
    for horizon, cooldown in ((.1, 0), (12, 42)):
        result = bench.policies(world.points[2], world.points[1], {1: world.points[0], 3: world.points[1]},
                                design(), world.speed, cooldown, horizon)
        assert not any(result.values())


def test_legacy_grid_cannot_invent_a_second_approach():
    raw = data()
    raw.pop("extra")
    snapshot = bench.Matrix.model_validate({**raw, "version": 1})
    with pytest.raises(ValueError, match="measure"):
        bench.evaluate(snapshot, design(), retry=True)


def test_replay_projects_the_old_catalogue_but_cannot_ignore_changes_in_movement_rules():
    design_at_measurement = design()
    live_book = bench.rules.handbook()
    # The two archives use the measured 180-second clock and the effective
    # defaults from before work goals and preparation pacing entered the schema.
    archived_clock = live_book.clock.model_copy(update={"daySeconds": float(design_at_measurement.clock_rate)})
    book = live_book.model_copy(update={"clock": archived_clock, "watchWorkGoal": 2, "preparationScale": 1.})
    prior = bench.files.read_json(Path(__file__).parents[2] /
                                  "docs/research/results/vigil-transit/config.json")["rules_sha256"]
    assert bench.rules_digest(book, 1, design()) == prior
    archived = bench.files.read_json(Path(__file__).resolve().parents[2] /
                                     "docs/research/results/vigil-options/config.json")
    assert bench.rules_digest(book, 2, design()) == archived["catalogue"]
    assert bench.rules_digest(book, 3, design()) == bench.files.digest(book.model_dump(mode="json"))
    changed = book.model_copy(update={"changedSpeed": book.changedSpeed + 1})
    assert bench.rules_digest(changed, 1, design()) != prior
    paced = book.model_copy(update={"preparationScale": 1.5})
    assert bench.rules_digest(paced, 1, design_at_measurement) != prior
    clock = book.clock.model_copy(update={"daySeconds": 200.})
    with pytest.raises(ValueError, match="Scene duration"):
        bench.rules_digest(book.model_copy(update={"clock": clock}), 1, design())
    with pytest.raises(ValueError, match="Unknown"):
        bench.rules_digest(book, 0, design())
