# One observer's allocation problem

The [protocol](v1.json) fixes 1,024 independent synthetic layouts with two to seven potential helpers and one to six tasks. Each costs its rounded Euclidean distance. Every seed supplies all comparisons. The primary endpoint is the number of distinct reachable tasks assigned by at least one active participant in the first round. Additional outcomes include redundant arrivals, total assigned distance and last arrival. Distances and the last arrival depend on how many tasks agents chose to cover. Report timings separately.

| Context | Observation | Who acts |
| --- | --- | --- |
| complete | Everyone sees every helper and task | All |
| partial | A participant sees only neighbours and tasks within 560 units | All |
| hidden | Same range. Each helper independently signals readiness with probability 0.55 | All |
| unreliable | Same incomplete signals. Each helper except the first independently fails to act with probability 0.35 | Active helpers only |

Only the scorer receives the set of active participants. Each policy gets the acting participant, visible signals, visible tasks and the range. The control chooses the nearest task. Other policies compute an allocation over their own view, with greedy, total cost or last arrival preferences. Each takes just its own job from that estimate. Compare each to the nearest control using paired mean differences with 2,000 bootstrap draws over starts. A central matching on eligible links supplies a bound, never a message.

These are one-round evaluations of choice under partial information. Duplicate assignments are measured before any treatment. A second arrival in the game might help a newly injured patient. The model omits movement, walls, dialogue and deadlines. Use the selected policy in Vigil only after checking it with ordinary guest actions.

## Findings

[Report](../../docs/research/results/allocation-v1/report.json) · [CPU profile](../../docs/research/results/allocation-v1/profile.json) · [checksums including individual blocks](../../docs/research/results/allocation-v1/manifest.json)

| Context | Central bound | Nearest | Greedy | Minimum sum | Minimum last |
| --- | ---: | ---: | ---: | ---: | ---: |
| Complete | 3,065 | 2,324 | 3,065 | 3,065 | 3,065 |
| Partial | 2,988 | 2,293 | **2,763** | 2,709 | 2,662 |
| Hidden | 2,988 | 2,293 | 2,549 | **2,576** | 2,575 |
| Unreliable | 2,484 | 1,936 | 2,025 | **2,047** | **2,047** |

With identical views, minimising the longest trip lowered its average from 360 to 342 units compared with minimum sum. Total distance rose by 3.4%. When visibility alone was limited, selecting the cheapest distinct pairs actually covered more tasks. An optimal decision on one participant's view may be incompatible with the optimal decision on another participant's view. In the hidden-signal condition the sum criterion covered 0.276 additional tasks per start relative to nearest (paired 95% interval +0.241 to +0.312). In the unreliable condition that advantage shrank to +0.108 (+0.074 to +0.142).

The direct comparison between minimising total cost and greedy was added **after** the first run, without changing a single choice. Its interval for the unreliable case includes zero. We retain both for live testing. The last-arrival policy had the highest p95 decision time at 192 µs per observer, compared with 71 µs for total cost, 43 µs for greedy and 1.4 µs for nearest. These are local M3 Pro measurements with other studies running. They exclude sensor projection and the simulation itself.

```sh
python -m actor_research.cli assignment --config experiments/allocation/v1.json --output build/assignment
python -m actor_research.cli verify build/assignment
cmp build/assignment/report.json docs/research/results/allocation-v1/report.json
```

Two complete replays generated identical `blocks.json` and `report.json` files. A timing file can differ. The private-view inputs were generated for each participant on every turn. Every policy made 17,443 choices over the four contexts.
