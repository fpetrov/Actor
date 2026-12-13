# Testing longer jobs in a running Vigil watch

**The independent repeat with the winter fix completed all 28 rooms.**
The village won once with the rule agenda and never with the other four
policies on the same four held-out starts. All eight training games went to
the marked side. The field-care variant produced considerably more confirmed
operations but fewer rescues than the rule agenda. These results do not
support a switch to a learned default. They also show why an operation count
is an inadequate proxy for useful activity.

[Paired blocks](results/vigil-clean/blocks.json) · [arm totals and differences](results/vigil-clean/report.json) · [build and code hashes](results/vigil-clean/source-hashes.json) · [fitted policy](results/vigil-clean-train/policy.json)

## Held-out watches

| Policy | Village wins | Piloted civilians alive | Confirmed / attempts | Confirmed per seat per minute | Interrupted jobs | Rescues | Field orders | Non-first choices / opportunities |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Rule agenda | 1/4 | 6/12 | 80/98 | 1.769 | 15 | 4 | 14 | 0/26 |
| Supported Q | 0/4 | 5/12 | 78/91 | 1.725 | 12 | 1 | 16 | 13/32 |
| Imitation | 0/4 | 9/12 | 78/95 | 1.724 | 12 | 3 | 13 | 1/29 |
| Q then imitation | 0/4 | 6/12 | 87/100 | 1.926 | 9 | 3 | 15 | 14/33 |
| Field care | 0/4 | 9/12 | 130/164 | 2.872 | 31 | 2 | 14 | 0/54 |

The denominator for survival covers the three controlled civilians in each
room. A scheduled operation can contain a whole recipe or several route
renewals. The final column counts decisions among multiple eligible
objectives at the same priority. A learned choice can agree with the first
one. Each intervention also changes the future set of candidates.
The opponent used the same treatment. No model services were called.

| Policy | Share of time in work | Civilian wait except recovery, s | Of that, watch or lookout, s | Confirmed marked attacks |
| --- | ---: | ---: | ---: | ---: |
| Rule agenda | 27.1% | 85.1 | 82.4 | 13 |
| Supported Q | 28.5% | 72.9 | 70.1 | 10 |
| Imitation | 25.1% | 107.8 | 105.1 | 9 |
| Q then imitation | 28.0% | 81.7 | 79.0 | 12 |
| Field care | 31.9% | 97.7 | 95.0 | 9 |

Field care gained 1.10 confirmed operations per seat per minute over rules,
with a paired 95% bootstrap interval of +0.80 to +1.40. This came with
four additional interruptions per room (+2 to +6), 12 shelter actions
in total and a quarter more of the controlled civilian seats surviving
(0.00 to +0.75). No learned alternative had a throughput interval that
excluded zero. Waiting excluding recovery includes ceremonies, watching a
post and periods with no eligible job. This measure increased with field
care by 12.6 seconds (−14.0 to +51.8). Earlier elimination can also shorten
it. The intervals use four independent setup blocks. They are descriptive
and conditional on one fitted table. Changing scheduling or the path of an
NPC can change the outcome even on the same setup.

Two training operations and one held-out field-care operation hit an
observation timeout. A timed-out action does not count as a success. These
players still received the authoritative result. Separately, an entire
earlier Q cohort lost the terminal observation on start 511 and failed the
completion gate. It is excluded. All four Q starts were run again on the
same frozen code. No rows were spliced together.

## Protocol and replay

Use the `5559a57` tree for collection and the comparator from `73963c8` or
later. Room protocol 4, macOS arm64, four separate guests and a local
authority. The [config](results/vigil-clean/config.json) pins executable
and managed assembly digests. The setup generator, private exploration
randomness and learning code are independent. The primary tactical study
does not initiate meetings or local talk. Run the separate route comparison
to study re-planning when the bell and patrol can interrupt work.

The [training report](results/vigil-clean-train/report.json) covers 32 seats,
176 jobs, 190 confirmed operations out of 212 and 15 interruptions.
`Tape` labels actual effects and the terminal result. `Tactics` fits 12
offline passes (2,112 updates) with a support floor of two examples and 60
supervised choices. Team keys stay separate. Q requires at least two
supported candidates. The hybrid uses imitation when Q has no preference
and the local rule agenda if neither can decide. A verifier fits the policy
again from private trajectories, checks the disjoint starts, team outcomes,
terminal links, source digests and matching role assignments. A fresh build
is a new cohort. Keep local journals private.

```sh
python scripts/vigil_study.py --player "$PLAYER" --output build/tactical-train \
  --policy train --seeds 410 411 412 413 414 415 416 417 --seats 4 --seconds 285
for arm in rules q clone hybrid keeper
do
  mode=$arm
  set --
  case "$arm" in
    rules) ;;
    keeper) mode=rules; set -- --keeper ;;
    *) set -- --model build/tactical-train/policy.json ;;
  esac
  python scripts/vigil_study.py --player "$PLAYER" --output "build/tactical-$arm" \
    --policy "$mode" --seeds 510 511 512 513 --seats 4 --seconds 285 "$@"
done
python scripts/vigil_compare.py --train build/tactical-train --baseline build/tactical-rules \
  --arms build/tactical-q build/tactical-clone build/tactical-hybrid build/tactical-keeper \
  --output build/tactical-comparison
```

## Can renewing a route backfire?

The [second experiment](results/vigil-clean-routes/report.json) changes
only whether a **cancelled** one-step navigation goal may be evaluated
again after a backoff. Both arms already refresh steering during an active
route. The rule agenda with field care calls meetings in both arms. All
four participants receive the treatment, including the marked player.
The seeds are distinct from the tactical comparison.

| Across four rooms | Retire cancelled routes | Re-evaluate routes |
| --- | ---: | ---: |
| Village wins | 0 | 0 |
| Piloted civilians alive | 12/12 | 3/12 |
| Confirmed / attempted | 145/182 | 203/267 |
| Confirmed per seat per minute | 3.154 | 4.417 |
| Interrupted jobs | 32/159 | 59/241 |
| Rescues | 0 | 5 |
| Shelter actions | 11 | 26 |
| Confirmed attacks | 5 | 29 |
| Field orders | 14 | 14 |
| Observation timeouts | 2 | 0 |
| Civilian wait except recovery, seconds per seat | 117.7 | 67.8 |
| Of that, council or ceremony | 37.0 | 37.0 |

[Paired starts](results/vigil-clean-routes/blocks.json) gave +1.26
confirmations per seat per minute (95% paired bootstrap +0.63 to +1.85),
six more attacks per room (+2.5 to +9) and −0.75 civilian survival
(−1.00 to −0.25). Shorter waits excluding recovery (−50.0 s, −66.1
to −20.4) coincided with longer incapacitation. Total civilian wait
changed from 117.7 to 110.0 seconds. A change in the cause of waiting
explains much of the apparent gain. The original tapes count interruptions,
decisions and effects, but do not link each interrupted route to its exact
successor. Five rescues refer to wounded people.

The [server](../../Agents%20Arena/Assets/FordFlat/FordVillageWatch.cs)
also checks unpiloted residents at dawn. A full surviving party can lose
the village. Four paired starts give limited precision. Do not promote
blanket renewal on throughput alone. A future comparison should change
one side at a time and retain the cause of each idle interval.

Use the same frozen client and runner as above. [Executable and assembly](results/vigil-clean-routes/config.json)
and [setup and source hashes](results/vigil-clean-routes/source-hashes.json)
are recorded separately.

```sh
for mode in fixed renew
do
  set --
  if [ "$mode" = renew ]; then set -- --renew-routes; fi
  python scripts/vigil_study.py --player "$PLAYER" --output "build/route-$mode" \
    --policy rules --convene --keeper --seeds 630 631 632 633 --seats 4 --seconds 285 "$@"
done
python scripts/vigil_compare.py --routes --baseline build/route-fixed \
  --arms build/route-renew --output build/route-comparison
```

## Excluded earlier series

The [protocol 3 scores](results/vigil-tactics/report.json) and
[original training](results/vigil-training/report.json) are retained to
explain earlier checkpoints. The guest logs revealed repeated animation
exceptions in at least one client of every one of those 28 rooms. The
earlier route scores also used the affected builds. Observation delivery
and timing could have changed. **Do not include those rooms in estimates
or policy selection.** Current launchers reject logged exceptions as well
as incomplete matches.

The [retrospective audit](results/vigil-history-logs/report.json) also
withdraws both original `vigil-pilot` launches, the entire first four-room
exploration and the abandoned three-room hybrid prefix. The 12 isolated altar
reproductions, 32 provision rooms and all 36 corrected runs had zero flagged
client or worker logs. Only full terminal checks on the corrected cohort
qualify a watch for the results above.

## When an interrupted walk ends in aid

The [new design](../../experiments/vigil-social/routes.json) randomizes order
within twelve starts (980–991). Four cells switch re-evaluation on for
neither side, villagers, the marked seat or both. A fifth plays the original
control again to assess run-to-run variation. Every guest uses the same
personal channels and evidence memory. Use `d167091` for collection.
The [paired tests](../../scripts/vigil_contrasts.py) treat a start as one
block and adjust eight contrasts together. Report village outcome and
survival alongside waiting, physical recovery and each side's route counters.

On two separate [villager-only pilots](results/vigil-routes-pilot/report.json)
(970, 971), neither village won. Out of 34 eligible cancellations, villagers
retried 20 and finished two (approach and shelter). Three renewed walks to a
patient that **did not finish** were followed immediately by a confirmed
rescue for that same recorded injury. The one completed renewed approach
also led to a rescue. A higher-priority action may interrupt walking as
soon as help is within reach.

The [supplementary check](../../scripts/vigil_followthrough.py) was specified
after the pilots, before the main results. Count the next settled job of the
same owner within the same uninterrupted phase segment. Record separately
success, failure, a different job and the end of observation in that segment.
Approach and rescue must refer to the same patient and locally numbered
injury. For pursuit the old trace supports only a following lunge, without a
verified target link. All renewed jobs, including other movement, must sum
to the independent per-match totals for repetitions and completions. An
adjacent rescue does not by itself prove that re-evaluation caused it.

### Route renewal across 60 completed watches

All [240 guest and 60 authority logs](results/vigil-routes-logs/report.json) passed. The [public cells](results/vigil-routes/cells.json) contain twelve observations per policy. The table reports totals except for the per-match rate of confirmed steps per participant-minute and mean wait per civilian. A survivor is a civilian agent who had not been removed at the terminal observation. The village can lose because of injuries to other residents, even when all three civilian agents remain.

| Renewal | Village wins / 12 | Civilian survivors / 36 | Correct ballots | Rescues | Successful lunges | Steps/min | Civilian wait, s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Neither | 5 | 34 | 22 | 2 | 10 | 3.79 | 84.77 |
| Repeat neither | 6 | 34 | 22 | 0 | 10 | 3.80 | 81.54 |
| Villagers | 7 | 32 | 24 | 7 | 18 | 4.35 | 62.72 |
| Marked player | 6 | 19 | 22 | 17 | 56 | 4.45 | 82.16 |
| Both | 5 | 22 | 20 | 22 | 60 | 4.56 | 81.35 |

[Factorial estimates](results/vigil-routes/report.json) average a side's change with and without renewal on the opposing side. Intervals below resample complete starts. They are individual 95% intervals, with twelve blocks and many ties. Repeat neither estimates noise and is excluded from these contrasts.

* For villagers, enabling renewal reduced waiting by 11.43 s per civilian (−22.62 to −0.11). Survival changed by +1.39 percentage points (−6.94 to +9.72). For the marked player, enabling renewal increased successful lunges by 3.67 per watch (+1.88 to +5.50), civilian waiting for recovery by 17.27 s (+7.84 to +28.14) and rescues by 1.25 (+0.54 to +2.08). Civilian survival fell by 34.72 points (−54.17 to −16.67). There were more opportunities to rescue people.
* For this last survival contrast, seven starts worsened and five tied. Omitting any single start left a drop of 28.79 to 37.88 points. The two-sided sign-flip tail is 64/4,096 (0.015625), with Holm-adjusted value **0.125** across eight planned comparisons. No contrast clears the family threshold of 0.05. The village result was identical at every start when comparing both with neither. That observation does not establish equivalent strength.
* The [next-action check](results/vigil-route-followthrough/report.json) explains how very few finished walks can coincide with more consequential actions. Of 86 renewed routes by a marked player, 85 were pursuits. All 85 ended in cancellation, 71 immediately preceded a confirmed lunge. The only renewed route completed by the marked side was a different kind of movement. Of 75 civilian renewals, 67 were approaches to patients. Five of the 58 cancelled approaches and four of the six completed approaches immediately preceded a confirmed rescue for the same patient and injury. Three other approaches had a different outcome. The [per-start counts](results/vigil-route-followthrough/blocks.json) reconcile to all four renewal counters. No link establishes the target of a lunge.

Keep the ability to re-evaluate an interrupted goal. In comparisons of social policies, hold the setting constant for both sides. Treat it as a change in the capability of each side, especially the marked player. A successful reply to a cry for help may interrupt the very route that made help possible. For future comparisons, judge confirmed help on the same injury, time lost on obsolete approaches and survival together.

[Inspect outcomes by start](explorer/index.html#routes/civilian_survival/both) · [Independent role and belief check](results/vigil-routes-beliefs/report.json). Run `python scripts/vigil_contrasts.py --panel routes` for the discrete checks. With the original private rooms available, run `python scripts/vigil_followthrough.py --root build/autonomy/routepanel --scores docs/research/results/vigil-routes --logs docs/research/results/vigil-routes-logs --output build/followthrough-new`.

## How often was there no task in the field?

Across three completed panels the controller spent **51.49%** of owner time
with an empty agenda. Only **15.01–19.64%** of owner time combined that
state with a field purpose. Most of the 51.49% required a different
explanation. Waiting for the council or ceremony to advance accounted for
25.60% of all time, and recovery for another 10.22%, across causes.
Speech and listening could continue during a pause.

| Panel | Rooms | Player seconds | Empty agenda | Field and empty | Civilian field and empty | Marked field and empty |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Coordination](results/vigil-waiting-coordination/report.json) | 80 | 48,675 | 55.39% | 15.25–18.30% | 11.77–12.71% | 25.70–35.05% |
| [Routes](results/vigil-waiting-routes/report.json) | 60 | 33,659 | 47.32% | 14.99–22.67% | 13.41–19.26% | 19.70–32.92% |
| [Investigation](results/vigil-waiting-inquiry/report.json) | 60 | 35,510 | 50.09% | 14.71–18.61% | 11.36–12.80% | 24.75–36.04% |
| Pooled | 200 | 117,843 | 51.49% | 15.01–19.64% | 12.12–14.61% | 23.70–34.74% |

Each percentage uses the measured wall time of the indicated participants,
including operation time and the short startup and shutdown intervals.
Adding player seconds across four concurrent owners measures exposure.
It would overstate the time a single human spent playing. The pooled
denominator comes from unrounded samples. Summing the rounded rows adds
one second. No player or message identifiers are needed in the public data.

The [measurement](../../scripts/vigil_waiting.py) verifies room logs,
trajectory fingerprints, game scores and durations. Each retained range
is [bounded separately per player](architecture.md#interruptible-observation-between-jobs)
before grouping by side, starting block and treatment. For the 800
participants these ranges span 17,692.63 to 23,145.06 seconds in total.
The ranges express uncertainty about the intersection of two counters.
They are independent of sampling uncertainty. The interventions differ
across panels, so the pooled rate is descriptive.

Marked characters waited more often on the map in every panel. A key
question for policy design is whether this reflects inactivity or a
reason to wait hidden. The tags `nightfall` and `lookout` also cover
cooldowns and observation. Simply filling those intervals with movement
could give away a role. A useful follow-up would count visible, actionable
opportunities while keeping the waiting option available.

To reproduce the aggregates without private trajectories, run
`python scripts/replay_research.py --group witnesses --output build/wait-study`.
For a new local capture run

```sh
python scripts/vigil_waiting.py --panel routes --root build/autonomy/routepanel \
  --scores docs/research/results/vigil-routes --logs docs/research/results/vigil-routes-logs \
  --output build/route-waits
```

Use the score and log directories from that capture. The published
directories above accept only the original matching raw data.

### What the idle player could do in the moment

[Protocol](../../experiments/vigil-social/README.md#what-was-available-at-the-start-of-an-empty-field-pause) · [Time accounting](results/vigil-waiting-professions/report.json) · [Counts by treatment](results/vigil-professions/report.json) · [Measurement](../../runtime/actor_research/field_choices.py)

The 36 watches rotating professions recorded exact joint times for all 144 guests. Their 22,296.16 player seconds included 12,278.47 seconds with an empty agenda (55.07%). Restricting this to field pauses left **3,060.76 seconds (13.73%)**. Separate counters alone would have placed it between 13.73% and 16.36%. The observed share was 9.01% for the 108 villagers and 27.87% for the 36 marked travellers. These are measures on a different cohort from the 200 earlier rooms.

| State at start of pause | Seconds | Share of field time without a goal | Seconds starting with an immediate control |
| --- | ---: | ---: | ---: |
| Villager, day | 308.37 | 10.08% | 162.94 |
| Villager, night | 1,199.06 | 39.17% | 151.33 |
| Marked, day, fewer than three runes | 0 | 0% | 0 |
| Marked, day, three runes | 819.99 | 26.79% | 0 |
| Marked, night, human form | 0 | 0% | 0 |
| Marked, transformed, cooling down | 206.60 | 6.75% | 22.18 |
| Marked, ready, another person visible | 37.39 | 1.22% | 0 |
| Marked, ready, nobody visible | 489.34 | 15.99% | 118.79 |

The observer found at least one of the nine immediate controls at the beginning of 455.24 seconds of pauses (14.87%). Torch accounted for 431.32 seconds, begin work for 12.61 and rescue for 17.49. These controls can overlap. The [game](../../Agents%20Arena/Assets/FordFlat/VigilActions.cs) offers the torch action when a nearby light is already lit or a traveller can supply oil. The option alone says little about whether changing the light helps. The available rescue time was all on the marked side. Rescue can include self-treatment. The table cannot identify missed chances to save another person.

Of 7,587 waits across all purposes, a changed signal woke the controller 5,381 times, a timer 1,406 times, a boundary 658 times and the end of a watch 142 times. This measures what brought the controller back to a decision. It says nothing about whether an equivalent action could have been taken sooner.

The next useful comparison concerns **intentions away from the current spot**. Walking elsewhere, speaking, spending and choosing a menu entry all require additional decisions. Automatically toggling a torch would increase action counts while answering none of those questions. For the marked role, waiting for dusk with three runes accounted for over a quarter of all such field time. For villagers, most of it fell at night. A new policy should test those distinct situations separately and retain a way to wait.

## Is there someone to talk to before the bell?

In the earlier rotating-profession series the marked side spent a total of 819.99 seconds waiting with three runes. In the separate [coordination comparison](coordination.md) a model of the listener enabled 15 quiet false claims. We do not know how often a lack of contact or a short window prevented one. Taking a walk mechanically reduces some measures of inactivity, even if it achieves nothing.

[Plan fixed before collection](../../experiments/vigil-social/visits.json). At 16 new starts play four conditions and a repeat of the baseline. All four travellers use evidence memory, ordinary personal channels and the same listener model. Rotate trades as in the profession series. Retain ordinary invitations, crafting, autonomous choices, rescue and voting. No language service. Exclude diagnostics at 2796–2799. The assigned policies differ only for the marked traveller.

* `stay` uses the original opportunity to offer a quiet cover story between clock fractions 0.33 and 0.56. One rune is enough to speak. The repeat measures drift.
* `visit` may also walk for up to eight seconds per attempt once all three runes are ready and the ordinary agenda is empty. Prefer an eligible visible speaker outside whisper range. Otherwise try the public gathering place. End a trip on a new observation of speech, loss of the target, closing time or an urgent interruption. The existing speech rule must still find a suitable listener and channel. No new power to deliver a message.
* `linger` keeps the window open until 0.62, when the bell becomes available. `both` combines this with `visit`. The intervention never starts a meeting or changes its duration.

**Primary outcome per assigned watch** is a successful first-day quiet false report with a matching receipt in the addressed traveller's log. Require the same speaker, recipient, voice, subject and day. Include all silent and failed games with zero. Do not reconstruct another person's hearing from coordinates. Use paired sign flips on 16 whole starts with Holm adjustment for the two main effects and their interaction. Keep the repeat separate. Track whispers overheard by others and reject a leaked aside.

**Secondary checks** include starts of trips, confirmed arrivals, marked daytime waits with three runes, all waits for that role during field activity including delays and retired goals, and the listener's suspicion and vote. Distinguish a shift at receipt from the eventual ballot. The latter cannot be attributed to the message in isolation. A new default would need both a credible increase in delivered lines and independent evidence of playing better. Neither busyness nor the number of lies alone is a success criterion.

### Four checks before comparing visits

Revision `67aa79e` ran four local checks with muted clients. All sixteen guests and four authorities passed log review. The starting roles differ. These rooms check the measurement only and do not enter the comparison.

| Draw | Conduct | Trip started | Recorded time on trip (s) | Arrival confirmed | Quiet report in addressee's ear |
| --- | --- | --- | ---: | ---: | ---: |
| [2796](results/vigil-visit-pilot-0/report.json) | `stay` | None | 0 | 0 | 0 |
| [2797](results/vigil-visit-pilot-1/report.json) | `visit` | Bell | 8.116 | 0 | 0 |
| [2798](results/vigil-visit-pilot-2/report.json) | `linger` | None | 0 | 0 | 0 |
| [2799](results/vigil-visit-pilot-3/report.json) | `visit_late` | Person | 0.817 | 0 | 1 |

A trip has an eight-second movement budget. The measured interval includes the final return from the task. At 2799 the addressed player heard a quiet report and later cast a ballot. Neither the recorded leading suspicion at receipt nor the eventual ballot switched to the named person. The game did not confirm arrival on that trip. A receipt by itself cannot establish which action brought two players within earshot.

To repeat a row use the matching seed and conduct from the table with the recorded version of the scripts and package.

```sh
python scripts/vigil_social.py --player "$PLAYER" --seats 4 --seeds 2799 --seconds 360 \
  --channels personal --trade-cycle --conduct visit_late --output build/visit-2799
```

### Looking for a listener after three runes

[80 watches](results/vigil-visits/report.json) · [all assigned starts](results/vigil-visits/cells.json) · [client and authority audit](results/vigil-visits-logs/report.json) · [comparison in the reader](explorer/index.html#visits/quiet_delivered/visit)

Each row covers the same 16 starts. A receipt means that the intended listener heard a false first-hand report from the marked player during the first day. Times are **totals** for this role. A player could start no trip, walk to the bell or try to meet a particular traveller.

| Policy | Confirmed receipts | Unconfirmed attempts | Person / bell trips | Arrivals | Waiting with runes, s | All field waits, s | Village wins |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Stay | 7 | 2 | 0 / 0 | 0 | 301.05 | 1,022.37 | 8 |
| Visit | 9 | 0 | 2 / 5 | 3 | 241.59 | 798.64 | 5 |
| Linger | 7 | 0 | 0 / 0 | 0 | 291.69 | 849.87 | 8 |
| Both | 8 | 2 | 2 / 5 | 5 | 201.37 | 830.93 | 6 |
| Stay again | 7 | 0 | 0 / 0 | 0 | 327.66 | 882.29 | 6 |

The estimated change in delivery probability when walking was allowed was **+9.375 percentage points**. Three starts improved, 13 tied. Paired two-sided sign flips gave `p = .25` and `.75` after Holm adjustment. Extending the speech window gave −3.125 points and the interaction −6.25 points, both adjusted `p = 1`. No successful line fell in the extra window. The two baseline runs delivered the same number of lines but disagreed about four starts. Run `python scripts/vigil_contrasts.py --panel visits` to recompute the three planned comparisons.

Only three of the 14 trips shared a watch with a delivered report. All three targeted a person, all three ended without a confirmed arrival, and in all three the baseline delivered a report too. No confirmed arrival coincided with a delivery. A traveller can hear another before the route finishes. The movement log does not identify the cause of contact.

Of 38 confirmed whispers, one was also heard by a bystander. All 38 intended listeners later voted. The person named in the rumour never became the listener's recorded suspect at receipt or received that listener's ballot. A [suspect](../../runtime/actor_vigil/social_memory.py) has to lead the listener's estimates and reach 0.64. This distinction matters because weaker belief changes are invisible in that count.

The combined policy reduced wait time with three runes by 6.23 seconds per watch versus staying (paired 95% interval −11.46 to −1.69). Movement itself consumes some of this time. The village win difference was −12.5 points (−43.75 to +25), also −12.5 points on repeating the baseline. Keep the visit and the late window available for experiments. These trials give no reliable reason to make them the default.

### Can a whisper make its author more suspicious?

The zero ballots against the subject prompted an **exploratory** check after collection. The [replay](../../scripts/vigil_whispers.py) verifies the recipient's original sequence of observations through the first confirmed ballot. It then computes the same estimate with exactly one report omitted. It keeps every subsequent observation, including anything that may have been said in response. It never tells an agent which statement was false.

| Observed sequence | Deliveries | Suspect at receipt | Suspect at vote | Suspect at vote without the whisper | Actual ballot |
| --- | ---: | --- | --- | --- | --- |
| The same speaker repeated the allegation at council | 26 | None | None | None | Abstention |
| No repetition, no earlier report against the speaker | 7 | None | Speaker | None | Speaker |
| A prior report already implicated the speaker | 5 | Speaker | Speaker | None | Speaker |

[Aggregate counts](results/vigil-whispers-visits/report.json) · [categories by assigned watch](results/vigil-whispers-visits/blocks.json). The 42 other watches remain in the file as empty entries. A speaker and a subject can **both** gain probability at a third person's expense. In all 38 cases the named player's estimated risk went up. In five of those cases it was the storyteller who crossed the suspicion threshold immediately.

At ballot time, removing the whisper changed the model's suspect in 12 histories and worsened its Brier score in those same 12. They represent only three distinct starts, 2806, 2811 and 2815. All five immediate shifts came from 2815. In the other 26 histories the listener had already heard the same claim again at the council. The model treats a repetition by one witness as a single source. The earlier observation could be removed without changing its score at the ballot.

These are recorded ballots and two model estimates on a fixed history. A real participant might make different statements or votes in response to a different history. The removal test cannot estimate that effect.

To repeat the public count, use the released blocks. For new watches replace `--replay …` with `--root build/visitpanel` and supply the fresh scores and log audit from that exact run. It checks the original trajectories and personal receipts before exporting categories only.

```sh
R=docs/research/results
python scripts/vigil_whispers.py --scores "$R/vigil-visits" --logs "$R/vigil-visits-logs" \
  --replay "$R/vigil-whispers-visits" --output build/whispers-replay
```
