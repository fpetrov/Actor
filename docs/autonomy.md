# Actor autonomy SDK

Use the installed Python runtime. The [port](../runtime/actor_autonomy/port.py) depends only on Python. The [recipe schema](../runtime/actor_autonomy/recipes.py) uses Pydantic. The [queue](../runtime/actor_autonomy/jobs.py) uses asyncio. No Unity, protobuf, model provider, game-specific ID or filesystem access is required in a portable controller.

## Connect an environment

To see the four methods in one file, start with the [garden example](../examples/autonomy/garden.py).
For a third-party simulator, [run a PettingZoo match](pettingzoo.md).

```sh
python -m pip install ./runtime
python examples/autonomy/garden.py
```

The script first checks an adapter on disposable state. A fresh game then loads a bounded
program, fills a watering can and waters two plots. The three actions each require an
observed change. All decisions are local.

Provide one `Environment` instance for one participant. The adapter is trusted application code. Keep a single queue for each actuator.

1. `read()` returns an immutable `Frame`. Project only the owner's facts, with bounded scalar names and values and currently legal operation IDs. A new round changes `episode`. A change such as a trading window closing can change `generation`. Advance `sequence` whenever the measured state changes. Declare `terminated` with an authoritative outcome. A timeout, disconnect or externally imposed cutoff is `truncated` and has no outcome.
2. `validate(operation)` must synchronously check the allowlist, argument types and ranges. It should be possible to validate future actions before an earlier step unlocks them.
3. `wait_newer(after)` wakes when a new frame is readable, including an already published frame or disconnect. It must cooperate with cancellation.
4. `dispatch(operation, expected, progress)` rechecks the boundary, ownership, arguments and legality before committing. Report monotonic subgoal progress between 0 and 1. Stop steering and release resources on every exit. Return `Effect` with the readback sequence. Mark an attempt retryable **only** when the adapter knows there was no effect. A timed-out handoff to an authority is ambiguous.

For a game that already speaks the Actor protocol, [SkillPort](../runtime/actor_runtime/job_port.py) wraps its installed `SkillScheduler`. The plugin supplies its projection, progress function, effect verifier and explicit list of Skills. The [Vigil implementation](../runtime/actor_vigil/jobs.py) is a concrete integration. Use a separate scheduler per seat. The leased scheduler still enforces typed capability ownership and cleanup.

### Connect a Python turn game over the bridge

Use [play_turns](../runtime/actor_runtime/turns.py) when the game lives in its own process and you want the installed Runtime, Brain, Skill and match lifecycle. The Python game acts as the authority for a single controlled seat. Use the local Environment above for training directly inside a simulator.

1. Call `turn_manifest` with the game ID, version, seat ID, generated extension metadata bytes and an allowlist of capabilities. This adapter supports a single command type plus one or more mandatory observation types. Register matching descriptor packages in an `ExtensionRegistry`. Supply only the extensions the simulator needs.
2. Implement two short, synchronous callbacks. `observe()` returns a mapping of every declared sensor ID to the seat's own typed protobuf. `step(message)` validates the decoded action against current rules and advances one tick. Return `False` to decline without changing state. Exceptions end the run. Both callbacks execute on the game loop. The peer has no way to interrupt a blocking callback.
3. Await `play_turns(manifest, registry, endpoint=endpoint, token=token, observe=observe, step=step, max_commands=128, seconds=60)`. Use the IPv4 loopback endpoint and per-run environment credential from the supervisor. The peer sends an initial frame, answers heartbeats, checks owner, type and lifetime before each step, sends a receipt and publishes a fresh frame after each accepted step. The caller must await readback before issuing another command. Continuous steering, concurrent inputs and game events need a different adapter.
4. Check the authority's terminal condition in the match policy. `TurnReport` counts exchanges only. A disconnect carries no game result. A timeout or lost receipt may follow an applied step, so never replay it blindly. Start a new call with a new game state and credential for a new match.

Two engines can both support Standard movement while interpreting a tick differently. An installed Skill may restrict its availability with a synchronous predicate checking `context.game_id` and `context.game_version`. Both the catalog and direct Skill invocation check it. These strings come from the negotiated game manifest. They identify a contract and provide no proof of executable integrity.

Install the [Rill example](../examples/rill/README.md) for two full matches with a separate Python game package. See the [live server tests](../runtime/tests/test_turns.py) for denied commands, deadline expiry, heartbeat, cancellation and fresh sessions.

For turn adapters, `play_turns` asks the loopback server for early response headers with `x-actor-early-headers: 1`. This lets the adapter read a rejection before writing its hello and manifest. On an older server the extra wait is at most 200 ms or a quarter of the session limit, whichever is smaller. This time counts against the original session budget. Headers convey no game permissions. No simulator callback runs until the server has accepted the manifest. Clients that omit the optional metadata use the original exchange.

### Check your adapter before training

Run [check_environment](../runtime/actor_autonomy/conformance.py) against a **disposable,
quiet fixture**. The function dispatches real requests to the object you provide. Keep
production accounts out of the fixture. Simulate callbacks only in response to the
test action. A mock server can drive the exchange from another coroutine.

```python
from actor_autonomy import Operation
from actor_autonomy.conformance import check_environment

result = await check_environment(
    fixture,
    Operation("fill", {"cups": 1}),
    invalid=Operation("fill", {"cups": 3}),
    verify=lambda old, new, effect: new.facts["water"] == old.facts["water"] + 1,
    writes=lambda: fixture.writes,
)
```

Choose an action that should succeed immediately in this setup. The invalid
sample must violate the game's schema. A future action that is merely locked at
spawn can still be valid. The optional write counter should increase only when
the adapter issues a command. It catches side effects that a faulty adapter
could hide by returning the old observation.

The check tries an unrelated owner, episode and generation, then a future
sequence. It cancels one observer while two others are waiting. After a valid
action, it checks both waiters, a late subscriber and the game's own success
criterion. `CheckResult` reports sequence distance, elapsed game ticks, writes
and progress signals below the previous high point. It contains no raw frames.
Failures raise `ContractError` or propagate an adapter exception.

The default two-second deadline covers asynchronous operations. As with the
queue, the adapter has to yield to the event loop and support cancellation.
The check covers one scripted transition. Keep separate tests for teardown,
lost connections, cancelling movement, private visibility and terminal rules.
The repository runs the same check on [Relay](../runtime/tests/test_research_relay.py),
[PettingZoo](../runtime/tests/test_pettingzoo.py) and the [Vigil adapter with a
simulated purchase](../runtime/tests/test_vigil_jobs.py).

### Event callbacks

Bind a [FrameStream](../runtime/actor_autonomy/stream.py) to each participant if the host pushes updates. A port can delegate `read` and `wait_newer` to the stream. Make a new stream on every reset.

```python
from actor_autonomy import Frame, FrameStream

view = FrameStream(Frame("p", "round-18", "play", 0, {}, ()))
before = view.read()
view.publish(Frame("p", "round-18", "play", 1, {"ready": True}, ("move",)))
latest = await view.wait_newer(before)  # also works if publication came first
view.truncate()  # wake every observer on external shutdown
```

Call these methods on one event loop. From a producer thread, schedule `loop.call_soon_threadsafe(view.publish, frame)` with an already projected immutable frame. Readers may skip sequence numbers. Store unacknowledged receipts and incoming events in the adapter until consumed. The stream holds just the latest view. Use a separate bounded log for replay or learning.

## Concurrent work on one seat

An ordinary Scheduler still excludes every other Scheduler for its session, through cleanup. A trusted adapter can opt into `actor_runtime.skills.skill_lanes` when its commands are independent. Supply named tuples of installed Skills. Each lane runs one at a time. Two lanes can share observations but cannot claim a common command capability, even through different Skill IDs. Each dispatch rechecks availability and execution policy. Pass `guard` to fence off an expired episode.

```python
from actor_runtime.skills import skill_lanes

async with skill_lanes(session, registry, guard=still_playing,
                       work=("sample.walk", "sample.stop"),
                       communication=("sample.report",)) as lanes:
    movement, delivery = await asyncio.gather(
        lanes["work"].run("sample.walk", destination),
        lanes["communication"].run("sample.report", message))
```

Use the game's own IDs and arguments. The partition is reserved until the group exits and active calls drain. A cancelled lane leaves the other lane running. Exiting the context cancels both, waits for cleanup and permanently closes their handles. An untrusted model cannot create lanes. Disjoint wire commands can still affect the same world object. The game must independently check both and expose observable effects.

### Reactions during an ordinary match

An installed match policy can opt a particular local Brain into a single
[reaction](../runtime/actor_runtime/reactions.py). Implement a synchronous
`reaction(brain)` hook. Return `None` for ordinary providers. For an opted-in
provider return the **same** `Reaction("game.signal", decide, limit=12)`
instance for every episode of this participation. The controller reserves that
Skill outside the Brain's foreground catalogue. Any other Skill claiming the same
command capability prevents admission.

`decide(session)` runs as trusted adapter code at most once per new world
sequence, during an active episode with budget to spare. Read the same
authorized observations as the foreground controller and return either an
argument dictionary or `None`. The callback must be cheap and synchronous.
Do no network or model work inside it. Never pass the session to a model.
The main queue reserves its full remaining episode allowance first. One
submitted reaction consumes one additional match decision even on rejection.
The next observation can supersede a pending cue while the previous Skill is
busy. There is no backlog of reactions to replay.

Suspension and phase changes revoke the extra lease. The final report exposes
only counts and an installed identifier after an authoritative outcome.
`during_work` counts submissions while a command-owning Skill was active.
That counter alone cannot prove delivery. See the [Vigil example](vigil-agents.md)
and [cancellation tests](../runtime/tests/test_match_reactions.py).

## Run and inspect a macro

```python
from pathlib import Path
from actor_autonomy import JobQueue, Recipe
from actor_vigil.jobs import port

recipe = Recipe.decode(Path("examples/vigil/provision.json").read_bytes())
async with JobQueue(port(session)) as queue:
    ticket = queue.submit(recipe, priority=30)
    cursor = 0
    while not ticket.done:
        for event in await queue.wait_updates(cursor, seconds=1):
            cursor = event.sequence
            print(event.job, event.step, event.event, event.code, event.progress)
    result = await ticket.wait()
    print(result.status, result.reason, result.confirmed)
```

The example needs a fresh watch with an empty first pocket, three coins and a free workshop. For the networked proof run `python scripts/vigil_room.py --player "$PLAYER" --scenario macro --seats 6 --output build/macro-01` with the [Vigil setup](vigil-agents.md). It visits the shop, buys bread, checks the pocket, uses the item and finishes a profession puzzle. Six seats use different professions in this scenario.

Only a `progress` event carries a numeric `progress` value. Each dispatch starts at zero and accepts strictly increasing values through 1. A retry or fallback starts over. This is the adapter's measure of progress within one attempt. Check the result for the confirmed effects. A late increase cannot revive a stalled operation. The sample aggregates only the number of reports and the number of steps with a report.

## Script and scheduling semantics

[The sample recipe](../examples/vigil/provision.json) is a versioned JSON document. Use `Recipe.model_json_schema()` for editors or structured proposals. Send external proposals through `Recipe.decode`. It rejects duplicate fields, unknown syntax, excessive repetitions and documents larger than 16 KiB. The default limits are 32 steps, 64 worst-case calls, three attempts per action and eight scalar checks per condition group. All checks in a group must hold. Missing facts fail even an inequality. A boolean is distinct from an integer.

* `prerequisite` gates admission and the first operation. Later steps can intentionally change that state. A satisfied `goal` ends the script, including during an observation wait or before retrying. `when` skips one step. If this condition ceases to hold between selection and dispatch, the job stops with `precondition_changed`. `expect` checks state after a confirmed action. An unmet postcondition never causes a blind repeat.
* A `call` step can have an optional registered `fallback`. Its execution deadline includes retries. A `wait` step requires a reason, condition and timeout. Non-progress and unrelated heartbeats cannot keep an operation alive forever. Lifetime includes queue time.
* A pending job can reach its deadline while the actuator is busy or cleaning up. Its ticket resolves with `status="expired"`, `reason="lifetime"` and zero calls. Subscribers receive the expiry event and another submission can take the slot. This does not release the active job's lease. Timers depend on the event loop. Admission also checks deadlines before choosing a job to displace.
* Jobs run in decreasing priority order and FIFO within ties. `interrupt=True` with a strictly greater priority requests cancellation and waits for cleanup before the next job. If the pending buffer is full, a more urgent interrupt may displace the newest lowest-priority pending job. Other overflow raises `asyncio.QueueFull`.
* `ticket.cancel()` explicitly requests termination. Cancelling a waiter leaves the work running. A job does not resume after interruption. Re-read state and submit a new job for the remaining goal. A stuck handler leads to quarantine. An asyncio task that deliberately ignores cancellation cannot be forcibly killed by this library. Isolate untrusted native plugins at the process boundary.
* Updates are bounded. Use monotonically increasing update sequence numbers to detect a slow reader missing older entries. Results separate elapsed, queued, executing and explicit waiting time. The durations of a dispatched Skill can contain travel or necessary waiting. Do not equate this whole interval to useful work.

The `started` event means the worker selected the job. A later `dispatch` means the queue entered the adapter. If cancellation arrives between these events, the queue drops the operation before it can change the environment. A higher-priority replacement follows the same rule. Each dispatch uses a fresh frame and checks its own deadlines. The adapter must still check the expected frame before sending commands. Once a command leaves the adapter it can take effect despite later cancellation. Treat an uncertain result as requiring a fresh observation before trying again. See the [scheduling example and measurements](research/architecture.md#cancelling-a-macro-before-its-first-command).

Recipes only select installed operations and evaluate scalar conditions. There is no code interpreter, shell, import, filesystem or unrestricted networking tool in the language. Installed Python plugins themselves run as trusted code. Never install code proposed by a player or model automatically.

## Learn and share a guarded program

[Library implementation](../runtime/actor_autonomy/library.py) · [Relay example](../runtime/actor_research/induction.py) · [Vigil vocabulary](../runtime/actor_vigil/provision.py)

A game developer supplies a versioned `Vocabulary` for one task, including approved, fully specified operations, prerequisite, objective and optionally public stages and categorical features. A player-specific name, raw chat, coordinates, role or private claim has no place in this vocabulary. This restriction matters even if the training process is local.

1. Wrap one owner's environment in `Recorder`. An example consists of the moves from a single attempt. Hold these in volatile memory. Assign the same block ID to all participants in a match. Use one example per block.
2. `induce(spec, examples)` uses confirmed moves that reached the goal. It aligns the most common length across at least three demonstrations. Each position gets a majority operation. It splits on a public categorical feature only if agreement improves, all options are supported, and the branch changes a common stage. Each alternate step checks that it is still at the source stage. The first matching branch must reach the expected destination. This intentionally small search space cannot infer loops or novel primitives.
3. `await trial(spec, candidate, block, env)` replays the checked recipe through the real queue on a fresh opportunity. Keep trials from disjoint episodes. `Library(path).promote(spec, candidate, trials)` requires 12–1,024 distinct validation blocks and a 95% Wilson lower bound of at least .65 for confirmed completion. This is an experimental admission rule. An application still needs to review its vocabulary, permissions and appropriate risk threshold.
4. `find(spec, env)` filters by task, current opportunity, content hash, types, observed success and installed operations. It ranks by lower bound then successful duration. Submit a selected entry's `recipe` to a queue. `retire(version)` disables a candidate. A later attempt cannot silently revive it.

The store contains only recipe bytes, hashes, aggregate evidence and active flags. It is a trusted local application database. Counts supplied by the host are not cryptographic proof. Do not accept an external SQLite database, vocabulary or claimed validation records from a player. Protection against malicious host code needs process isolation.

```sh
actor-research induce --config experiments/relay/skills.json --output build/induction
actor-research verify build/induction
```

[Measured reuse](research/results/relay-skills/report.json) covers four programs, two per good. Each had 32 demonstrations and 64/64 validation successes. A new library instance selected the weather-aware programs with seven guarded steps and five actual operations. On 96 unseen normal maps the mean first oil delivery fell from 9.00 to 7.875 ticks. The corresponding bread figures were 8.990 to 7.833. In dry and reversed conditions the selected versions took longer. All four completed every first delivery in three test conditions (1,152 attempts on the same 96 underlying maps). This benchmark concerns a single trip and a restricted set of features. It is not evidence of general code synthesis or a full-match win.

## Select goals continuously

`actor_autonomy.director.Director` combines a trusted agenda, an optional local scorer, an optional asynchronous adviser, a cheap observation key and a priority trigger. One instance owns one episode. This is a policy-level alternative for users of the engine port. Existing Actor Brains can continue to use the ObjectiveRunner. Never run the two controllers on the same actuator.

```python
from actor_autonomy import Call, Invoke, Recipe
from actor_autonomy.director import Agenda, Director, Goal
from actor_research.induction import fresh
from actor_research.racing import bid

async def participate():
    def choices(frame):
        goals = tuple(Goal(Recipe(name=op, steps=(Call(action=Invoke(name=op)),)), 1.)
                      for op in frame.legal)
        return Agenda(goals, wait_reason="other_couriers", reconsider=2.)

    return await Director(fresh(3503), choices,
                          select=lambda frame, names: bid(frame)).run(seconds=3, limit=64)
```

* Derive opportunities from the owner's current frame. The director evaluates prerequisites, completed goals, first actionable steps, cooldowns, priority and utility. Selectors see only the highest available priority tier. Invalid choices fall back to its highest-utility task.
* Add `Advice(select=async_rank, budget=4, timeout=5, lifetime=12)` to speculate about the next task when at least two alternatives are available. Inference runs while a job owns the actuator. It gets a frame and goal IDs, never an environment handle. Dispatch always rebuilds the task from the latest agenda. A proposal must still be legal and belong to the same owner, episode, generation and offered set. There is at most one outstanding request. A non-cooperative adviser is quarantined after cancellation. Providers must also enforce their own token and billing limits.
* `timeout` limits how long the adviser can take to produce an answer. A timely answer may wait for the next choice until `lifetime` has elapsed since submission. At a generation change the Director withdraws obsolete advice and can act locally while the provider drains. Cleanup has a 200 ms grace period. A stuck provider loses further calls for that run. The Director waits out any remaining grace at shutdown. Keep blocking inference off the event loop.
* Supply `wake(frame)` to distinguish meaningful changes from incidental timer ticks and `urgency(frame)` to interrupt when a newly higher priority appears. A reason and a finite wake deadline are mandatory for intentional rest. An observed non-effect can back off while another job runs. A partial or ambiguous failure suppresses that named job for the rest of the generation. Distinct recovery opportunities must have their own names and safeguards.
* `record(Decision)` receives private before/after frames, choice source and job result. Keep the callback fast and owner-scoped. The returned `Activity` separates dispatch time, purposeful waiting, other overhead, interruptions, confirmed calls and selection sources. An elapsed budget, owner switch or disconnect cannot declare a winner.

### Actions that end their own phase

A successful interaction can close a shop, join a match or convene a meeting.
The old generation must still release all actuators. An adapter can expose
an owner-specific receipt on the first frame of the new phase. A host can
declare up to eight `transition` checks on a single-call `Goal` without
retries, fallback or other postconditions.

```python
goal = Goal(
    Recipe(name="deliver", steps=(Call(action=Invoke(name="deposit")),)),
    utility=5,
    transition=(Check(fact="my_delivery", value=True),
                Check(fact="order", value=frame.facts["order"])),
)
```

The Director evaluates these checks immediately after cancellation and
cleanup. The sequence must advance and the phase must change in the same
live episode for the same owner. The combined condition must become true.
Use a receipt for the exact request when possible. A general change like
“the shop closed” can happen because of somebody else.

Keep `Decision.result` for job accounting. `Decision.observed_transition`
records the separate outcome, and `Activity.observed_transitions` counts it
by goal name. A match does not convert the job to a success, increment
confirmed calls, run a script continuation or restore an old lease. See
the [Vigil adapter](../runtime/actor_vigil/duties.py) and the
[independent queue tests](../runtime/tests/test_autonomy_director.py).

### Multiple incidents with one operation

Set `Goal.incident` to a stable, bounded key for a genuinely distinct case, such as the same resident becoming injured again **after an observed recovery**. The default `None` keeps existing per-name behavior. The director names the action consistently to learners while tracking cooldown, backoff and uncertain execution by the pair of recipe and incident. Late advice is dropped when the named goal points to another case. Never generate a fresh key on every frame, on a timeout, or on mere loss of visibility. That would defeat replay protection for uncertain effects. Keys remain local to one controller and generation.

## Interrupted travel

The default Director blocks a cancelled or ambiguous job in its current generation. Trusted adapters may supply `renewable=("example.walk",)` when re-issuing that intent is safe. Only an interrupted single call with one attempt, no fallback and zero confirmed operations qualifies. Eligibility returns after the bounded backoff. The Director asks for a new agenda, verifies the current target and issues a fresh job only if it is still selected. It never blindly resumes a saved script. A timeout, ambiguous outcome, partially completed recipe or changed owner does not use this path. The optional `--keeper --renew-routes` trial in `scripts/vigil_study.py` declares only `vigil.navigate`.


## Ask a local model while a job keeps running

For a short-lived action such as a conversation, the next useful decision
can disappear before inference finishes. Poll `Opportunity` when a new
observation arrives. The model gets a `Cue` with an explicit feature list
and acceptable action names. The caller keeps the recipient, actor, guard
and transport. Each episode and seat gets a fresh instance.

```python
from actor_autonomy.inference import Cue, Opportunity, PENDING

async def choose(cue):
    # Replace this small example with a bounded async model client.
    return "offer" if cue.facts["stock"] else "decline"

gate = Opportunity(choose, budget=4, seconds=0.9)
try:
    async for frame, invitation, partner in opportunities:
        cue = Cue("help", ("offer", "decline"), {"stock": bool(frame.facts["stock"])})
        token = f"help.{invitation}"
        result = gate.poll(frame, token, cue, guard=partner)
        if result is PENDING:
            continue
        reply = result if result is not None else local_policy(frame)
        # Revalidate and consume this invitation once through the game adapter.
        await send_if_current(frame, invitation, partner, reply)
finally:
    await gate.close()
```

Here `opportunities` is a game-supplied iterator over still-live requests
on successive observations. It omits already consumed invitations. An
immutable guard distinguishes a different addressee or new evidence even
when the public question is identical. Call `gate.discard()` if the request
ceases to be relevant. The time budget starts at the first accepted poll.
An expired request still uses one admission, even if the selector never
runs. Before entering the selector the gate checks the deadline and
passes only the remaining time to the async timeout. A failed, illegal
or expired answer lets local rules proceed. A slow model never holds the
Skill lease. An advisory deadline cannot stop a CPU kernel that has
already started, so the
[local worker](../runtime/actor_research/live.py) charges late work and
keeps pending requests bounded. See [the adapter](../runtime/actor_vigil/live.py)
for the finite fields used in the game.

Transport progress can differ from the progress of a specific observer.
The Skill port waits for an actual projection change, termination or loss of
connection, consuming filtered transport frames only once. In a 100 ms
reproduction with one entirely rejected frame, the old implementation read
the same state 1,096 times. With the cursor fix it did two reads including
closure. The regression test asserts waiting behaviour without relying
on wall-clock throughput.


## Compare possible testimony without changing the evidence

For a domain with one hidden identity, the adapter can give each player
an independent `Beliefs` or `Mixture` from `actor_autonomy.beliefs`.
The former uses specified reporting accuracies. The latter maintains
weights over alternative reporting tendencies. An incident groups
dependent statements about a single event. Its two probabilities describe
the event under the named hypothesis and each alternative. The adapter
assigns receipt IDs, provenance and evidence quality from its contract.

```python
from actor_autonomy.beliefs import Beliefs, Evidence, Incident

known = Beliefs("observer", "trial-1", ("a", "b", "c"))
event = Incident("gate-at-noon", "a", hit=.92, false_alarm=.07)
known.record(Evidence("observer", "trial-1", "r1", event, "b", True, "claim"))
possible = known.branch()
possible.record(Evidence("observer", "trial-1", "r2", event, "c", True, "claim"))
print(known.posterior(), possible.posterior())
```

`branch()` retains the episode, owner, receipts and current model weights.
Each branch has its own update tables. It accepts the same events as the
original. A repeated report from the same witness cannot manufacture a
second witness. A `relay` is hearsay, with no additional likelihood term.
Use a fresh model for another observer and feed it only receipts you have
reason to place in that observer's hearing. Never branch a real owner's
complete private model to simulate a different player's knowledge.
[The calibration study](research/testimony.md) examines the assumptions
behind these probabilities.


## Where did an agent's time go?

`Director.run()` returns an `Activity`. `acting` includes time spent in
scheduled operations. `waiting` includes both recipe waits and pauses
between jobs. `overhead` covers remaining time. A separate reaction can be
speaking during either activity. Adding its duration to wall time would
count that time twice.

There are two complementary ways to inspect pauses. `waits` records the
environment's stated purpose for each pause between jobs. `pause_causes`
partitions *all* waiting time using the agenda and the most recent local
observation at the beginning of each interval.

| Cause | Interpretation |
| --- | --- |
| `no_goal` | The adapter offered no task, for example while waiting for a ceremony |
| `ineligible` | The adapter offered work but no first step met the current requirements |
| `cooldown` | The next eligible goal is temporarily on hold after success |
| `backoff` | A bounded retry delay is still in effect |
| `retired` | Every feasible goal has been suppressed for this generation, for example after an ambiguous outcome |
| `recipe` | A scheduled recipe is waiting for its stated condition |

When several timers apply, use the earliest release for a feasible goal.
`retired_goals` attributes a retired interval to each feasible name, so
those durations can overlap. `longest_rest` measures consecutive pause
seconds until another job starts or the generation changes. Heartbeats and
periodic reconsideration do not reset it. Recipe waits are excluded from
that maximum. A timeout in an environment's `wait_newer` propagates to its
caller. A normal reconsideration deadline simply rechecks the agenda.
An empty agenda can mean either deliberate observation or missing policy
coverage. Read the domain purpose, local affordances and outcome together
before interpreting a pause as avoidable idle time.

`activity.rest_summary()` returns a detached list of groups. Each
dictionary has `purpose` (the adapter's `Agenda.wait_reason`), `cause`
(one of the first five rows above), `wake`, `count` and `seconds`. Use a
small vocabulary for purposes. Keep names, targets and free text out of
them. An empty list means no pause between jobs. It can coexist with
positive `pause_causes["recipe"]`.

| Wake | What ended the interval |
| --- | --- |
| `signal` | The configured observation key changed within the same generation |
| `timer` | A local reconsideration or retry deadline expired |
| `boundary` | A new episode, generation or owner invalidated the previous choice |
| `terminal` | The adapter returned a final observation |
| `cancelled` | The enclosing task was cancelled, including a run deadline |
| `error` | Waiting failed, for example on an adapter timeout |

For example, sum `seconds` for rows whose purpose is `lookout` and whose
cause is `no_goal` to measure time observing with an empty agenda. Group
those same rows by `wake` to see whether a new event usually arrived
before the deadline. A high event count may accompany a very short total
duration. A single long pause may be purposeful. Neither metric measures
whether the adapter could have offered a better task.

Pass `record_pause=observe` to a Director to inspect the owner's choices
at the start of a completed pause. The synchronous callback runs after
the interval and before another choice. For example, a harbor adapter
could group time by whether any work was legal when the agenda was empty.

```python
from collections import Counter
from actor_autonomy.director import Pause

seconds = Counter()

def observe(interval: Pause):
    if interval.cause == "no_goal":
        available = "ferry" in interval.before.legal
        seconds[interval.purpose, available] += interval.seconds
```

Use the original observation because a new event may already have changed
the situation. A legal operation at the start may disappear mid-wait.
The callback does not run for cancelled or failed waits, so those outcomes
remain available only in the activity totals. Like the decision recorder,
it is trusted owner-local code. Keep it quick, avoid storing the frame
and propagate collection errors instead of quietly losing samples.

## Who moves next?

If several players can act from the same prior observation, use a
[joint step](pettingzoo.md#simultaneous-choices). Their selectors may
wait for I/O concurrently. Keep each action private until all players
have moved. Every participant still owns a separate transition.

[Experience and Values](../runtime/actor_autonomy/learning.py) use one
owner's utility by default. A step extends to that owner's next decision,
even if many other players move in between. Use this form for Vigil and
other partially observed games. The adapter must never make a confidential
opponent observation available to the speaker.

In a public alternating two-player game with strictly opposite payoffs,
a next decision may belong to the rival. `RivalTurn` marks **only** this
case. The continuation then enters the Bellman target with the opposite
sign. The legal mask and the next key must both use the next mover's
perspective. Terminal outcomes still belong to the player who acted.
For example, one step with no cost, immediate progress 0.1, discount
0.5 and an opponent best reply worth +1 has target −0.4. An ordinary
same-owner continuation would produce +0.6. Fit and online updates use
the same rule. The marker survives `dataclasses.asdict` and prevents a
silent conversion to plain `Experience`. This corrects the sign of a known
reply. It cannot recover replies that are missing from the data.

### Missing replies

[ReplyBounds](../runtime/actor_autonomy/bounds.py) is a stricter optional
check for public, deterministic, acyclic games. Feed it one-ply
`RivalTurn` records and terminal `Experience` records, with zero shaping,
no time cost and terminal utility in [−1,+1]. Every state key must
specify a complete position and every legal action. The graph rejects
observed cycles, inconsistent masks and conflicting edges. No observation
can prove that a state key contains enough information, or rule out a
stochastic outcome. Validate those assumptions in the adapter.

A missing action could have any result in [−1,+1]. A known response
with bounds [L,H] gives the previous mover [−H,−L]. Each decision takes
the maximum of the lower endpoints and the maximum of the upper endpoints.
Induction from leaves gives bounds for optimal play with missing branches.
Prefer moves with maximal lower endpoint on **every** decision, then use
a learned score to break ties. Forming this partial graph needs no
simulator calls at inference. Never pool private observations from Vigil
or simultaneous choices for this purpose.

## Trace a fresh decision after interruption

If a cancelled job meets the [renewal rules](#interrupted-travel),
`Decision.can_renew` is true. A later decision for the same goal and
incident in the same period of uninterrupted eligibility carries the
previous queue-local job ID as `renews`. The new job receives fresh
arguments and a new ID. Another cancellation can continue the chain.
`segment` increases on each observed generation change, including when
a temporary period without work ends with the same generation name as
before. A new injury or a different destination can have its own incident
key. These identifiers belong to the owner and must stay out of public
telemetry during play.

`Activity.renewable_stops` counts eligible cancellations. `replanned`
counts immediate successors for those incidents and `replanned_ok` counts
only successors with a confirmed successful effect. These are job counts.
A fresh decision can change the exact route, the physical target or both.

## Plan exchanges within a budget

Use [`actor_autonomy.procurement`](../runtime/actor_autonomy/procurement.py) when a host can predict the effects of public deterministic exchanges. Supply a hashable immutable state, a test for the desired outcome and a function yielding possible transitions from that state. Model inventory, capacity, discounts and one-use vouchers in that state. Keep offers independent of the path taken to the state.

```python
from actor_autonomy.procurement import Exchange, quote

def offers(state):
    if state == "empty":
        yield Exchange("rent", "hall", 8, "bike")
        yield Exchange("coupon", "booth", 1, "ticket")
    if state == "ticket":
        yield Exchange("redeem", "hall", 3, "bike")

result = quote("empty", lambda item: item == "bike", offers, budget=8)
assert [e.name for e in result.path] == ["coupon", "redeem"]
assert result.price == 4 and result.visits == 2
```

`prefer="visits"` chooses the direct trip in this example. A visit is one contiguous run at a station. It does not estimate route quality or travel time. Prices are nonnegative integers. Search keeps distinct remaining balances, step budgets and stations. A cheap detour can be too long for a given horizon. Stable enumeration of offers breaks exact ties.

- `found` includes the empty path if the goal already holds.
- `exhausted` means the supplied transitions could not meet the goal within budget and horizon.
- `limit` ends the computation without a verdict. No partial path is submitted. Default bounds are eight transactions, 256 expanded states and at most 64 offers per state. Bound execution time of host callbacks separately.

Predictions have no dispatch rights. Translate the first exchange into a registered skill with a spending ceiling. Check the next observation before spending again. Replan if stock, earnings, phase or safety changes. The [enumeration tests](../runtime/tests/test_autonomy_procurement.py) cover cycles, ties, both objectives and constrained path lengths.

## Divide tasks using a single participant's information

[Allocation](../runtime/actor_autonomy/allocation.py) takes eligible worker–task pairs with integer costs. Supply estimates the owner can actually make. Each worker handles at most one task in this round. Each task needs at most one worker.

```python
from actor_autonomy.allocation import Bid, allocate

seen = [Bid("ava", "bridge", 2), Bid("ava", "mill", 8), Bid("joe", "bridge", 6)]
guesses = allocate(seen, prefer="latest")
mine = next((b.task for b in guesses if b.worker == "ava"), None)
assert mine == "mill"
```

Only Ava appears able to reach the mill. Taking the shortest journey first would leave it uncovered. Both exact modes choose maximum cardinality. The default `total` then minimises the sum of costs. `latest` first minimises the largest cost, helpful when a round ends with the last arrival. It breaks ties by the sum. `greedy` takes the cheapest remaining edge and serves as a comparison. Missing edges are forbidden. Inputs are bounded at 32 workers and 64 tasks. An observer may get different results from a neighbour who saw another person or missed a promise. The returned tuple grants no authority to command other players. Recheck the local offer, watch for progress and reclaim unattended work after a timeout.

The [test oracle](../runtime/tests/test_autonomy_allocation.py) enumerates assignments for 1,024 small graphs per exact mode, including empty, sparse and rectangular cases. Sorting the identifiers keeps the result independent of observation order.

## Keep an actionable observation when its history grows

An installed match policy can nominate one chronological list of repeated
message records, ordered oldest first. Use the protobuf JSON field names
from the observation schema. A game can use its own capability and path.

```python
from actor_runtime.snapshots import ContextSelection, HistoryTail

def context_selection(self, session):
    return ContextSelection(
        omit_default_fields=True,
        history_tail=HistoryTail(capability_id="example.turn", path=("journal", "recent")),
    )
```

When a payload or the entire decision would exceed its budget, the runtime
can remove whole records from the beginning of the list. The snapshot keeps
the latest record and all other fields together, or drops the value as usual
if even that cannot fit. A shortened list has `truncated=True` and a positive
`history_omitted` count for this projection alone. Keep checking the
observer, revision, freshness and schema. Treat an ordinary truncation or
a missing value as incomplete. Never infer the absence of an earlier event
from a suffix.

Only the selected observation is eligible. The world, routed triggers,
unrelated capabilities and persisted memories keep their original semantics.
The shortcut handles 2–128 records. Before JSON conversion a wire payload
larger than the normal limit must fit both twice that limit and 64 KiB for
the runtime to copy and reduce it. All output limits still apply. See
[the voting tests](../runtime/tests/test_vigil_history.py).

## Account for one installed Brain across episodes

After an authoritative terminal result, `MatchEpisodeController.report()`
adds `activity`. It is absent during play and on a disconnected or cancelled
match with no authoritative result. An unavailable partition is `null`, for
example after a missing duration or inconsistent clocks. No Skill arguments,
actor names, speech or provider text are needed.

The entries under `wall_seconds` divide elapsed participation time once.

| Bucket | Measurement |
| --- | --- |
| `waiting`, `suspended` | Time in the match loop waiting for a change when the installed policy has no active episode |
| `restart` | Equivalent wait while active play is allowed but the restart deadline has yet to pass |
| `decision` | Foreground Brain decisions, including waiting for the provider |
| `command` | Foreground Skills owning a command capability, including travel, cleanup and unsuccessful attempts |
| `read_only` | Other foreground Skills, including explicit observation waits |
| `episode_other` | Residual time within an objective, including constructing context and starting or closing its provider |
| `between` | Remaining time, including routing, transitions, terminal grace and participation cleanup |

The intervals under `parallel_seconds` overlap those buckets. They record
background plan continuation and the separate reaction lane. Neither
a long read-only interval nor a successful command alone measures productivity.
Compare the verified effects and the actions actually available at the time.

The local Vigil test aggregates `wall_person_seconds` over `timed_players`.
The duration of the room's slowest participant is `elapsed`. Use the
sum of the individual seconds as the denominator for activity shares.
`wait_person_seconds` is a subset of reading. `completed_with_commands`
counts completed foreground Skills with at least one issued command.
A single journey may produce many movement commands and only one arrival.
See the [rotation measurements](research/architecture.md#waiting-for-a-fresh-objective)
and [instrumented example](research/results/rotation-meter/profile.json).

### A successor can become available before the receipt

Suppose buying supplies ranks at 55, calling a meeting at 60, and inspecting
a delivered item at 72. Raising the priority of buying to 72 would put it
ahead of the meeting whenever both are possible. Instead, installed host
code may create `Goal(recipe, utility=1, priority=55, interrupt_floor=72)`.
The goal still competes at 55. Once it is running, a new opportunity at
68 or 72 leaves the existing lease alone. An emergency above 72 can still
interrupt it. The same holds if a receipt never arrives. The original
deadline, watchdog and cancellation paths remain active.

The optional threshold must be an integer between the priority and 100.
Its default is the goal's priority. Switching phase or owner always ends
the task's authority, even with a floor of 100. No observed inventory change
by itself confirms a command. See the [interleaving and selection tests](../runtime/tests/test_autonomy_director.py).

## Stop work when the reason for doing it disappears

By default, recipe prerequisites are entry checks. Set `watch_prerequisite=True` on a host-created `Goal` when the condition must also hold during execution. For example, the observer can assign a new ticket number to each ferry request.

```python
from actor_autonomy import Call, Check, Invoke, Recipe
from actor_autonomy.director import Goal

route = Recipe(
    name="crossing",
    prerequisite=(Check(fact="ticket", value=17),),
    steps=(Call(action=Invoke(name="ferry")),),
)
goal = Goal(route, utility=1, incident="pass.17", watch_prerequisite=True)
```

The Director evaluates the check on newer observations. A missing value, wrong type or different ticket can end the trip even at unchanged priority. When cancellation wins, the queue drains the operation before the next decision. `Activity.invalidations` counts such same-boundary stops within `preemptions`. An operation that completed first keeps its receipt. Cancellation cannot undo a committed effect.

Only opt in for a continuing condition. A purchase may consume its own budget before it returns. Leave that prerequisite at the default. The flag does not modify the recipe format, elevate priority or grant any new retry permission. Restarting an interrupted route still needs a host-approved renewable operation or a distinct incident.

## Keep a local advisor for an entire match

An installed game policy can pass a `ReactionAdvisor` as the optional `advisor` of a [Reaction](../runtime/actor_runtime/reactions.py). The reaction still owns one installed Skill. Command selection stays synchronous. The advisor never receives a session from the runtime.

* `prepare(remaining_tokens)` runs just before the local selector considers an eligible observation. Start heavyweight work asynchronously. Fall back to an ordinary decision if the model is cold, the input would exceed the allowance or the situation is urgent.
* `discard()` invalidates any result from the outgoing episode. It must be synchronous, cheap and safe to call repeatedly. Poll a new decision only for a fresh observation, using `Opportunity` or an equivalent guard on owner, scope, phase, recipient and cue.
* `usage()` returns an `AdviceUsage` snapshot. Counters are cumulative across episodes. Report a completed answer even when the initiating action has gone away. Input includes any cached input. Total measured tokens add input and output once. No raw prompts, recipients or response text are accepted in this record.
* `async close()` drains background work and releases resources once per participation. Clean up independently of a successful verdict. The controller samples the final totals after closing. Cleanup has a five-second limit.

The allowance subtracts completed episodes, reported usage of the active foreground Brain and previously measured advice. A second provider can finish while a call is running. The match limit is checked between updates and is not a hard reservation for two concurrent providers. Bound the advisor independently, and account for any issued calls until settled. With a deterministic, token-free foreground policy, one outstanding request and a known upper bound per request, the local advisor can refuse work unless its whole input fits. The controller keeps detailed reaction counts private until an authoritative result. Foreground provider telemetry and the optional `reactions.advice` group are separate. `participation.measured_tokens` includes both.

## Decide whether to take a connection

When an adapter knows more than one way to reach a destination it can compare estimated times with [transit.choose](../runtime/actor_autonomy/transit.py). All durations are seconds from the current decision. Offer only connections visible and available to this participant.

```python
from actor_autonomy.transit import Transfer, choose

links = [Transfer("west", "park", access=2, crossing=1, onward=3, ready_in=1),
         Transfer("near", "hill", access=1, crossing=1, onward=1, ready_in=4)]
route = choose(11, links, horizon=9, minimum_saving=1, access_factor=1.2, reserve=0.5)
assert route.on_time and route.transfer.entry == "west"
assert route.estimate == 7.5 and route.saving == 3.5
```

The shorter ride to the hill would require standing still for three seconds. The planner discards it. The accepted ride adds 20% uncertainty on both walking legs and half a second for overhead. If `route.transfer is None` the adapter may keep walking. Check `on_time` before promising to arrive. The planner accepts up to 256 options, uses stable tie breaks and holds no reservations. Verify access again before paying, and obtain a fresh position after crossing. A receipt for the fare alone cannot establish arrival. See [measurements on the village paths](research/transit.md).

## Publish a subset and check a replay

```sh
actor-research induce --config experiments/relay/skills.json --output build/new-run
actor-research archive build/new-run --output build/share
actor-research verify build/share
actor-research match docs/research/results/relay-skills build/new-run --include reuse.jsonl
```

The archive command creates a new local directory with the configuration, report and manifest. Review these before sharing. Repeat `--include FILE` for each extra file that is safe to distribute. The manifest lists checksums of omitted files. Archiving a subset again preserves the digest of the first run. Verification hashes the files it has, checks the configuration and reconstructs the original manifest from both lists. It cannot inspect absent files or authenticate the source.

`match` compares the bytes of both configurations and reports. A selected file must exist in the replay, even if the reference records only its checksum. A timing profile, an SQLite database and a Unity match with the same starting seed can all vary independently of the result. Select deterministic evidence such as JSONL trajectories where the experiment supports it. Check module versions separately.

## Choose among changing candidates

The optional [conditional logit model](../runtime/actor_autonomy/conditional.py) ranks a set of 2–32 candidates using the same coefficients for each one. It accepts 1–64 binary features computed separately for each candidate. The environment chooses these features and removes ineligible options. Provide training labels only after the outcome becomes observable.

```python
from actor_autonomy.conditional import Observation, fit, pool

columns = ("has_supplies", "on_route")
ready, close, both = (1, 0), (0, 1), (1, 1)
history = [Observation((ready, close, both), 2, count=6),
           Observation((both, close), 0, count=2)]
model = fit(columns, pool(history))
probabilities = model.probabilities((close, both))
assert probabilities[1] > probabilities[0]
```

`label` is the zero-based index of the observed outcome among the original choices. `pool` sorts candidate rows and combines equal observations. Rows with identical features share one score even if their observed labels differ. Do not encode the identity or list position of the answer. Store `model.export()` as data. Restore with `Model.restore` and compare `columns` with the game's expected order before applying it. The softmax distribution is conditional on the supplied options. It can be confident when the true candidate is missing or the environment changes. Recheck support and calibration on separate episodes. An adapter decides when to abstain.

## Decline a choice on unfamiliar evidence

`actor_autonomy.conditional.Consensus` checks empirical support before a decision. It matches the full **unordered** multiset of binary feature rows. It returns an index in the current list only when all recorded outcomes on that set point to one unique row and the observation count meets the configured minimum.

```python
from actor_autonomy.conditional import Consensus, Observation

clear, busy = (1, 0), (1, 1)
history = [Observation((clear, busy), label=0, count=6)]
guard = Consensus(("nearby", "occupied"), history, minimum=5)
decision = guard.match((busy, clear))
assert decision.index == 1
assert guard.match((busy, clear, clear)).status == "unseen"
```

A missing index means that the policy should keep its fallback. Reasons include unknown option sets, too few observations, conflicting past outcomes and indistinguishable candidates. Count independent matches separately if that is the deployment requirement. Five observations from one game can all describe the same mistake. Matching examples alone cannot guarantee the correct answer under a new policy or player population.

## Compare actions on matched starts

A policy can always choose the first legal goal and still fill a large replay buffer. If a simulator can replay a starting configuration, intervene on **one** decision per run. Preassign a random permutation of the alternatives to each unit and repeat the start for every alternative. Keep other actors on ordinary policies when measuring a unilateral change. If several actors explore together, the result describes the mixture of other behaviours they faced.

```python
from actor_autonomy.trials import Trial, compare

actions = ("work", "collect")
samples = [
    Trial("run.1", "unit.1", "scout", {"work": .20, "collect": .45}),
    Trial("run.1", "unit.2", "scout", {"work": .30, "collect": .42}),
    Trial("run.2", "unit.1", "scout", {"work": .36, "collect": .52}),
    Trial("run.3", "unit.2", "scout", {"work": .25, "collect": .39}),
]
estimate = compare(samples, actions, minimum=3, margin=.08)["scout"]
assert estimate.blocks == 3 and estimate.units == 4
assert estimate.select(actions) == "collect"
assert estimate.select(("collect",)) is None
```

Each unit contributes one complete set of returns in [0, 1] per start. Report exclusions when eligibility changes between runs. Use outcomes measured after play. The [fitter](../runtime/actor_autonomy/trials.py) averages units within a context and start, then weights starts equally. It will only replace the first action if the gain survives omitting any single start at the requested margin. To estimate one common policy across contexts pass `pooled=True` and use the `pooled` entry. A missing context or changed ordered mask calls for the application's fallback. Keep unrelated evaluation starts for actual deployment tests. See the [Vigil morning experiment](../experiments/vigil-morning/README.md) for the distinction between intermediate progress and winning.
