# Can visible supplies reduce duplicate trips?

## Observation that motivated this comparison

We inspected the [first 16 completed watches](results/vigil-approaches/report.json) from the [social exploration series](results/vigil-social-fit/report.json), starts 800–815. For each of the 48 controlled villagers we examined the next goal after a cancelled approach. A cancellation is often the expected consequence of a priority change. The log records a treatment only after both consumption and recovery have been observed. After all 24 games finished we verified the source manifest and repeated the count on the original subset with [vigil_care.py](../../scripts/vigil_care.py).

- Out of 69 approaches, 48 were cancelled. Of these, eight led directly to confirmed aid for the same person, three to confirmed aid for another person, one to an unsuccessful rescue and 25 to a shelter attempt. Six led to other goals. Five lack a next decision in the same phase. Earlier traces do not identify separate injuries to the same person.
- There were 39 confirmed rescues, 16 of ordinary residents and 23 of controlled players. Repeated injuries are possible. The village can lose at dawn after failing to reach just one resident.
- On 35 of 69 approaches there was a second helper approaching or treating the same patient within 24 authority revisions. Revision is a sequence in [the server](../../Agents%20Arena/Assets/FordFlat/FordVillageOnline.cs). Targeted refreshes can advance that sequence between regular snapshots. This window has no fixed duration and does not prove wasted effort.

This is a retrospective observation. [First-round matching](../../experiments/allocation/README.md) compared ways to allocate visits in generated scenes with missing information. [The new comparison](../../experiments/vigil-social/care.json) uses different seeds and the actual game.

## Registered before playing

All human-controlled slots use independent instances, all channels, their own signed observations and the same standard role policy. The intervention changes the villagers' night care. Twelve setups 1210–1221 are each played in six conditions, shuffled within setup.

| Arm | Intervention |
| --- | --- |
| `standard`, `repeat` | Nearest patient. Two equivalent controls check run variation |
| `signal` | Select a bandage in an idle hand when safe. The game displays the actual held item to visible neighbours. No inventory query |
| `greedy` | Signal plus locally sorted worker–patient pairs by distance |
| `total` | Signal plus matching for maximum coverage followed by minimum total distance |
| `pledges` | Same matching, with voluntary remarks about help and a four-second allowance for a visible colleague who has just offered aid within earshot |

Each [participant](../../runtime/actor_vigil/triage.py) considers visible, available fellow players. Untrusted, positively identified, incapacitated or absent people cannot reserve work. A helper can ignore a rumour and use a visible bandage. A simple spoken offer is never proof of the contents of a pocket. Assignments may disagree. Only the observer's next goal is affected. The policy never distributes a private table of tasks.

Nearby opportunities for immediate help override delegation. A volunteer gets up to 1.2 seconds to make eight units of progress and up to 2.5 seconds total. Losing sight, closer danger or an urgent local recovery changes the active agenda. A new injury can justify another attempt. A character never waits for an unseen claimant at the other end of the map.

Primary outcome is **confirmed rescues per match**. Report ordinary residents and other participants separately, and check village victory and survival alongside this measure. More injuries can inflate successful treatment counts. Secondary measures include interventions with no confirmation, approaches with possible overlap, reassignment, fallback, time spent as backup, visible and audible signals, completed work and vote results. A confirmed operation can be selecting a bandage. It is not itself a rescue. The forecast does not guarantee that a person can be reached through an obstacle.

Compare each arm with standard. Additionally compare greedy and total with signal, total with greedy, and pledges with total. The unit for paired intervals is an initial setup. Retain comparable controls even on null results. Interpret intervals as descriptive and check disagreements of the repeated control. A terminal observation is required. Never score an interrupted room as a loss.
