# Connect a discrete PettingZoo game

For a complete learning experiment using this port, see [the ten-policy comparison](research/duel.md).
To play with the [learned action table](research/duel.md#actively-return-to-a-missing-reply),
append `--moves docs/research/results/frontier-v1/moves.json` to the example
command. This loads choices for both seats entirely offline.

Start with the [runnable example](../examples/pettingzoo/play.py). It uses
an unmodified environment, two [Directors](autonomy.md) and separate
random generators. No game engine, socket, graphics window, external
model or dataset is needed.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -e 'runtime[dev,pettingzoo]'
.venv/bin/python examples/pettingzoo/play.py
.venv/bin/python -m pytest -q runtime/tests/test_pettingzoo.py
```

The optional extra pins the two tested games' runtime dependencies.
The [adapter](../runtime/actor_pettingzoo/__init__.py) itself uses no
third-party environment imports. A regular checkout can run its protocol
tests even without that extra.

## Fit the game to the port

Use a fresh synchronous [Agent Environment Cycle game](https://pettingzoo.farama.org/api/aec/)
with distinct string IDs after reset. Supply a bounded seed, an episode
identity and two game-specific functions. The projection receives only
the selected owner's observation. Return up to 253 immutable scalar
features with lowercase field names. The outcome function receives
the owner and cumulative score on natural termination. Interpret it
according to the rules of your game. Do not derive a win from a partial
trajectory.

* `Match` owns reset, current selection, `last()`, every `step` and
  cleanup. Use the context manager, including on cancellation. The initial
  roster has 1–64 seats. Elimination is supported through final
  selections. Adding a new participant or silently removing one raises.
* A zero-based Discrete space of size 1–128 maps to `act.0`, `act.1` and
  so forth. Use `frame.legal`. A binary `action_mask` can appear in the
  observation or info. Two masks must agree. A missing mask allows every
  action. A bad mask ends the run. Other info, global state and foreign
  observations never enter the policy interface.
* Supply one fresh Director per owner. `controller(port, choose)` wraps
  a simple discrete policy as a one-step job. The seat reads just
  `{"turn": False}` while someone else plays. Every live selection
  exposes `turn`, `reward` and `score` and the projected facts. A previously
  accepted or out-of-turn operation cannot advance the simulation.
* An action receipt means the host accepted the step. Its reward may
  only be known several steps later. After play, `turns(owner)` pairs
  that decision with the next `last()` of **the same seat**. Use these
  records for training. Queue cancellation at a time limit can make
  confirmed-job counts lower than executed steps.
* The adapter sends `None` on final selections and collects remaining
  rewards. Truncation takes precedence if both flags are set. An external
  cutoff wakes all live seats, leaves the outcome absent and omits actions
  whose next observation was never delivered. Check the final status
  before using an episode for outcome-based learning. The history is
  unavailable during play or after an environment fault.
* `max_steps` counts actual choices globally. `limit` bounds jobs per
  controller and `seconds` bounds wall time. If a live controller exits,
  the rest are stopped too. All callbacks and steps run on one asyncio
  loop. Use a separate worker process for a blocking or untrusted
  simulation. Neither policy code nor environment code is sandboxed.

## Why two games

[Tic Tac Toe](https://pettingzoo.farama.org/environments/classic/tictactoe/)
has a shrinking action mask and owner-relative planes. Flatten each
plane in storage order to align marks with cell numbers. The integration
test makes seven legal choices and checks both terminal rewards.

[Rock Paper Scissors](https://pettingzoo.farama.org/environments/classic/rps/)
models simultaneous choices through sequential callbacks. Our test
chooses three changing pairs. Neither side sees the current opponent
move early. Both keep the last reward, and reaching `max_cycles` ends
the trace with no declared winner. For another simultaneous game, check
the semantics of the official [conversion wrappers](https://pettingzoo.farama.org/api/wrappers/pz_wrappers/)
and repeat this information-boundary test before comparing agents.
An environment that already leaks an opponent's move through its own
observation needs a fix in its projection or implementation.
