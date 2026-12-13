from pathlib import Path
import sys
from types import SimpleNamespace as NS

import pytest

from actor.core.v1 import actor_pb2 as core, bridge_pb2 as wire
from actor_runtime.mailbox import OutboundMailbox
from actor_vigil import NAVIGATE, pb

sys.path.insert(0, str(Path(__file__).parents[1]))
from vigil_motion import Motion


def pilot():
    owner = NS(world=NS(self_actor_id="private"), mailbox=OutboundMailbox(), trace_errors=0)
    return owner, Motion(owner)


def queued(owner, trace, i, *, stop=True, cleanup=False):
    message = wire.RuntimeToGame(command=core.CommandEnvelope(command_id=i))
    message.command.payload.Pack(pb.NavigateCommand(stop=stop, destination=dict(x=3851, y=5858)))
    owner.mailbox.put_latest(("private", NAVIGATE), message)
    trace("command_queued", dict(command_id=i, capability_id=NAVIGATE))
    trace("skill_command", dict(command_id=i, cleanup=cleanup))
    assert owner.mailbox.commands["private", NAVIGATE] is message


def ack(trace, i, rejected=False):
    trace("command_result", dict(command_id=i, error_code="CommandSuperseded" if rejected else "",
        status=core.COMMAND_STATUS_REJECTED if rejected else core.COMMAND_STATUS_ACCEPTED))


def test_paired_sinks_read_only_their_own_envelope_and_exclude_unsent_successors():
    a, observer = pilot()
    b, separate = pilot()
    queued(a, observer, 1)
    queued(b, separate, 1, stop=False)
    observer("command_queued", dict(command_id=2, capability_id="vigil.act"))
    queued(a, observer, 3, stop=False)
    observer("command_discarded", dict(command_id=3, error_code="CommandSupersededBeforeSend"))
    queued(a, observer, 4, cleanup=True)
    ack(observer, 1, True)
    ack(separate, 1)
    ack(observer, 4)
    assert separate.reconcile(1) == {"issued": 1, "sent": 1, "steer_accepted": 1}
    row = observer.reconcile(3)
    assert row == dict(issued=4, sent=3, stop_bridge=1, steer_local=1, stop_accepted=1, cleanup_accepted=1,
                       stop_bridge_then_cleanup=1, steer_local_then_cleanup=1)
    assert "private" not in str(row) and "5858" not in str(observer.records)


def test_reconcile_requires_lease_status_wire_count_and_a_successor():
    owner, trace = pilot()
    queued(owner, trace, 1, stop=False)
    with pytest.raises(ValueError):
        trace.reconcile(1)
    ack(trace, 1, True)
    with pytest.raises(ValueError, match="replacement"):
        trace.reconcile(1)
    queued(owner, trace, 2, cleanup=True)
    ack(trace, 2)
    with pytest.raises(ValueError, match="Wire"):
        trace.reconcile(1)
    assert trace.reconcile(2)["steer_bridge_then_cleanup"] == 1
    owner.trace_errors += 1
    with pytest.raises(ValueError):
        trace.reconcile(2)


def test_a_still_seat_needs_no_navigation_commands():
    a, trace = pilot()
    assert trace.ready() and trace.reconcile(0) == dict(issued=0, sent=0)
    queued(a, trace, 7)
    with pytest.raises(ValueError):
        trace("command_queued", dict(command_id=8, capability_id=NAVIGATE))


def test_published_motion_and_care_partitions():
    from actor_research.verdict import WINNER
    from vigil_motion import verify_blocks

    config = dict(study="vigil.motion.v1", seeds=[100])
    cmd = dict(issued=2, sent=1, steer_local=1, steer_local_then_stop=1, stop_accepted=1)
    scores = {"ending_" + e: int(e == "fallen") for e in WINNER}
    scores["village_wins"] = 0
    game = dict(seed=100, commands=cmd, scores=scores)
    report = dict(games=[game], commands=cmd.copy())
    verify_blocks(config, report)
    config["study"] = "vigil.motion.v2"
    game["care"] = dict(night_s=8., patient_s=5., direct_s=5.)
    verify_blocks(config, report)
    for record, field in ((game["care"], "patient_s"), (cmd, "sent"), (cmd, "steer_local_then_stop"),
                          (scores, "village_wins"), (report["commands"], "issued"), (game, "seed")):
        record[field] += 1
        with pytest.raises(ValueError):
            verify_blocks(config, report)
        record[field] -= 1


def test_successor_can_follow_one_replacement_in_each_stream():
    from actor_research.verdict import WINNER
    from vigil_motion import verify_blocks

    t = dict(issued=3, sent=2, stop_accepted=1, cleanup_accepted=1,
             steer_local=1, steer_local_then_cleanup=1,
             steer_bridge=1, steer_bridge_then_cleanup=1)
    scores = {"ending_" + e: int(e == "fallen") for e in WINNER}
    scores["village_wins"] = 0
    game = dict(seed=100, commands=t, scores=scores)
    config = dict(study="vigil.motion.v1", seeds=[100])
    report = dict(games=[game], commands=t.copy())
    verify_blocks(config, report)
    alternative = next(e for e in WINNER if e != "fallen" and WINNER[e] == WINNER["fallen"])
    scores["ending_fallen"] = 2
    scores["ending_" + alternative] = -1
    with pytest.raises(ValueError, match="terminal"):
        verify_blocks(config, report)


@pytest.mark.parametrize("t", [
    dict(issued=2, sent=2, steer_bridge=1, steer_bridge_then_cleanup=1, stop_accepted=1),
    dict(issued=2, sent=2, steer_bridge=1, steer_bridge_then_stop=1, stop_accepted=1, cleanup_accepted=1),
    dict(issued=3, sent=2, steer_bridge=1, steer_bridge_then_stop=1, stop_local=1,
         stop_local_then_steer=1, steer_accepted=1),
    dict(issued=3, sent=3, steer_bridge=2, steer_bridge_then_stop=2, stop_accepted=1),
    dict(issued=2, sent=2, stop_bridge=2, stop_bridge_then_stop=2),
    dict(issued=2, sent=2, steer_bridge=1, steer_bridge_then_stop=1, stop_accepted=1, unknown=1),
])
def test_replacement_with_no_possible_successor_is_rejected(t):
    from actor_research.verdict import WINNER
    from vigil_motion import verify_blocks

    scores = {"ending_" + e: int(e == "fallen") for e in WINNER}
    scores["village_wins"] = 0
    game = dict(seed=100, commands=t, scores=scores)
    with pytest.raises(ValueError, match="successor|Unknown"):
        verify_blocks(dict(study="vigil.motion.v1", seeds=[100]), dict(games=[game], commands=t.copy()))
