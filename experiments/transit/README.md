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
