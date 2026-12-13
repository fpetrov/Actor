# Rill

Drive a tiny Python game through the installed Actor bridge. The game and the Runtime are separate processes. Both use Standard movement and position. The game has no Unity dependency, network service, model download or provider account.

## Play two crossings

From this checkout, use a fresh Python 3.12 environment. The paths below use a Unix shell.

```sh
python3.12 -m venv build/rill-env
source build/rill-env/bin/activate
python -m pip install ./runtime ./examples/rill
PLAYER="$(command -v rill-player)"
actorctl doctor --game rill --client "$PLAYER"
actorctl join Bend-7b --game rill --client "$PLAYER" --headless --output build/rill-lower
actorctl join Bend-7B --game rill --client "$PLAYER" --headless --output build/rill-upper
```

Use fresh output directories if repeating the calls. On Windows activate the environment via `Scripts` and select the installed `rill-player.exe`. The example is pinned to the local Runtime built from this branch.

The boat starts at (0, 0). Row east to (4, 0). The current displaces the boat at x = 2. The game selects the current from the **case-sensitive** course name. The Brain observes its position after each stroke. It has no course label. Compare the two tracks in `client.json`.

| Course | After stroke two | Correction | After stroke five |
| --- | --- | --- | --- |
| Bend-7b | (2, −1) | north | (4, 0) |
| Bend-7B | (2, 1) | south | (4, 0) |

Check `runtime.json` for `match.result.authoritative_terminal`, reason `docked` and five commands in the sole session. Check `launch.json` for `state=completed` and `cleanup_complete=true`. The terminal frame can stop an in-flight Skill. The game track plus the terminal observation establish arrival.

## Adapt this example

* [Game profile](rill/__init__.py) keeps admission rules with the simulator. The user chooses an existing course. A local CLI launch starts both processes.
* [Game process](rill/game.py) owns the state. The step callback can refuse an illegal stroke. Accepted impulses last one tick. The authority publishes one new transform per step. Its output file is for verification only.
* [Runtime plugins](rill/pilot.py) give one water-specific Skill the movement lane, expose the current legal interface to a feedback controller and check the terminal condition in a match policy. The Skill checks the game and version even if an unrelated game also supports the Standard extension.
* [Package](pyproject.toml) registers the four entry points. Other Runtime users do not need this example installed. See [the adapter contract](../../docs/autonomy.md#connect-a-python-turn-game-over-the-bridge) for limits.

This example measures integration. The five-step feedback controller has fixed rules. For learned policies and multiple participants see [PettingZoo](../../docs/pettingzoo.md).


## End of a crossing

It is normal for the game to finish before the Runtime has flushed its final report. When the game exits cleanly first, `actorctl join` waits up to two seconds for the Runtime exit code. The Runtime must succeed. A nonzero early client exit or an unfinished Runtime still fails. Check both `launch.json` and `runtime.json` when diagnosing a crossing. A docked client alone is insufficient evidence.
