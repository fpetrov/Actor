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
