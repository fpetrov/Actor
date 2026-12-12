# When should an agent use an alternative form of travel?

## Fixed before measuring the travel matrix

Use the real Vigil steering and map collision loop at the normal changed
speed in an editor-only fixture. Include every distinct public field stop,
workbench entrance, starting point, shop, engineer counter, belfry and
open roost. Walk from each point to every other point at the fixed motion
tick. The goal radius is 14 map units. A boarding leg must end at a valid
launch location. Record stuck legs and evaluate them with a conservative
50 second penalty. Also record whether any chosen flight uses an
unreachable entrance.

Primary comparison on **all ordered distinct pairs** with the ability
ready and 60 seconds remaining. Compare three online choices with walking.
One option boards at the nearest roost and takes the nearest different
exit to the goal whenever possible. A second option compares straight-line
travel times. A third includes a 15% detour allowance on both access walks,
a quarter second for dispatch and requires at least 0.75 s improvement.
Use only distances between the owner, the goal and open roosts to choose.
All can take at most one flight. Direct travel wins ties. A transfer cannot
be started when already at the goal.

After selection score the actual measured access and onward time and
the game flight duration. For sensitivity compare cooldowns and horizons
from [v1.json](v1.json) in a full grid. A cooldown can expire while
approaching a transfer. Allow no deliberate waiting. If the cooldown
actually outlasts that leg, charge for the trip to the roost and then
walking to the destination from there. A reference with access to every
measured leg gives the lowest time among legal alternatives with this
one-flight model. It is evaluator-only. Report mean time, delay relative
to reference, route regressions, deadline misses and usage. The cases
share the same map. Report descriptive effects without treating map
points as independent game launches.

Reject a shortcut policy as the default if it raises mean elapsed time
relative to walking on the primary grid or chooses an inaccessible leg.
For viable policies favour fewer delays over 0.5 s, then mean time.
Check the result in real clients with observed takeoff, landing and
cooldown. These tests cannot establish team-win benefits. Frozen social
comparisons predate this intervention.

## Reproduction

The first two unseeded grids had identical points but differed on 52 leg
times because the lobby can draw different active altars. `c747c7b` fixes
the editor fixture to a day-one study draw. The initial seeded matrix
still has nine failed legs and two ineligible boarding points. Apply the
registered rejection criterion to that first attempt. `7d8333b` repairs
the steering itself. The subsequent fixture records a closer approach
separately in `extra` for blocked departures. The second pass is a
follow-up motivated by those two failures.

```sh
python scripts/verify-vigil.py --suites jobs --transit --transit-seed 1701 --output build/travel-grid
python scripts/vigil_transit.py --config experiments/transit/v1.json \
  --matrix build/travel-grid/jobs/transit.json --output build/travel-score
python scripts/vigil_transit.py --config experiments/transit/v1.json \
  --rules-version 1 --matrix docs/research/results/vigil-transit/matrix.json --output build/travel-replay
cmp build/travel-replay/report.json docs/research/results/vigil-transit/report.json
```

Run with the expected Unity editor and Python 3.12 Actor installation.
Use a fresh output directory per command. For the original steering use
the [stored matrix](../../docs/research/results/vigil-transit-before/matrix.json)
or export from `c747c7b`. To test a different distribution of obstructions
repeat the export with 1702, 1703 and 1704. Each grid contains row-major
ticks, eligibility and extra settling ticks, indexed by ordered endpoint
pairs. A negative tick count indicates failure. A missing launch after
an approach is counted as inaccessible and charged 50 seconds. Retried
entries that succeed charge the new tick count in addition to access.
A negative regret can occur when a trip misses its deadline yet beats a
slower walk. The reference excludes transfers arriving too late.
The 0.25 second charge is an allowance for selection only. Profile timings
are independent of scores. [Results](../../docs/research/transit.md).

## Matching native checks

Four ordinary guests in a disposable loopback room. The evaluator selects
the seat by its own privately assigned role. That participant collects its
three runes, walks near the forest roost, waits for the natural night,
changes form and travels toward the crossing. Other owners must see no
private roost markers or cooldowns. Check the measured distance, remaining
cooldown and command count on arrival. Compare approach timings within
each start. This is a control test, not a completed watch.

```sh
for start in 411 413; do
  for mode in flight flight_walk; do
    python scripts/vigil_room.py --player "$PLAYER" --seats 4 --scenario "$mode" \
      --seed "$start" --output "build/trip-$start-$mode"
  done
done
```
