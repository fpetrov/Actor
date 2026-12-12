# Native social panel

Protocol fixed after feasibility seeds 651, 652 and launcher 655 and before
opening any of the 12 evaluation rooms. All seats use the same treatment.
One independent unit is a start seed. A channel setting governs which voices
the **authority** delivers (including the behaviour of NPCs). All treatments
may call a meeting and vote. Silent suppresses generated player utterances
only. It does not turn off sight, the bell, NPCs or work. Repeat is an
independent A/A execution, not a second seed.

Primary comparisons are meeting, local and both against personal on village
wins and final villager role Brier score. Also compare the same two measures
of interest under memory alternatives and silence, and report the repeat
spread. The primary scale is one score per room. Additional metrics are
descriptive and include response, prediction of who can hear, overhearing,
claims, calibration, switches, coalitions, support and survival. A predicted
audience is fixed before sending. Exact alignment is limited to unambiguous
signatures. A change in suspicion measures influence on the observer.
Only a ballot after the shift can count as matching it. Correct attribution
scores the hidden identity, not the literal truth of an alibi.

Shuffle arms within each seed using the specified independent order seed.
Commit a cell only after all players report the same authoritative outcome
and native error checks pass. Stop on a mismatch. Retain failed attempts
separately. Do not discard inconvenient games or add seeds based on outcomes.
No policy is updated during the panel. Bootstrap whole paired seeds. Report
undefined rates without converting lack of exposure into perfect accuracy.
Wall time and scheduling can vary despite deterministic initial worlds.

```sh
python scripts/vigil_matrix.py run --player "$PLAYER" --config experiments/vigil-social/channels.json --root build/panel
python scripts/vigil_matrix.py score --config experiments/vigil-social/channels.json --root build/panel --output build/scores
```

The first command resumes by verifying existing finished cells. The root
contains private participant diagnostics and should never be published.
The second command only reads local data and writes aggregate results.


## Native comparison of strategy, prompts, effort and return models

This is a **separate** panel. Freeze the [language records](../../docs/research/counsel.md)
and [agent arms](agents.json) before training. All 16 policies receive the same personal
channels and evidence memory. Include every completed language strategy, including
the Qwen order controls. The primary outcomes are village wins and correct votes per
civilian relative to rules. The random policy samples uniformly among the same legal
social choices. It cannot issue commands outside the mask or change direct sightings.
Track how often the intervention reaches a decision and changes the default. A change
in task score is not a change in the game policy. A given model's strategic choices
are reused across starts. The study describes their deployment, conditional on one
generation per strategy, and cannot measure within-model sampling variation.

Training starts 800–823 are for exploration only. With 80% probability a player
samples uniformly from the current valid social labels, otherwise they use the rule.
There is one independent policy random stream per seat and start index. The agent
does not receive the authority's seed. After the watch, fit 10 synchronous passes
of tabular Q over intention transitions. Each completed match supplies +1 for
victory or −1 for defeat, subject to +0.25/−0.25 for a confirmed correct/incorrect
civilian ballot, zero for abstention and −0.05 for an unsuccessful attempt to speak.
Unit discount, no reward from language preferences. Discard unsupported actions
from fitting and continuation estimates. This can truncate the credit horizon.
A choice needs at least two options supported on at least two different starts
each, with unequal estimates. Fall back to a plurality vote of four teachers
(Terra, Sol, Astra at low effort, direct Qwen) for hybrid and to ordinary rules for Q.
Ties in the teacher vote use the first tied option in the local mask. The ensemble
is also evaluated alone. Write and reload a data-only checkpoint before evaluation.

```sh
python scripts/vigil_social.py --player "$PLAYER" --channels personal --guide explore \
  --seats 4 --seconds 285 --seeds 800 801 802 803 804 805 806 807 808 809 810 811 \
  812 813 814 815 816 817 818 819 820 821 822 823 --output build/social-train
python scripts/vigil_guides.py --train build/social-train --output build/social-fit
python scripts/vigil_matrix.py run --player "$PLAYER" --config experiments/vigil-social/agents.json \
  --decisions docs/research/results/counsel-v1 --fitted build/social-fit --root build/agents
python scripts/vigil_matrix.py score --config experiments/vigil-social/agents.json \
  --root build/agents --output build/agents-scores
```

The evaluation seeds 840–847 are held out by the loader. Same-start comparisons
use whole game blocks. Avoid reading p-values into exploratory differences with
eight starts and many combinations. Repeated votes on one start cannot enlarge
the number of independent samples. If a cell is incomplete, keep the failed
folder separately before resuming that exact condition.


## Local inference on a moving game clock

A smaller [live panel](live.json) compares four different speech selectors on
four unused starts. Every arm uses the same evidence memory, movement and
ballot rules. The cached arm looks up direct Qwen answers, with the same
emergency exclusions as the live arms. Actual local scoring adds eight finite
facts from the current observer. Measure the number of answers still
applicable, response time including backlog, attempts dropped, and measured
tokens per usable answer. Use room wins, confirmed actions and vote accuracy
as descriptive outcomes. A single processor worker serves separate forward
passes in order. Direct and cyclic scoring share the same weights.

```sh
HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false python scripts/vigil_matrix.py run \
  --player "$PLAYER" --config experiments/vigil-social/live.json --device mps \
  --local "$QWEN" --decisions docs/research/results/counsel-v1 --root build/live
python scripts/vigil_matrix.py score --config experiments/vigil-social/live.json \
  --root build/live --output build/live-scores
```

Use `--device cpu` on hosts without Metal. Each live player gets at most six
decisions with a 0.9 second deadline. The game can progress while the local
model is running. We separately account for a warmup before joining.
The observed deadline starts on request. A label must also be current on
the next available frame. Under load a completed forward can still miss a
valid opportunity. Track all forwards, including abandoned results. Cyclic
scoring is one decision with multiple forwards. No prompted names, message
text, role labels of other players or conversation history go to the model.
