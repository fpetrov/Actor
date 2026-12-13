"""The client and Runtime are two separately scheduled OS processes."""
import subprocess
from unittest.mock import Mock

import pytest

from actor_runtime import control
from actor_runtime.errors import ActorError


@pytest.mark.parametrize("runtime_code,error", [(0, None), (1, "participation_failed")])
@pytest.mark.parametrize("finishes_first", ["client", "runtime"])
def test_runtime_decides_success_in_either_clean_shutdown_order(monkeypatch, runtime_code, error, finishes_first):
    server, game = Mock(), Mock()
    runtime_first = finishes_first == "runtime"
    server.poll.side_effect = [None, runtime_code if runtime_first else None]
    server.wait.return_value = runtime_code
    game.poll.side_effect = [None, 0]
    pause = Mock()
    monkeypatch.setattr(control.time, "sleep", pause)
    if error:
        with pytest.raises(ActorError) as caught:
            control._wait_participation(server, game)
        assert caught.value.code == error
    else:
        control._wait_participation(server, game)
    pause.assert_called_once()
    if runtime_first:
        server.wait.assert_not_called()
    else:
        server.wait.assert_called_once_with(timeout=2.)


@pytest.mark.parametrize("client_code", [0, -9, 1])
def test_client_exit_cannot_confirm_unfinished_runtime(client_code):
    server, game = Mock(), Mock()
    server.poll.return_value = None
    game.poll.return_value = client_code
    server.wait.side_effect = subprocess.TimeoutExpired("runtime", 2)
    with pytest.raises(ActorError) as error:
        control._wait_participation(server, game)
    assert error.value.code == "client_exited"
    if client_code:
        server.wait.assert_not_called()
    else:
        server.wait.assert_called_once_with(timeout=2.)


def test_interrupt_can_still_reach_launcher_cleanup_during_shutdown():
    server, game = Mock(), Mock()
    server.poll.return_value = None
    game.poll.return_value = 0
    server.wait.side_effect = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        control._wait_participation(server, game)
