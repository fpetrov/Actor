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
