from collections import Counter
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import vigil_stops as stops


def test_paired_counterbalanced_blocks():
    rows = [dict(seat=i, mode=mode, counts={"stop_accepted": 8}, ms=2000, legs=8)
            for i in range(4) for mode in stops.order(i)]
    assert stops.order(0) == tuple(reversed(stops.order(0)))
    for i in range(4):
        assert Counter(stops.order(k)[i] for k in range(4)) == {"confirm": 2, "eager": 2}
    for entry in stops.summary(rows).values():
        assert entry == dict(blocks=8, legs=64, counts={"stop_accepted": 64}, median_ms=2000)


def test_outcome_accounting_separates_stop_steering_and_layers():
    trace = stops.Trace()
    trace("command_result", {"command_id": 99})
    for key in range(1, 5):
        trace.issue(key, key % 2 == 0)
    trace("command_discarded", dict(command_id=2, error_code="CommandSupersededBeforeSend"))
    trace("command_result", dict(command_id=4, error_code="CommandSuperseded",
                                 status=stops.core.COMMAND_STATUS_REJECTED))
    trace("command_result", dict(command_id=1, error_code="",
                                 status=stops.core.COMMAND_STATUS_ACCEPTED))
    with pytest.raises(ValueError):
        trace.counts()
    trace("command_result_evicted", {"command_id": 3})
    assert trace.counts() == dict(stop_local=1, stop_bridge=1, steer_accepted=1, steer_other=1)
    trace("command_result", dict(command_id=2, error_code="",
                                 status=stops.core.COMMAND_STATUS_ACCEPTED))
    with pytest.raises(ValueError):
        trace.counts()
    with pytest.raises(ValueError):
        trace.issue(2, False)
