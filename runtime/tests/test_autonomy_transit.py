"""Check portable time planning without any game adapter."""
from itertools import combinations, cycle
import math
import random

import pytest

from actor_autonomy.transit import Transfer, choose


def test_hurry_only_for_a_real_saving_and_a_reachable_launch_slot():
    c = Transfer("near", "far", 2, 1, 3, ready_in=2)
    assert choose(10, [c], horizon=6).transfer == c
    assert choose(10, [c], horizon=6).saving == 4
    assert choose(6, [c], horizon=6).transfer is None
    assert not choose(10, [c], horizon=5).on_time
    assert choose(10, [c], horizon=10, minimum_saving=4).transfer == c
    assert choose(10, [c], horizon=10, minimum_saving=4, reserve=.1).transfer is None
    assert choose(10, [c], horizon=10, access_factor=2).transfer is None
    # A late connection is not made eligible by assuming detours.
    cold = Transfer("near", "far", 2, 1, 3, ready_in=2.1)
    assert choose(50, [cold], horizon=60, access_factor=2).transfer is None


def test_exhaustive_small_networks_and_random_permutations():
    rng = random.Random(7023)
    for _ in range(180):
        direct, horizon = rng.randint(0, 15), rng.randint(0, 20)
        paths = [Transfer(a, b, rng.randint(0, 4), 1., rng.randint(0, 4), rng.randint(0, 3))
                 for a, b in combinations("abcdef", 2)]
        planned = choose(direct, paths, horizon=horizon, reserve=.1, minimum_saving=.5)
        times = [p.access + p.crossing + p.onward + .1 for p in paths if p.access >= p.ready_in]
        expected = min([direct] + [s for s in times if s <= horizon and s <= direct - .5])
        assert planned.estimate == expected and planned.on_time == (expected <= horizon)
        rng.shuffle(paths)
        assert choose(direct, iter(paths), horizon=horizon, reserve=.1, minimum_saving=.5) == planned


@pytest.mark.parametrize("bad", [-1, math.inf, math.nan, True, 100000, "later"])
def test_untrusted_costs_cannot_break_ordering(bad):
    with pytest.raises(ValueError):
        Transfer("a", "b", bad, 0, 0)
    with pytest.raises(ValueError):
        choose(8, [], horizon=bad)
    with pytest.raises(ValueError):
        choose(8, [], horizon=20, access_factor=bad)


def test_bound_search_even_with_infinite_or_invalid_offer_streams():
    with pytest.raises(ValueError):
        Transfer("a", "a", 1, 2, 3)
    with pytest.raises(ValueError):
        Transfer("secret goal", "end", 1, 2, 3)
    with pytest.raises(ValueError):
        choose(3, cycle([Transfer("dock", "ship", 0, 2, 0)]), horizon=10)
