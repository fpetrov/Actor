# An investigation paid for by work in Vigil

Can a villager with empty pockets, three coins and at most two daily field orders pay for a mirror? If they can, will there be enough time to check somebody before the first vote? Only the first question can be answered from public rules.

## Catalogue experiment

[Public order book](../../runtime/actor_vigil/rules.json) · [Card rotation](../../Agents%20Arena/Assets/FordFlat/FordVillageJobs.cs) · [Complete comparison](results/vigil-supply/report.json) · [Per-pair quotes](results/vigil-supply/offers.json)

Enumerate each profession, first offer and odd stride once. These are 6 × 8 × 4 = 192 distinct ordered pairs. In a real room a first destination can be changed to avoid congestion. This enumeration gives the same weight to every pair. It does not estimate the frequency of any card, profession or reward in play.

For a supply stage, use the required item from the first order if available. Otherwise the field skill may spend at most three coins per missing item at the shop. Exclude workshop awards, cooperation, stock from the ground, salvage, subsequent days and spending before the two contracts apart from that requirement. Fifteen pairs lack an affordable source for a supply under those conditions. No other order is dropped from the calculation.

| Acquisition rule | Feasible pairs out of 192 | Can also afford or already have a bandage | Station visits | Trades | Coins spent on making or buying mirrors |
| --- | ---: | ---: | ---: | ---: | ---: |
| Buy ready-made only | 121 | 22 | 121 | 121 | 1,573 |
| Minimise coins | 151 | 96 | 263 | 357 | 1,535 |
| Minimise station visits | 151 | 28 | 181 | 209 | 1,857 |

Totals cover only feasible pairs in each row. For the **same 121** pairs where the finished item can be bought, engineering and shopping save 322 coins in aggregate under the cheapest policy. For the **same 151** pairs, minimising visits saves 82 station visits and 148 transactions relative to minimising coins. These are visits after the orders, excluding any earlier stops to fulfil them. The kit column counts purchasing power, with no extra trip charged.

The [bounded planner](../autonomy.md#plan-exchanges-within-a-budget) operates on the five actual pockets. As in [the game](../../Agents%20Arena/Assets/FordFlat/FordSatchel.cs), consuming an equipped stack takes precedence. A complete recipe must fit after ingredient consumption. Purchases fill existing stacks before empty pockets. A search with a fixed four-step limit originally overcharged for an unrelated four-component recipe. The horizon now includes a purchase for every missing unit plus the final engineering operation. Tests compare all partial sets for all eight recipes against the price list. The skill also rejects an impossible exchange before walking.

### Reproduce locally

Use the repository Python environment. No server or model is needed. Run twice with distinct empty output paths.

```sh
python scripts/vigil_costs.py --output build/costs-a
python scripts/vigil_costs.py --output build/costs-b
cmp build/costs-a/report.json build/costs-b/report.json
cmp build/costs-a/offers.json build/costs-b/offers.json
python -m pytest -q runtime/tests/test_autonomy_procurement.py runtime/tests/test_vigil_supplies.py scripts/tests/test_vigil_costs.py
```

The two local runs matched byte for byte for configuration, report and all 192 offers. For 531 single queries the [first timing sample](results/vigil-supply/profile.json) showed median 22.8 µs and p95 104.7 µs on the M3 Pro while two games were running. The second measured 22.0 and 98.3 µs. Timings include cold catalogue lookups and vary with system load. No planner exhausted its expansion budget.

## Remaining questions for play

The first bell can sound 57.6 s after the start. A viable budget may still leave too little time to reach both shops, identify another participant and get within 39 units. An investigator may overinvest, leaving fewer rescuers after dark. Keep the equipment rules fixed and measure those effects in new, paired native watches. A cheaper plan by itself does not establish an improvement in civilian survival.

## When an inspection outruns its own purchase receipt

[Development records](results/vigil-receipts/report.json) · [Four input manifests and binary fingerprints](results/vigil-receipts/config.json) · [Predeclared comparison](../../experiments/vigil-social/README.md#does-an-affordable-mirror-help-during-an-actual-investigation)

We inspected nine completed four-player games on five **development** starts. The wallet and private inventory are checked separately from the completed job. A native startup timeout before all four clients connected is retained separately and contributes no observations.

| Start | Bell allowed | Python | Field orders finished / started by investigators | Procurement receipts / attempts | Confirmed mirror cost | Mirrors credited | Checks | Known results before own vote |
|---|---|---|---:|---:|---:|---:|---:|---:|
| 1000 | yes | `a0bdfa2` | 2/2 | 0/0 | 0 | 0 | 0 | 0 |
| 1001 | yes | `a0bdfa2` | 1/2 | 0/0 | 0 | 0 | 0 | 0 |
| 1002 | yes | `a0bdfa2` | 3/4 | 0/1 | 0 | 0 | 0 | 0 |
| 1003 | no | `a0bdfa2` | 1/1 | 0/0 | 0 | 0 | 0 | — |
| 1004 | no | `a0bdfa2` | 3/3 | 3/4 | 9 | 1 | 2 | — |
| 1004 | no | `ed83b05` | 3/3 | 4/4 | 22 | 2 | 2 | — |
| 1002 | no | `ed83b05` | 4/4 | 2/2 | 26 | 2 | 2 | — |
| 1004 | yes | `ed83b05` | 2/3 | 3/3 | 9 | 1 | 1 | 1 |
| 1002 | yes | `ed83b05` | 3/4 | 0/1 | 0 | 0 | 0 | 0 |

On 1003 the prospective buyer saw an identifying rune. Further spending was unnecessary. On 1004 without the bell two people examined a reflection. The original ledger credited only one mirror. One buyer earned enough on a single contract for the two ingredients and the engineer's service, spending nine coins in total. The second bought the ready-made item. The personal inventory gained one mirror and the wallet lost 13 coins, but the job was cancelled when that very change enabled the next inspection.

`e28aa17` protects the active transaction through the ordinary inspection priority of 72. Initial selection remains 55 for a purchase and 68 for selecting the item. Higher priority danger, care, deadlines and a change of phase retain their interrupt rights. In `ed83b05` each procurement transaction also carries the observed changes in the product and its ingredients. We continue to count a success only with a positive receipt. The two repeated starts without the bell issued all six receipts and completed four private checks. This is direct evidence of the corrected handoff. It does not estimate failure frequency in other conditions.

With normal meetings, 1002 still interrupted a purchase without any net change in stock. That is a legitimate interruption. On 1004 one villager identified the vampire, reported it and voted accordingly. Two others abstained after hearing competing claims. The vampire won. Access to private evidence does not imply successful persuasion. The held-out study keeps meetings active and counts findings actually available at the owner's vote.

To reproduce, use the 1.3.0 executable, a fresh output directory per row group and the indicated frozen Python sources. Run `scripts/vigil_social.py --player "$PLAYER" --channels personal --seats 4 --seconds 285 --conduct express` with `--seeds 1000 1001 1002` for the first group, `--no-bell --seeds 1003 1004` for the second, and `--seeds 1004 1002` with and without `--no-bell` for the updated groups. Pass each output directory to the scorer as follows.

```sh
python scripts/vigil_receipts.py --regular build/regular --unrung build/unrung \
  --retry-unrung build/retry-unrung --retry-regular build/retry-regular --output build/receipts
```

## Replaying each trade in Unity

[Play Mode generator](../../Agents%20Arena/Assets/FordFlat/VigilMarketParity.cs) · [Indexed actions](../../runtime/actor_vigil/actions.py) · [Unity inputs and masks](results/vigil-options/offers.json) · [Audit](results/vigil-options/report.json)

Can the policy identify a trade that can be completed from this bag? Being near a shop only exposes the general operation. Even after checking materials and coins, the answer depends on which stack will be consumed first and whether there is space for the entire output.

In an isolated Editor copy the market proof used seed 2239 and 512 generated states (511 distinct purse, pocket and selection tuples). They cover every empty purse from zero through eighteen coins, the exact ingredients with and without the fee, competing cloth stacks and a random sample biased toward full bags. Both counters were open. Every one of the 15 retail and 8 engineering choices started from a fresh copy of its original state. The oracle called Unity's normal `ApplyMarket`. Its only inputs were artificial in-game items and coin counts. It recorded the accepted indices and a single digest over the resulting purse, selected slot and five ordered item/count pairs after every attempt, including refusals.

| Counter | Attempts | Accepted | Accepted with all five slots occupied | Errors using price alone | Errors checking price and materials | Errors checking the complete draft |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Shop | 7,680 | 2,470 | 756 | 2,869 | 2,869 | 0 |
| Engineer | 4,096 | 156 | 94 | 3,519 | 176 | 0 |

Both Play Mode runs passed 46 checks and produced identical receipt bytes. [Python](../../scripts/vigil_options.py) reproduced the entire transition digest and every action mask. These are fixture counts. In particular, 3,045 errors from ignoring room in a pocket are **not** an estimate of how often that error occurs during play. Opportunities still depend on the particular guest, its current position, personal spending limits and the authority's response at dispatch.

To regenerate, use the market suite in a [disposable copy](reproduce.md). Add `-vigilOffers` after `-fordMarketProof /absolute/output` when calling `Actor.Presentation.FordFlat.Editor.FordGuildVerification.Run`. Run `python scripts/vigil_options.py --receipt /absolute/output/offers.json --output build/trades`. For offline verification use `python scripts/replay_research.py --only vigil-options --output build/trade-replay`.

## Choosing what information to send

[Fixed program](../../scripts/vigil_knowledge.py) · [Balanced scoring](calibration.md) · [Public input](results/vigil-options/offers.json)

Before running the models, freeze 32 pairs at seed 2240. Eight pairs change the empty purse across the price of an ordinary good. Eight hold cash fixed with all five pockets occupied and the requested item already present. Eight concern making two bandages from cloth. Two of the latter change only the equipped pocket. The first 24 pairs ask for trade or wait. In eight more pairs both purchases would fail. The task is to tell whether one extra coin or one free pocket suffices. The bags within a pair can differ in other respects. The test uses fixed synthetic receipts with Unity outcomes, without assuming independent draws from natural matches.

Each condition reuses those questions and answer order. Compare state alone, the current counter's entire public list of offers, one matching offer and that same offer plus the list of currently valid products from `vigil.consult`. This last condition gives the answer to the eligibility test by membership. It probes whether the model can read the menu. Only the active product list changes between the two final prompts.

On CPU with two threads, score both answer orders for each of the two pinned local models. No generation. Limit to 512 forwards per family, 1,024 tokens per forward. Compare single-pass and two-pass scores. Primary measures are fully solved pairs, individual accuracy, agreement when answer order is reversed and input tokens. Picking one label throughout gets exactly 32/64 answers and zero pairs. Keep the symbolic check at dispatch in all cases. No model can bypass this requirement by achieving a particular score.

### Reading the menu

[Scored decisions](results/vigil-knowledge/report.json) · [Two orders of each question](results/vigil-knowledge/rows.json) · [Model revisions and prompt hashes](results/vigil-knowledge/config.json)

The 1,024 CPU forwards used 116,010 Qwen and 116,666 SmolLM2 input tokens. Both families scored 32/64 for every single-pass condition, with zero answers preserved after swapping label order. The table shows what happens when averaging the scores for each **action** across the two orders. It also gives the input cost for just the first pass.

| Context | Qwen tokens | SmolLM2 tokens | Qwen correct / 64 | SmolLM2 correct / 64 | Perfect pairs out of 32, Qwen / SmolLM2 |
| --- | ---: | ---: | ---: | ---: | ---: |
| State alone | 10,435 | 10,442 | 32 | 32 | 0 / 0 |
| Price list | 23,827 | 24,058 | 32 | 32 | 0 / 0 |
| One offer | 11,371 | 11,400 | 32 | 30 | 0 / 1 |
| Offer and active menu | 12,372 | 12,433 | 33 | 38 | 1 / 6 |

Neither model solved both sides of any of the 24 eligibility pairs, even with the answer available by membership. The only gain was in diagnosing a failed purchase. With the active menu, SmolLM2 got 14 of 16 individual repair questions right. In all eight pairs the empty bag needed money and the full one needed space. Comparing total token counts within the pair identifies the latter **eight times out of eight** in both families. A threshold selected afterwards at 188 tokens scores 15/16 on individual questions. Simply checking if the active menu is nonempty scores 12/16. These checks expose a shortcut. They cannot establish that the model used it. Do not promote a repair policy based on these questions.

For the application, one offer cut the price-list input roughly in half. Use the exact trade draft to determine feasibility. Keep the model budget available for deciding what to pursue. The figures concern constrained letter scores under this prompt and these two checkpoints.

Run `python scripts/replay_research.py --only vigil-knowledge --output build/knowledge-replay` to check the full table offline. To repeat inference use `python scripts/vigil_knowledge.py --local build/autonomy --output build/knowledge-fresh` with the [pinned snapshots](families.md). Timings are machine dependent.

### Diagnosing a refused offer

The [offer card](../vigil-agents.md) and [Shortfall](../../runtime/actor_vigil/supplies.py) expose money and material gaps separately. A missing ingredient leaves the capacity question open. An agent can inspect the shortfall while travelling. The current counter and phase still gate trade.

[Recheck every receipt](../../scripts/tests/test_vigil_options.py) with `python -m pytest scripts/tests/test_vigil_options.py`. Of the 4,096 engineering trials, 3,742 lacked ingredients, 16 would fit but needed money and 176 were funded but lacked space. In five of those 176, selecting a different first stack would make room without discarding anything. The 156 accepted recipes and 2,470 accepted shop purchases agree with Unity. In a separate [Unity exercise](../../Agents%20Arena/Assets/FordFlat/VigilTradeProof.cs), test every suggested change of pocket against the actual market. Recreate the same 512 bags. Try every offer at one coin short and at exact funding. When all ingredients are already present and the second attempt fails, try selecting each occupied pocket before paying. Rebuild the bag each time. Hash the shortfall, ingredient availability, fully funded outcome and the complete bit mask of single selections. Compare with [the Python check](../../scripts/vigil_repairs.py) using the public offers from the first experiment. These trials do not simulate a lifetime of play or automatic spending.

Both Unity runs passed 47 checks and produced identical files. [Full results](results/vigil-repairs/report.json) · [Independent digest](results/vigil-repairs/advice.json). Each run made 45,522 attempts. Of these, 23,552 tested the price boundary. None of 21,060 hand changes could fix an overfull shop purchase. At the engineer exactly five of 910 selections allowed a formerly blocked exchange to succeed. In all five cases the original purse already covered the recipe. The full digest matched. The set of suggested hand changes therefore missed no single selection and contained no invalid one for the tested cases.

To regenerate, pass `-vigilOffers -vigilAdvice` in the same market suite. Compare the two `offers.json` files as JSON and run `python scripts/vigil_repairs.py --receipt /absolute/output/advice.json --output build/advice`. For an offline check run `python scripts/replay_research.py --only vigil-repairs --output build/replay-advice`.

### Following a finding to a ballot

Secondary diagnostic specified while the inquiry rooms were running. Keep the [original endpoint and contrasts](../../experiments/vigil-social/README.md#does-an-affordable-mirror-help-during-an-actual-investigation). For every participant who requested a quote, count how far the transaction progressed. Record unsuccessful order attempts and their duration. Count verified spending on paths ending with no verified mirror separately. Compare daily ballot records only to events observed by that owner up to the decision revision. Remove either private marked and clear findings, or other people's claims about mirrors and alibis. Measure change in suspicion and squared probability error, holding all other receipts fixed. This cannot tell us what would have been said in a different match. No selection of a new default by the diagnostic.

## Mirror results across 60 watches

[Matched starts](explorer/index.html#inquiry/mirror_before_vote/frugal) · [Scores](results/vigil-inquiry/report.json) · [240 guest logs](results/vigil-inquiry-logs/report.json) · [Belief replay](results/vigil-inquiry-beliefs/report.json) · [Investigation stages](results/vigil-findings/report.json)

All 60 four-player rooms finished. The native audit found zero affected rooms among the 240 guests and their 60 authorities. Each treatment used the same 12 starts. The scores below count controlled civilians separately from other residents. The last column is a postgame mean squared probability error summed across candidate identities per civilian, lower is better.

| Plan | Village wins / 12 | Civilians alive / 36 | Correct votes / 36 | Orders | Rescued players + residents | Brier |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Standard | 8 | 27 | 20 | 36 | 8 + 8 | .2418 |
| Standard again | 4 | 22 | 18 | 36 | 13 + 15 | .2655 |
| Purchase | 5 | 25 | 19 | 47 | 5 + 7 | .2635 |
| Frugal | 5 | 16 | 19 | 47 | 0 + 8 | .2634 |
| Express | 8 | 25 | 19 | 47 | 4 + 8 | .2672 |

**One timely finding per treatment.** All three policies bought one mirror each on starts 1011 and 1013, spending 26 coins per treatment. Only 1011 produced an inspection before the owner's ballot. It cleared a traveller. There were zero marked results and zero public or local claims of a mirror finding or alibi. No such results occurred in the controls. The paired difference against standard was +0.083 findings per watch (95% bootstrap interval 0 to 0.25). Frugal minus express was zero for every start. The successful start is shared by the three treatments. Counting it as three independent confirmations would overstate the evidence.

On that one decision, removing the owner's personal clearing while retaining other receipts drops the correct suspect and increases squared error from .049568 to .510950. This illustrates how ruling someone out can help. It measures an inference with fixed evidence. It cannot tell us the effect of making a different purchase, moving to another spot or revealing the finding to others.

**Where the time went.** Each treatment had 15 participants who requested a quote. Five never started a procurement job. Eight had one cancelled with no net inventory or coin change. Their next recorded job was a vote that day. One obtained a mirror without using it and one checked in time. Of 29 investigator field orders started in each treatment, three went unconfirmed, occupying 90.65 to 91.34 seconds in total per treatment. There was no unexplained payment. A cancelled walk or order still costs time.

**Why all three paid the same.** After seeing the equal prices we inspected the assignments. The frozen runner chose professions by lobby seat. The protocol chose potential investigators by public directory position. In each treatment the 15 who requested prices were seven bakers and eight millers. Across their 26 confirmed cards **zero** offered glass, copper or silver dust. This describes the rewards on the cards, without assuming every reward fitted in the bag. All ten attempted exchanges were direct purchases. The [catalogue](#catalogue-experiment) spans all six trades. That wider comparison gave the cheaper route opportunities missing in this sample. A follow-up should vary jobs independently of public position while preserving each matched start.

The two executions of the same standard strategy differed by four wins. Frugal minus express was −25 percentage points in wins (paired 95% interval −58.33 to +8.33) and −25 points in survival (−55.56 to +5.56) despite identical spending and timely evidence. Tactical movement and the timing of the meeting remain sources of variation. There is no basis here to promote a spending strategy.

The secondary [script](../../scripts/vigil_findings.py) binds the original treatment plan, logs and trajectory checksums before producing anonymous [per-start counts](results/vigil-findings/blocks.json). The exploratory occupation, component and cancellation breakdowns were added after the main calculation. The original fields matched in all 60 blocks.

```sh
python scripts/replay_research.py --only vigil-findings --output build/check-investigations
```

## Changing the profession at each lobby seat

The [rotation protocol](../../experiments/vigil-social/README.md#do-mirror-policies-choose-different-routes-when-professions-rotate) varies the profession independently of the public directory. Compare price and travel at the first affordable offer for each investigator, on the same inventory. A person can request prices without ever receiving a feasible proposal. The direct policy will not offer an engineering plan even if one is feasible. A missing proposal therefore says little about whether a different policy could afford an exchange.

During collection we added a secondary check of what happens after each initial offer. Group the observed inventories by whether the cheapest and fewest-visit plans start with the same transaction. Count investigators who start procurement, those whose first attempt matches their own offer, and those whose matching first attempt has a receipt. Count eventual mirror ownership through verified transactions and timely private identification separately. Replanning after that initial offer is allowed. A changed first step does not prove a malfunction. The [replay](../../scripts/vigil_findings.py) uses the recorded trade verified against the start and lobby seat, checks totals against each room and publishes no private inventory. Reapplying this analysis to the earlier fixed-seat panel reproduced the original report and all 60 per-room rows exactly.

### Results across 36 matched watches

[Prices and decisions](explorer/index.html#professions/different_first/frugal) · [Scores](results/vigil-professions/report.json) · [Audit](results/vigil-professions-logs/report.json) · [Beliefs](results/vigil-professions-beliefs/report.json) · [Investigation stages](results/vigil-findings-professions/report.json)

All 36 authorities and 144 guests finished without a reported native error. Each policy ran on the same twelve starts. **The policies really did choose different transactions.** Five first offers per policy separated the price and visit rules, always on starts 2264, 2266, 2267, 2269 and 2271. All five owners per policy attempted their own first offer. Three per policy received confirmation for that first step. Among these five, one owner per policy identified a person in time, always on start 2266. These three observations share a start.

| Per 12 watches | Purchase | Frugal | Express |
| --- | ---: | ---: | ---: |
| Travellers who requested a quote | 16 | 16 | 16 |
| Completed funding orders with a component reward / completed | 11 / 26 | 11 / 27 | 11 / 26 |
| First feasible offers / distinct starts with an offer | 7 / 5 | 11 / 8 | 10 / 7 |
| First bags containing a component | 5 | 9 | 8 |
| Different first transaction / offers | 5 / 7 | 5 / 11 | 5 / 10 |
| Feasible only through engineering at that offer | 0 | 4 | 3 |
| Attempts at ready-made / ingredient / recipe transactions | 7 / 0 / 0 | 2 / 15 / 7 | 7 / 6 / 3 |
| Confirmed transactions / attempts | 5 / 7 | 18 / 24 | 13 / 16 |
| Cancellations followed directly by a vote | 2 | 6 | 3 |
| Coins spent / spent without a verified mirror | 65 / 0 | 77 / 23 | 90 / 7 |
| Mirrors obtained / checked before a ballot | 5 / 2 | 5 / 3 | 7 / 4 |
| Identified as marked / cleared | 0 / 2 | 0 / 3 | 1 / 3 |
| Correct ballots by controlled villagers / 36 | 18 | 18 | 18 |
| Controlled villagers alive / 36 | 11 | 23 | 14 |
| Marked travellers alive / 12 | 8 | 8 | 8 |
| Village victories / 12 | 3 | 5 | 4 |

**Opportunity.** The 16 quote holders in each arm comprised four bakers, four herbalists, three carpenters, two lamplighters, two bell keepers and one miller. Everyone with an offer started procurement. No first offer came after the bell window opened. The marks on the funding cards describe rewards. Only the first quoted inventory establishes which items remained in the bag.

**Cost of an unfinished recipe.** In the price arm, four owners on different starts spent a combined 23 coins without a verified mirror. That money bought ingredients. All six unconfirmed transactions in this arm had no net effect on the recorded items or purse. The corresponding figures for the visit arm were seven coins on one start and three attempts with no change. Direct buyers left no such spending. Optimising the price of a complete plan can still put more coins at risk while the plan is in progress.

**Findings.** Timely checks occurred on 2266 and 2267 in all three arms, additionally on 2268 in both engineering arms, and on 2264 in express. That last watch produced the only positive identification. An exploratory join within the private owner's history showed that this investigator could afford a recipe at the first offer and could not buy direct then. They made two statements about the finding. [Public blocks](results/vigil-findings-professions/blocks.json) support totals, not an independent replay of the private owner join.

Express minus purchase was +0.167 timely findings per room (paired bootstrap 95% interval 0 to +0.417). Frugal minus purchase was +0.083 (0 to +0.25), and frugal minus express was −0.083 (−0.25 to 0). The three two-sided paired sign tests all have Holm-adjusted `p = 1`. The [per-start table](results/vigil-professions/cells.json) includes zero-finding rooms. Twelve starts give little precision here. The three strategies are alternatives for research.

**Information.** With actions held fixed, removing the private finding loses the correct suspect on one of two exposed civilian ballots in purchase, one of three in frugal and two of four in express. Independently removing other people's mirror reports and alibis loses one correct suspect in each arm. These effects can overlap. None of the three arms produced more correct civilian votes overall.

```sh
python scripts/replay_research.py --only vigil-findings-professions --output build/check-rotated
python scripts/vigil_contrasts.py --panel professions
```
