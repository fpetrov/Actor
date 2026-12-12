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
