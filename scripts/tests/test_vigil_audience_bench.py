"""Every counterfactual must agree with appending a real semantic receipt."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_audience as experiment


@pytest.mark.parametrize("memory", experiment.social_memory.MEMORIES)
@pytest.mark.parametrize("length", (0, 8, 48))
def test_branching_is_identical_to_replaying_each_history(memory, length):
    rows = tuple(experiment.council(length))
    original = experiment.replay(rows, memory)
    assert len(original) == 42
    assert original == experiment.branch(rows, memory)
    assert original == experiment.branch(rows, memory)


@pytest.mark.parametrize("n", (0, 257))
def test_out_of_budget_experiments_do_not_create_a_directory(n, tmp_path):
    out = tmp_path / "study"
    with pytest.raises(ValueError):
        experiment.execute(out, n)
    assert not out.exists()
