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

## Does an affordable mirror help during an actual investigation?

Fix [inquiry.json](inquiry.json) before collecting the sample. This panel requires the 1.3.0 Vigil extension, with identical player and server builds across all arms, twelve held-out starts (1010–1021) and five arms. Starts 1000–1004 are reserved for development. The [catalogue calculation](../../docs/research/supply.md) ignores time and supplies from workshops. The actual game uses automatic field resupply including workshops and charges real travel time.

The first and then every other entry in the sorted public directory can finance an inquiry if civilian, with no access to other allegiances. Keep observed commitments to ring or fetch a bandage. Start a field contract before .50 of the day, attempt the last workshop payment before .525, start an exchange before .65, reconsider the price after each verified payment. Any civilian with a mirror may use it on a visible participant. The alternatives use a single shop purchase (`purchase`), least coins (`frugal`) or fewest station visits (`express`). The selection rule for a visible target is common. Other profiles here retain ordinary behaviour.

Primary measure is the number of identified mirror findings available to a voter by their own successful ballot in that day. Measure separately the number acquired, actual checks, marks, clear findings, expenses on the procurement path, transactions, public or local mirror reports and alibis. A claim does not require a real finding. Anonymous outcomes inform no voter about identity. Secondary outcomes include civilian survival, voting, rescues, orders, wins and postgame Brier score. The standard and repeat arms estimate natural scheduling variation. Pair each intervention with standard, and compare frugal with express directly on matched starts. A gain in purchasing power may increase costs or endanger the rescuers. Do not make the intervention a general default based only on the number of successful acquisitions.

The first command resumes by verifying existing finished cells. The root
contains private participant diagnostics and should never be published.
The second command only reads local data and writes aggregate results.


### Pre-evaluation correction after feasibility tests

Starts 1000–1002 used the express policy with the usual meeting.
Starts 1003 and 1004 disabled ringing. In the latter game a participant
spent 13 coins, obtained a mirror and inspected someone, yet the action
log recorded a cancelled purchase. The newly available check could
preempt processing the purchase receipt. Revision `e28aa17` adds a
threshold of 72 while purchasing or selecting, preserving their original
selection priorities. Threats, injuries, new phases and deadlines can
still interrupt those actions. This applies equally to the comparison
arms. A found mirror can require selection in any arm.

Before opening the 1010–1021 panel, verify this correction on development
starts. Add a secondary inventory check for attempted exchanges, recording
only the product and ingredients, the cost and mirror count change. Keep
unconfirmed changes, unchanged balances and ambiguous deltas separate.
Do not redefine success or the primary vote endpoint. Do not disable
meetings in any evaluation arm. Reducing the time to purchase may limit
the effects of all three policies, which is itself an informative result.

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


## Additional private replay

This is a **post hoc** diagnostic. It leaves the registered outcomes in the
original report unchanged. Score the complete cohort with the recorded
runner first. Then use a checkout containing `vigil_debrief.py`.

```sh
python scripts/vigil_debrief.py --root build/agents --scores build/agents-scores \
  --output build/agents-beliefs
```

The reader verifies the original score and every per-start manifest, checks
that the grade can be reproduced from exactly these players, then replays
each personal stream of semantic receipts. It compares each change in trust,
suspicion and probability with what that player logged. A dropped receipt
excludes **the whole game** from evidence and commitment diagnostics.
Role outcomes and survival times remain countable. See `incomplete_ledgers`.
Compute probabilities from receipt types alone. Stored posteriors and
the hidden identity of the marked player only enter scoring or verification.

- `replay_*` compares four memory rules on the same received evidence, holding
  subsequent words and actions fixed. `effect_*` measures the increase in
  multiclass Brier loss when removing a particular source of evidence.
  Repeated claims, overheard words, denials and council testimony may overlap.
  A positive value means the original information helped in this replay.
  `sensitive_*` counts confirmed nonempty ballots that matched the original
  suspect and lost that support after removal. `misled_*` restricts that
  count to mistakes. This does not identify the result of playing without
  a channel or the intent of a speaker.
- Before a vote the observer can try to estimate another player's posterior.
  Start that hypothetical listener as a civilian. Compare the prior, the
  observer's own beliefs after eliminating the listener, treating every
  utterance the observer heard as shared, and using only public council
  testimony or words the listener wrote or was addressed in. The third
  method even projects private asides, as a negative control **in replay**.
  No method gets the listener's private evidence or ballot as input. Score
  on ordered pairs of civilians with a confirmed vote on the same day.
  A vote can be an abstention. The observer and listener cutoffs are their
  own last observations before attempting those votes. The target is that
  listener's estimated distribution, not the true allegiance of each player.
- `pledges_*` requires a directed offer, successful acceptance and an echo
  in the same private stream on that day. Each may get credit for one
  consistent subsequent confirmed action that day. Never reuse an action.
  Reaching the belfry alone does not count as ringing the bell. Count
  accompaniment only with a unique possible ally. Missing echoes and
  ambiguous escorts are explicit. The action may also have been useful
  without the conversation. `rescued_caller` requires the caller to identify
  themselves as injured and the confirmed patient to match.

Rates pool eligible observations. Paired differences give equal weight to
each eligible start and use the same seed bootstrap as the primary panel.
One eligible game has no interval. No eligible observations give a null rate.
Publish only `config.json`, `manifest.json`, `report.json` and `blocks.json`.
The latter contains counts and sums per start without transcripts, seat
keys or message records.


## Listener modelling and joint work

[coordination.json](coordination.json) fixes a 2 × 2 experiment with one
additional independent repeat of the reference. Use four seats, personal
channels, evidence memory, concurrent local speech, renewable navigation
and the ordinary council schedule. No remote calls, language tables,
learned selectors or tuning on these starts. Keep feasibility checks
outside starts 920–935. Run 80 native rooms, up to 285 seconds per player.
All seats receive the same variant, including the marked traveller.

| Conduct | Choice of audience | Coordination of field work |
| --- | --- | --- |
| `standard` and `repeat` | Closest eligible recipient, quietest mode | Invite for supplies first and watch second |
| `audience` | [Forecast](../../docs/research/testimony.md#choosing-an-audience-during-a-watch) testimony uptake and use it when selecting a cover | Standard |
| `partners` | Standard | Invite a scout and a bell keeper first. Observe at most three seconds at a charged altar, defer to a credible volunteer until clock 0.64, designate a single follower and withdraw from a visible identified suspect |
| `combined` | Forecast | Coordinate |

The audience intervention includes an opportunity for an early private
bluff and different disclosure choices. It is a test of that policy as a
whole. The work intervention includes the invitation order. An individual's
decision to hesitate at a meeting is still their own. An offer without a
matching acceptance never delegates the bell. Multiple identical reports
from one speaker do not justify a route change.

Primary contrasts use **village wins** and **correct votes per controlled
civilian**. Average the two differences for each factor on each seed,
holding the other factor constant. Report the interaction as the difference
between its two simple effects. Use paired whole-start bootstrap intervals
for each contrast. Keep standard vs repeat as a diagnostic for variability,
excluded from the factorial calculation. Compare the combined treatment
against standard separately. The five game outcomes for one seed are a
single block. Consider uncertainty, sparse opportunities and opposite
effects for different roles before changing installed behaviour.

Secondary diagnostics include Brier score, survival, local lines,
successful bluffs and avoidance actions, job interruptions, confirmed
operations per minute, work share, [pause causes](../../docs/autonomy.md#where-did-an-agents-time-go)
and escort target checks. `covert_claims` counts confirmed covert messages.
It cannot certify that the other person believed one. `identified_avoidance`
requires the confirmed route's avoided identity to match the marked role
after play. `bell_delegated_s`, `covering_post_s` and `backup_due_s` count
time where the conditions held, using a 0.5 s cap between successive local
observations. These may overlap with work. `wait_guard` and `wait_delegate`
are actual pauses in decision execution.

```sh
python scripts/vigil_matrix.py run --player "$PLAYER" --config experiments/vigil-social/coordination.json \
  --root build/coordination
python scripts/vigil_matrix.py score --config experiments/vigil-social/coordination.json \
  --root build/coordination --output build/coordination-scores
python scripts/vigil_debrief.py --root build/coordination --scores build/coordination-scores \
  --output build/coordination-beliefs
```

For a single unscored trial, pass `--conduct combined` to `vigil_social.py`.
The run and scoring commands must use the same source snapshot. Any
change in runner, build, protocol or teaching data needs a fresh root.

## Which side benefits from route renewal?

The earlier eight [route trials](../../docs/research/tactics.md#can-renewing-a-route-backfire)
changed both sides together. A [separate factorial comparison](routes.json)
uses new starts 980–991 with normal autonomous dialogue, personal channels,
evidence memory and no language selector. Each start includes locked
routes, a locked repeat for timing sensitivity, village-only renewal,
marked-only renewal and renewal for everyone. The player computes
eligibility from its own allegiance. No other role is disclosed.

Primary measures are village win, controlled civilian survival and waiting
after an interrupted objective has been retired. Also record recovery,
total time waiting, confirmed operations per minute by team, attacks,
rescues and the number of eligible, revisited and successful route jobs.
A repeated goal counts as a new decision only for the same owner,
episode, generation segment and incident key, linked to one earlier
eligible cancellation. The scorer checks the private links and totals.
An injured character may recover within the same night. Time awaiting
treatment is not the same as time without any eligible job.

Report paired marginal effects and their interaction for the two toggles.
The repeat cannot increase the number of independent starts. A switch
to one side changes the response of the other. The social controller in
this study differs from the earlier nonspeaking control.

```sh
python scripts/vigil_matrix.py run --player "$PLAYER" --config experiments/vigil-social/routes.json --root build/renew
python scripts/vigil_matrix.py score --config experiments/vigil-social/routes.json --root build/renew --output build/renew-scores
```

## Held-out timing and private memory

The [channel study](../../docs/research/channels.md) on 702–713 produced a
large advantage in village wins for the last four accusations with several
confident errors. Those data are now development data for this follow-up.
The disadvantage of the marked player may depend on *when* deception is
allowed. The new [timing panel](timing.json) covers 1260–1271, twelve
previously unused starts, all personal channels, the same four clients per
watch and the 1.3.0 game build. Use the registered order within each start.
No external calls, training, extra runs based on the results or pooling
with 702–713. An unscored integration trial on 1258–1259 is allowed.

Cross evidence versus the last four accusations with two opening strategies.
The marked participant can propose a fabricated report either with less than
17 seconds left at the fire or on their first ordinary turn. A turn still
requires the normal speaker stagger and cooldown. The same defence,
consistency, audience and deliberate silence checks apply. No extra sensory
input is provided. The conduct flag has no effect on civilians. The primary
replication is recent minus evidence under usual timing in village wins and
confirmed correct votes per civilian. The primary stress test is that same
difference under early timing minus the ordinary difference. Negative values
indicate a loss of the recency advantage. Compare the two timing settings
within each memory, report the interaction with whole-start paired intervals
and check actual first-speaker order before attributing any changes to it.
An earlier opportunity need not lead to an earlier successful report.

Also report incorrect confirmed votes and abstentions separately per
civilian, marked statements followed by a false switch, survival and final
Brier score. A missing confirmed vote counts toward neither incorrect votes
nor abstentions. For diagnosis, record the number of civilian voters who
received a first-hand identification before voting, the first explicit
report in their council, and whether another civilian repeated its target
before their vote. As a sensitivity check, remove the marked player's words
from personal histories and then remove all third-party words, leaving echoes
and personal sightings in place. Report which nonempty ballots lose support.
These deletions leave other players' behaviour untouched.

## Rechecking native process logs

Keep each authority and guest log inside the corresponding private room
folder. Run the check on the same host after scoring. The reader can use
the current audit script with an older frozen runner.

```sh
python scripts/vigil_audit.py --root build/panel --scores build/scores --output build/logs
```

The audit first verifies the published config, the expected set of
seed × arm manifest digests and each cell's checksummed files. It checks
the precise guest count, distinct process logs, service acknowledgements
and native error signatures. Every scored game is required. A fault stops
the audit before it can issue an output manifest. The combined digest
covers the ordered process hashes alongside the cell manifests. Compare
that digest only across rescans of the same logs. A fresh launch produces
different raw content. See the [first check](../../docs/research/results/vigil-channel-logs/report.json).

The separate `--history history.json` mode accepts an explicit list of
legacy room folders under `--root`. It counts guests and rooms with errors,
keeping affected rooms in the denominator. Its purpose is to diagnose the
old experiments. It cannot certify successful gameplay or replace the
scorer. Both modes export aggregates. Raw logs can contain room identifiers
and participant messages and must stay private.

## Repeating deadline tests with a known source tree

The initial CPU and Metal [development timing](../../docs/research/counsel.md) records include a hash of an intermediate version of `actor_research.live` for which no committed copy was found. Keep these observations separate. Before collecting replacements, fix the source and the order of eight fresh interpreters to CPU, Metal, Metal, CPU, Metal, CPU, CPU, Metal. Use the same laptop, fp32 on CPU with two threads, fp16 on Metal, one model per launch and no deliberate eviction of system caches.

Each launch measures loading and a first four-request burst separately. Submit four simultaneous finite social choices after warming, for each of the four rotations of their arrival order. Then repeat the rotations with label cycling. The primary outcome is how many of the 64 decisions per device and method finish within 900 ms, including the wait behind earlier decisions. Report the response by slot and by launch, the median and p95, measured input tokens and agreement of actions in adjacent paired launches. Count deadlines on saved microsecond-resolution timestamps. Check all 47 reference labels and the subset of 35 action choices. These are repeated measurements of the same four prompts. No vote, gameplay effect or general inference quality follows from meeting the deadline. Precision varies with device and the two methods always run in the same order within an interpreter.

```sh
python scripts/vigil_queue.py --local "$QWEN" --output build/queue
python scripts/vigil_queue.py --replay build/queue --output build/queue-replay
actor-research match build/queue build/queue-replay --include rows.json
```

Fresh measurement requires local weights, working Metal and the optional `local-model` dependencies. The sibling `build/queue-processes` directory retains all eight original manifests. Replay needs the aggregate archive and recorded bursts only.

## Reusing an instruction, with no conversation history

The fourth turn missed the CPU deadline in all sixteen warmed direct bursts in [the replication](../../docs/research/results/vigil-queue/report.json). A development probe on four examples tested standard PyTorch attention, restricting the output projection to letters, and reusing the 71-token instruction alone. With the existing attention and output projection, three warmed CPU groups took 0.967–0.990 s in full and 0.756–0.876 s with instruction reuse. The same split on Metal changed the individual logits by up to 0.078125. The alternative attention backend changed them by up to 0.109375. Restricting the output projection saved little time on these inputs. Keep both original operations for the declared comparison.

[Comparison code](../../scripts/vigil_prefix.py) uses one local Qwen3-0.6B instance per device. Compare the original path with an immutable cache of the public system instruction. Construct it in a separate pass from system text alone. Validate the token boundary for each question. Copy keys and values into a fresh cache before processing private input. Do not reuse a cache that has ever seen a user token. Count each logical input once, including the reused tokens. Calculate the reusable subset separately.

Measure CPU and Metal independently. After a cold four-request burst on each path, alternate order ABBA BAAB twice per method, with A denoting the original path first and B the reusable path first. Rotate the four questions on each pair. Compare direct and label-cycled answers and their deadlines separately. Count 64 attempts per method and path. Vary eight binary flags in four predefined combinations for each of 35 situations, including intentionally unlikely combinations as numeric stress cases. Also check the 47 synthetic reference prompts without flags. After those 187 comparisons, repeat the final 35 private turns in reverse order. All inputs are synthetic, with no access to actual guests.

Require zero changed actions in the 187 checks, all paired bursts and all 35 repeats for a device to qualify. Time savings also require at least one extra on-time choice under either method and no fewer under the other. A changed decision disqualifies a transparent substitution on that device, even if faster. This checks a finite sample of labels. Logits need not match and equivalence on arbitrary inputs remains unproven.

```sh
python scripts/vigil_prefix.py --local "$QWEN" --device cpu --output build/header-cpu
python scripts/vigil_prefix.py --local "$QWEN" --device mps --output build/header-metal
python scripts/vigil_prefix.py --replay build/header-cpu --output build/header-replay
```

## Who made the allegation and what did they claim to see?

The [registered feature sets](claims.json) follow inspection of the channel comparison and the speech selection code. The marked player's standard deliberate cover story uses a rune report. Witnesses can describe multiple types of encounter. A classifier could exploit this asymmetry without learning a general skill. Freeze the design before scoring the strategy panel. No evaluation scores or player receipts from that panel were used to choose the features.

- Fit on the nine conditions of `channels` only, grouped by twelve starts. Use one row per confirmed civilian ballot, including abstentions. Stop at the revision on which the player chose the vote. Exclude any ballot preceded by a verified private identification or clearance, since that evidence overrides social inference. Eliminate the observer from the candidates. Require a complete ledger and a four-player watch. The only supervised target is the actual hidden seat after the match.
- Use binary features from received speech, ignoring one's own echoes. `support` includes any firsthand identification of the candidate, endorsement or relay, denial, or alibi. `source` adds multiple distinct first-person witnesses, a resident witness outside the player roster, testimony given by the candidate, whether the candidate named the listener, and conflicting first-person identifications or alibis. `order` records authorship and target of the first delivered firsthand council allegation on that day. `story` distinguishes a rune account from other sight claims for the alleged target and for the speaker. No names, positions, seat indices, role, authority state, policy arm or outcome may enter the feature columns. The ordering of the candidate rows has no effect. Repeat endorsements alone cannot increase a column.
- Train a shared conditional logit model per feature set. Minimize mean negative log probability of the true seat plus 0.01 times the squared norm using 320 deterministic full-batch updates from zero. Publish coefficients and a pooled histogram of unlabeled feature patterns with target frequencies, without timestamps, seats, messages, start identifiers or links to individuals. Verify the original model by fitting again from this histogram.
- The primary comparison on the separate `agents` panel is the change in role Brier score for `attributed` versus `evidence` on eligible ballots. Lower is better. The main diagnostic is `story` versus `attributed`. Repeat both on `coordination`. Stress-test order dependence in `timing`. Compare with uniform probabilities and the recent-claims rule. Recompute `story` and `full` after mapping every first-person sight claim to the same public rune wording. This changes only the observer's interpretation. It does not simulate how a whole room would react to other dialogue.
- Pool eligible votes within each start and pair the starts. Report missing exposure, choices over threshold 0.64, correct and mistaken choices and abstentions. A tie has no vote. These shadow choices are never counted as actual outcomes. Use a learned rule for a live trial only if the primary Brier contrast favours it in both independent panels without an increase in the number of mistaken votes. The story and order variants remain diagnostic regardless of apparent gains.

### Ambiguous Metal decisions

One Metal choice changed at index 112 with the original two highest scores tied. The largest absolute change among the first 187 comparisons was 0.125. Test the following mitigation as a **new** policy. If the leading margin of a split forward is at most 0.25, recompute in full and charge both passes. For a cyclic choice use the margin after averaging and recompute every rotation together. The threshold is twice the observed maximum drift. It is an empirical guard, with no guarantee for new prompts.

Reuse the paired four-turn design, then evaluate all 187 prior inputs and 140 additional inputs from flag patterns 10011011, 00011010, 11111001 and 01000101. Repeat the last 35 in reverse. Report all changes, recheck counts, tokens and deadline coverage. Require zero changes, no net losses by method and at least one extra timely decision before considering integration. The comparison is on Metal only, after selecting the threshold from the earlier run.

```sh
python scripts/vigil_margin.py --local "$QWEN" --output build/margin
python scripts/vigil_margin.py --replay build/margin --output build/margin-again
```

## Spoken form and actual earshot

The `channels` cohort motivated the form selector in `0de1768`. Apply the same selector without retuning to all 128 `agents` matches as a held-out check. Both recorded clients used the original frozen vocabulary and the same selection equation. Require the complete score, trajectory seals, native logs and exact self-echoes. Count equal form slots after the first within each listener, room, game day, street or council, and intention. Ignore the inserted name or landmark. Exclude the listener's own echo, NPC talk and private sightings. Keep the formal server accusation separate. Room-level pooling measures traffic even if the two senders never met.

The primary check requires the largest possible new repeat count across non-formal listener receipts to be lower than the smallest possible original count. A listener may have heard a subset of a player's successive cries. Take extrema over every possible subset of the observed size, keeping each sender's actual number of successful calls. Do not use a global timestamp to align listeners. These are identification bounds conditional on the fixed deliveries. No inference on wins, real human perception or timing follows from them.

## Sensitivity check for strategy contrasts

Added during data collection, before examining aggregate strategy results. The original outcomes and panel remain fixed. Use `python scripts/vigil_contrasts.py` on the released scores. Analyze 15 variants versus rules plus nine direct comparisons. Those cover high versus low effort within the same model (three), brief versus evidence instructions (two), the two Qwen order variants versus direct Qwen, and hybrid versus Q or ensemble. For each pair compare village win and correct ballots per civilian on the same eight starts. Keep both outcomes and every pair in **one family of 48 exploratory comparisons**.

Recover the integer numerator for votes using three civilians per watch. [Swap treatment labels within each start](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.permutation_test.html) under the assumption that the paired labels are exchangeable under the null. Use the exact two-sided tail of the absolute sum, including ties. [Holm's step-down correction](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/p.adjust.html) covers the whole family. The smallest possible raw two-sided probability with eight nonzero pairs is 2/256. Even that would give an adjusted value of 0.375 for the smallest comparison. This design can describe differences and expose instability. It **cannot** establish superiority at a family-wise level of .05. Report sign counts and the range of means after removing one whole start. Check the originally scheduled paired bootstrap intervals separately. Do not interpret similar scores as statistical equivalence.

## Restricting the advice of a learned witness

[Separate follow-up](corroboration.json) to the failed no-extra-errors criterion. This check was designed **after** the strategy comparison. The earlier estimates and decision rule stand. Discovery used the 108 channel watches and 128 strategy watches, including an exploratory sweep from 0.64 to 0.95. No outcomes from coordination or timing were examined in selecting this procedure. Keep the derived model and cutoffs fixed for both of those panels. These are shadow ballots conditional on actual conversations. Exclude direct personal evidence as in the original [claim design](claims.json).

* `evidence` keeps the existing ballot at 0.64. `automatic` replaces it with the learned attributed choice at 0.64, repeating the original comparison for integrity.
* The other methods only supplement an abstention. `additional` uses attributed at 0.64, `high` at 0.90.
* `unanimous` uses only training counts. Sort the anonymous binary rows of candidates on exactly the attributed columns. Require an identical matrix in training, at least five recorded observations, one and only one winning **feature row** throughout those examples, and exactly one current candidate with that row. Five observations can share starts. Do not assume five independent matches.
* `guarded` additionally requires the unique attributed choice at 0.64 to agree with that row. It never changes an existing nonempty evidence vote.

Compare correct, mistaken and abstained votes by start. The primary rule `guarded` must add correct votes and add **no** mistaken votes in each evaluation panel to merit consideration as an optional live trial. Check whether a simple frequency table already makes the same choices. No evidence about the best threshold or about generalization to humans can be inferred from the discovery set. A fresh intervention must test any claim about resulting victories.

## What transfers from the learned social policy

[Transfer plan](transfer.json) fixed after reading the 128-watch [agent comparison](../../docs/research/counsel.md), before observing the new starts. In the earlier sample the learned table made more correct and more mistaken votes than rules. It selected both speech and ballots. Test the working hypothesis that the increase in correct votes comes mainly from intervening at the ballot, possibly by replacing abstentions. Speech can change who comes to the meeting and what others learn, including their later ballots.

Use the same four-seat authority and client for all arms of this new experiment. Target Vigil 1.3.0, personal channels, evidence memory, ordinary conduct and renewed routes. Rotate treatment order within each of 12 starts. Keep the historical 24-room 1.2.0 fit, all 35 prompts and action masks, and the minimum support unchanged. Only the explicit `transfer_*` guides permit this change of assembly. Their identities bind both builds, the fitted config, weights and semantic contract. Raw game outcomes, trajectories and new evaluation data never enter the decision table. Exclude pilots 1497–1499. Assess no absolute difference between clients on different starts.

The four cells use rules, Q only for speech including meetings, Q only for ballots, and Q for both. A skipped opportunity keeps the ordinary choice. A learned decision to abstain or remain silent counts as advice. Use the 12 starts as blocks for all three contrasts. The primary measure is correct ballots per villager. Compare the mean change from enabling Q at ballots, averaged over speech settings, with the corresponding speech effect. Also report their difference (ballot-only minus speech-only) and the difference of differences. Use paired starts and describe the interaction even when it opposes the main effects. For these four contrasts report two-sided paired sign flips and Holm correction as in the earlier study. If the ballot effect is positive but its advantage over the speech effect is uncertain, leave the attribution open.

Report corresponding changes in mistaken ballots and abstentions per villager, village wins, survival, role Brier, agreements, lines, share of active time and orders. Tabulate changed intentions, confirmed votes, withheld speech and exclusions from recorded proposals. Inspect whether changing speech also changed the number of ballots available. These are diagnostics. More mistaken votes or worse beliefs preclude recommending a default change based on the primary result alone. Multiple agents share the intervention, so estimates describe the whole room. The table needs no per-match language calls.

```sh
python scripts/vigil_matrix.py run --player "$PLAYER" --config experiments/vigil-social/transfer.json \
  --root build/transfer --fitted docs/research/results/vigil-social-fit
python scripts/vigil_matrix.py score --config experiments/vigil-social/transfer.json \
  --root build/transfer --output build/transfer-scores
```


### Sharing and privacy

[sharing.json](sharing.json) uses ordinary empty inventories. This [factorial comparison](../../docs/research/care.md#a-private-request-or-a-public-hint) changes whether the controller asks for and agrees to share a spare and whether a private reply is available. It applies the same availability observer in every arm. Read `exchange.contrasts.successful_rescues` in the report. `first` is the average effect of sharing, `second` of enabling aside, `open` and `personal` are effects of sharing in each channel set, and `sharing` compares private access while exchange is enabled.


### Check the sensitivity of the two factorial comparisons

In addition to the planned paired intervals, `python scripts/vigil_contrasts.py --panel coordination` and `--panel routes` give an exact sign-flip sensitivity check for bounded discrete outcomes. Use village victory and correct ballots per civilian for coordination, victory and survival for route renewal. Treat the two main effects, their interaction and the difference between the joint treatment and reference as one eight-contrast family per study. Each flip is applied to a complete start difference. Holm's adjustment includes zero effects. Exchangeability of signs is an additional assumption. Do not extend this calculation to waiting time measured continuously.

The repeat is kept out of both the factorial estimate and this family. The coordination calculation also reports the change in estimates if start 931 is removed in its entirety. This is where [host audio was switched off](../../docs/research/reproduce.md#как-запускать-матчи-без-звука) during the original run. These supplementary diagnostics were defined while that panel was running. They do not replace the original analysis.

## Do mirror policies choose different routes when professions rotate?

The [original inquiry](../../docs/research/supply.md#mirror-results-across-60-watches) placed all quote holders in two trades. Their completed field cards offered no materials for the mirror recipe. This motivates a new matched comparison on the 1.4.0 client. Keep that first study intact.

Freeze [professions.json](professions.json) before collecting its starts. Use twelve fresh seeds, 2262 through 2273, four seats, full personal speech, native movement, meetings and the ordinary village clock. The same three investigation programmes retain their budgets, role constraints, job priorities and target selection. Assign the profession of each seat as `(seed + zero-based lobby seat) % 6`. Thus each lobby position receives each profession twice. The agent's decision to start an inquiry is still based on its own first-hand information and public directory position. Eligibility can still vary across professions. The lobby, not the choice of investigators, is balanced. Reserve 2259–2261 for instrument checks.

The [observer](../../runtime/actor_research/markets.py) captures the first affordable plan proposed to each owner's planner. It records the owner's pocket contents, active hand, purse, clock and proposed first deal in that owner's private file. Other agents cannot read it. Compute competing plans only when the room has closed. Verify the chosen first step exactly. Count all seats that requested any quote, including seats with no affordable plan. Record which confirmed cards offer ingredients, whether the first bag has one, and the number of actual retail, material and recipe attempts.

Primary diagnostic is the number of first offers at which minimising cost and minimising visits select different first transactions on **the same bag**. Report by arm against the number of captured offers. The separate primary game outcome remains identified private findings by the owner's own vote. Compare each alternative with purchase and compare frugal directly with express using paired starts. Report whether one policy could afford a plan when buying direct was impossible. Count cancellations followed by a vote, confirmed spending, completed purchases, role outcomes and survival. Show sparse results as counts with the number of distinct starts. No causal comparison against the original panel, which has different seeds, software and professions. There is no untreated arm here. This is a test of policy separation during investigation, not of whether everyone should buy a mirror.

### What was available at the start of an empty field pause?

An additional descriptive measurement uses the same 36 profession games.
All three arms observe every seat. Nothing here changes the starting order,
spending policy, list of proposals, vote rule or the primary outcomes above.
The early two-room check stays separate. No data from this measurement
has yet been collected.

The [observer](../../runtime/actor_research/field_choices.py) reads the
same private frame that produced the empty agenda. It counts a field pause
once when at least one of nine immediate interactions was in the guest's
mask and the matching Skill was legal. The list is job, begin, salvage,
pickup, ring, transform, interact, rescue and torch. Exclude rescue without
a bandage and a transformed interaction still cooling down. Exclude free
movement, speech, menus, spending, travel and other controls requiring a
choice of arguments. Durations per control can overlap.

Group time separately for civilians by day and night. For marked roles split
daytime by whether all three runes have been found and night by human form,
cooldown, visible people and nobody visible, in that priority order. The
last two depend only on the nearby people available to the owner's adapter.
An empty list cannot establish that the area is empty. Report duration of
each stage, its share of field pauses without a goal, and duration starting
with any of these controls enabled. The base is measured in owner seconds.
If the denominator is empty report no rate.

The first observation says what the interface allowed when the decision was
made. It does not imply the control remained enabled, was a good choice or
would have succeeded. An unrelated authority change can invalidate it
before dispatch. The observer sends no commands. Each private summary must
reconcile with the independent Director interval counters. Only aggregate
seconds, counts and ratios are included in the public scores.

## Four simultaneous requests on one resident model

The PettingZoo wait experiment used concurrent timers. Local actors in
Vigil share a serial scorer. Test whether a shared forward can actually
help the last seat without mixing observations or making a first seat
miss its deadline. Freeze this plan before running the alternatives.

* Use Qwen3-0.6B at the pinned revision, one model at a time, two CPU
  threads. Run CPU fp32, then Apple Metal fp16. No network or sampling.
  Use the evidence instruction with direct label scoring. Do not
  generate a dialogue or place two people's text in the same sequence.
* Compare ordinary serial scoring, serial reuse of the fixed public
  instruction, serial projection of just the offered label rows, and
  joint projection over four **separate** rows. Fix the joint shape at
  four by 192 tokens. All 327 existing control inputs fit within 183.
  Use a per-row attention mask. No private prefix reuse. A partial last
  group gets independent filler copies of a fixed control input.
* Audit against full individual scoring on the 327 inputs from
  `scripts/vigil_margin.py`. For the joint method, permute the group
  assignment and row position and check again. Every target must change
  neighbours. Check the maximum change to offered scores and any change
  of action. Record raw and guarded results separately. As in the earlier
  margin test, a top gap at or below 0.25 in a new method requires a full
  serial recalculation. Charge the extra call, time and input. Do not
  average raw or recomputed logits. Report prompt tokens and physical
  padding separately.
* After one warm-up group per method, run sixteen complete blocks of
  four simultaneous choices per method, rotating the work in
  `scripts/vigil_local.py`. Within each group use the same player order
  for all methods. Cross all four rotations with each of four balanced
  orders of methods. Keep all answers, including late ones. Report
  first and last return, median, p95, time at each position, fraction
  within 900 ms, active tokens, and extra calculations. Evaluate the
  last return per paired block. Resample blocks together within device.
  This is inference throughput, without room traffic or player deliberation.
* Require zero changed guarded choices relative to individual scores and
  zero neighbour-dependent choices across permutations. To recommend a
  new method also require no fewer responses on time and an upper 95%
  paired interval below zero for last return relative to the fastest
  eligible existing approach. For joint scoring report the delay paid
  at the first seat even when the last seat improves. A method that
  misses the gate stays experimental. An apparent gain here does not
  establish a change in live win rate or player activity.

Use the strongest established serial control on each device. Public
prefix reuse is plain on CPU and repeats gaps up to 0.25 on Metal,
where the previous test found a tie. For the two new methods apply the
same guard on both devices. A timed group starts with four ready
questions in a single process. Record release when each individual
response is ready. Release the joint result together after its checks.
Include tokenization, masking, model execution and repeat calculations.
Exclude environment, event-loop and network transfer time. The primary
latency comparison is the mean paired difference of the last release.
Choose the existing reference by lowest mean last release among methods
passing the action checks. All entries in this protocol are synthetic
queries built from game rules. The first four-input compatibility check
on each device has only checked that both kernels run. No timing or
full-grid result has been collected yet.

## How much of a minute should the foreground scheduler spend listening?

In an installed `vigil-company` seat a parallel speech lane already sees
the latest observation. The main Brain also waits on `vigil.monitor`.
Check whether waking both on each new line forces an objective turnover or
delays a reply near the end of discussion. No change to human timing, game
networking, the public decision budget or speech limits is under test.

Use real RuntimeSession negotiation, protobuf snapshots, hearing events,
MatchEpisodeController and the installed skills. Supply an artificial
eight-seat meeting without Unity. Run in real time at a nominal 10 Hz.
One neighbour opens with a question. Add 0, 12 or 36 neutral statements
over the next 54 seconds, rotating their speakers. At second 55 a neighbour
accuses the controlled villager by name. Record the actual command, echo
its text privately to that recipient and enforce 1.6 seconds of cooldown.
At second 60 open the vote for up to 18 seconds. No voice or vote is
injected on the controlled seat's behalf. Stop after acknowledging the
ballot or reaching its deadline.

Run both the room launcher delay of 150 ms and the standard participation
delay of 2 s between objectives. Compare the existing monitoring policy
to one in which only the active parallel speech lane handles new turns
during discussion. Keep injury, phase and other actionable wake-ups.
Keep the ordinary monitor for single-lane brains. Compare matching
schedules in the same process, reversing order on a second pass. Treat
the exercise as a deterministic stimulus with machine-dependent latency.
No inferential claims about people or win rates follow.

Require each proposed run to produce exactly one confirmed defence
within the five seconds, one valid sealed vote before the deadline and
the same ballot as its control when available. Reject a claimed gain
if any proposed run increases foreground decisions or if the crowded
schedules fail to reduce them. Report per-schedule counts and response
latencies, phase restarts, and missed inputs. A snapshot gap of one
second or more invalidates a timing result.

## When an additional ballot changes a live verdict

The rule in [corroboration.json](corroboration.json) passed both held-out
checks on frozen conversations. Replacing a white stone may change the
verdict and the rest of a watch. The earlier checks cannot measure either.
Make an optional, local, four-guest trial on the 60-second client. Do not
combine it with the historical 23-second results.

- Eight new starts 2500 through 2507. Two full watches per start with the
  same professions, channels `personal`, memory `evidence`, standard conduct
  and formal endorsements. Shuffle the two treatments within each start
  with `order_seed=86419`. Limit each watch to 360 seconds. Verify the same
  starting fingerprint, personal receipts, authority and guest logs, votes
  and official verdicts. Allow two unscored setup trials on 2498 and 2499
  and an installed profile check on 2497. No paid language calls.
- In both arms run the same frozen selector on the owner's own receipts,
  with the model and frequencies from `vigil-claims-fit` only. No refitting.
  Use three other eligible participants and the first day's council. Never
  replace an existing nomination, a marked player's choice or a decision
  made with a direct identification or clearance. Skip an incomplete
  journal. A vote requires at least five training observations with one
  unambiguous unanimous choice on these rows and the attributed model
  identifying the same candidate at 0.64. Also count disagreements with the
  table alone on the same inputs.
- `shadow` only records the proposal. `guarded` also applies it to an
  abstention. Keep speech, beliefs and other actions independent of this
  advice. Score a change only on confirmation. Report every opportunity and
  every change, including additions in favour of an innocent. Use all eight
  starts, even if the decision was never reached. No additional starts for
  low coverage.
- The primary outcome is correct **first-council** ballots of the three
  controlled civilians per start. Also compare mistaken first ballots,
  first expulsion of the marked participant and village wins. Use exact
  paired sign flips with Holm correction for the four comparisons, plus
  whole-start bootstrap intervals. A missing council contributes zero to
  both correct and mistaken counts. Report white stones and missing votes
  separately. A single wrong new ballot or a changed established decision
  precludes recommending this rule for general play. Even a clean small
  trial leaves the feature opt-in.
- For diagnosis, hold all other recorded votes fixed and count how many
  final tallies in each arm would gain or lose the marked player among the
  potential winners after toggling the additional votes. Account for ties
  and white stones. Do not resolve a hypothetical tie or infer a new
  game outcome from a fixed tally.
