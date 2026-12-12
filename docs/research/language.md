# Language guidance under a fixed budget

[Study](../../experiments/language/v1.json) · [choice records](results/language-v1/answers.json) · [providers](results/language-v1/sources.json) · [full results](results/language-v1/report.json) · [hashes](results/language-v1/manifest.json)

## Replay without credentials, models or network access

Install the runtime (Python 3.12+) and use an unused run directory. The client checks the archived inputs, regenerates all tasks and fitted values, scores the recorded letters, plays **3,456** races and checks both the aggregate and the byte digest of every match row before publishing a completion manifest.

```sh
actor-research language --config experiments/language/v1.json \
  --replay docs/research/results/language-v1 --output build/language-replay
actor-research verify build/language-replay
```

Seeds 91000–91255 supply 256 exploration matches for the [Relay learner](relay.md). Validation uses 48 other maps, both sides, one opponent (bidding with forecast-based routing). Testing uses 96 unseen maps with both sides and that same opponent. Each test win earns one point, a tie half. We report paired map bootstrap intervals conditional on a single trained policy and frozen choices. Comparing many arms increases the chance of apparent effects. A control with identical play on symmetric maps will score .5 in draws.

## What the model actually controls

* **Planner** chooses among four prewritten contract policies from their descriptions. The low-level path policy is the same offline learner throughout. The descriptions contain no test outcomes.
* **Teacher** assigns a runner to a supply on eight distinct opening keys from training, with costs and tie rules. The key compresses the state. A supervised table overrides high-level Q only when it has a legal label. The fallback still uses learned values or a short route heuristic. Coverage depends on which decisions are reached.
* **Critic** selects a checkpoint from anonymous validation records showing wins, draws and losses. The binding order differs from the planner's. Maximizing this criterion can be computed exactly, so a numeric selector is a useful control and cheaper than an additional call.
* **Diagnostics** generate two small items per [ability](literature.md) plus paired belief and action checks. These use the MTGBench taxonomy as inspiration. They have neither the task difficulty nor the interactive protocol of the source benchmark. A tone label is an authored proxy. `recent` intentionally removes necessary evidence from six items. Accuracy there includes guesses. `ledger` compresses the relevant information by construction.

Every arm received the same frozen prompts within a condition. Each cloud probe saw all 32 questions in a single tool-free structured batch. This allows cross-item influence. Local inference scored each item separately. There is no free-text output in the dataset. The eight examples affect demonstrations only. No critic score is added to rewards. Prompt text, scoring and execution are in [cognition](../../runtime/actor_research/cognition.py), [guidance](../../runtime/actor_research/guidance.py), [providers](../../runtime/actor_research/providers.py) and [study code](../../runtime/actor_research/language.py).

## Results on 2026-12-12

The [official model list](https://learn.chatgpt.com/docs/app-server#list-models-modellist) for this account and installed SDK did not list `gpt-6.3-astra` or `gpt-6.2-sol`, including hidden entries. No requests were made to those IDs. The following versions were measured separately. Treat aliases and their availability as run-specific. Base style asks the solver to distinguish evidence from claims. Base memory keeps the full log. The latency column includes preparation and cleanup for one cloud batch or all 32 local scores, excluding one-time local loading.

| Model and intervention | Diagnostics /22 | Labels /8 | Planner | Critic | Points with labels | Tokens | Seconds |
| --- | ---: | ---: | --- | --- | ---: | ---: | ---: |
| gpt-6.1-terra low | 22 | 7 | Q | Joint | .417 | 5152 | 8.53 |
| gpt-6.1-terra high | 22 | 8 | Q | Joint | .380 | 5433 | 13.92 |
| gpt-6.1-sol low | 22 | 8 | Q | Joint | .380 | 5576 | 17.17 |
| gpt-6.1-sol high | 22 | 8 | Q | Joint | .380 | 5992 | 25.15 |
| gpt-6-astra low | 22 | 8 | Q | Joint | .380 | 5515 | 15.77 |
| gpt-6-astra high | 22 | 8 | Q | Joint | .380 | 5898 | 23.31 |
| Terra low, brief | 21 | 7 | Q | Joint | .417 | 5132 | 7.57 |
| Terra low, recent | 19 | 7 | Q | Joint | .375 | 5042 | 7.94 |
| Qwen3-0.6B | 11 | 2 | Q | Nearest | .255 | 4632 | 7.07 |
| Qwen, brief | 12 | 2 | Q | Joint | .255 | 3992 | 6.51 |
| Qwen, recent | 11 | 2 | Q | Nearest | .255 | 4522 | 7.14 |
| Qwen, ledger | 11 | 2 | Q | Nearest | .255 | 4569 | 7.21 |
| Qwen, rotated choices | 9 | 6 | Inverse | Q | .307 | 4632 | 7.23 |

| Frozen policy | W / D / L | Points | Difference from Q, 95% interval |
| --- | --- | ---: | --- |
| Option Q | 28 / 54 / 110 | .286 | reference |
| Independent nearest | 18 / 80 / 94 | .302 | +.016 [−.073, .099] |
| Joint allocation | 0 / 192 / 0 | .500 | +.214 [.141, .286] |
| Inverse allocation | 4 / 2 / 186 | .026 | −.260 [−.339, −.188] |
| Eight rule labels on Q | 32 / 82 / 78 | .380 | +.094 [.042, .151] |

The joint policy exactly matched the rival in all 192 games. Model selection by validation found the same policy as a numeric selector in all eight remote batches. The fixed-order planner always chose Q. This could reflect position bias or prompt framing. Rotating options changed Qwen's planner and critic selections. Its correct label count rose from two to six. Qwen chose A in 23 of 32 base items and 27 of 32 rotated items. Test option order and calibration before letting a small scorer control actions. For these data the operational choice is to compare strategies by validation, keep masked tactical policies local and test demonstrations independently. These findings do not rank the model families.

Eight correct assignment labels matched the rule teacher and covered 23.93% of eligible upper-level decisions. Terra low with seven correct covered 24.85%, gaining .130 points over Q [.078, .188]. One disagreement can help in a compressed state shared by multiple underlying situations. The eight labels, this ordering, only two items per ability and one response per condition cannot establish a reasoning-effort effect. More discriminating tests should vary witness access, dependence and conflicting reports. The live Vigil outcome remains a separate question.

## Fresh runs

Defaults make no provider calls. Add `--local PATH` after installing `runtime[local-model]` and running `python scripts/fetch_local_qwen.py --output PATH`. The installer expects a new dedicated directory or previously verified files. It streams about 1.52 GB and checks pinned lengths and SHA-256 digests. The [Qwen model card](https://huggingface.co/Qwen/Qwen3-0.6B) describes non-thinking mode. We used the pinned snapshot, verified safetensors, two CPU threads, no remote code, 32-bit weights and next-token letter comparisons. A two-item smoke run peaked at 2.75 GB RSS on the M3 Pro. The runtime reports local input tokens and zero generated tokens.

With `runtime[codex]` and an authenticated provider, `--allow-remote` opts into a fresh run. Remove `--replay` and provide a new output directory. The v1 bound is eight requests, 90 s each and **stop before the next call** after 46,000 measured tokens. The final request can cross that threshold. An error, missing usage or unexpected tool telemetry stops subsequent requests. No automatic retry. The recorded run used 39,718 input tokens (including 2,816 cached), 4,022 output tokens and 43,740 total. A verified price was unavailable. No amount in currency is imputed. For online research use separate run budgets and keep raw runs private. Never send real room text through these generated test prompts.

## Does position correction generalize?

When local scores prefer a particular first letter, shifting every answer through every position and averaging logits by **meaning** cancels an additive position bias. It cannot force the semantic ranking to be correct. `cycle: true` is available only for the local scorer. Ties use the option text so an exact tie is stable across cyclic shifts. Each scored question now needs as many forward passes as answer choices.

[First comparison](results/language-order/report.json) · [fresh split](results/language-holdout/report.json). Use the replay command above with `order` or `holdout` in both file names. The first comparison reuses the v1 prompts. The second draws new questions, fits on maps 94000–94255, validates on 95000–95047 and tests on 96000–96095. Each row covers 32 choices and 192 test races.

| Split | Scoring | Diagnostics /22 | Labels /8 | Points with labels | Input tokens | Seconds |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Original | Direct | 11 | 2 | .255 | 4632 | 7.04 |
| Original | Cyclic | 9 | 4 | .193 | 12584 | 18.91 |
| Fresh | Direct | 12 | 6 | .245 | 4659 | 7.18 |
| Fresh | Direct after one shift | 10 | 2 | .359 | 4659 | 6.93 |
| Fresh | Cyclic | 9 | 5 | .365 | 12648 | 18.82 |

On **both splits** shifting the input by one position before cyclic scoring preserved 32/32 meanings. Only 15/32 matched direct scoring in the original order on each split. Cyclic scoring chose the deliberately bad inverse strategy as both planner and critic on each split. Its demonstration effect versus direct scoring changed sign, with roughly 2.7 times the input. Keep it as a robustness probe. There is no case here for enabling it by default or delegating an irreversible action to this scorer alone.
