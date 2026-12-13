# Architecture decisions for the autonomy experiments

**Status** — design recorded after the [baseline audit](audit.md), [literature review](literature.md) and [Vigil playthroughs](vigil.md). An entry here states an intended boundary or a testable hypothesis. See the [log](STATUS.md) for what has run.

## A controlled seat is the unit of deployment

```text
 Game authority  ── normal protocol ──  player client  ── Actor Core v1 ──  RuntimeSession
        │                              game adapter       loopback            │
        │                         observation + commands        negotiated Skills / WorldState
        │                                                                      │
        └── result after episode ── evaluator       scoped decision view ── environment port
                                      │                                        │
                              offline learner          local policy ↔ jobs ↔ bounded strategy
```

Keep the existing C# SDK, gRPC bridge, Python Skill validation, cleanup and session ownership. The station implementation already exercises those contracts. A separate universal player, a second network protocol or direct server control would enlarge the attack surface and lose evidence that a human player can do the same thing.

* **Vigil** gets its own versioned extension, guest/client adapter, launch policy, Skills, lifecycle and knowledge package. Use the normal room protocol for movement and interaction. Validate round and phase at dispatch, expire steering, stop on disconnect. Keep the human path independent of a Python installation. The operator decides who creates and starts a room. Joining alone must not create one.
* **Portable control** receives a single owner's observation, a generation, feasible choices and a way to request actions and wait for a newer view. It knows no Unity vectors, station role enums, game map or provider-specific model classes. Another engine can implement that small interface or use the existing negotiated bridge. A second pure Python environment serves as a conformance test and a cheap source of repeated, counterbalanced trials.
* **Runtime integration** keeps short Skills available independently to existing Brains. Longer, interruptible work can use the same trusted operations inside a bounded execution lease. Preserve `SkillPlan` validation limits and finalizers. Run independent planning, observation and classification concurrently. Serialize commands that own the same actuator. Preemption has to drain the old owner, including cleanup, before granting the next lease.

## Control and learning

1. **Separate legality, preference and evidence.** The environment owns the mask of legal actions. A strategy provider proposes a semantic objective from a current catalogue. A tactical policy ranks available work using progress or learned values. Local fallback, intervention and failure have distinct provenance. A late suggestion cannot resurrect a previous watch.
2. **Use scripts made of data.** A script contains registered operations and checks. Bound size, repetitions, retries, deadline, result history and nested execution. Publish progress, completion, failure and cancellation separately. Re-evaluate prerequisites at execution time. Persist recipe data and evidence of reuse. Keep live actuator state ephemeral.
3. **Detect useful work.** The adapter defines progress toward an objective, for example reaching a waypoint or advancing a card. Unrelated clocks, heartbeat packets and oscillation around a wall do not satisfy the watchdog. Productive waiting needs a reason, an end time and a wake condition. Reserve a category for actor time lost to the architecture.
4. **Use communication only where permitted.** A scheduler may assign complementary work in a cooperative test that allows it. The public Vigil game has a council and physical exchanges. No private coordination channel should inform one Vigil agent of another's inventory, role, plan or vote.
5. **Keep learning separate from grading.** An option boundary carries duration and verified subgoal effects. The authority supplies game outcome. A demonstration, a replay update, a language critique and an on-policy reward need different fields. A truncated trajectory supplies partial transitions but cannot count as a loss or fabricated terminal reward.
6. **Make experiments replayable.** Version the environment, prompts, adapters, models, decoding settings, policy, seeds, split and limits. Store structured legal choices, selected actions and objective outcomes. Exclude raw reasoning, credentials and player text from public traces. Aggregate correlated agents within the same seed before estimating uncertainty.

## Alternatives and acceptance checks

| Hypothesis | Competing design | Decision evidence |
| --- | --- | --- |
| Local skills and overlap reduce avoidable stalls | One decision per operation, existing plan-ahead, queued jobs | Same work and deliberation latency. Report useful completions, intentional waits, lost time, interrupted commands and stale actions |
| Semantic options help under limited calls | Fixed heuristic, flat learned policy, learned goal-conditioned tactic, language guidance | Matched seeds, novel start states and opponent policies. Include a deliberately wrong planner |
| Learning improves reusable behavior | Imitation only, offline value updates, online/self-play updates | Held-out success, interaction cost, role splits, first-run and reused skills. Record regressions |
| Evidence-aware social inference helps | Uniform prior, latest claim, independent witnesses, reliability and duplicate control | Brier score, log loss, correct action, changes to both target and speaker beliefs. Show abstentions |
| Engine independence is operational | Local pure Python port and real Vigil client against the same agent contracts | Contract tests, real command acceptance and verified effects, teardown, network outcome distinct from disconnection |
| Larger context or greater reasoning effort helps | Short scoped card, fuller rules, model and effort grid | Same scenario and output validator. Log measured time, tokens, unavailable models and failed generations. No automatic paid retries |

A failed alternative is worth retaining when it clarifies the conditions under which another policy helps. Choosing defaults requires evidence for the task at hand. The best synthetic policy has no presumption of winning in Vigil.

## Decision after the first networked watch

The player work in `b3f878d` makes it possible to run real actions and verify readbacks. An initial four-seat policy chose 103 Skills including 77 monitoring calls. A correct policy still needs to manage competing work over time. We will compare the existing reactive runner against a queue with explicit time limits and a local tactical policy. The idle-time outcome remains open.

The portable part should be implementable against either an async game stream or a turn-based simulator. Separate these contracts.

* **Frame** — a typed scalar feature projection, current action mask, owner, episode, generation, monotonic sequence, explicit terminal or truncation. The game plugin chooses the projection. It cannot be a handle into a mutable server object.
* **Operation** — a registered action ID and bounded validated arguments. Trusted game code owns the handler, legal mask, effect predicate and progress signal.
* **Execution** — one action owner, cancellable operation, absolute deadline and bounded cleanup. A blocked execution cannot grant the next owner before it drains. A stale queued operation cannot acquire a new generation implicitly.
* **Control** — the planner proposes validated data. A tactical selector chooses an allowed objective or an explicit observation wait. Hard interrupts can displace ordinary work. Background inference must not hold movement rights.
* **Study** — collect episode and transition outcomes, with objective credit separated from demonstrations, proposed goals and critiques. A learner may consume an immutable trajectory after grading. Match-private evidence remains scoped to the active owner.

## Waiting for a fresh objective

An episode can finish even if the game has no new observation to send. The
original match supervisor waited for observations, cancellation or a 200 ms
timer. Completion could miss that wake-up. The next timed check could also
overshoot a mandatory restart delay. With a 20 ms policy delay this put
hundreds of milliseconds between episodes.

The [measurement](../../scripts/episode_latency.py) runs the real
`RuntimeSession`, `MatchEpisodeController` and `ObjectiveRunner` in one
process. Each provider executes a 15 ms `actor.wait` and finishes its
objective. An empty observation stream runs at a nominal 10 Hz in half the
cases. The other half send no observations after negotiation. For each
handoff compute elapsed time from the end of the old provider's `close`
to entry into the next `start`, minus the required delay. Results include
cleanup and new context setup outside those two calls. They exclude remote
inference and are serial measurements on one machine.

| Required ms | Hz | Transitions | Original median excess ms | Wake median excess ms | Original p95 ms | Wake p95 ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 | 0 | 20 | 365.340 | 3.325 | 366.476 | 3.611 |
| 20 | 10 | 20 | 164.018 | 3.013 | 165.266 | 3.848 |
| 150 | 0 | 20 | 234.633 | 3.357 | 236.531 | 4.161 |
| 150 | 10 | 20 | 135.488 | 3.344 | 137.601 | 4.136 |
| 2,000 | 0 | 4 | 201.429 | 3.246 | 202.745 | 3.779 |
| 2,000 | 10 | 4 | 112.961 | 3.616 | 118.611 | 4.193 |

[Before, revision 7767896](results/rotation-original/profile.json) · [After](results/rotation-wake/profile.json)

All 88 transitions in each run respected the configured delay. The last two
rows have only four samples each, so p95 there is the maximum. To repeat on
either revision, run `python scripts/episode_latency.py --output build/rotation`
in a fresh output directory. The configuration and code hashes accompany
the measurements. The small gaps are scheduler observations, not a claim
about match outcomes.

The controller now waits on the foreground task as well as the stream.
When the next episode is allowed but has a future release time, that
deadline caps the next heartbeat. Cancellation still belongs to the
existing runner, and the heartbeat continues to check for stale state
or suspended participation.

## What happened to my command?

The latest movement value can replace an earlier one twice. Python can
replace a queued command before the bridge sees it. The bridge can also
replace a received command before its game thread runs. Only the second
case produces a wire rejection. Previously, a Skill waiting on the first
case slept through the entire deadline. An expired command could disappear
at the Python writer in the same way.

[Measure on a negotiated stream](../../scripts/receipt_latency.py) with
`python scripts/receipt_latency.py --output build/dispatch`. Run each revision
in its own environment and use a fresh output path. A Skill issues typed
Standard commands, then awaits its first ID for at most 20 ms. The receiver
acknowledges only envelopes it sees. For the expiry case the harness ages the
envelope by one second before the writer runs. Cases alternate over 64 rounds.
A second stream measures 64 batches of 1,000 updates with no reader.

| Measurement, ms | [ce48ed7 median / p95](results/queue-before/report.json) | [5d02d7a median / p95](results/queue-after/report.json) |
| --- | ---: | ---: |
| Matching acknowledgement | 0.181 / 0.309 | 0.120 / 0.150 |
| Replaced before send | 21.676 / 22.235 | 0.116 / 0.149 |
| Expired before send | 21.951 / 22.311 | 0.113 / 0.138 |
| Enqueue 1,000 updates | 3.458 / 3.838 | 3.829 / 4.232 |

Each run dispatched 128 values and recorded 128 matched RTT samples. Both
dropped cases hit all 64 caller timeouts in the first run. The new Runtime
resolved all 128 locally. It spends an extra 0.37 µs per update on this
machine at the median batch time. The [original](results/queue-before/profile.json)
and [revised](results/queue-after/profile.json) samples include OS scheduling
noise. These timings do not establish how frequently a running game needs this
path or how often a bridge coalesces a completed Skill's final stop.

A waiting caller now also wakes if the writer never drains the queue or
if the peer becomes silent. The timeout uses the command's issue clock
in the queue and a fresh monotonic reply timer after dispatch. Cancelling
one subscription leaves other subscribers intact. [Repeat on 1a6f4b0](results/queue-stalled/report.json)
kept all 128 early resolutions with median 0.116 and 0.114 ms. Three separate
[regression cases](../../runtime/tests/test_session.py) hold the writer or
the peer indefinitely, with two waiters on one command and no heartbeat.

### Measuring consecutive turns in Vigil

`python scripts/vigil_stops.py --player "$PLAYER" --output build/stops`
starts three local four-seat rooms (711–713). Each seat walks between its
own spawn point and a point 24 pixels east, with a seven-pixel arrival
radius. Each of four blocks contains eight legs. Two guests use eager,
confirm, confirm, eager while two use the reverse assignment. Confirm
awaits the bridge reply for each stop, eager issues the stop and proceeds.
Both await steering and verify arrival against a private observation.

Compare steering and stop outcomes separately for local replacement, bridge
replacement and acceptance. Check command counts against the stream and
record total time inside each Skill. Fail the run on missing or duplicate
results or an unfinished route. These deliberate immediate turns test a
worst case for coalescing. They cannot estimate natural frequency. Keep
confirmation for irreversible follow-up operations. Avoid imposing it
globally unless movement commands are lost or completion improves.


[First counterbalanced run](results/vigil-stops/report.json) on the 1.3.0 bridge, starts 711–713. All 384 legs reached the destination. No steering commands were replaced or rejected.

| At each arrival | Accepted steering | Accepted stops | Stops replaced before send | Stops replaced at bridge | Median time for 8 legs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Continue immediately | 192 | 24 | 168 | 0 | 1,687.98 ms |
| Await acknowledgement | 192 | 192 | 0 | 0 | 1,734.97 ms |

For each seat subtract the two eager block times from the two confirmed times and divide by 16 legs. The mean extra time per leg over the four seats was 0.22, 6.79 and 6.27 ms by room. In each immediate block, the next turn replaced the seven intermediate stops inside Python. The last stop in every block reached the bridge. This leaves a separate question. Natural matches in the [advisor comparison](counsel.md) did produce `CommandSuperseded` from the bridge. An application dominated by queued jobs and cancellation can differ from one Skill walking all eight legs. The next check records the kind of motion command, cleanup flag and outcome during ordinary watches without saving destinations or message payloads.


### Two complete watches with a private motion trace

[Reconciled report](results/vigil-motion-pilot/report.json) · [Reader and check](../../scripts/vigil_motion.py) · [Opportunity measurements](care.md#when-an-injured-person-is-visible)

`python scripts/vigil_motion.py --player "$PLAYER" --seeds 1797 1798 --endorsement both --output build/motion-pilot` runs the council wording pilot. It adds a passive per-owner callback. For each queued navigation envelope the observer retains its command ID and stop flag. It checks synchronous issuance against the originating Skill's cleanup flag, eventual stream reply and final wire count. The next on-wire motion command can differ from the next locally issued one. Directing the actor, saving route payloads and reading another session are outside the observer.

Across the two watches the eight players issued 2,206 commands of all kinds. All reached the bridge. Of 1,908 steering updates, 1,898 were accepted and ten were replaced. Every one of those ten was followed by a stop during cancellation cleanup. Of 104 stops, 78 were accepted and 26 were replaced by steering. Of the 35 stops marked as cleanup, 22 were accepted and 13 were superseded. There were no unaccounted navigation commands. Replacement describes delivery. Acknowledging steering does not establish arrival. Blocking all future turns on individual stop acknowledgements is not warranted by these pilots.

For the independent profiles use formal accusations, starts 1830–1833 with four guests, then 1834–1835 with eight. Check both command categories, the successor of each replacement, and whether lost steering appears outside cancellation.

### Who replaced a navigation command in ordinary play?

[Four-seat traces](results/vigil-motion-regular/report.json) · [Eight-seat traces](results/vigil-motion-eight/report.json) · [Time spent near patients](care.md#time-with-a-visible-patient-in-six-watches)

For both profiles the bridge received all 6,675 commands. The table isolates 5,983 navigation commands. Cleanup is part of the stop count. No local displacement occurred. The independent reread of the native logs, including the two earlier pilots, found zero affected rooms among eight, with 40 guests and eight authorities.

| Seats | Issued, all kinds | Steer accepted | Steer followed by cancellation stop after replacement | Other steer outcome | Stop accepted | Stop replaced by steer | Of all stops, sent during cleanup |
|---|---:|---:|---:|---:|---:|---:|---:|
| 4 | 3,765 | 3,183 | 14 | 2 | 154 | 50 | 63 |
| 8 | 2,910 | 2,449 | 4 | 0 | 111 | 16 | 13 |

Every superseded steering command had a cancellation stop as the next navigation command on the wire. Of 76 stops due to cleanup, 30 were superseded. The following steering command gives a new direction. We cannot tell whether the character stopped in between. Two steering results at start 1832 were neither confirmed nor classified as replacements. The exported trace lacks a per-command error code for those two. Avoid attributing them to cancellation or a specific rejection seen elsewhere in the log.

[Verification](../../scripts/vigil_motion.py) checks that each displaced command has a successor and that there are enough distinct successors of the recorded kind. A cleanup stop cannot fill the ordinary stop category. A locally displaced command cannot replace a command on the wire. A command can legitimately be the successor of two different displacements, one in each stream. [Tests](../../scripts/tests/test_vigil_motion.py) include that case and impossible totals with correct row sums.

```sh
python scripts/vigil_motion.py --player "$PLAYER" --seeds 1830 1831 1832 1833 --seats 4 \
    --endorsement formal --output build/motion-regular
python scripts/vigil_motion.py --player "$PLAYER" --seeds 1834 1835 --seats 8 \
    --endorsement formal --output build/motion-eight
```

Use `94cad9b` with the historical player whose assembly starts with `3abe2f1a00b9` to match this profile. Running with the latest player changes the clock and potentially the command mix.

### When a rejection arrives before the next observation

For each guest, count adjacent decisions where the first ended in `dispatch_rejected`. Compare their **starting** watch revisions and, when equal, count how often the second decision also ended in rejection. The five completed panels yielded the following diagnostic. The individual traces stay private.

| Panel | Games | Rejected, then another decision | Same starting revision | Both rejected at same revision |
| --- | ---: | ---: | ---: | ---: |
| Channels | 108 | 32 | 2 | 2 |
| Agents | 128 | 44 | 4 | 4 |
| Live advisors | 16 | 2 | 0 | 0 |
| Coordination | 80 | 30 | 4 | 3 |
| Routes | 60 | 17 | 2 | 1 |

This flags possible bursts. A long route can end much later than it starts. These counts alone cannot identify the precise rejected command or reason. During a later inquiry run, the bridge logged `WatchChanged` in a burst where a lead, the belfry and earning money were each tried at revision 539. Backoff by goal cannot suppress a different goal using the same view.

[Reproduce the timing race](../../runtime/tests/vigil_refresh.py) with `python runtime/tests/vigil_refresh.py` in the development environment. The probe negotiates the actual extension, runs Director, JobQueue, SkillPort, scheduler and outgoing stream, and simulates only the bridge. Reject a belfry route, advertise the same old state halfway through the delay, then expose the ballot. The agent has another option to visit the shop. For the reference use the same script and environment with `runtime` and `generated/python` from `100c4fa` first on `PYTHONPATH`. The warning lines on stderr are intentional.

| Delay to vote frame | Extra movement requests before → after | Median from vote frame to ballot request, ms before → after |
| --- | ---: | ---: |
| 0 ms | 0 → 0 | 2.699 → 2.727 |
| 25 ms | 8 → 0 | 2.142 → 2.681 |
| 80 ms | 8 → 0 | 2.567 → 3.618 |
| 200 ms | 8 → 0 | 3.225 → 4.123 |

Each version confirmed 32/32 ballots and sent a stop before the update in all 24 delayed cases. The small timing samples include scheduling noise. The [Vigil adapter](../../runtime/actor_vigil/play.py) now stops steering first. On a stamped `WatchChanged` rejection it waits up to one second for the owner's stamp to change, waking immediately for a newer cached state. Cancellation and disconnect can interrupt the wait. An open bench or held control goes straight to cleanup. The rejection stays a failure and nothing is replayed automatically. This check does not estimate win rates. Panels pinned to earlier commits keep the original code.

### Interruptible observation between jobs

An empty agenda is common while a vote resolves. The old profiles exposed
separate durations for each purpose and cause. Their totals cannot tell
how often the field agenda was empty. The [Director](../../runtime/actor_autonomy/director.py)
now groups each interval once by purpose, cause and wake event. This
adds no timers, state reads, message content or model calls. The format
and the different clocks are described in the [SDK guide](../autonomy.md#where-did-an-agents-time-go).

The [Vigil scorer](../../runtime/actor_research/rests.py) checks both
marginals for every player before computing a joint rate. Mixed cohorts
fail closed. Earlier captures retain their original metrics. For these
players let F be the time tagged watch, no kit, lookout or nightfall,
N the time without a goal, and T the duration between jobs spent paused.
The possible overlap is bounded by max(0, F + N − T) and min(F, N).
Compute both endpoints per player before pooling. An in-job recipe wait
is outside all three terms. The interval constrains elapsed time with
a specific label. It does not measure wasted opportunities.

## Can a waiting script lose its place on time?

The queue checked the lifetime of an operation on admission to the
actuator. An earlier job could keep an expired script in the pending
buffer and leave its caller waiting indefinitely under repeated priority
traffic. A full buffer could refuse useful work despite having only
expired tickets.

The [probe](../../scripts/pending_latency.py) holds a dispatch through two
delays totalling 75 ms. Fill the pending buffer with 10 ms tickets, wait
35 ms and attempt an ordinary replacement. Finish the active dispatch
after the remaining delay. The measurement uses the actual queue and a
local adapter with no ambient observations. A job's excess is the time
from submission until its result was recorded, less 10 ms. It includes
any delay in scheduling the callback. Widths alternate across 40 rounds.

| Pending slots | Results due before release | Resolved by the 35 ms check, before → after | Replacement accepted, before → after | Median excess, ms | p95 excess, ms |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 40 | 0 → 40 | 0 → 40 | 68.29 → 1.03 | 69.69 → 1.09 |
| 8 | 320 | 0 → 320 | 0 → 40 | 68.70 → 0.92 | 70.12 → 1.05 |

Both runs kept every expired job out of the actuator. Each admitted
replacement completed after the active job. The [new queue](../../runtime/actor_autonomy/jobs.py)
arms a single timer for the first deadline behind an occupied actuator.
Expiry never hands out the lease. Admission checks the monotonic clock
even before a due timer gets its turn. Cleanup retains its own deadline.

Run `python scripts/pending_latency.py --output build/expiry` once per
isolated revision. See the [original measurements at 79c7ebc](results/pending-original/profile.json)
and the [revised measurements at fae1c4f](results/pending-alarm/profile.json).
Submitting then cancelling 32 ordinary tickets in a single turn cost a
median 47.63 and 32.26 microseconds per ticket respectively. These serial
timings include validation and fluctuating machine load during native
game studies. They cannot establish a throughput advantage. A Director
that keeps just one active ticket sees no pending expiry benefit.

## How long does a phase change wait for advice?

An adviser receives an immutable frame and the names of candidate goals.
A pending call can therefore lose its place on a phase change even when
the provider still has work to release. The old Director waited up to
200 ms for cancellation on the same path that submitted the next job.
A provider catching its own timeout could also return a late choice.

The [probe](../../scripts/advisor_latency.py) runs the Director, stream,
JobQueue and a two-step local environment. A provider starts in parallel
with the first job. The bridge closes, invalidating the original plan.
Measure from publication of this transition until entry to dispatch of
the only remaining action. Vary the provider's cleanup time across 20
rounds in alternating order. Each row kept the new action in all 20 trials.

| Provider cleanup, ms | Median delay, ms before → after | p95 delay, ms before → after | Provider quarantines before → after |
| ---: | ---: | ---: | ---: |
| 0 | 0.417 → 0.328 | 0.482 → 0.472 | 0 → 0 |
| 60 | 61.455 → 0.331 | 61.617 → 0.531 | 0 → 0 |
| 260 | 201.279 → 0.335 | 201.620 → 0.499 | 20 → 20 |

In a separate 20 runs the provider caught a 10 ms cancellation and
offered a previously allowed goal. The original controller used all 20
answers. The revised controller counted 20 timeouts and used zero.
An answer produced in time can still be used later within its lifetime.

[Original samples](results/advisor-original/profile.json) · [Revised samples](results/advisor-independent/profile.json).
Run `python scripts/advisor_latency.py --output build/advice-delay` on
`5281447` and `6008ca2` with separate output directories. No model or
paid API participates. Results describe cooperative event-loop scheduling.
A provider that blocks the interpreter can still delay all work. A
cancelled network operation may continue at the service. The revised
Director withholds further calls while the adviser drains and awaits
the remaining cleanup grace at shutdown. Actuator cleanup continues to
exclude other actuators.

## One listener during a minute of discussion

A council line changed the public portrait, the recipient's journal and sometimes the availability of speech. When an agent already ran a separate reaction for speech, the foreground planner could wake on all three. The background reaction had already decided whether to answer. Replanning also consumed the cooldown before the next job.

[The comparison](../../experiments/vigil-social/README.md#how-much-of-a-minute-should-the-foreground-scheduler-spend-listening) at `39cbb15` fixed the decision rule before either run. A real match controller receives synthetic updates for one of eight participants at 10 Hz. The same question opens every discussion. Between that question and an accusation at second 55 come 0, 12 or 36 neutral lines. The last case exceeds journal capacity. Each input runs twice, reversing launch order, with 150 and 2,000 ms restart cooldowns and both listeners. There is no model, Unity process or network in this measurement.

| Recording, same 12 pairs | Foreground decisions, both listeners | Foreground decisions, speech delegated | Episode restarts | Time in restart cooldown | Confirmed defence and timely ballot |
| --- | ---: | ---: | --- | --- | --- |
| [Before integration](results/vigil-deliberation/report.json) | 278 | 120 | 28 → 12 | 30.153 → 12.914 s | 12/12 → 12/12 |
| [Integrated behaviour](results/vigil-deliberation-repeat/report.json) | 281 | 120 | 28 → 12 | 30.132 → 12.925 s | 12/12 → 12/12 |

All 48 runs received the entire scheduled input. The table gives foreground decisions in the first pair of runs and the repeat. The last two columns show the slowest response across both recordings in milliseconds. Each arrow compares the original listener with the delegated one.

| Neutral lines | Cooldown, ms | First pair | Repeat | Defence | Vote |
| ---: | ---: | --- | --- | --- | --- |
| 0 | 150 | 12/12 → 10/10 | 12/12 → 10/10 | 8.6 → 7.7 | 191.6 → 190.5 |
| 0 | 2,000 | 12/12 → 10/10 | 12/12 → 10/10 | 7.7 → 8.4 | 2,028.1 → 2,027.8 |
| 12 | 150 | 18/16 → 10/10 | 18/18 → 10/10 | 613.4 → 630.5 | 185.9 → 185.6 |
| 12 | 2,000 | 17/17 → 10/10 | 17/18 → 10/10 | 1,838.0 → 635.1 | 2,047.7 → 2,048.4 |
| 36 | 150 | 42/42 → 10/10 | 42/42 → 10/10 | 9.9 → 10.2 | 207.2 → 208.2 |
| 36 | 2,000 | 39/39 → 10/10 | 39/39 → 10/10 | 10.7 → 11.2 | 2,067.6 → 2,068.4 |

Every pair retained the same ballot. Each delegated listener confirmed exactly one answer in the five seconds available. With 36 neutral lines in the repeat, 39 or 42 decisions fell to ten. The foreground still revisits the meeting every eight seconds. An injury, a phase boundary or another actionable change can wake it sooner. A single-lane listener still wakes on speech. `vigil.monitor` 1.1 accepts `parallel_voice` only for a council wait. A bound company sets it during discussion. The [native test](spatial.md#reading-and-composing) separately checks delivery and voting.

The timings are sums across runs. The largest interval between scripted frames was 637 ms in the first recording and 122 ms in the repeat. These measurements support the change in scheduling work. They do not measure persuasion, win rate or human response time.

To collect new observations run `python scripts/vigil_deliberation.py --output build/meeting-fresh`. To check the archived measurements use `python scripts/replay_research.py --group core --output build/replay-meeting`. The first capture (`10871a9`) opted in to the separate listener experimentally. The second (`7ee9a93`) used the shipped behaviour with an opt-out comparison. Each original score omitted its configuration digest. The scorer at `dac30e6` checked the old scores and added the digest while retaining byte-identical rows and the original manifests in `measurement.json`. `scripts/verify_research.py --history` checks both source sets against Git.

## Cancelling a macro before its first command

A worker can pick a queued recipe, schedule its actuator and yield. A task
already on the event loop then gets a turn **before** the actuator. In
`f24fbee` the worker noticed cancellation in its watchdog, but the scheduled
operation could enter the adapter first. A caller saw a cancelled ticket
with zero confirmations even when the environment changed.

The [benchmark](../../runtime/benchmarks/macro_entry.py) places one task
between scheduling and adapter entry, checking that this order was
actually reached. A basket accepts a command only with the exact current
frame. All six cases have the same delivery goal. Each row below covers
1,000 repetitions per implementation. The second pair of runs reversed
the order and produced identical counts.

| Intervening event | Old entries / effects | Revised entries / effects | Revised result for original task |
| --- | ---: | ---: | --- |
| None | 1000 / 1000 | 1000 / 1000 | Goal confirmed |
| Ticket cancelled | 1000 / 1000 | 0 / 0 | Cancelled |
| Higher priority rescue | 1000 / 1000 | 0 / 0 | Preempted, all rescues confirmed |
| Another agent fulfilled the goal | 1000 / 0 | 0 / 0 | Goal confirmed without a dispatch |
| Weather changed | 1000 / 0 | 1000 / 1000 | Current observation accepted |
| Packing became unavailable | 1000 / 0 | 0 / 0 | Unavailable |

The old adapter correctly rejected stale frames. An independent weather
update still prevented delivery. [JobQueue](../../runtime/actor_autonomy/jobs.py)
now checks cancellation, lifetime, per-step deadline and progress timeout
on the actuator's first turn. It validates the current frame, generation,
action mask and conditions before counting a dispatch. A newly observed
goal can also end a wait, even when the local condition for waking up is
still false. This matters when a second player delivers the requested item.

Control median ticket times in microseconds were 134.37 and 135.58 before,
139.75 and 137.37 after. The corresponding p95 times were 166.54 and
172.17 before, 192.21 and 169.17 after. The two real-time game workers
continued to run during this short local benchmark. It measures a forced
interleaving without network delay. It does not measure how frequently a
user hits this race in a game. Commands already sent remain subject to the
adapter's cancellation and receipt semantics.

To reproduce from the project root use the same Python and dependencies
for both runs. Only the library on the import path changes. The temporary
checkout below contains no game logs.

```sh
baseline="$(mktemp -d)"
git archive f24fbee runtime | tar -xf - -C "$baseline"
PYTHONPATH="$baseline/runtime" python runtime/benchmarks/macro_entry.py --repeats 1000
PYTHONPATH=runtime python runtime/benchmarks/macro_entry.py --repeats 1000
python -m pytest runtime/tests/test_autonomy_jobs.py -q -o asyncio_mode=auto
```
