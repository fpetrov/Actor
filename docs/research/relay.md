# Relay · learning and coordination

[Protocol](../../runtime/actor_research/relay.py) · [Policies](../../runtime/actor_research/racing.py) · [Design](../../experiments/relay/v1.json) · [Full results](results/relay-v1/report.json) · [Checksums](results/relay-v1/manifest.json)

Relay is a headless second game for studying options under simultaneous decisions. It exercises the same [Actor environment and queue](../autonomy.md) as a Vigil guest, with no engine or network dependency. It lets us control the horizon, demand, role, weather shift, teammate bids and training stream. The results below apply to Relay.

## Repeat

Install `runtime` into a clean Python 3.12 environment, then run these commands at the repository root. Give each run a new directory.

```sh
python -m pip install -e 'runtime[dev]'
actor-research relay --config experiments/relay/v1.json --output build/relay-study
actor-research verify build/relay-study
cmp build/relay-study/report.json docs/research/results/relay-v1/report.json
python -m pytest runtime/tests/test_autonomy_learning.py runtime/tests/test_research*.py -q
```

The CLI checks input budgets and disjoint map sets. A run writes its canonical configuration, data-only weights, per-match rows, report and a separate wall-time profile. A completion manifest contains SHA-256 checksums of these files, relevant Python modules, interpreter and platform. Verification checks local integrity against the manifest. A manifest alone does not authenticate its author. Only the small aggregate files and original checksums are in Git. Recreate the full directory before running verification.

## Task

Two teams of two couriers each need six deliveries divided between oil and bread. Each trip involves choosing a good, choosing a route, collecting, choosing a return route and delivering. Pickup takes 1–4 ticks depending on the current offer and speciality. Shelter takes two ticks. Express takes one plus a potential delay of two or four ticks depending on cargo and direction. An alert predicts delay with probability .72, a quiet forecast with .08. Evaluation also reverses those probabilities or sets both to zero. Couriers see their own forecast at a route choice, never the regime, map seed or sampled delay as features. All agents see scores and team demand. Where enabled, a crew can see current reservations and simultaneous load bids. Competitors never see another crew's bids.

Simultaneous ready couriers choose on the pre-step board. A request outside the action mask rejects the entire batch. Both crews resolve the tick before scoring. The first crew to complete demand wins. If both finish on the same tick the result is a draw. At 32 ticks the higher score wins. Stopping the environment before its own terminal condition produces a truncation. Choices address exogenous draws by seed, courier, trip, good and direction so a detour cannot advance another seat's random stream. Duplicate delivery order varies by time and seed.

`RelayPort` runs one owner through `JobQueue` while other policies keep playing. The high-throughput study uses `Relay.step` directly. Time is game ticks, independent of host CPU speed. Delays count completed express legs, including both couriers. The server history supplies recorded transitions. Inference receives only `Frame`.

## Compared policies and credit

* Shortest always chooses the cheaper load and express. Weather shelters on an alert. Independent also considers outstanding demand. Bids accounts for in-flight deliveries and jointly minimizes load time, peak load time and remaining imbalance when both teammates are ready. The two seats reconstruct the choice independently. Filter starts with equal prior odds on the three regimes and updates from its own completed express trips. Its decision minimizes next-leg expected time.
* A shared exploratory corpus uses 52% uniform legal actions and 48% bids. One crew has partner signals. Imitation memorizes legal teacher choices on visited multi-choice states. This is extra supervision. Both Q estimators use the same measured transitions without teacher scores. Training covers 480 maps, 30,707 actions, 17,197 labels. Flat fitted Q runs eight synchronous passes. High-level Q instead attributes observed delivery (+1), waste (−0.8) and final team outcome (±1.5 or 0) to contracts, with discount .97 per tick and cost .035 per tick. Low-level Q takes one pass over measured travel times with cost one per tick. A cut-off leg supplies no local label. Both fitted methods require three observations of a state-action pair. The fallback is shortest.
* Online incremental Q updates only the learner's two seats after each match against bids. Self-play samples frozen snapshots plus three fixed policies, updating the bounded pool every 20 matches. The validation scores at 20, 60, 120, 240 and 480 matches are reported separately. The final policies always come from 480 matches. Online and offline training have equal map counts but different learner-action counts.
* `bids_options` and `bad_plan` hold the low-level policy fixed. One uses the explicit assignment rule, the other always selects the opposite contract where possible. Neither calls an LLM. These controls test whether an unreliable planner can undo a good tactic.

## Held-out v1 results

The score is mean points against **weather**, with win = 1, draw = 0.5, loss = 0. Each column contains 192 paired seeds × two side assignments per policy. The symmetric assignment checks side bias. Each seed contributes one block to the 2,000-draw paired percentile bootstrap. Total evaluation covered 16,128 matches. Role-specific deliveries, W/D/L, elapsed ticks, delay, waste, action count, coverage and throughput are in the report. Intervals condition on one training stream. Contrasts are descriptive with no multiplicity correction.

| Policy | Normal | Reversed | Dry |
| --- | ---: | ---: | ---: |
| Uniform | .096 | .562 | .279 |
| Shortest | .094 | .867 | .977 |
| Weather | .500 | .500 | .500 |
| Independent | .531 | .523 | .547 |
| Bids | .635 | .635 | .648 |
| Filter | .378 | .953 | .904 |
| Imitation | .635 | .654 | .643 |
| Flat fitted Q | .240 | .289 | .250 |
| Options | .531 | .591 | .562 |
| Options without crew bids | .211 | .266 | .232 |
| Bids + learned route | .635 | .635 | .648 |
| Wrong plan + learned route | .133 | .188 | .133 |
| Online | .466 | .500 | .482 |
| Self-play | .534 | .576 | .523 |

On the normal maps, separating the two credit paths improved points over flat Q by **.292** (95% interval .229–.349). Yet options lost **.104** to imitation (.062–.148). Coordination helped the explicit assignment rule by .104 (.060–.148) and reduced mean duplicate deliveries from .276 to .010. The same low-level policy under a bad planner lost .503 (.448–.555). Tactical learning alone cannot protect against a bad goal.

Equal-prior adaptation was costly in ordinary weather (−.258 against bids) but gained .318 under reversal. Both teams can be wrong together. Under reversal, bids kept .635 points while deliveries per 100 ticks fell from 25.49 to 20.00. Even random play beat weather there. Report physical throughput alongside relative outcomes. The filter has only a few samples per courier and never samples the outcome of a road it avoided. The next test should vary the prior and the opponent on fresh maps. Preserve the simpler assignment rule as a fallback.

## Follow-up · stronger opponent and CPU networks

[Configuration](../../experiments/relay/robust.json) · [Aggregate and fits](results/relay-robust/report.json) · [Checksums](results/relay-robust/manifest.json) · [Training API](../../runtime/actor_autonomy/neural.py)

```sh
python -m pip install -e 'runtime[neural,dev]'
actor-research robust --config experiments/relay/robust.json --output build/relay-robust
actor-research verify build/relay-robust
python -m pytest runtime/tests/test_research_neural.py -q
```

After v1, we compared against **bids** on fresh maps with three new independent training blocks of 240 maps and 128 held-out maps per fit. Symmetry was verified earlier, so the candidate plays crew zero. Ten policies × three conditions × 384 test maps = 11,520 matches. We use the same regime hypotheses as before, with prior probabilities for normal, reversed and dry of (⅓, ⅓, ⅓), (.65, .25, .10) or (.90, .05, .05). All three filters keep the assignment rule.

The optional PyTorch study uses 11 public or own-team inputs, two 32-unit ReLU layers and a legal-action mask. The three networks share initialization and measured contract intervals within a fit. They all delegate routes to the same offline table. Cloning uses 160 Adam steps on teacher labels. Neural fitted Q uses six frozen target rounds of 25 steps on measured returns. Fine-tuning starts with 80 cloning steps and uses the same fitted Q schedule with 0.2 times auxiliary teacher cross-entropy. That arm gets more gradient steps. Neural methods see finer features than the table. Each policy is restored from numeric weights before evaluation. The unlabelled run is tested for invariance to changing the demonstration. No GPU, LLM, executable model files or internet calls are used during the experiment.

| Policy | Normal | Reversed | Dry |
| --- | ---: | ---: | ---: |
| Weather | .307 | .333 | .318 |
| Bids | .500 | .500 | .500 |
| Filter, equal prior | .130 | .954 | .891 |
| Filter, .65 normal | .286 | .936 | .664 |
| Filter, .90 normal | .479 | .806 | .500 |
| Table imitation | .431 | .447 | .426 |
| Table options | .342 | .378 | .331 |
| Neural cloning | .461 | .492 | .475 |
| Neural fitted Q | .358 | .385 | .368 |
| Supervised then Q with prior | .396 | .458 | .415 |

A .90 normal prior reduced the stable-weather shortfall to .021 against bids (paired interval .009–.034) while gaining .306 (.275–.335) in reversed weather. This prior never gained in dry weather. The route filter is useful when there is a credible risk of shift and a measurable consequence of the choice. Keep fixed bids available as the ordinary control.

On normal maps the fine-tuned policy beat pure neural fitted Q by .038 (.001–.073) and lost .065 (.035–.095) to neural cloning. Each of the three fits exhibited the latter ordering. We therefore keep cloning as an independent candidate and avoid assuming that continued TD training improves a useful demonstration. The intervals resample maps conditional on the three fitted models. They do not quantify variation across an unlimited population of training runs. Five seconds of aggregate training and 21.5 seconds of evaluation were measured on the CPU with one Torch thread, excluding process start and reporting. Cross-platform floating-point reproducibility is not guaranteed.
