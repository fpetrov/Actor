import itertools
import random

import pytest

from actor_autonomy.allocation import Bid, allocate


def quality(matching, mode):
    return (-len(matching),
            max((e.cost for e in matching), default=0) if mode == "latest" else 0,
            sum(e.cost for e in matching))


def brute(rows, mode):
    choices = [[None] + [e for e in rows if e.worker == w] for w in sorted({e.worker for e in rows})]
    best = (0, 0, 0)
    for options in itertools.product(*choices):
        picks = [x for x in options if x]
        if len({o.task for o in picks}) == len(picks):
            best = min(best, quality(picks, mode))
    return best


@pytest.mark.parametrize("mode", ("total", "latest"))
def test_small_sparse_allocations_against_exhaustive_oracle(mode):
    randomizer = random.Random(627)
    for _ in range(1024):
        n, m = randomizer.randint(0, 4), randomizer.randint(0, 5)
        edges = [Bid("actor." + str(i), "job." + str(j), randomizer.choice([0, 1, 1, 5, 9, 2**31-1]))
                 for i in range(n) for j in range(m) if randomizer.random() < .67]
        got = allocate(iter(edges), prefer=mode)
        assert len(got) == len(set(e.worker for e in got)) == len(set(e.task for e in got))
        assert set(got) <= set(edges)
        assert quality(got, mode) == brute(edges, mode)
        randomizer.shuffle(edges)
        assert allocate(edges, prefer=mode) == got


def test_local_bids_are_a_forecast_not_a_shared_lock():
    bids = [Bid("alice", "a", 1), Bid("alice", "b", 9), Bid("bob", "a", 6)]
    assert len(allocate(bids, prefer="greedy")) == 1
    assert allocate(bids) == tuple(bids[1:])
    assert allocate(bids[:2]) == (bids[0],)
    more = [Bid("a", "x", 1), Bid("b", "y", 8), Bid("a", "y", 5), Bid("b", "x", 5)]
    assert allocate(more) == tuple(more[:2])
    assert allocate(more, prefer="latest") == tuple(more[2:])


def test_forbidden_duplicates_malformed_identifiers_and_unbounded_estimates():
    b = Bid("ab", "cd", 0)
    with pytest.raises(ValueError):
        allocate([b, b])
    with pytest.raises(ValueError):
        allocate([b, True])
    for cost in (True, -1, 2**31, float("inf"), 1.5):
        with pytest.raises(ValueError):
            Bid("x", "y", cost)
    with pytest.raises(ValueError):
        Bid("x", "unsafe command", 1)
    with pytest.raises(ValueError):
        allocate([], prefer="missing")
    with pytest.raises(ValueError):
        allocate(Bid("x", "y." + str(j), j) for j in itertools.count())
    with pytest.raises(ValueError):
        allocate(Bid("x." + str(j), "y", j) for j in itertools.count())


def test_largest_rectangular_mask_with_deterministic_equal_costs():
    edges = [Bid(f"a.{i:02}", f"job.{j:02}", 22) for i in range(32) for j in range(64)]
    result = allocate(edges, prefer="latest")
    assert len(result) == 32 and result == tuple(edges[i*64 + i] for i in range(32))
