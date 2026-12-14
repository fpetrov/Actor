# Which errand should come first?

## Why new data are necessary

Two [completed panels](../../docs/research/README.md) contain 14,085 recorded objectives. Use [the support audit](../../scripts/vigil_support.py) on the original private game folders to count executed choices after checking the game hashes, process logs and transition chains.

| Panel | Rooms | Jobs | More than one candidate | Chose the first | State and unordered mask pairs | Pairs with two observed choices |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Channels | 108 | 6,610 | 1,409 | 1,409 | 45 | 1 |
| Agents | 128 | 7,475 | 1,665 | 1,665 | 45 | 0 |

The first civilian job was a field order in 205 + 273 cases, a pledged bandage in 63 + 53 and a watch in 56 + 58. Speech, memory and voting differed. The order of work still came from the same utility agenda. Even perfect imitation here tells us little about another opening.

```sh
python scripts/vigil_support.py --panel channels --root build/channel-rooms
python scripts/vigil_support.py --panel agents --root build/agent-rooms
```

## Plan before collecting new starts

[Fixed starts and thresholds](plan.json). Four local clients use the same social rules, crew memory and personal channels as the base social panel. All start with empty bags. In each watch rotate professions with `(seed + seat) % 6` using zero-based guest order. Require one authority build and matching start fingerprints across repeats. Pilot starts test the instrumentation only.

**Single decision.** At the first job on day one a mobile villager can take a field order, buy one bandage, or look for supplies in a nearby cache. Override the agenda only if the original candidate tuple at its highest priority is exactly `order, provision, search` and the opening still has its initial work and inventory conditions. Stop offering a choice when the day clock passes 0.32. Never replace an earlier job, urgent task, prior assignment, or a commitment. Other decisions follow the usual rules. An assigned move can fail. Keep its measured outcome.

**Exploration.** Run each training start three times. Preassign an independent uniform random permutation of the three options to each seat, including the hidden monster seat, before observing the roles. Use a separate stream for each start and seat. Give a controller only its assigned option. Other players can influence outcomes through ordinary play. This measures a response under varied peer behaviour. It does not isolate a player's contribution to public work. Count incomplete triples and ineligible seats separately. Only seats eligible in all three runs contribute paired training data. Keep the complete start together when estimating stability.

**Target.** From clock 0.30 to 0.55 on the first day, measure the time for which the village has already completed the two required works including the field order and this villager has at least one bandage. Accumulate in tenths of a game second. Credit only subsequent time after an owner observation, with the last observed value held until the next one. Require evidence of crossing the endpoint and reject interrupted windows or long observation gaps. This interval of 45 game seconds ends before the trip to the bell. Training rooms stop after the endpoint. No outcome or episode victory is imputed. Keep time with just the kit and just the public works as separate diagnostics.

**Fit.** Learn a contextual bandit policy with profession as the only context, plus a pooled comparison. Within a start average all eligible seat contrasts for a context before pooling starts. Prefer the largest mean improvement over the order if it retains at least 1.5 seconds of gain when any one start is left out. Require eight independent starts in that context. Ties follow the original action order. Otherwise retain the first action. This is a stability heuristic. It gives no confidence guarantee. Publish all three returns, including those of rejected alternatives.

**Transfer.** Freeze choices before the 18 independent test starts. Compare full watches with the initial order rule, an independent repeat of it, an immediate bandage purchase and a cache search. Include the profession policy when it differs from all fixed policies. The pooled choice is one of the fixed arms. Run all eligible villagers on the assigned policy. Include all three villagers in each room summary regardless of eligibility. Evaluate the primary time prepared, village wins, civilian survival, correct votes, rescues, field orders, hearing and runtime costs. Compare the selected policy and the pooled choice with the original order using paired starts. The repeat estimates timing variability. Do not promote a policy on the preparation proxy alone.

The test targets the joint effect of deploying a policy in a group. It cannot identify how an individual would have fared with all other moves held fixed.

**Directional check fixed before full watches.** Alongside the paired mean in seconds, count in how many of the 18 starts the average time prepared increased, tied or fell. Run a two-sided exact sign test across starts, retaining ties as zero. Adjust with Holm across both fixed alternatives to the order and the profession rule when distinct. Count a pooled or profession choice identical to a fixed opening only once. Keep the repeat outside the family. Its differences measure variation with no intended policy change. The sign test asks how consistently the direction repeats. It discards the magnitude, so report the mean gain separately. A comparison of seconds is about preparation, even if the corresponding votes and outcomes disagree.

## Sampling contract

The [controller](../../runtime/actor_vigil/morning.py) seals its one opportunity on selection or completion of any first job, even a mandatory one. Constraints include the five empty inventory slots, three coins, no work completed, no role change, no calls requiring attention and no patient. Roles enter the analysis only after the four independent streams finish. Each policy sees its own role.

The [observer](../../runtime/actor_research/morning.py) rounds elapsed game time to tenths and keeps the latest sample in each bin. The first 450 bins measure duration. Bin 450 closes the interval. Initial unread time receives no credit. Gaps longer than one game second invalidate a recording. Bit 0 records a bandage, bit 1 means both public works and the field requirement are satisfied. The joint counter increases only in state 3. Silence, taking turns and assisting another traveller remain under normal control.

## Repeat a morning

With the Runtime installed, set `PLAYER` to the native executable and use a fresh private root. The public [runner](../../scripts/vigil_morning.py) validates process logs before accepting a case. It checks already finished cases on restart and refuses changed code, player, plan or measurements. An interrupted directory has no completion manifest. Retain it separately before resuming the same shard.

```sh
python scripts/vigil_morning.py run --root build/morning-pilot --player "$PLAYER" --split pilot
python scripts/vigil_morning.py score --root build/morning-pilot --player "$PLAYER" --split pilot --output build/pilot-ticks
python scripts/vigil_morning.py run --root build/morning --player "$PLAYER" --split train --shards 2 --shard 0
python scripts/vigil_morning.py run --root build/morning --player "$PLAYER" --split train --shards 2 --shard 1
python scripts/vigil_morning.py score --root build/morning --player "$PLAYER" --split train --output build/opening-fit
python scripts/vigil_morning.py verify --output build/opening-fit
```

The final command only uses the archive. A hyphen in a time series denotes an unobserved bin. Bins with a bit mask record a real local sample. For each case the report binds the four series to the opening fingerprint and SHA-256 digests of the original run manifest and five native logs. A pilot report cannot produce policy choices.

## Freeze the complete watches

On the same build, derive the test plan directly from the training report. Its SHA-256 and the entire six-profession mapping enter the test specification. The pilot, a changed player, reordered assignments or any new seed require a separate study. The runner and scorer recompute the fit and require the expected test plan.

```sh
python scripts/vigil_morning.py transfer --fit build/opening-fit --player "$PLAYER" --output build/transfer-plan.json
python scripts/vigil_matrix.py run --config build/transfer-plan.json --opening build/opening-fit \
  --player "$PLAYER" --root build/opening-test
python scripts/vigil_matrix.py score --config build/transfer-plan.json --opening build/opening-fit \
  --root build/opening-test --output build/opening-scores
```

`morning_ready_s` is the mean joint readiness time over all three civilians. `morning_kit_s` and `morning_work_s` measure the two requirements separately. `opening_choices` counts actual selections and can be zero in a room. The scorer checks the first selected job against the recorded option, legal alternatives and local decision source. The count of ready seconds does not depend on the number of later controller calls.


## Instrument check on starts 1640 and 1641

[Six short rooms](../../docs/research/results/vigil-morning-pilot/report.json) on `700b7dd`. All 24 observation streams crossed the endpoint with 335–342 populated bins each, 8,097 samples in total. On both starts exactly one villager had the three options throughout the intervention repeats. The other four civilian seats across those starts stayed ineligible. Fixed start fingerprints and the assignments matched, with no partial triplet.

| Start | Trade index | First goal | Time with a bandage, s | Time with work done, s | Time with both, s |
| --- | ---: | --- | ---: | ---: | ---: |
| 1640 | 3 | Order | 20.7 | 28.6 | 20.7 |
| 1640 | 3 | Buy | 37.3 | 21.5 | 21.5 |
| 1640 | 3 | Search | 19.9 | 27.7 | 19.9 |
| 1641 | 4 | Order | 0 | 21.5 | 0 |
| 1641 | 4 | Buy | 37.3 | 13.6 | 13.6 |
| 1641 | 4 | Search | 0 | 21.5 | 0 |

Early shopping overlapped more time with public readiness in these two examples. The village also completed its tasks later. The target is sensitive to both effects. Neither start contributes to training or testing. Recompute with `python scripts/vigil_morning.py verify --output docs/research/results/vigil-morning-pilot`.

## What the 48 starts taught

[Training measurements](../../docs/research/results/vigil-morning-fit/report.json) · [Public time series](../../docs/research/results/vigil-morning-fit/blocks.json) · [Frozen test settings](../vigil-social/morning.json) · [Installed profile](../../examples/vigil/morning.json)

All 144 training rooms and 576 guest records passed the checks on `700b7dd`. The first attempt at 1676, index 0, lost a guest after the clients had joined, before the synchronized start. It lacked a completion receipt and was set aside. Repeating the same assignment completed the triple. The 48 starts gave 144 civilian seats, of which 73 never qualified. The remaining 71 qualified in all three assignments, giving 213 recorded choices. There were 25 starts with one eligible villager and 23 with two. For each column, average those villagers within a start before averaging starts.

| First goal | Seconds with a bandage | Seconds with public work done | Seconds with both |
| --- | ---: | ---: | ---: |
| Order | 7.33 | 18.10 | 7.19 |
| Buy a bandage | 37.02 | 14.28 | 14.11 |
| Search | 6.64 | 17.39 | 6.45 |

The table measures time already in each state during the 45-second window. Starting with a purchase gave 6.92 more seconds of joint readiness than the order while the village spent 3.83 fewer seconds with the work done. These trade-offs depend on the other travellers and may change if everyone follows the same rule.

| Trade | Eligible starts | Order, s | Buy, s | Search, s | Buy minus order, s | Smallest gain after omitting one start, s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Lamplighter | 10 | 7.21 | 17.65 | 6.08 | 10.44 | 8.42 |
| Baker | 11 | 6.75 | 12.44 | 6.02 | 5.69 | 4.25 |
| Herbalist | 11 | 10.23 | 13.22 | 8.44 | 2.99 | 1.59 |
| Miller | 12 | 8.59 | 16.38 | 7.54 | 7.78 | 7.15 |
| Bell keeper | 15 | 4.71 | 14.39 | 5.14 | 9.69 | 8.56 |
| Carpenter | 12 | 7.28 | 12.40 | 6.41 | 5.12 | 4.04 |
| Pooled by start | 48 | 7.19 | 14.11 | 6.45 | 6.92 | 6.53 |

The Herbalist barely cleared the 1.5-second stability margin. Every profession chose the same first action, so conditioning on profession added no choice beyond the pooled policy. The transfer plan at `09cc4db` has four arms including the repeat. There are 72 full watches on 18 new starts. Buying once covers both learned policies. Both the current code and `fe11b7c` generated identical test settings. The installed profile records the SHA-256 of the training report and carries no observations.

## Transfer to 72 complete watches

[Scores](../../docs/research/results/vigil-morning/report.json) · [Control comparison by start](../../docs/research/explorer/index.html#morning/morning_ready_s/provision) · [Native logs](../../docs/research/results/vigil-morning-logs/report.json) · [Evidence at voting time](../../docs/research/results/vigil-cutoff-morning/report.json)

The gain in joint readiness largely disappeared when everyone eligible used the same opening and all three civilians counted. Buying gave **0.38 more seconds** than taking the order, with a paired 95% resampling interval of −2.18 to +2.63. The gain in time with a bandage was 13.61 s [10.68, 16.32]. Time with public work finished fell by 6.70 s [−9.50, −4.20]. These are different conditions for the same 45-second window. Their separate changes do not add up to the change in their overlap.

| First goal | Bandage, s | Public work, s | Both, s | Wins / 18 | Civilians alive / 54 | Correct votes / 54 | Confirmed rescues of others |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Order | 16.74 | 20.38 | 11.02 | 6 | 28 | 22 | 34 |
| Order repeated | 16.21 | 20.38 | 10.71 | 5 | 25 | 22 | 27 |
| Buy | 30.35 | 13.68 | 11.40 | 7 | 24 | 24 | 25 |
| Search | 16.36 | 18.05 | 9.50 | 3 | 15 | 20 | 30 |

Every controlled civilian cast a ballot. All votes outside the correct column were abstentions. The extra village win for buying is compatible with considerable variation [−16.7, +27.8 percentage points]. Every arm produced 26 actual opening decisions across 18 watches. Ten starts had one eligible villager and eight had two. The remaining participants continued their own agendas. No head-to-head test here holds a teammate's behaviour fixed.

| Paired with order | Higher readiness | Tied | Lower | Mean change, s | Two-sided sign p | Holm p |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Buy | 10 | 2 | 6 | +0.38 | .45450 | .45450 |
| Search | 1 | 2 | 15 | −1.52 | .00052 | .00104 |
| Order repeated | 6 | 3 | 9 | −0.31 | .60724 | Outside family |

Run `python scripts/vigil_contrasts.py --panel morning`. The `seconds` field reports magnitude. The `delta` inside `direction` counts the excess of increases over decreases divided by 18. Only the first two rows belong to the family frozen at `84f2cc4`. The repeated order is a timing check.

| First goal | Orders completed | Utterances | Receipts | Overheard | Projection, µs per snapshot | Active job share |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Order | 52 | 477 | 1,113 | 152 | 74.15 | 42.12% |
| Order repeated | 54 | 467 | 1,078 | 137 | 71.27 | 43.22% |
| Buy | 50 | 456 | 1,071 | 117 | 73.27 | 41.88% |
| Search | 52 | 488 | 1,137 | 146 | 71.87 | 42.14% |

The projection time is the sum of measured projection nanoseconds divided by all snapshots. Active share is averaged across starts. These controllers made no remote calls. All 288 guests and 72 authorities passed exception checks. Keep buying as an optional example. The evidence does not justify making it the default.

### Whose readiness changed?

A [secondary analysis](../../docs/research/results/vigil-spillover-morning/report.json) at `561d9d2` uses two groups inside each room. One contains the players who recorded a first choice. The other contains the remaining civilians. On all 18 starts the number making a choice matched across arms. Group averages weigh each start once. The last two columns divide both groups' summed seconds by three before averaging, so they add to the published room mean.

| First goal | Ready per eligible villager, s | Ready per other villager, s | Eligible contribution, s | Other contribution, s |
| --- | ---: | ---: | ---: | ---: |
| Order | 7.62 | 15.17 | 3.817 | 7.204 |
| Buy | 13.68 | 9.89 | 6.493 | 4.904 |
| Order repeated | 7.51 | 14.76 | 3.781 | 6.924 |
| Search | 6.45 | 13.32 | 3.176 | 6.320 |

The eligible group contributed +2.676 s to the difference between buying and taking an order. The rest contributed −2.300 s. On starts with one recorded choice the public work time fell by 4.56 s, on those with two choices by 9.38 s. The number of choices was not randomly assigned. In particular these contrasts cannot establish that a queue at the market caused the delay. The villagers see the same public work advancing. Changing one agenda can affect everyone's time.

```sh
python scripts/vigil_spillover.py --panel morning --scores docs/research/results/vigil-morning \
  --logs docs/research/results/vigil-morning-logs --replay docs/research/results/vigil-spillover-morning \
  --output build/replayed-opening-groups
```

## Next test of a shared reward

This hypothesis is a response to the 18 completed test starts. They stay outside the new training data and the next test. Keep the 48 original training starts and all original assignments, eligible units, three actions, minimum of eight starts and 1.5 s leave-one-start-out margin. Replace only the training label. For each eligible villager's assigned action take the mean of **all three** civilians' joint readiness times in that run. A trial still belongs to one profession and only that profession is available to the controller. The other two villagers need not be eligible. The same start can inform different trades. A gain cannot be interpreted as one person's isolated effect.

The exploratory refit changed the purchase decision for five professions. Only the Lamplighter retained it, with 1.548 s in the least favourable omission, just 0.048 s above the threshold. Test this fragile result on the signed build with the minute of discussion. Never compare raw win totals across game versions as a treatment effect.

**Protocol before collection.** Compare three assignments. All eligible villagers receive an order, all receive an early purchase as in the individual fit, or they receive the new profession policy. Four seats with the original trade rotation and personal channels. Use the 16 starts `2901 + 6k` and `2903 + 6k` for integers `k` from 0 through 7, for 48 new watches. The Lamplighter is in the fourth or second lobby position respectively. The roster is intentionally enriched for the job affected by the policy. Roles stay hidden. Keep every start, including those where the Lamplighter cannot choose or is marked. Use order seed 239989. Each run is limited to 360 seconds.

**Primary.** Use the same 45-second overlap averaged across all three civilians. Compare selective buying with taking an order and with universal buying. Report the two paired means and 95% resampling intervals, direction on every start and exact two-sided sign tests adjusted together with Holm. Do not count more than one paired observation per start. Check the actual number of purchase choices. Treat work and bandage time, group contributions, voting, survival, rescues, runtime costs and village wins as secondary. This estimate applies to the tested rosters only. Retain the default agenda if the new strategy only beats one comparator or comes with lost work or survival.

### Reproduce the village policy

Use the [original training archive](../../docs/research/results/vigil-morning-fit) and the [minute client](../../docs/research/reproduce.md). The [shared estimates](steward-fit.json), [agenda](../../examples/vigil/steward.json) and [assignment](../vigil-social/steward.json) can be regenerated before starting any match. Use fresh output names.

```sh
TRAIN=docs/research/results/vigil-morning-fit
python scripts/vigil_steward.py --training "$TRAIN" --output build/shared-fit.json
cmp build/shared-fit.json experiments/vigil-morning/steward-fit.json
python scripts/vigil_strategy.py --mode rules --team-opening "$TRAIN" --output build/steward.json
cmp build/steward.json examples/vigil/steward.json
python scripts/vigil_steward.py --training "$TRAIN" --player "$PLAYER" --output build/shared-plan.json
cmp build/shared-plan.json experiments/vigil-social/steward.json
python scripts/vigil_matrix.py run --config build/shared-plan.json --opening "$TRAIN" \
  --player "$PLAYER" --root build/shared-rooms
python scripts/vigil_matrix.py score --config build/shared-plan.json --opening "$TRAIN" \
  --root build/shared-rooms --output build/shared-scores
```

`--team-opening` selects the reward when compiling an agent. `--opening` on the matrix commands supplies the evidence for either design. The runner and scorer derive the required reward from the signed-off plan, recompute both checksums and reject modified starts, assignments and builds. The only data sent to the decision code are the first actions. `opening_purchases` counts initial purchase **decisions**. A failed trip can still count as a decision. The kit and readiness metrics require observations of an actual bandage.

### Shared readiness in 48 new watches

**Keep the regular agenda.** On the 16 new starts, buying early only as a Lamplighter improved joint readiness over taking an order. It did not reliably improve on buying for everyone who could choose. Civilian survival was also lower. Both observations matter for the [decision rule](#next-test-of-a-shared-reward) fixed before this comparison.

[Paired observations](../../docs/research/results/vigil-steward/cells.json) · [Scoring report](../../docs/research/results/vigil-steward/report.json) · [Explore by start](../../docs/research/explorer/index.html#steward/morning_ready_s/selective) · [Native checks](../../docs/research/results/vigil-steward-logs/report.json)

Time is the mean over the three civilian agents, including those with no opening choice. The window lasts 45 s on day one. Joint readiness counts only time when the village has met both work requirements and that individual has a bandage. The chooser counts and purchases are decisions. A decision to buy counts even if the trip fails.

| Assignment | Decisions | Buy decisions | With bandage, s | Work complete, s | Both, s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Order | 23 | 0 | 12.76 | 17.59 | 7.09 |
| Buy | 23 | 23 | 27.63 | 12.28 | 9.10 |
| Lamplighter buys | 25 | 12 | 19.87 | 16.99 | 9.60 |

| Lamplighter policy compared with | Higher / tied / lower | Paired mean, s | 95% resampling interval, s | Exact sign p | Holm p |
| --- | ---: | ---: | ---: | ---: | ---: |
| Order | 14 / 0 / 2 | +2.50 | +1.02 to +4.20 | .00418 | .00836 |
| Buy | 7 / 0 / 9 | +0.50 | −1.49 to +2.79 | .80362 | .80362 |

The sign and mean comparisons answer different questions. Against buying, on start 2939 the selective rule led by 12.37 s. The **total** lead summed over all 16 starts was only 7.97 s. The mean was positive despite losses on nine starts. Rounding can also obscure a win of a single 0.1 s bin for one civilian, worth 1/30 s to the room. `python scripts/vigil_contrasts.py --panel steward` restores the integer bins before counting directions.

| Comparator | Starts where selective was lower | Ties |
| --- | --- | --- |
| Order | 2913, 2927 | None |
| Buy | 2901, 2903, 2907, 2909, 2913, 2921, 2927, 2933, 2945 | None |

All remaining scheduled starts favoured selective. In the [contribution analysis](../../docs/research/results/vigil-spillover-steward/report.json), civilians with a choice contributed 2.588, 5.423 and 5.448 s per village in table order. The remaining civilians contributed 4.504, 3.675 and 4.148 s. Their sum recovers the joint measure before rounding. The groups changed size. On start 2927 the selective assignment produced three choices while the others produced one each. We kept this start. As a secondary check, on the 15 starts with matching counts, the selective lead was 2.77 s over orders and 0.86 s over buying. Matching counts alone cannot isolate what a particular teammate did.

| Assignment | Completed orders | Correct votes / 48 | Civilians left / 48 | Rescues of players / all | Village wins / 16 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Order | 55 | 28 | 33 | 13 / 25 | 9 |
| Buy | 46 | 24 | 26 | 13 / 27 | 6 |
| Lamplighter buys | 49 | 24 | 22 | 11 / 18 | 5 |

Every remaining civilian ballot was an abstention. These outcomes are secondary and concern rosters deliberately enriched for one profession. They do not establish that giving a Lamplighter a bandage causes a death.

| Assignment | Confirmed operations | Snapshots | Projection µs per snapshot | Mean active job share |
| --- | ---: | ---: | ---: | ---: |
| Order | 623 | 110,222 | 112.37 | 36.10% |
| Buy | 623 | 116,554 | 127.48 | 35.02% |
| Lamplighter buys | 601 | 117,009 | 99.53 | 34.38% |

Projection time is summed across snapshots, then divided by their number. Active job share gives each watch equal weight. All three arms recorded zero live model requests and zero live tokens. All 192 guest and 48 authority logs passed. Use the [frozen policy code](../../docs/research/reproduce.md#параметры-длинных-серий) at `20eeb0f` with the one-minute council when repeating this comparison. The later change to who rings after an open invitation was absent here.
