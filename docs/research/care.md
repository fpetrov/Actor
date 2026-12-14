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

## Do spare bandages reach a traveller who needs one?

This is an exploratory check of existing scored games. For each public call (`request` or `summon`) successfully issued by a villager, look for a **different** villager with a successful `reserve` action during the daytime of the same watch day. The [policy](../../runtime/actor_vigil/keeper.py) uses that action to buy one further bandage when already carrying one. A call is eligible only when the speaker sees a wounded person and has no kit. A wounded traveller calling for themselves is counted separately in the game and excluded here. The evaluator can inspect team membership after the match. The player cannot.

| Original series | Civilian players with reserve purchase | Night calls | Of those, after another's purchase | Rooms with a call | Of those, after another's purchase |
| --- | ---: | ---: | ---: | ---: | ---: |
| Channels | 242/324 | 53 | 49 | 35/108 | 35 |
| Agents | 294/384 | 64 | 55 | 40/128 | 37 |

[Recount](../../scripts/vigil_stock.py) using private folders matching the published scores and native checks. The two panels include different restrictions on speech. This is a count of co-occurrences. We do not know if a spare remained, the buyer was still present, or the two were within reach. No one could conclude from this table that an immediate exchange was possible or would have saved a traveller.

```sh
python scripts/vigil_stock.py --panel channels --root build/channel-rooms
python scripts/vigil_stock.py --panel agents --root build/agent-rooms
```

Test a voluntary alternative in play. A traveller short of supplies can ask someone close by, and that person can agree to set down a spare. Reuse ordinary physical drop and pickup. Neither hearing the request nor finding a bandage on the ground establishes who received it. Require two recent, addressed messages, no competing pickup, spare stock, a fresh view and separate inventory readbacks. Actionable injuries and imminent danger take priority. A bystander can still race to collect a loose item. Measure each stage before attempting a larger study.

### How to check actual contact

[Observer and scoring](../../runtime/actor_research/stock.py) · [Hand-off exercise](../../scripts/vigil_handoff.py) · [Player guide](../vigil-agents.md#как-передать-запасную-повязку)

Use `--stock` only for a cohort where every arm enables the same observation. Each seat creates its own private diary at fresh views. Keep only revision, day, shortfall or surplus, and visible addressable neighbours in two distance bands. Nothing goes back to the controller. A missing revision in one diary prevents a pair at that revision. In [FordVillageOnline](../../Agents%20Arena/Assets/FordFlat/FordVillageOnline.cs), the authority increments `netSerial` once per batch and [encodes](../../Agents%20Arena/Assets/FordFlat/FordOnlineState.cs) the same number for every recipient of that batch. Urgent updates can reach one guest only. Never join by earshot counter, client clock or nearest time.

* `stock_pairs` counts distinct ordered pairs per game day with a shared eligible revision. One has at least two bandages and can drop. The other has none, has pocket space and cannot readily buy. The latter means night, or fewer than three coins from .36 on the daylight clock. Exclude an unsafe, incomplete or occupied view, observed wounds and urgent calls. Exclude the last part of the day from .56 to nightfall so the bell stays a priority.
* `talk_pairs` requires both to be addressable by ordinary local speech at a shared revision. `close_pairs` further requires both estimates of distance to be at most 38 pixels and no competing loose item nearby. Neither implies willingness or time to finish. Sampling can miss short encounters. Counts from different arms describe outcomes of those arms.
* `spare_calls` and `lay_replies` count actual successful sends. `matched_exchanges` requires a verified one-unit debit and a later verified one-unit receipt, both between the same participants that day. Each action must refer to the appropriate directed messages in that player's local history. There are no transferable item serial numbers. These checks cannot rule out another identical drop between observations. `subsequent_help` means the recipient completed a rescue later that day. It cannot identify which bandage was used or establish causality.

First run three controlled encounters at 705. A third shopper supplies a second bandage using ordinary purchases, drop and pickup. The two participants then have to decide what to say and do from their own views. In the final exercise a bystander intervenes before the requester can take the item. Reject a successful receipt assigned to the wrong person. Run a free pilot on 1600–1603 with the personal channel. Use contact and progress through these stages to decide whether a new full-watch intervention is warranted.

```sh
python scripts/vigil_handoff.py --player "$PLAYER" --output build/exchange-test
python scripts/vigil_social.py --player "$PLAYER" --channels personal --seats 4 --seconds 285 \
  --conduct sharing --stock --seeds 1600 1601 1602 1603 --output build/spare-pilot
```

### Delivery and interception

[Three four-guest exercises on start 705](results/vigil-handoff/report.json) began with empty bags. The fixture purchased two bandages, consolidated them and staged contact. The two decision-makers selected their own speech and jobs from separate observations. In all three cases one requested a bandage, one agreed, the donor laid down one and kept one. In both ordinary deliveries the intended recipient picked it up. A directed aside produced zero receipts for the two bystanders, whereas whisper produced four (two lines each). In the third room a scripted bystander won the race and the recipient received nothing. The advisor did not credit the transfer to the intended recipient.

This establishes a possible exchange, with control over the audience but no reservation on the ground. The fixture's forced purchases and gathering cannot establish its frequency or utility.

### Four unscripted watches

The [pilot aggregate](results/vigil-spare-pilot/report.json) on `e5972e4` covers 16 guests on starts 1600–1603. There were two eligible pairs on the same day, both within ordinary speech and both close. The same traveller lacked a kit in both pairs. One request and one reply led to one debit and one verified receipt. The controllers spent 1.41 seconds in exchange waits in total. Nobody who received a gift confirmed a subsequent rescue. There were nine rescues in the four watches, five for guests and four for ordinary residents. The village won one game.

In the local pilot records, both lines at 1601 were asides. The giver had two before the drop and one after. The other participant started with zero and ended the exchange with one. The two bystanders received neither line. Neither side of the exchange could read the other inventory. The pilot's older aggregate does not retain recipient-level counts. The follow-up scorer at `0cdeed1` counts directed, private, overheard and monster receipts separately. An extended rendezvous range would not have exposed another eligible pair in these four samples. Keep the current contact rule for the registered comparison below.


## When an injured person is visible

[Observer](../../runtime/actor_research/reach.py) · [Full-watch profiler](../../scripts/vigil_motion.py)

A successful approach does not establish that the traveller treated the intended person. Record a second, independent description inside each villager's client. Each fresh revision at night contributes up to 0.5 s until the next observation. Report any excluded gap. Time with a patient in sight belongs to one of five states, in this order.

1. The observer is themselves injured, immobilised or otherwise occupied by the game.
2. The observer can move but has no bandage.
3. The game offers direct help. Several people can be in sight. This flag does not identify one of them.
4. The observer can move, has a bandage and sees an active threat within about 130 pixels.
5. The remaining time with a bandage and a patient in sight. A clear path is not guaranteed.

A second measure follows each individual seen hurt by this observer that night. They may come within 29 pixels while the observer has a kit and is free to act. This measures proximity only. Once the observer sees them healthy again, a later wound starts a new episode. Disappearance never establishes recovery or death. A return while still hurt stays in the same episode. The authority may have processed several injuries outside the field of view. Episodes from different observers can concern the same person. Split guest and ordinary resident observations only in the evaluator after all players finish.

For cancelled approaches report the situation on return, in priority order. The night or watch may have ended, the helper may be unable to act or out of supplies, the selected patient or incident may have changed, help may now be near, or there may be a retreat available. All other cancellations are reported separately. These labels describe the last snapshot. They are not causes of cancellation.

The pilots use starts 1797 and 1798 with informal accusations on both sides. Profile ordinary formal speech at four seats on 1830–1833 and at eight seats on 1834–1835. Room sizes have different starts. This is a check for bottlenecks and command accounting, with no treatment contrast or selection on the winner.


### Time with a visible patient in six watches

[Four guests, 1830–1833](results/vigil-motion-regular/report.json) · [Eight guests, 1834–1835](results/vigil-motion-eight/report.json) · [Commands and reproduction](architecture.md#who-replaced-a-navigation-command-in-ordinary-play)

In the four-seat runs, helpers were often unable to act themselves. Of 535.65 civilian observer-seconds with a patient visible, 365.15 s (68.2%) were spent injured, immobilised or busy. Seeing someone in need rarely coincided with an immediate treatment action. In 401.08 s more than one patient was visible. The observer ignores flying characters and the anonymous form. Times overlap between observers. The 0.5 s cap excluded no recorded night time.

| Seconds across observers | Four guests | Eight guests |
|---|---:|---:|
| At night, still in play | 696.31 | 541.55 |
| At least one patient visible | 535.65 | 100.46 |
| Unable to intervene | 365.15 | 28.16 |
| Able, no bandage | 42.77 | 19.86 |
| Immediate treatment offered | 2.79 | 5.09 |
| Threat close by | 42.76 | 4.25 |
| Remaining time with a kit | 82.17 | 43.10 |

The last five rows partition time with a patient visible before rounding. Two councils ended their watches before any active night samples (1833 and 1834). **All the eight-seat night observations came from one game.** The room sizes also used different starts, so the difference between columns cannot establish a benefit from additional teammates.

* Four guests. In 30 sightings of injured guests and 14 of ordinary residents, observers with supplies came within range in eight and two episodes respectively. There were 25 approaches and 18 cancellations. Upon return the helper had a refuge available ten times, the target or injury had changed four times, the helper was unable to act three times, and direct contact was possible once. Nine of the ten refuge observations came from 1831. All ten treatment attempts succeeded.
* Eight guests. Of 78 observed episodes involving another guest, the observer had a kit and could act in 57, and came within range in 32. None concerned an ordinary resident. Five of nine approaches were cancelled. The patient or incident had changed four times and contact was possible once. Thirteen of 20 treatment attempts succeeded. None of these counts identifies a unique beneficiary across observers.

These results support checking the helper’s own state and whether the patient still needs help before counting missed opportunities. They do not measure the reason a particular helper stopped.

## A private request or a public hint

[Registered comparison](../../experiments/vigil-social/sharing.json) on 12 fresh starts, four watches per start, shuffled within setup. Cross autonomous exchange off and on with access to aside off and on. Whisper, ordinary speech, calls and the council stay available. The two variants without exchange retain normal purchase, use, drop and pickup capabilities. No purchase, meeting or supply shortage is staged. Every arm has the same stock observer.

* Primary outcome is the number of confirmed rescues per game across all controlled civilians. Use the average of the within-channel effects of enabling sharing. A person with a second bandage may need it themselves. Do not count a hand-off as a rescue.
* Record requests, replies, matched transfers, later rescues by recipients, total time spent waiting and win and survival rates. Report the difference of sharing effects across channel sets. Study the number of bystander and monster receipts of the two exchange intents in the sharing arms. One line can reach several listeners. Include receipts even when the sender did not see its echo in time to confirm the send. Treat any bystander receipt of an aside as an error.
* Keep every game in the denominator. Contact and remaining supplies are outcomes, not random assignments. An earlier conversation can change a route, a purchase, or the council result. Addressability checks may also exclude someone during voice cooldown. No one can identify the effect on would-be donors from a subset selected for completed trades. Report paired intervals over starts, with no deployment decision from a small number of trades. Starts 1600–1603 and the scripted transfers at 705 are excluded.


### Two different dawns under the same council result

[Two four-person watches](results/vigil-motion-pilot/report.json). Both councils retained everyone. Each time a single civilian correctly named the monster and the two ordinary residents abstained. In both watches the village completed the work requirement. At 1797 the village won at dawn. At 1798 it lost with two controlled civilians eliminated. There were two confirmed night treatments in each.

| Civilian observer-seconds | 1797 | 1798 |
| --- | ---: | ---: |
| Observed night | 232.21 | 231.86 |
| At least one visible casualty | 39.57 | 124.93 |
| Helper unable to act | 0 | 26.75 |
| Mobile but no kit | 0 | 46.67 |
| Direct command available | 0.22 | 2.34 |
| Mobile with kit, close threat, no direct command | 9.12 | 5.54 |
| Other mobile time with kit, no direct command | 30.23 | 43.64 |

Across the two games 6 of 9 approaches were cancelled. Four came back in contact with the same patient and two with a refuge available. The six treatment decisions yielded four confirmations. At 1797 each of six resident sightings was followed by seeing the resident healthy again. Several observers can see the same resident. At 1798 four resident sightings and three guest sightings remained unresolved. The disappearance of a resident does not prove a death. The two watches motivate a check of why equipped helpers often spend time outside reach. They cannot tell us how the same villages would have fared with a different treatment policy.

## How long did helpers wait for a rescue outcome?

A [retrospective check](results/vigil-aid-waits/report.json) on the 108
channel and 128 policy games compared all 518 rescue attempts from controlled
villagers. These are separate from the pilots at 970–971. The time column
sums wall time inside the rescue job, which can include selection, a few
steps and the confirmation wait. Different helpers can act at the same time.

| Result | Jobs | Total seconds | Another confirmation within 0 / 2 / 4 / 8 / 12 / 24 revisions |
| --- | ---: | ---: | --- |
| Confirmed | 405 | 69.35 | 0 / 0 / 0 / 0 / 6 / 14 |
| Observation timeout | 81 | 142.86 | 8 / 17 / 19 / 22 / 24 / 28 |
| Other unsuccessful | 32 | 14.36 | 10 / 12 / 13 / 13 / 13 / 14 |

These windows compare **start** revisions in either direction. The original
calculation required another controlled villager, the same visible handle
and the same watch, day and phase. A temporary handle can represent an
unidentified appearance. The [target audit](#treatment-targets-in-the-first-980-watches)
therefore repeated the calculation after removing 21 such jobs from these
two series. Use this second table to reason about identifiable patients.

| Identified target | Jobs | Total seconds | Another confirmation within 0 / 2 / 4 / 8 / 12 / 24 revisions |
| --- | ---: | ---: | --- |
| Confirmed | 393 | 67.50 | 0 / 0 / 0 / 0 / 6 / 14 |
| Observation timeout | 75 | 133.49 | 8 / 17 / 19 / 22 / 24 / 27 |
| Other unsuccessful | 29 | 12.19 | 7 / 9 / 10 / 10 / 10 / 11 |

In 48 of 75 timeouts even the widest window found no other confirmed
treatment by an observed helper. The order of execution on the authority
can differ. The same patient can be hurt again. A timeout can also occur
while selecting a bandage, following a moving target or waiting for a
state change. Coordination alone may leave many of these waits unchanged.

Movement statistics can be equally misleading. The 565 jobs named
`return` went back towards the **last known** location of someone who
had left sight. None reached the intended point as a completed job. In 260
cases the next decision in the same phase was either to approach a patient
or provide aid. Regaining sight often makes the old destination obsolete.
No earlier return record identifies which patient prompted the return.

[Anonymous counts by room](results/vigil-aid-waits/blocks.json) have no
player or patient identifiers. The [collector](../../scripts/vigil_aid_waits.py)
re-checks both cohorts against the archived scores and audited native logs.
`verify_research.py` rebuilds the report from the counts, tests nesting of
the windows and reconciles confirmed rescues with every match.

```sh
python scripts/vigil_aid_waits.py --channels "$CHANNEL_ROOMS" --agents "$POLICY_ROOMS" \
  --output build/aid-waits
```

## Changing the plan when the patient changes

[Registered design](../../experiments/vigil-social/response.json) with 12
previously unused setups (2000–2011), four arms per setup. Separate pilots
1998 and 1999. All arms log approach and rescue duration, change of visible
incident and change of bandage count. No observer asks for extra snapshots.
There is no additional speech, item supply or speed adjustment.

* `standard` and `repeat` use equivalent controls. Agents can already
  abandon travel for a higher priority duty and use direct rescue at a fire.
* `monitor` names one patient when starting the rescue job. If the guest
  offers direct aid and the list of wounded people is complete and unambiguous,
  the agent can use the nearby action. This still resolves on the server.
  Otherwise aim a selected bandage at the chosen person. Recheck that person
  while walking, selecting and waiting for the effect. A recovery without a
  spent bandage cannot earn credit. Losing sight and a healing that cannot
  be confirmed are distinct errors. These outcomes do not authorize a retry
  of an ambiguous spend. A visible recovery and loss of one bandage remain
  observational evidence. They cannot establish the precise order of two
  concurrent treatments within a snapshot interval.
* `attentive` additionally binds the longer approach job to the current
  patient and the local injury number using the portable Director's live
  prerequisite. A different nearer patient, recovery, or loss of sight
  triggers reconsideration. A new plan can still select the old patient
  when they return to view. Treat a reversal due to temporary occlusion as
  a possible cost.

Primary contrast is `monitor` minus `standard` for total seconds in all
unconfirmed rescue jobs per game. Include timeouts, cancellations and
early errors. Report confirmed rescues, lost bandages without confirmation,
survival and village wins alongside it. Fewer attempts can lower waiting
time too. A second comparison, `attentive` minus `monitor`, measures
the additional change in total approach time and confirmed rescues. Use
paired intervals across all setups and include zero-treatment games.
Check duplicate-control drift. Do not enable either variant on timing
alone. The last sighting when an approach ends can change for unrelated
reasons. Time spent in those approaches is not time spent knowingly
walking to an obsolete target.

The installed `vigil-company` can use the same `attentive` profile. Its
ObjectiveRunner does not run Director's prerequisite check during a skill.
Instead `vigil.navigate` 1.2.0 accepts `follow_wound` for a visible person
and checks the same ordered patient list on each snapshot. The command
stops with `destination_changed` on recovery, flight, occlusion or another
patient taking precedence. The test runs the profile through BrainRegistry
and the real SkillScheduler. As with Director, no agent can see an intervening
recovery and new injury if neither is sampled. The prospective response
study uses the frozen Director code from `fe11b7c`.

## Do extra rescues reach different people?

Secondary description specified before collecting either the care or response panel. The primary contrasts and treatment assignments above stay fixed. A person can be hurt several times. Two travellers can see the same injury. Counting treatments, people and observations answers three different questions.

* Within a watch, count the distinct intended patients of confirmed treatment jobs across all controlled villagers. Split them into travellers and ordinary residents. The same person treated twice counts once here. The participants use a common public handle for each human figure. The check fails if an anonymous transformed handle appears as a patient. The client verifies a spent bandage and recovery, with a named target for the targeted skill. The nearby command can select a different victim if the situation changes while the request is in flight. Describe these as intended patients of confirmed jobs.
* Within one villager's history, count observed injury episodes. The first sight of an injured neighbour opens an episode. The next healthy sighting of that person closes it. Losing sight, returning to a wounded person or missing a movement update does not certify a new injury. Use the observer's own episode number to count episodes with an approach or direct intervention, episodes with an intervention and episodes with a confirmed treatment. Never join these numbers across observers.
* Report time the controlled villagers themselves spent wounded, and time with a patient in sight. The client credits the last observation for at most half a second. These are observed seconds under each strategy. A policy can change whom a villager meets and for how long. Reporting them alongside coverage describes the demand for treatment that each group could see. Neither time nor episode count is an independent treatment allocation.

Require every watch, including those with zero injuries or zero treatment attempts, and check the released counts against each scored room. Report the number of rooms with at least one confirmation, repeat treatments and the two coverage counts without selecting a policy from these diagnostics. Keep the two series separate.

### Instrument check and an additional count

The [coverage script](../../scripts/vigil_coverage.py) accepted both reserved rehearsals, 1198 and 1199. The six villager histories contain 23 observed episodes. In eleven the observer started either an approach or a treatment. Five direct interventions targeted four observer episodes. Two treatments were confirmed, one aimed at a traveller and one at a resident. Both happened in one room. The other room stays in the denominator.

During collection we added a check for **distinct targets of any effort** across the whole watch. Count a target once per room if a villager started an approach or direct intervention. Also count targets for whom more than one villager did so. Several attempts by one person contribute a single helper. The pilots had five targets, four of whom attracted several helpers. This cannot establish that the helpers addressed the same wound or arrived at the same time. The separate overlap measure uses a 24-revision window.

```sh
python scripts/vigil_coverage.py --panel care --root build/autonomy/carepanel \
  --scores docs/research/results/vigil-care --logs docs/research/results/vigil-care-logs \
  --output build/coverage-care
```

Use matching local score and log directories when collecting new rooms. To replay published tables, substitute `--replay docs/research/results/vigil-coverage-care` for `--root` and its path. The same protocol accepts `response` with the corresponding files. A replay requires the named panel and both matching parent archives.

### Unidentified forms in the coverage audit

The first application of the coverage check to the 72 scored watches stopped on one action in `1214-standard`. A villager picked an approach toward the visible wounded form (handle 10000) at revision 1065. It was cancelled 0.317 seconds later. This handle is a temporary appearance. A civilian identity cannot be recovered from it. None of the 86 direct interventions in this series targets an anonymous form. All 72 rooms passed the primary scorer and native log audit.

This is an amendment **after seeing the primary results**, before completing the coverage tables. Preserve all recorded approaches and the original private injury episode counts. Record approaches to an anonymous form and their observer-local episodes in separate columns. Never add such a handle to a set of distinct people or link it across observers. The counts of visible wounds can include anonymous observations that prompted no approach. A direct intervention with no named target still stops the analysis. Do not infer an identity from the role revealed at the end.

Apply the same rule to the independent response study before launch. A correction to the live planner will be evaluated separately. These two frozen studies retain the original policy.

## Results across 72 watches

[Paired scores](results/vigil-care/report.json) · [Every start](results/vigil-care/cells.json) · [Patient counts](results/vigil-coverage-care/report.json) · [Native audit](results/vigil-care-logs/report.json) · [Compare starts](explorer/index.html#care/successful_rescues/total)

Keep the nearest visible patient as the default. Minimum-distance matching reduced the count of potentially overlapping approaches from 30 to 16, but recorded nine treatments where the original controller recorded fifteen. Adding pledges returned to fifteen. Only one explicit offer was confirmed in that arm. The observed difference cannot be attributed to that one line.

The frozen code at `9e47f4f` ran four controlled seats per room, before the extension of council time. One guest failed to join `1211-greedy` at launch. The unsealed attempt was retained separately and the same cell restarted from scratch. The scorer accepted exactly 72 terminal watches. All 288 client logs and 72 authority logs passed. No model service was used.

| Strategy | Confirmed / attempted | Treatments of travellers / residents | Different travellers / residents treated | Repeats | Rooms with any treatment / 12 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Standard | 15 / 18 | 7 / 8 | 4 / 6 | 5 | 5 |
| Repeat | 15 / 17 | 11 / 4 | 6 / 3 | 6 | 5 |
| Signal | 11 / 15 | 8 / 3 | 5 / 3 | 3 | 4 |
| Greedy | 4 / 6 | 0 / 4 | 0 / 4 | 0 | 3 |
| Total | 9 / 13 | 4 / 5 | 4 / 4 | 1 | 4 |
| Pledges | 15 / 17 | 12 / 3 | 5 / 3 | 7 | 4 |

Count each identified recipient once per watch. Of 69 confirmed treatments, 22 were for someone already helped in the same watch. These can be new injuries. Standard care reached ten different people, compared with eight with pledges. The repeat retained fifteen treatments but changed their split between travellers and residents. On seven of twelve starts, the controls disagreed on the treatment count.

### Which comparisons held up?

Each row subtracts the second condition from the first. The interval resamples starts in pairs. The additional two-sided sign-flip check enumerates all 4,096 assignments and adjusts the eight planned contrasts together using Holm's method. All eight adjusted values were 1.00. The repeat is a check on variability.

| Comparison | Extra treatments per watch | Descriptive 95% interval | Higher / same / lower | Raw p |
| --- | ---: | ---: | ---: | ---: |
| Repeat vs standard | 0.00 | −1.00 to 1.00 | 4 / 5 / 3 | 1.000 |
| Signal vs standard | −0.33 | −1.50 to 0.75 | 3 / 5 / 4 | .688 |
| Greedy vs standard | −0.92 | −1.75 to −0.16 | 1 / 6 / 5 | .125 |
| Total vs standard | −0.50 | −1.42 to 0.50 | 2 / 6 / 4 | .438 |
| Pledges vs standard | 0.00 | −1.25 to 1.17 | 3 / 6 / 3 | 1.000 |
| Greedy vs signal | −0.58 | −1.33 to 0.17 | 1 / 7 / 4 | .313 |
| Total vs signal | −0.17 | −0.67 to 0.33 | 1 / 8 / 3 | .750 |
| Total vs greedy | 0.42 | 0.00 to 1.00 | 3 / 9 / 0 | .250 |
| Pledges vs total | 0.50 | −0.33 to 1.33 | 4 / 6 / 2 | .406 |

The difference for greedy vs standard illustrates why the raw bootstrap interval alone is a weak basis for selection. Only six starts differed. Three of the four interventions that succeeded with greedy occurred on two starts, and none helped a player. Run `python scripts/vigil_contrasts.py --panel care` to repeat the paired check.

### Demand and coordination

| Strategy | Wounds seen / with effort | Civilian seconds / visible wound / own injury | Approaches / potential overlap | People targeted / several helpers | Redirected / successful action | Reclaimed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Standard | 97 / 38 | 5,177 / 1,126 / 755 | 43 / 30 | 16 / 9 | 0 / 0 | 0 |
| Repeat | 77 / 31 | 4,911 / 958 / 639 | 39 / 27 | 15 / 7 | 0 / 0 | 0 |
| Signal | 77 / 27 | 4,912 / 1,091 / 815 | 36 / 22 | 14 / 5 | 0 / 0 | 0 |
| Greedy | 79 / 19 | 4,912 / 1,111 / 1,017 | 27 / 13 | 11 / 6 | 1 / 1 | 3 |
| Total | 73 / 25 | 4,910 / 1,023 / 814 | 36 / 16 | 16 / 4 | 4 / 1 | 3 |
| Pledges | 105 / 33 | 5,175 / 1,323 / 1,077 | 38 / 18 | 16 / 7 | 1 / 0 | 2 |

The 216 civilian histories contain 508 observer-local episodes, 173 with an effort. One of the latter was the [anonymous approach](#unidentified-forms-in-the-coverage-audit). The remaining efforts targeted 88 distinct people across rooms. Of these, 38 attracted several helpers in a single watch. Redirection can succeed by reaching a location alone. A potential overlap can end in a handoff. Neither count measures waste directly.

| Strategy | Kit displays | Helper visible / heard, seconds | Backup seconds | Orders | Correct votes / abstentions | Surviving civilians / 36 | Village wins / 12 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Standard | 0 | 0 / 0 | 0 | 38 | 22 / 14 | 20 | 5 |
| Repeat | 0 | 0 / 0 | 0 | 38 | 24 / 12 | 21 | 6 |
| Signal | 12 | 0 / 0 | 0 | 35 | 24 / 12 | 18 | 6 |
| Greedy | 11 | 80.81 / 0 | 0.31 | 38 | 24 / 12 | 18 | 6 |
| Total | 14 | 155.27 / 0 | 2.85 | 38 | 24 / 12 | 20 | 6 |
| Pledges | 16 | 114.07 / 4.48 | 4.66 | 38 | 22 / 14 | 16 | 5 |

Helper time measures a policy considering the signal. The zero for Signal means that policy only displays the kit. All civilian agent votes against a person selected the marked participant. The only change to the winning side occurred at start 1220, where the two identical control policies also differed. The comparison gives no support for adopting a new default on village victories. The next test separates detection of a changed injury from allocation of another helper.

### Preventing anonymous aid assignments

The observation was real. An [online projection check](../../Agents%20Arena/Assets/FordFlat/FordOnlineProjectionVerification.cs) wounded a transformed character and inspected the other guest's view. It contained a wound on the temporary form, no addressable person at that location and no ordinary resident reference for the same subject.

The current adapter distinguishes **seeing a wound** from **being able to follow a patient**. The controller still considers the anonymous figure when checking if the untargeted rescue action could reach somebody else. Only an ordinary visible resident can enter the ranking, reserve a helper, interrupt a call for help as a patient or leave a persistent location in memory. A new `vigil.rescue` 1.2 job rejects a temporary handle before a trip or purchase. The game itself keeps its usual physical interactions.

The [five policies](../../runtime/tests/test_vigil_triage.py) previously selected the anonymous form when alone or first in a mixed group. All ten cases now pass, as do a memory check and the [command tests](../../runtime/tests/test_vigil_aid.py). The latter confirm an explicit recipient when a generic action might choose the wrong character. Play Mode passed 208 online checks and the adapter passed 1,018 tests. This tests the fix without revising a single historical match score. No new win-rate estimate is implied.

## Where an interrupted walk leads

An [exploratory audit](results/vigil-retreat/report.json) at `29c6c4a` traced every civilian approach to a visible patient after the first vote in the first 12 completed panels. The first pass omitted 78 walks by people without a later receipt. The released collector includes them. Controllers started 3,698 walks. Of 2,970 cancelled walks, 1,958 led immediately to a shelter job. Those walks used 4,363.49 actor-seconds across 732 rooms. The shelter job finished successfully 1,794 times. Cancellation can represent a necessary retreat.

The next approach or treatment after shelter concerned the same person in 1,103 cases, including 1,085 walks and 18 treatment attempts. In 536 cases the next patient was someone else. In 319 there was no such later job. These counts track decisions by one observer at a time. Multiple decisions can concern the same incident.

The [first decision on a later revision after suspicion changed](perspective.md#ночные-находки-в-первых-732-партиях) was an approach 50 times. Of the 47 cancelled ones, shelter followed 36 immediately. Seven went straight to successful treatment of the same patient. Including nonadjacent decisions gives six later confirmations for the same locally tracked wound among 17 visits with incident keys, and nine for the same person among 30 earlier visits without those keys. The two descriptions overlap. One cannot establish continuity of an injury from the person alone.

### The first public warning

1,323 civilian histories included at least one danger call by another participant after the vote. Count from the first such call received that night by the particular helper. Negative differences, no warning and all later starts go in the last row. The unit here is a recorded state revision. Delivery cadence can vary.

| Start revision minus warning revision | Walks | Cancelled and immediately followed by shelter | Share |
| --- | ---: | ---: | ---: |
| 0–35 | 681 | 643 | 94.4% |
| 36–71 | 371 | 234 | 63.1% |
| 72–107 | 320 | 155 | 48.4% |
| Other | 2,326 | 926 | 39.8% |

The alert could reflect a nearby threat that would also interrupt the walk. These associations cannot establish the value of waiting. The intervals and cohort are exploratory.

```sh
python scripts/vigil_retreat.py --replay docs/research/results/vigil-retreat --output build/check-retreat
```

To repeat from private trajectories pass `--panel NAME PRIVATE_ROOT` once per source panel listed in the [collector](../../scripts/vigil_retreat.py). The collector audits each set of native processes, binds each game's checksums and cross-checks the 50 later approaches against the owner-specific change-of-mind counts.

## Is an early warning worth waiting for?

[Prospective comparison](../../experiments/vigil-social/warnings.json) registered before any warning pilot. Use the current 60-second discussion, four independent controlled guests, all channels and the same ordinary rule policy. Separate engineering pilots 2596–2599. Run all four arms in shuffled order on each of 24 unused setups, 2600–2623.

* `notice` records the first danger call heard from another player during the night. `repeat` independently repeats that control.
* `heed` waits until three seconds after that call before considering a new approach to a visible patient outside immediate reach. `delayed` applies the same check from second six up to second nine. Use seconds from the message age and the agent's monotonic clock. These windows do not equate wall time to a revision count.
* Keep direct help, self-care, other activities, shelter and already running jobs available. A repeated warning never extends the interval. The caller can be mistaken or lying. Never query their private evidence. Both roles can speak and choose their own ballots. Only civilian routes to visible patients can change.

The primary outcome is the per-room count of cancelled night approaches immediately followed by shelter. Include zero-exposure and zero-approach watches. Compare `heed` with `notice` and `delayed`, using paired starts, two-sided exact sign-flips of the mean differences and Holm correction across the two contrasts. Report 95% paired intervals and duplicate-control drift. Secondary checks include confirmed rescues, unsuccessful attempts, controlled civilian survival, village wins, actual wait seconds, start counts, cancelled walk time and repeated approaches to the same person. A lower reversal count alone cannot justify adopting a new default. A policy that simply avoids helping could also lower that count.

### Checking the listener's timer

The [timer](../../runtime/actor_vigil/warnings.py) stores the first incoming danger call from a different participant heard at night. A whisper, remark at the fire, nearby sight, self-echo or request for help cannot start it. The agent can choose a shelter, help directly or carry on with independent work. Only the start of a new approach beyond 23 pixels is withheld. A new observation can bring the patient into reach before the timer expires. A cached observation can also outlive the timer. The check runs on the agent's clock in both cases.

[Runtime checks](../../runtime/tests/test_vigil_warnings.py) caught a priority inversion in the first implementation. A walk normally has priority 88. Simply skipping it exposed a lower-level treatment interrupt at 90. That could have stopped a walk already under way. The corrected scheduling signal suppresses this interrupt during the interval, while direct care and shelter keep their higher priorities.

The [post-match reader](../../runtime/actor_research/alerts.py) checks the first receipt separately for each listener. `alert_heard` counts civilians receiving a call. `alert_exposed` counts those who had a visible patient, supplies and the ability to move during the assigned window outside immediate reach. A traveller can be busy with a different job then. `alert_wait_s` counts actual scheduler rest attributed to the warning. `night_turns` counts a cancelled approach immediately followed by a shelter job in the same night, regardless of whether that job completed. `turn_s` sums the durations of those cancelled approaches. `turned_back` counts the subset for which the next care decision after shelter was a new walk towards the same person.

```sh
python scripts/vigil_strategy.py --mode rules --conduct heed --output build/heed.json
python scripts/play_vigil.py --model build/heed.json --seats 4 --name Иней --mute
```

Use `notice` to observe without waiting, or `delayed` to start the check at six seconds. The ordinary `standard` policy is unchanged.

### Warning pilots before the paired watches

These four complete watches on `4e3a608` checked registration, exposure and actual rest separately. Each had four participants, personal channels and one council. All four authorities and 16 guest logs passed. The starts differ, so differences between rows do not estimate the effect of a pause.

| Start | Policy | Heard / within the restriction | Warning rest, s | Approaches / cancelled / next job shelter | Later went back to the same person | Treatments |
|---|---|---:|---:|---:|---:|---:|
| [2596](results/vigil-warning-pilot-0/report.json) | Observe | 3 / 0 | 0 | 19 / 14 / 11 | 2 | 3 |
| [2597](results/vigil-warning-pilot-1/report.json) | Observe | 3 / 0 | 0 | 7 / 4 / 0 | 0 | 4 |
| [2598](results/vigil-warning-pilot-2/report.json) | Immediate | 2 / 2 | 1.413 | 7 / 6 / 4 | 4 | 1 |
| [2599](results/vigil-warning-pilot-3/report.json) | At six seconds | 3 / 2 | 0 | 3 / 3 / 1 | 1 | 0 |

An eligible observation need not cause idleness. In 2598 two listeners met the conditions 1.682 and 1.718 seconds after the call. Only the first registered a warning wait. The other was already surveying. In both records the next approach ended with a turn to shelter. In 2599 two listeners met the conditions with a delay and neither registered warning rest. The first two controls had zero eligible observations by construction, since they impose no restriction.

```sh
python scripts/vigil_social.py --player "$PLAYER" --seeds 2596 --seats 4 --seconds 360 \
    --channels personal --aid-window --conduct notice --output build/warning-2596
```

To repeat the other cases, change the output directory, seed and conduct according to the table. Use `notice`, `heed` and `delayed` for observation, immediate response and the six-second delay respectively.

### Should a listener stop at the first warning?

**Keep the normal response as the default.** Immediately restricting approaches reduced the observed number of reversals by 12 across 24 starts. The two unmodified control runs differed by 14. Both the immediate and the delayed response had fewer confirmed treatments than the first control. There is no reliable evidence of a benefit from the specific time window.

[Measured starts](results/vigil-warnings/cells.json) · [Totals](results/vigil-warnings/report.json) · [Primary comparisons](results/vigil-cutoff-warnings/report.json) · [Log audit](results/vigil-warnings-logs/report.json)

| Per 24 watches | Civilian listeners / eligible / waited | Wait, s | Approaches / cancelled | Next job shelter / completed shelter | Time on those cancelled walks, s | Returned to same patient |
|---|---:|---:|---:|---:|---:|---:|
| Notice | 54 / 0 / 0 | 0 | 129 / 102 | 63 / 60 | 113.51 | 35 |
| Notice again | 55 / 0 / 0 | 0 | 144 / 114 | 77 / 69 | 160.42 | 43 |
| Immediately | 52 / 33 / 14 | 23.78 | 127 / 88 | 51 / 46 | 91.32 | 27 |
| After six seconds | 51 / 35 / 12 | 10.79 | 111 / 86 | 48 / 45 | 126.60 | 20 |

A reversal means that the next recorded job after cancelling a night approach was to seek shelter. We retained watches with no such jobs. The time column includes only the cancelled approach preceding shelter. A later walk back to the same person may address another injury. The number of listeners who actually waited comes from their private rest accounts.

* Immediate minus notice was **−0.50 reversals per watch**. The paired 95% bootstrap interval was [−1.58, +0.38]. Eight starts had fewer, ten tied and six had more reversals. The two-sided sign-flip test gave `p` = .414 and Holm-adjusted `p` = .828.
* Immediate minus delayed was **+0.125**, interval [−0.79, +1.04], eight starts in each of the three directions, adjusted `p` = .864.
* Repeating the control gave +0.583, interval [−0.08, +1.29]. Both controls heard calls in 20 of 24 watches. Actual warning rest occurred in nine immediate and eleven delayed watches. Eligibility in the two controls is zero by design.

| Per 24 watches | Confirmed aid / unsuccessful attempts | Surviving controlled civilians / 72 | Village wins / 24 |
|---|---:|---:|---:|
| Notice | 46 / 10 | 30 | 8 |
| Notice again | 36 / 11 | 36 | 8 |
| Immediately | 39 / 13 | 36 | 8 |
| After six seconds | 38 / 6 | 28 | 7 |

An immediate hold differed from notice by −0.29 confirmed treatments per watch [−0.92, +0.33] and +8.3 percentage points of civilian survival [−11.1, +27.8]. These secondary outcomes cannot distinguish the policies. A treatment is an action, and one patient could be treated repeatedly.

**Whose warnings were these?** All 212 first calls received by civilian listeners came from other civilians. The [speaker policy](../../runtime/actor_vigil/initiative.py) restricts this danger call to villagers. An agent cannot infer that rule about a human or a different speaker policy. The study does not test deceptive warnings. This check used the roster after the watch and supplied no information to the listener.

<details>
<summary>Recount listeners with rest and the source roles on the private run</summary>

```python
import json
from collections import Counter
from pathlib import Path

for arm in ("notice", "repeat", "heed", "delayed"):
    counts = Counter()
    for seed in range(2600, 2624):
        folder = Path("build/autonomy/warningpanel") / f"{seed}-{arm}"
        players = json.loads((folder / f"private-{seed}.json").read_text())
        roles = {p["ref"]: p["summary"]["role"] for p in players}
        for p in players:
            rows = p["warning"]
            if not rows:
                continue
            assert len(rows) == 1 and roles[p["ref"]] == "villager"
            by_number = {e["number"]: e for e in p["events"]}
            event = by_number[rows[0]["number"]]
            assert event["voice"] == "call" and event["intent"] == "danger"
            counts["heard"] += 1
            counts["marked_source"] += roles[event["source"]] != "villager"
            counts["eligible"] += rows[0]["first_ms"] is not None
            counts["waited"] += p["summary"]["waits"].get("warning", 0) > 0
    print(arm, counts)
```

</details>

All 96 complete watches passed on `4e3a608`, with 384 guest logs and 96 authorities. Two failed lobby setups on starts 2611 and 2616 were kept apart from completed watches. Each was repeated in its original condition before the remainder of its shard. No completed result was replaced.

## When stopping a job is part of getting well

The night patrol can leave a traveller [wounded and bleeding](../../Agents%20Arena/Assets/FordFlat/FordVillagePatrolNight.cs). While bleeding, the owner can still move more slowly. With a bandage available, the [game helps that owner first](../../Agents%20Arena/Assets/FordFlat/FordFlatItems.cs), even if a second patient is nearby. Clearing the wound changes the [generation](../../runtime/actor_vigil/jobs.py) of the controlled seat. The running job loses its permission to act.

In the same 732 watches as the [route audit](#where-an-interrupted-walk-leads), all 29 attempts to treat oneself ended as cancelled jobs. Twelve attempts came from villagers, 15 from werewolves and two from vampires. Eight subsequent jobs started with no wound. Two started wounded, eight lacked the generation field and 11 attempts had no next job. A companion might have helped, the traveller might have been injured twice or the next job might have started much later. We cannot assign a successful treatment to any of the 29 by looking at the next job.

### A recovery observed across a cancellation

The [controller](../../runtime/actor_vigil/duties.py) can now count a separate observation after revoking a single self-care command. The player had to be wounded and bleeding with a bandage. A later snapshot of that same seat, watch, day and phase must show both conditions cleared, the owner still active and exactly one fewer bandage. The Director checks sequence, revision, the generation change and a single cancelled invocation with zero confirmations. This observation gives no extra training reward, does not start a retry and cannot count as helping a neighbour. At the raw Skill level a recovery next door can no longer satisfy this owner's self-care check.

The [reader](../../runtime/actor_research/recovery.py) checks the observations against the original jobs, including first and last revisions, inventory and count of transitions per player. `self_stopped` counts cancelled jobs. `self_cleared` and `self_spent_one` count each piece of evidence independently. `self_observed` requires both and the cancellation checks. An owner can receive two credits only after a fresh injury. Pilot checks revisit five starts chosen for past self-care opportunities. They test the measurement on today's client. These selections cannot estimate the frequency of bleeding or any effect on victory.

```sh
python scripts/vigil_social.py --player "$PLAYER" --seats 4 --channels personal \
  --seeds 1214 844 2504 2505 1263 --seconds 360 --output build/self-care
python scripts/vigil_progress.py --batch --root build/self-care
```

### Five diagnostic watches

[Combined report](results/vigil-owner-recovery/report.json) · [Build and seeds](results/vigil-owner-recovery/config.json). Five authorities and 20 guests completed the check on `9197bec` with the one-minute council. On all six occasions the action had one call and zero confirmations, and the owner recovered after spending one bandage. The cancellation remained in the job log. The observations occurred on the first night, one to four state revisions after the initial reading.

| Start | Self-care attempts | Cancelled | Cleared and one bandage spent | Role observed | Treatments of others |
| --- | ---: | ---: | ---: | --- | ---: |
| 1214 | 2 | 2 | 2 | Villager | 2 |
| 844 | 1 | 1 | 1 | Villager | 5 |
| 2504 | 2 | 2 | 2 | Werewolf | 0 |
| 2505 | 0 | 0 | 0 | — | 4 |
| 1263 | 1 | 1 | 1 | Villager | 3 |

The two observations at 2504 involved the same werewolf and two separate injuries. Counting only completed jobs would miss both. Counting all cancellations as recoveries would skip the required checks on who healed and whether any bandage was spent. Vampire self-care passed a controlled transition test but never occurred in these five watches. Fourteen successful treatments of other players were counted independently. The original 29 cases still have insufficient evidence.

## Two checks of rescue timing before the comparison

In [starts 1998 and 1999](results/vigil-response-pilot/report.json) all eight agents used `attentive`. The guest records and native room checks passed. Eight treatments completed, four for other players and four for residents. Two unconfirmed rescue jobs occupied 2.231 seconds. One timed out after 2.017 seconds with the same bandage count. The other was cancelled after 0.214 seconds with one fewer bandage, then the helper sought shelter. The observer cannot establish who helped from a change in supplies alone. Across 32.650 seconds of approaches, the incident visible at the end differed in three cases totalling 5.485 seconds. Neither start enters the paired comparison.

```sh
python scripts/vigil_social.py --player "$PLAYER" --seats 4 --seconds 285 --channels personal \
  --conduct attentive --aid-window --seeds 1998 1999 --output build/response-check
python scripts/vigil_progress.py --batch --root build/response-check
```

Use the 1.3 client and `fe11b7c` for collection. The second command runs from the current checkout.

## No eligible exchange in 48 watches

[Paired scores](results/vigil-sharing/report.json) · [Player logs audit](results/vigil-sharing-logs/report.json) · [Rescues by start](explorer/index.html#sharing/successful_rescues/open_share) · [Role totals](results/vigil-sharing-beliefs/report.json)

Starts 1900–1911, four assignments each. All 192 guest records and 48 hosts passed. An aborted connection before the third guest joined on 1905 was repeated with the same settings. The first attempt did not reach play.

| Channels | Offer a spare | Confirmed treatments | Named players | Named residents | Unidentified | Watches with treatment | Civilians surviving / 36 | Village wins / 12 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Local and council | No | 24 | 15 | 8 | 1 | 7 | 16 | 3 |
| Local and council | Yes | 15 | 9 | 6 | 0 | 6 | 10 | 3 |
| Also private | No | 21 | 10 | 11 | 0 | 8 | 25 | 6 |
| Also private | Yes | 17 | 11 | 4 | 2 | 7 | 16 | 4 |

Correction after the response audit. The historical `resident_rescues` field included three treatments aimed at a temporary appearance. The table separates these three from the 29 identifiable residents' treatments. This changes no treatment totals or planned contrasts.

Enabling the exchange routine changed confirmed treatments by **−0.542 per room**, paired 95% interval [−1.375, +0.208]. Without asides the difference was −0.750 [−2.250, +0.750], with asides −0.333 [−1.083, +0.417]. The difference between those effects was +0.417 [−1.250, +2.167]. Exact two-sided swaps of the paired differences gave Holm-adjusted probabilities 0.531 and 0.734 for the main effect and interaction respectively. The corresponding exploratory differences averaged over channels were −20.8 percentage points for civilian survival [−37.5, −8.3] and −8.3 points for a village win [−20.8, 0]. These two secondary intervals have no adjustment for multiple testing.

**No one initiated a hand-off.** Across the 48 watches there were no shared revisions with a qualified supplier and borrower, no eligible pairs within speech or pickup distance, no exchange requests, replies, waiting time, drops, collections or subsequent treatments by recipients. Addressed, private, bystander and marked receipts of the two exchange intents were all zero. Without any exchange lines the probability of interception is undefined. The differences above concern running the policy under live timing. They cannot establish a benefit or harm from transferring a bandage. Keep the feature optional. The [physical transfer checks](#delivery-and-interception) answer a separate question about what can happen when players do agree.

```sh
python scripts/vigil_contrasts.py --panel sharing
```

### Which side was missing?

This is a retrospective [count of rooms](results/vigil-availability-sharing/report.json), prompted by the absence of exchanges. It uses the same private diaries with the same eligibility filters. The [public blocks](results/vigil-availability-sharing/blocks.json) contain counts and flags only. A nearby listener in an owner's diary can be any controlled player, including the marked guest. The two people need not see one another in that sample.

| Variant | Spare observed | Supplier had someone in speech range | Someone within 38 px and no pile | Shortfall observed | Different people on same day | At same revision |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Open | 12 | 9 | 6 | 1 | 1 | 0 |
| Open with exchange | 12 | 10 | 7 | 0 | 0 | 0 |
| Private available | 12 | 9 | 7 | 2 | 2 | 0 |
| Private with exchange | 12 | 10 | 7 | 0 | 0 | 0 |

All 48 watches had qualifying surplus. In 27 the supplier had someone close at least once. Only three watches ever showed a qualified shortfall. In just one of them that owner had an addressable neighbour nearby. All three occurred in controls. The two sides occurred on the same game day, but without a single common observed revision. A traveller who has no bandage may still be able to buy one or be busy responding to a wound. Short encounters can also fall between updates. Widening the radius would not have joined the sampled diaries. This does not show what would happen if the rule changed earlier jobs, prices or purchases.

For an alternative that can help with an **existing injury** while the holder still has supplies, see the [response comparison](#changing-the-plan-when-the-patient-changes). It does not require a separate encounter with an empty-handed volunteer.

```sh
python scripts/vigil_availability.py --panel sharing --scores docs/research/results/vigil-sharing \
  --logs docs/research/results/vigil-sharing-logs --replay docs/research/results/vigil-availability-sharing \
  --output build/availability-check
```

## Timing results on 12 unseen starts

[Registered comparison](#changing-the-plan-when-the-patient-changes) · [Paired results](results/vigil-response/report.json) · [Audit of all 192 guest logs and 48 hosts](results/vigil-response-logs/report.json) · [Explore by start](explorer/index.html#response/aid_unconfirmed_s/monitor)

| Variant | Attempts | Completed | Seconds in unconfirmed jobs | Timeouts | Spent without confirmation | Approach seconds | Civilian survivors / 36 | Village wins / 12 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Standard | 23 | 20 | 1.42 | 1 | 0 | 118.14 | 21 | 6 |
| Same policy repeated | 24 | 18 | 4.37 | 2 | 1 | 141.52 | 20 | 5 |
| Monitor treatment | 19 | 16 | 2.34 | 0 | 0 | 85.39 | 24 | 7 |
| Also monitor approach | 14 | 13 | 0.20 | 0 | 0 | 106.15 | 17 | 5 |

* Monitoring treatment changed unconfirmed time by **+0.077 s** per room [−0.039, +0.266] relative to standard. Two jobs saw an already recovered patient. There were four fewer attempts and four fewer completions, a difference of −0.333 completions per game [−1.500, +0.583]. The corresponding differences were +8.3 percentage points in civilian survival [−19.4, +36.1] and +8.3 in village wins [−16.7, +33.3]. No bandage spend lacked confirmation in either variant.
* Adding the live approach condition to treatment monitoring changed approach time by **+1.730 s** per room [−2.853, +6.680] and completions by −0.250 [−1.167, +0.667]. Eight approaches ended with a different visible incident, compared with four under treatment monitoring alone. Those approaches lasted 15.87 and 4.95 seconds respectively. This is an endpoint comparison, without the instant when sight first changed.
* Repeating the standard policy changed unconfirmed time by +0.246 s [−0.213, +0.767]. No estimate establishes a reliable time saving. Retain the standard strategy. A shorter list of attempts can account for a small total even when the helpers miss opportunities.

### One successful action on a temporary appearance

The historical monitor in `2000-monitor` saw the same injured appearance at revisions 1061 and 1095. A 3.839-second trip ended in cancellation. The separate rescue job lasted 0.106 seconds, saw the wound clear and recorded one bandage spent. That supports a completed operation but the helper could not identify a recipient. The first coverage audit stopped because it allowed only **approaches** to anonymous figures. Preserve the action, duration and result in the original report. Separate this observation from all identifiable patients and make no inference about a repeat treatment or about the hidden owner. This is an amendment after seeing the data. The [current player](#preventing-anonymous-aid-assignments) already rejects such assignments.

### Whom did the helpers reach?

[Coverage report](results/vigil-coverage-response/report.json) · [Per-watch counts](results/vigil-coverage-response/blocks.json)

| Variant | Player treatments | Resident treatments | Anonymous | Different named recipients | Further named treatments | Watches with treatment |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Standard | 14 | 6 | 0 | 15 | 5 | 6 |
| Repeat | 13 | 5 | 0 | 13 | 5 | 5 |
| Monitor | 10 | 5 | 1 | 11 | 4 | 5 |
| Attentive | 10 | 3 | 0 | 10 | 3 | 5 |

A named recipient counts once in each watch. Across the 48 watches there were 49 such recipients and 17 further treatments for them. The remaining completion is anonymous. All 67 completions remain in treatment and timing counts. In the monitoring condition, helpers chose 16 named targets and confirmed treatments for 11. Five targets had no recorded successful action from any controlled civilian. Multiple helpers targeted ten of the 16 people. Attempts toward the same person can relate to different wounds.

`vigil.coverage.v3` applies to `response`. In the blocks the `resident_rescues` field is the original count outside the controlled roster, kept for equality with the primary data. In the report `off_roster_rescues` retains that number, `anonymous_successes` separates appearance-only completions, and `resident_rescues` counts identified residents. Unknowns are excluded from counts of identifiable people, several helpers per person and repeated treatments. A local incident can include an approach and a direct intervention. It counts once for that observer. The `care` series retains `vigil.coverage.v2`, whose public replay still matches the original blocks and report byte for byte.

```sh
python scripts/vigil_coverage.py --panel response --scores docs/research/results/vigil-response \
  --logs docs/research/results/vigil-response-logs --replay docs/research/results/vigil-coverage-response \
  --output build/replay-response
```

## Treatment targets in the first 980 watches

[Independent audit](results/vigil-recipients-initial/report.json) · [Public counts per room](results/vigil-recipients-initial/blocks.json) · [Verification](../../scripts/vigil_recipients.py)

Rechecked all 16 completed comparisons, including every game where nobody received help. Across 5,011 approaches and 1,739 direct rescue attempts by controlled villagers, **1,391** attempts completed. The last observed target was an identifiable controlled player in 761 completions, a named ordinary resident in 602, and an unidentified appearance in 28. The units are operations, not unique people. The observer never gets a lookup from the appearance to the owner. An observed recovery and spend still cannot prove the order of simultaneous treatment on the server.

| Where the distinction matters | Guest | Resident | Unidentified |
| --- | ---: | ---: | ---: |
| Channels | 93 | 91 | 1 |
| Agents | 124 | 85 | 11 |
| Live language advice | 14 | 15 | 1 |
| Rewording | 64 | 47 | 2 |
| Transfer | 43 | 28 | 2 |
| Verdict | 43 | 64 | 4 |
| First duty | 66 | 47 | 3 |
| Sharing | 45 | 29 | 3 |
| Response | 47 | 19 | 1 |

The remaining seven comparisons had zero unidentified completions. Some early scores store only `rescues`. Where `resident_rescues` exists it means every target outside the controlled roster. For an identified breakdown use `panels.<name>.arms.<variant>` in the audit. The split reproduces completed operations in every original cell. No winner, duration or confirmation changed.

The old numerical handle also appeared in 33 approaches and 41 direct attempts. It accounted for 15 possible approach overlaps and seven proximity flags near another completion within 24 revisions. Those flags cannot establish that two helpers identified the same person. Four of the seven affect the [early timing comparison](#how-long-did-helpers-wait-for-a-rescue-outcome). Its corrected table excludes these cases along with every other job targeting an anonymous appearance. All six windows, the outcome counts and elapsed time are checked against the original records.

```sh
python scripts/vigil_recipients.py --group initial \
  --replay docs/research/results/vigil-recipients-initial --output build/recheck-recipients
```

For collection from the matching private records, replace `--replay …` with one `--panel NAME FOLDER` per series in `GROUPS["initial"]`. Both paths bind to every original score and host audit. The second group covers the six other scheduled comparisons separately.

## Treatment targets in the remaining 408 watches

[Follow-up audit](results/vigil-recipients-followup/report.json) · [Per-room counts](results/vigil-recipients-followup/blocks.json)

The six remaining series have 2,314 approaches and 849 direct interventions. The 664 completed treatments include four where the observer could see an appearance but could not identify the recipient. The home practice scenes, short training rooms and interrupted launches are outside these counts.

| Series | Watches | Interventions | Guest treated | Resident treated | Unidentified |
| --- | ---: | ---: | ---: | ---: | ---: |
| Standby | 48 | 102 | 38 | 37 | 3 |
| Local models | 56 | 146 | 59 | 55 | 1 |
| Warnings | 96 | 199 | 77 | 82 | 0 |
| One-minute accusation | 80 | 133 | 61 | 53 | 0 |
| Listener visits | 80 | 178 | 65 | 63 | 0 |
| Shared readiness | 48 | 91 | 37 | 33 | 0 |
| **Follow-up** | **408** | **849** | **337** | **323** | **4** |

Combining the two disjoint groups of watches gives 2,055 completed treatments in 2,588 interventions. The target was a guest in 1,098 completions, a resident in 925 and unidentified in 32. The same recipient can appear repeatedly. In particular, summing all off-roster appearances as residents would overstate that count by 32. These are a second reading of the same 1,388 watches.

```sh
python scripts/vigil_recipients.py --group followup \
  --replay docs/research/results/vigil-recipients-followup --output build/recheck-recipients-followup
```
