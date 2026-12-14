# Actor research log

This is an append-only record of checkpoints and changed conclusions. Earlier counts belong to the specified snapshots. See the [source audit](audit.md), [research review](literature.md) and [initial machine-readable evidence](baseline.json).

## 2026-12-12 · From `6990bb5` to `a31fa10`

The initial checkout was clean. Work is local on `codex/vigil-autonomy`. No remote room, release, production deployment or signing key is required.

| Slice | Reproduction from repository root | Observed result |
| --- | --- | --- |
| Baseline protocol | `scripts/generate-proto.sh --check` | 56 artifacts checked |
| Baseline .NET | `build/tools/dotnet/dotnet test Actor.sln --configuration Release --no-restore --nologo -m:1` | 409 SDK and 42 Control Plane tests passed |
| Source Python | `PYTHONPATH=runtime:generated/python python -m pytest runtime/tests scripts/tests deploy/ford -q -o asyncio_mode=auto` | 1,910 passed, one skipped and 120 passing subtests in 156.87 s |
| Local model | `HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false OMP_NUM_THREADS=2 python -m pytest classifiers/minilm/tests runtime/tests/test_minilm_integration.py -q -o asyncio_mode=auto` | 20 passed with MiniLM v7 on CPU in 13.60 s |
| Existing plan-ahead | `python runtime/benchmarks/plan_ahead.py --repeats 10 --output build/plan-ahead.json` | Real scheduler with simulated 120 ms deliberation and 200 ms work. Median inter-action gap 122.703 → 2.407 ms. Both arms used three decisions, two actions and one concurrent decision at peak. This isolates overlap, with no evidence yet on live idle time. |
| Vigil | `python3 scripts/verify-vigil.py` | 421 checks across guild (92), online projection (68), jobs (3 covering all 48 orders), market (45), council (101), monsters (47), patrols (30), touch (35). These Play Mode checks include in-process authority and projection tests. |
| Product | `python -m pytest deploy/ford/test_vigil_release.py` and `FordMacRelease.Build` in a disposable project | Two release tests. Local universal Vigil.app, both x86_64 and arm64, bundle 0.14.0, existing ID `com.actor.ford.flat`. Local download page checked in Chrome at five sizes. |

Use Python 3.12 and an isolated editable environment, e.g. `python -m pip install -e 'runtime[dev,broadcast,codex,jev]' -e 'classifiers/minilm[test]'`. The pre-existing installed 0.8.0 wheel in this checkout predates the executable-plan sources and initially produced five import errors. A source-based run resolved this. The existing environment was left intact. Unity 6000.6.4f1 was run from a separate project to preserve the open editor and unsaved work. The checker accepts `--unity` and `--suites`, creates a new evidence directory, and fails on missing receipts, nonzero exits or timeouts. Loopback and local IPC are needed for integration tests.

**Failures and corrections.** The original satchel scenario compared salt marks to ordinary footprints. `19b2e64` tests the existing salt capacity and lifetime. `04be0c7` removes the four test piles and the prefilled bag on every new watch, retaining the purse and earned items on reconnect. `36e3bab` names the game Vigil, preserves service/protocol identifiers and separates the new signed feed from the older application layout. No published binary was replaced. One rerun stopped after 87 guild checks when the patrol briefing intercepted T during dusk. `a31fa10` tests transformation after the call window and verifies patrols separately. All eight suites then passed.

**Provider discovery.** The official `openai-codex==0.162.1` SDK reported an authenticated session. [model/list](https://learn.chatgpt.com/docs/app-server#list-models-modellist) including hidden entries exposed `gpt-6.1-terra`, `gpt-6.1-sol` and `gpt-6-astra` with low, medium, high, xhigh, max and ultra. The requested `gpt-6.2-sol` and `gpt-6.3-astra` did not appear on this surface. A listing does not establish completion, price or quota. No generations were made for discovery. Never substitute a different version under a requested model ID.

**Next checks.** Verify Windows packaging, finish the game rules and capability crosswalk, then validate a guest-only adapter against real isolated room traffic. Compare local and hybrid policies under fixed budgets and held-out seeds. Do not infer human-level social ability or full-game performance from a toy simulation or a successful process start.

## 2026-12-12 · Handbook and desktop builds

* See [Vigil rules and controls in Russian](vigil.md). `FordVillage.ExportVigilHandbook` runs only in the Editor during the jobs proof. It exports 16 item types, 15 shop offers, 8 recipes and 151 steps in 48 orders. `python3 scripts/verify-vigil.py --suites jobs` compares this receipt to the packaged version. The explicit `--refresh-rules` flag updates it after a passing scenario. Nine Python tests passed, including an intentional drift check.
* `FordFlatBuild.BuildWindows` with target StandaloneWindows64 produced `Vigil.exe` and `Vigil_Data`. `python scripts/ford-windows/package.py PLAYER OUTPUT.zip` created and verified the archive. All 17 checks in `FordInstallerTests` passed on the Mac host against this ZIP. This uses a controlled relaunch stub. Native Windows execution remains unverified.
* The Mac `/var` alias initially triggered the updater's intentional link check. Use a real directory such as `TMPDIR="$PWD/build/windows-tests/"` after creating it. Unity's standalone Mono executable lacked its native ZIP helper. The same test assembly built with `package.compile_helper(package.SDK, output, tests=True)` ran using `build/tools/dotnet/dotnet exec --runtimeconfig tests/Actor.Sdk.Tests/bin/Release/net10.0/Actor.Sdk.Tests.runtimeconfig.json TEST.exe OUTPUT.zip` after the .NET baseline. No checks were disabled.

## 2026-12-12 · A real guest bridge

After `61e2c65` the client registers the Vigil extension on an explicit Actor guest connection. It exposes only a player's projected view. The adapter checks the watch, phase, day, snapshot age, operation and range. The normal room authority still decides effects. Treat a command receipt as dispatch evidence only. Navigation reuses the player's route planner with a short, renewable lifetime. Signed builds and the public server were left untouched.

* `python3 scripts/verify-vigil.py --suites online` — 78 checks, including stale actions, hidden identity and secret ballot tests. A test double initially initialised only half a network session. Restricting that double to projection calls fixed the fixture.
* Build the standalone client from this checkout. With the runtime installed and `PLAYER` pointing at the executable, run `python scripts/vigil_room.py --player "$PLAYER" --seats 2 --output build/room-2`. Repeat with seats 4 and 8 and a new output path each time. On Apple Silicon each run created a fresh loopback broker, game authority and independent headless guests. Each watch had one private monster assignment, all purses held three coins and all bags were empty. All three deliberately invalid requests were rejected per run. Movement was 57.05, 59.49 and 50.47 world units respectively. Drift during the final 600 ms after expiry was 0 in each run. The observed durations **after all seats were ready** were 2.126, 2.176 and 2.143 seconds. These smoke checks cover startup and movement only.
* The installed extension allowlist test initially expected the original three. The amended allowlist, typed round trips and handbook suite passed 33 tests. Full regression is still due after the Skills and policy integration. Retain private raw logs under ignored build directories. Report aggregate results without tokens, player messages or assignments.

## 2026-12-12 · Command ordering and first field trials

`772d8d6` added active-lease waits for dispatch and newer snapshots. The focused Session, Skill and gRPC run passed 69 tests. The first six native guests attempting a workshop finished 5/6 professions. One route stalled. Several older stop intents were rejected as `CommandOutOfOrder`. The runtime's control queue could overtake a latest-value message with a lower command ID. The SDK checks IDs globally within each connection. Merge the surviving messages by issue ID while retaining latest replacement and control priority for non-command messages. Six interleaving cases and the focused Session, gRPC and signal suite passed (43 tests). No ordering rejections occurred in the next room.

The first six-seat field trial finished 2/6 orders. Four stalled at obstacles, two independently at the same coordinate. The watchdog correctly aborted them. The existing trail graph and sparse line checks were sufficient for a smoke walk, insufficient for closed-loop execution. Next measure traversal across all 151 legs with actual movement and collision handling before retrying in a room. These lobbies use newly randomized orders. Compare counts descriptively, not as paired trials.

## 2026-12-12 · Route experiment and Skill acceptance

A Unity Play Mode proof now runs every field leg, every workshop from the square, both stores and the belfry. Each leg starts at the previous waypoint, or the square for leg one. The client sends signed-byte axes at 30 Hz through the same movement and collision functions as the server. It must reach the requested radius before the travel budget, keep making progress and meet every perishable delivery deadline. The Editor simulates tick time. Wall time below covers the entire simulation of a route with no frame sleeps, excluding scene load. This is not a claim about rendered frame rate or network latency.

| Controller at 78 units/s | Stalls / 167 | Median ms | p95 ms |
| --- | ---: | ---: | ---: |
| Original sparse checks and 3-unit waypoint tolerance | 20 | 10.518 | 33.926 |
| Dense axis checks per tick with clamped final step | 2 | 39.286 | 129.639 |
| Simulate candidate shortcuts at turns with actual movement | 0 | 5.786 | 15.938 |

One baseline failure at (772.74, 891.24) reproduces the guest snapshots at (773, 891). The intermediate approach was discarded. The selected controller accounts for the market obstruction, uses the predicted tick origin and clamps the last input to reach each turn. It preserves the ordinary movement limits and server authority. `python3 scripts/verify-vigil.py --suites jobs` now covers 501 cases, 167 each at speeds 78, 92.04 and 94. On the expanded run all arrived on time with median wall times 5.819, 5.172 and 5.078 ms. This regression uses the fixed map with the bridge closed. Dynamic blockage, altered speeds and player input during live traffic need additional checks.

### Skill readbacks over a private network

With `fa1fc79` steering, `python scripts/vigil_room.py --player "$PLAYER" --seats 6 --scenario SCENARIO --output build/SCENARIO` used ordinary lobby trades and a new room per scenario. No test control of the authority. For `field_order` the six simultaneous clients each increased their own daily order count and received the expected wage, in 22.929–38.983 s per participant. For `craft` all six solved their own profession's puzzle and received two coins in 1.554–8.590 s. For `runes` the marked participant collected three in 23.254 s. These are separate activities with finite deadlines, not completed matches. The 35-test Python suite covers private observations, invalid arguments, visibility, readbacks, interruption and cancellation.

The Skills package uses the same installed plugin system as the station. Only explicit room operators start watches. The regular action schema excludes start, requires expected pocket contents, validates targets and confirms subsequent state. A consumed resource is not proof of a particular effect on another actor. A fully capped purse cannot establish a craft wage and is conservatively reported as unconfirmed. Every observation and action result remains session-scoped.

## 2026-12-12 · Local match policy, launch and full watch

[Guest instructions and Skill examples](../vigil-agents.md) cover the new launch profile, bounded player view, handbook lookups, monitoring and lifecycle. The station profile remains the default. Direct joins specify `--game vigil`. A local rule Brain is the default for this profile and requires no network inference. The controller follows round, day, phase and incapacitation. A lobby is not an active episode. Private council claims retain their source and time. A disconnect or duration limit never manufactures a winner.

* In the `economy` scenario a guest bought Bread, moved it to pocket 5, selected it, dropped and picked it up, selected again and ate it. The final snapshot showed acceleration, no contents and one coin. In `council` three clients witnessed a call, one message and three accepted white stones. A second seat saw the speaker's words and no other ballot before verdict.
* **Withdrawn after checking the four client logs.** In `match --seats 4` the four independent `vigil-pilot` controllers saw the same monster victory after 165.972 s. They made 103 decisions including 77 monitor calls. The per-Skill reports contained 12 event preemptions and one destination change. This measures one unseeded room. Calls to monitor do not directly measure idle time. The next experiment needs a wall-time breakdown and matched policies.
* The focused guest, episode and launcher run passed 88 tests. The later negative rescue cases verify a missing bandage and a person replaced during treatment. Build the wheel locally with `python -m pip wheel --no-deps --no-build-isolation --no-index ./runtime -w build/wheels` after installing the pinned build dependencies. Source-tree egg metadata from an earlier wheel can mask new entry points when working inside `runtime/`. Build from the repository root and verify installed plugins outside the source tree.

**Withdrawn after checking all guest logs.** In a second room, `--scenario actorctl --seats 3` launched the third independent player via `actorctl join --game vigil`. All three observed a monster win after 171.15 s. The CLI ownership record confirmed completion and cleanup of both child processes. The first report included that participant's 18 decisions but omitted its per-Skill breakdown. Replaying the aggregation with the retained local `cognitive` report gives 3 terminal results and 70 calls including 56 monitor, 3 runes, 3 interact, 2 craft, 2 navigate, 2 field orders, 1 market and 1 rescue. Six were preempted and two hit the observation deadline. No match conclusions can be drawn from two unpaired watches. A common aggregator now handles in-process and CLI participants.

Full Python regression at the guest milestone passed 2,014 tests plus 120 subtests in 153.67 s, using the source installation and local MiniLM model. The report aggregation regression was added and run separately. Repeat the full run after installing further SDK or experiment plugins.

## 2026-12-12 · Engine-independent queue

After `4ac454c`, [the SDK guide](../autonomy.md) describes port, operation, effect, queue, priority and recovery contracts. `python -m pytest runtime/tests/test_autonomy_jobs.py runtime/tests/test_vigil_jobs.py -q` passed 26 cases. Two initial adapter tests caught invalid cancellation metadata that masked generation changes as generic errors. The integration now uses the existing scheduler's event preemption code and rechecks the owner frame. Non-cooperative cleanup quarantines the queue.

`python scripts/vigil_room.py --player "$PLAYER" --seats 6 --scenario macro --output build/vigil-macro` ran six simultaneous four-operation recipes on ordinary native guests. All 24 were confirmed, without retries or fallbacks, in 11.0124–21.2502 seconds per participant. No planning provider was used. This is a scripted baseline. Further work will compare adaptive selection, learned recipes and held-out outcomes.

**Additional scope** — after the primary platform, integrate spatial speech into Vigil, keep the existing council phases, validate limited hearing at the authority, produce editable Aseprite artwork, and benchmark local, assembly, combined and restricted personal communication conditions in real play. The existing Aseprite toolchain resolves to `~/Applications/Aseprite.app/Contents/MacOS/aseprite`. At this checkpoint only public council speech exists.

## 2026-12-12 · Reproducible learning and held-out tests

`9d559dd` introduces an independent environment, checked demonstrations, duration-aware replay and data-only policies. [Relay v1](relay.md) reports all 14 arms, datasets, limitations and reproduction steps. The queue, credit, simulator and platform subset passed 60 tests. Two independent runs gave byte-identical weights, per-match rows and aggregate reports over 16,128 evaluation matches each. The first run spent 3.19 s training and 29.81 s simulating the three evaluation conditions on Apple Silicon, excluding validation, bootstrap and final checksums.

Separate option credit improves on flat replay. Imitation and explicit coordination remain stronger on ordinary maps. Filter performance reverses under forecast shift. These results motivate a held-out robustness check, support-aware fallbacks, bounded strategic guidance and direct live-game evaluation before drawing conclusions about Vigil.

## 2026-12-12 · Robustness, reuse and target identity

* `21d2e41` added optional CPU networks. In **11,520** new Relay races across three fits, neural cloning consistently beat continuing supervised weights with a mixture of TD updates and an auxiliary cloning loss. Giving ordinary forecasts prior probability .90 cost .021 points against the equal bidding rule on stable maps and gained .306 against it on reversed maps. [Full tables and limitations](relay.md).
* `cfc3553` added voting over demonstrated operations, guarded splits and a data-only Skill library. [Validation protocol](../autonomy.md). On 96 held-out maps, four programs completed every first delivery across three weather conditions. The ranking from ordinary weather lost its speed advantage under a regime change. `e8de346` added continuous selection with asynchronous advice. Nine focused tests passed, including a complete independent race, preemption after cleanup, stale proposals, timer accounting, priority and owner changes.
* While wiring target-dependent decisions, a server-side `NetUse` could fall back to a different focus if the explicitly named character left range. Reject invalid nonzero IDs for targeted items. The first test placed the second target near an obstructed altar. It failed the valid-use case. Moving the pair onto the square and verifying reachability **before** dispatch established the positive control. All 81 online projection checks then passed, including out-of-range, unknown and valid explicit targets. Zero still requests the game's automatic focus. Older compiled local players do not include this change.

## 2026-12-12 · Native timing study, provision v1

`python scripts/vigil_learning.py --player "$PLAYER" --output build/provision-v1` ran 32 isolated rooms in series. The first four supplied one verified demonstration each. A new candidate reached the task goal in all 16 fresh validation rooms. The last 12 rooms each ran four independent guests concurrently with rotating seats and professions. Each arm encountered all six workshops twice. [Configuration](results/vigil-provision/config.json), [attempts without names or dialogue](results/vigil-provision/attempts.json), [report](results/vigil-provision/report.json) and [checksums](results/vigil-provision/manifest.json). The original player was compiled before `7f34027`. This series preceded fixed setup streams. It is balanced by profession, not deterministic at the frame or puzzle level.

The task was to buy bread, select pocket one, eat it and finish a workshop. These are normal hands-on gameplay operations, not a full watch. The controlled 350 ms delay stands in for a decision. No model was billed. Reactive requests a decision before each operation. Overlap starts the next decision while the preceding Skill runs. Macro has one initial decision. Reuse reads the admitted version locally without any simulated deliberation. This is a test of scheduling limits for known work, not of prediction accuracy.

| Method | Reached goal / 12 | Confirmed / 48 | Median gap ms | p95 gap ms | Mean outside dispatch s | Mean total s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Reactive | 11 | 47 | 353.891 | 355.354 | 1.415 | 16.769 |
| Overlap | 12 | 48 | 245.959 | 295.976 | .888 | 16.261 |
| Macro | 12 | 48 | 1.007 | 1.393 | .356 | 15.870 |
| Reuse | 12 | 48 | .955 | 1.445 | .028 | 15.510 |

The median uses all 36 gaps per arm. Outside dispatch includes first-plan time, small scheduling gaps and setup. Active dispatch includes movement, feedback control and waiting for readback. These durations do not represent physical motion. Versus reactive, reuse saved 1.387 seconds outside dispatch per attempt (paired room bootstrap 95% interval 1.378–1.396). Total time saved was 1.259 seconds with interval −.648 to 3.241. Do not infer a reliable total-duration change from this sample. A single rejected command at the mill in room three prompted a fault-injection check. The process returned nonzero and retained all rows. `python -m pytest runtime/tests/test_vigil_provision_study.py` recomputes the summary and checks the original hashes and balance.

## 2026-12-12 · Reproducing a mill race

`f7dce1b` exposes optional **local authority** setup streams. The live projection test has 84 checks. Seeds for setup are supplied to the loopback broker and authority only, never the guest, its policy or a feature. `python scripts/vigil_mill.py --player "$PLAYER" --output build/mill --start 100 --rooms 6 --delay .32` delays the first eligible input above 94% progress. Time through the final 6% varies. This tests a race suggested by the earlier unseeded rejection. Its original exact cause was not recorded.

[Before](results/vigil-mill/before.json), all six mills paid two coins and closed, yet four reported failure. Five runs delayed an eligible input. In four of them the last input got `Unavailable` after the mill was finished. [After](results/vigil-mill/after.json), all six matched the later authoritative state. Four runs encountered an eligible input. Three received the late rejection. No key was retried. A successful reconciliation now requires a newer sequence, newer revision, the same watch and phase, a closed puzzle and the expected personal wage. Missing compensation, stale input and an open bench remain negative controls. Four dedicated tests passed.

## 2026-12-12 · Seeded setups and tactical replay

`python scripts/vigil_study.py --player "$PLAYER" --policy setup --seeds 141 142 143 --output build/setups` created two rooms per seed with four clients per room. [The setup checks](results/vigil-setup/report.json) compare the initial private role, trade, field offer and stage, purse, inventory count and rounded distance to the closest visible rune for each seat via an evaluator-only digest. Both repetitions matched for all three seeds, with distinct digests between seeds. The authority logs an acknowledgement and a requested study fails if it is missing. The server splits role, card, workshop, stock, altar, sky, council and patrol draws. This does not lock wall time, player timing or ambient NPC motion. Rebuild after `f7dce1b` before supplying `--seed`.

`actor_vigil.duties` supplies current objectives to the portable director. `actor_vigil.training` retains an owner-only feature key, masked choices, duration through the next actual decision, effect-specific progress and the observed team outcome. Each full match is graded after its participants return. The private training directory contains per-player actions and eligibility. Publish aggregates only. Nine dedicated tests cover interruption eligibility, recovery, private state, anonymous beast handles, council abstention, truncation and distinguishing high-return actions from frequent demonstrations. A full native training series is running with seeds 410–413. Evaluate saved weights only on disjoint seeds.

## 2026-12-12 · Private altar readback

**Withdrawn due to animation exceptions in three of four rooms.** [The exploratory round](results/vigil-runes/discovery.json) finished four watches and confirmed 83 of 96 operations. It exposed long periods on lookout and four observation timeouts. Keep its training data out of subsequent policy comparisons. In isolated reproductions, the guest offered interaction as it crossed the outer edge of the altar. A bridge acknowledgement there did not reliably lead to an increased rune count. The final failed attempts were at rounded guest distances 28, 30, 28 and 29. The server position was not measured and these distances alone do not establish the exact mechanism.

`python scripts/vigil_runes.py --player "$PLAYER" --seeds 410 411 412 413 414 415 416 417 --output build/runes` runs one assigned traveller and three still guests in each four-seat room. [Initially](results/vigil-runes/before.json) zero of the first four finished. Require a stop within 21, a newer eligible view within 24, and an observed increase after one interaction. [Now](results/vigil-runes/after.json) four of four repeats and four of four additional seeds reached three runes. All 24 attempts were at rounded distances 18–21. The skill tests pass 42 cases, including a rebound after stop and acknowledgement before readback. Training is restarting on these eight seeds, with separate evaluation seeds and unchanged gameplay rules.

## 2026-12-12 · Model roles and evidence

`a57a9d5` adds bounded language choices, recorded labels and validation-based criticism. [Results and replay](language.md). Eight completed SDK requests consumed 43,740 total tokens. The requested Astra 6.3 and Sol 6.2 were absent from this account's list. Terra 6.1, Sol 6.1 and Astra 6 all reached the ceiling on the brief diagnostic set at low and high effort using evidence prompts. Qwen3-0.6B on CPU was sensitive to answer order. The planner's option policy earned .286, validation-based selection .500 (all ties), and eight correct labels on the option learner .380. A fresh offline run reproduced the exact 3,456 match rows, SHA-256 `4ff87f9eec8805195b81843208c0458333bf32a68bf1c4eee9274b168d8b6561`. The committed archive retains only the scored choices, metadata, results and hashes. Platform and language tests pass 28 cases. Next test dependence and misleading reports, and compare to actual gameplay.

## 2026-12-12 · Order bias and private beliefs

`23cee1b` tests every local choice in every position. The semantic choice survived cyclic input changes on both 32-item splits. Diagnostic accuracy dropped, the sign of the effect on demonstration-based play reversed and evaluation cost roughly 2.7 times the tokens. Keep cyclic scoring optional. All three archived language experiments replayed without providers.

[Private testimony](testimony.md) compares six observers on 768 matched seeds per condition and two additional distribution shifts on a new set of 768 seeds. A flexible prior reduced the damage from a mostly truthful hidden player, with residual error versus pooled fidelity. Explicit relays and independent witnesses have different semantics. Two runs of the first three conditions produced identical scene and report digests. Fourteen tests include exact enumeration, order independence, contradictions, numerical extremes and separation of examiner labels from private inference. Validate in live Vigil with information that each player actually receives. No synthetic accuracy implies real gameplay performance.

## 2026-12-12 · Spatial delivery

`d7a5d75` compares four geometry rules on 4,096 pairs, includes 512 crowded bursts and fixes a flaky interest-radius fixture. `27aaa22` supplies the original layered Aseprite master and repeatable export. [Mechanics and measurements](spatial.md). The room protocol changes to 4. Keep old client experiments on a frozen source snapshot with their original descriptors. A long-running v3 hybrid arm stopped before its last seed when the regenerated descriptor no longer matched the loaded class. Its partial output is excluded and all four seeds are rerunning on the sources from `8df0465`. The eight-client v4 smoke check delivered 64 copies, isolated a personal exchange and excluded the participant who walked away. Local tests passed 127 Python cases including 27 new receipt, authority and knowledge checks. Next verify live councils and UI, then compare social policies.

## 2026-12-12 · Held-out tactics

**Withdrawn after the native log audit.** See the [fresh runs](tactics.md) for the admissible estimates. The frozen hybrid rerun reached the end. All 20 held-out watches ended for the marked side. Field care improved controlled civilian survival to 11/12 from 8/12 and confirmed operations to 126 from 76. It also produced 34 interrupted jobs and just one rescue. Do not promote on aggregate activity alone. `3c82fcc` adds private v4 delivery. The complete additional four-seat loopback council checks retained four votes in each of the combined and silent-meeting arms. Four attempts at speech were rejected in the latter.

## 2026-12-12 · Readable speech

[Actual client frames and Play Mode timings](spatial.md#reading-and-composing). Four distinct personal histories across four guests at two desktop sizes. Added input isolation, a fallback journal for late lines, mobile composition and market priority. A wound could have widened a pending whisper to a call. The fixed build discards the draft and passes 147 Play Mode checks. Next compare autonomous exchanges and practical changes to work, warnings, aid and ballots.

## 2026-12-12 · Speech during work

`5e0b462` and `5242453` together passed all 504 checks in eight Play Mode suites. The cold imports sometimes printed UnityEditor.Search index exceptions at startup, before game execution. The first guild test raced the prior pocket transition. The second ran through the source-settle assertion and measured an intermediate focus of 1.05 between 1 and 3 in a separate repeat.

**Withdrawn after the native log audit.** The extra four Keeper watches with bell enabled (seeds 630–633) had 145/182 confirmed operations, 31 interrupts, 12/12 controlled civilian survivors and four losses. No confirmed rescues. Some approaches were interrupted by shelter and did not resume. Track interrupted movement and access to the last known location in further experiments. `e39b2e6` lets a trusted host explicitly partition command ownership. Extension 1.2.0 separates speech from steering and ordinary actions. The four-client seed 626 trial delivered a message during a single 305 px trip with 14 route commands and rejected a second directed message out of range. All 66 generated artifacts passed freshness checks.

## 2026-12-12 · First autonomous exchange

`5607fb1` adds a standalone Director participant with an independent speech lane. Its observer registers only personal percept numbers. Control uses recognized phrases and public names. A sender cannot claim a sight receipt. Propagated allegations and endorsements do not supply independent witnesses to the evidence model. Eighteen tests cover offers, hearsay, silence, late responders, phase boundaries and personal delivery. Three more exercise the offline grader. Run a pilot before freezing the channel test. Check for repeated lines, improbable trust, interrupted assistance and actions that advertise knowledge the agent does not have. Keep complete records under the private output folder.

## 2026-12-12 · Withdrawing affected native comparisons

A returned terminal result did not guarantee valid guest execution. Scanning the original seat logs found `NullReferenceException` in `UpdateResidents` across **all** 8 training and 20 held-out rooms in [the historical tactics comparison](tactics.md). Also exclude the four later bell runs and the initial route ablation (16/16 affected seat logs with renewal disabled, 13/16 with it enabled). The 1.1 second cold animation and delayed idle by a fire tried to look up absent Warm and Cold clips. Play Mode now checks 4 costumes × 4 directions × 2 winter states. The new test failed on Werewolf ColdNorth before the change. All 79 monster checks passed after binding the correct existing directional idle frames without copying sprites. The study harness scans every worker and guest log including an actorctl child, and rejects a runtime exception before accepting a match. Repeat the route, training and evaluation cohorts without reusing weights. The first autonomous channel pilot will use the corrected executable.


## 2026-12-12 · Native follow-up, 029bbd0 through 4bcdb8b

The current clean macOS authority and guests have executable SHA-256 `ff5a2b45c1a15129aba7cb85a1a6efc81f6732f6f961a6c4d8a7c4873e601b17` and Assembly-CSharp SHA-256 `91fdcaf2598869ce7d36b88c7271a8a0054542e91058ff944702c49600536e9a`. Testing uses ignored build folders and disposable localhost rooms. The provider is never given the seed or another participant's evidence.

- Feasibility, seed 651. Four concurrent Directors, all channels. 26 successful utterances, two mutual agreements, both accepted jobs executed, three rescues. Three receipts of mistaken identity claims, one flagged. A second run with local speech and meeting but no asides gave 24 lines. Bystanders received seven directed lines with asides enabled and eleven without. None had a traced response to an overheard line. This exploratory comparison motivated a change to the policy. Seed 652 is also excluded from the panel.
- `029bbd0` exposes `vigil-social` via BrainRegistry and actorctl. Apply `a22d87d` to ask an overheard volunteer for news or aid if they are still reachable. In a 4-seat private test with `--scenario actorctl --brain vigil-social --channels personal --seed 655 --seconds 285`, all four guests completed with the same village win in 95.25 seconds. 132 decisions and 18 speech skill calls. 12 operations preempted by game events. The actual launcher confirmed owned process cleanup. These are lifecycle checks. They provide no estimate of a general win rate.
- `79de5d4` fixes the [panel plan](../../experiments/vigil-social/README.md). Frozen before observation of the evaluation seeds, scheduled in even and odd position shards. The work directory stores one independent manifest per arm and seed. Never combine rows from other source hashes. `5559a57` is the separate source snapshot for rerunning tactics. Compare only completed manifests with matching initial conditions. The normal Play Mode tests and the command-line client do not need either experiment.
- `4bcdb8b` adds a separate [strategy probe](../../experiments/vigil-social/strategy.json), 35 masked dialogue/ballot decisions and 12 solver-checked diagnostics. The optional provider input is the fixed generated questionnaire. No individual trace or world state is needed. The social channel study does not use these choices. The model comparison needs fresh native seeds. The seven-call allowance is independent of the earlier Relay study.

The 166 Vigil tests passed before adding the strategy study. A focused run of 60 tests for strategy, language, dialogue and the installed Brain passed after the change. Full regression, a renewed crew-size test, ordinary game rendering and final platform builds remain open at this point.


## 2026-12-12 · Recovered attempts and the installed participant

- [Counsel](counsel.md) records structured answers, limits and wall times for the social questions. The two language experiments together used 15 remote SDK turns and 89,803 measured tokens including cache. The second series crossed its between-call stop threshold by 1,063 tokens on the final response. No additional remote calls are planned. `bc4c238` pins the independent exploration, teacher and live local inference plan. The M3 Pro measurements distinguish use of a result from completion of a model pass.
- In the clean repeat on `5559a57`, all 8 training and all 4 reference watches completed. In the first Q cohort, start 511 lost fresh observations on several seats before the result. During the same wall-clock interval, channel start 704 with the direct memory also lost two final observations. Guest logs show readmission. Both cohorts failed their completeness gates. Retain the affected Q batch (three other completed starts) privately and repeat the whole four-start batch. For the resumable channel study keep completed manifests and repeat only the failed cell. The repeated 704/direct and 511/Q reached full agreement on the terminal observation. A process-scoped idle sleep assertion now covers the long macOS series. The cause of the interruptions is not established.
- `73963c8` re-fits the table from the private trajectories, checks policy and source digests and adds `--routes` for paired trials which can differ only by renewal. `0bb8898` separates two fake SDK counters that previously collided under the full broadcast suite. `7c92015` installs the guarded local reaction hook and `f23e7f8` exposes [vigil-company](../vigil-agents.md#разговор-по-пути). The controller test negotiated the real extension, kept a route live while addressing a newly arrived witness and charged two decisions. Its server acknowledgements are fixtures. Native launcher verification remains a separate check.
- Full offline regression through `f23e7f8` passed 2,295 tests and 120 subtests in 168.43 seconds. Command from repository root on Python 3.12.3 with installed developer, Codex, broadcast and classifier test dependencies, `HF_HUB_OFFLINE=1 OMP_NUM_THREADS=2 python -m pytest runtime/tests scripts/tests deploy/ford classifiers/minilm/tests -q -o asyncio_mode=auto`. Two local four-person rooms were running during this measurement.


## 2026-12-12 · Network replay, player beliefs and recovery

- `e73c9cf` and `672e089` add a calibrated comparison of state encoders and make logged exceptions fail the isolated check. [Eight clean Unity suites](results/vigil-wire/summary.json) passed 550 checks on 6000.6.4f1. Run `python3 scripts/verify-vigil.py --output build/isolated-check` from the repository root. The handbook matched the engine output. [Eight listeners](spatial.md) with eight new entries each cost p95 115.0 µs for encoding all eight packets, down from 151.2 µs with the stock writer, with identical bytes. Reading and projecting the journals still create managed objects.
- `81940b5` adds [postgame replay](../../experiments/vigil-social/README.md#additional-private-replay). The primary panel reports the last active assignment. The new diagnostic links each acceptance to the actual offer and a later action, and tests alternative memory rules without feeding private data to an agent. Agreement on posteriors and event-by-event changes held on the first 20 eligible channel games, independently of the original aggregate format. An additional 30 tests of replay, manifests and grading passed. Complete the frozen panel before calculating treatment contrasts.
- Private study input directories include `build/autonomy/clean-*` for the tactical comparison and `build/autonomy/panel` for channels. Use runner snapshots `5559a57` and `79de5d4` respectively and the identical player executable, whose SHA-256 is in the config. For model exploration, agent and live panels use `bc4c238`. Reproducing one treatment with a newer policy or serializer requires a new cohort. Avoid pooling it into an old score.

## 2026-12-12 · Independent checks across games

- [All 28 tactical rooms and eight renewal rooms](tactics.md) passed the corrected player's exception and terminal checks. The renewed side of the route experiment gained 58 confirmations and 24 attacks. Nine fewer controlled civilians survived. The simultaneous change to both teams prevents assigning this to one side. The next comparison should isolate that factor. The shorter non-recovery wait mostly reflected incapacitation. `62dd387` separates wait causes for subsequent runs.
- `8c17035` and `3fd52bd` extend private reports and replies. `d89e9a0` models listener knowledge. `03eefd8` uses heard commitments and observations to divide work. `db5d5d1` registers the paired intervention. Full offline Python regression through that snapshot passed 2,412 tests and 120 subtests in 170.61 seconds.
- `3d91306` and `c9e2529` connect callback-driven hosts and optional [PettingZoo games](../pettingzoo.md) to the same Director. Two stream tests and fifteen adapter tests passed including both third-party games. The simultaneous game retained the last rewards without creating a verdict on a time limit. The second shard of the channel study started after the route cohort, with both shards pinned to `79de5d4`.

## 2026-12-12 · Missing replies and local strategies

- `149eb42` marks zero-sum opposing continuations, `bebd606` bounds unobserved replies, `08026d7` fixes the design and `282587f` runs the [external game study](duel.md). All 63,488 games and the complete repeat passed. Both journals and reports matched byte for byte. Symmetry, perspective, interval and adapter tests passed together (66 checks). One training fit remained vulnerable as second player. Test active collection before increasing the training budget.
- `ffad1fd` loads a checked data-only strategy on the installed `vigil-company` Brain. It maintains a separate decision log for each owner and rejects a policy swap during play. The [ensemble example](../../examples/vigil/ensemble.json) regenerated exactly. A mock owner chose silence from a loaded table. Full client verification including a fitted social policy is still pending.

## 2026-12-12 · Goal-directed collection

- `ef54242` fixes the [follow-up design](../../experiments/frontier/README.md) and implements guarded replay. `7d14fa9` runs it. [Four training blocks](duel.md#actively-return-to-a-missing-reply) covered the entire small public graph in 638 games each. The second run reproduced the table, report and both journals exactly. The learned table matches all optimal move sets in all reachable decision states. This result depends on cooperative public training. No public graph is shared among Vigil players.
- Refreshed the local editable install after adding a package. Core tests work without optional environments. A separate path containing the pinned PettingZoo extra ran all 19 adapter and frontier tests, including actual games.

## 2026-12-12 · Private mirror evidence

- `f28e6b6` fixed a duplicate test file name in the joint Python run. 578 tests plus 120 subtests passed, with three skipped optional games. The pinned PettingZoo environment ran 38 tests covering those three. An additional scenario for a returning hunter brings the Vigil subset to 309 passing tests.
- `vigil` 1.3.0 uses [owner-only, signed reflections](spatial.md). All 168 online Unity checks passed, including tampering, range, another guest, anonymous transformation and disconnection. The 66 generated files match source. The age of a transient banner can no longer confirm a mirror skill. No role is inferred from another agent's words alone with certainty.
- The first two channel shards remain on frozen 1.2.0. The current social participant can now interpret a mirror but has not yet demonstrated a successful investigation starting with empty pockets in an autonomous watch. Measure how often one can earn, obtain and use it before the bell.

## 2026-12-12 · Investigation experiments

- `25f85ea` implements bounded exchange planning with two objectives and exact enumeration checks on 128 small graphs per objective. `774e1af` applies it to the actual satchel and [192 possible first-day order pairs](supply.md). Timings differ but both catalogue reports and offers reproduced exactly. The fixed four-trade cap failed for a recipe requiring four ingredients. It now derives from the public recipe.
- The [inquiry protocol](../../experiments/vigil-social/inquiry.json) separates cost, number of visits and availability of a finished item. A personal check must have reached the owner by a confirmed ballot to count as timely. The standard actor may use a found mirror. Paying specifically for investigations remains opt-in. No claims yet about a match advantage.
- 366 Vigil Python checks passed including 13 pursuit and acquisition cases, followed by all 17 matrix checks with the direct cost contrast. A replay of 72 complete pre-mirror games recovered the original aggregate scores and private updates after the new sight types were added. The first channel shard finished on 1.2.0. Exploration uses separate seeds 800–823.

## 2026-12-12 · Listening and clarification

- [Speech recognition experiments](listening.md) cover 650 labelled examples, additional perturbations, 144 reserved appeals and near misses, plus 72 new local reformulations of public templates sampled by intent from 54 completed native games. No private messages went to a model. See `4be45fa`, `fbb03c5`, `0da9da3` and `7edd2d7`. The best filtered classifier still raised a false alarm after treatment. Its weights stay outside production.
- `75c67a6` adds the conservative forms and a literal control. The offline Python run on this commit passed 2,622 tests and 120 subtests in 170.53 s with five optional tests skipped. The pinned PettingZoo path separately passed 38 adapter, duel and frontier checks.
- `f4d6503` permits a single directed request to rephrase a question. 158 focused checks passed. The [next comparison](../../experiments/vigil-social/reword.json) tests passing and pausing against a shared vocabulary and two one-turn listeners. 27 checks for the grader and panel configuration passed. All 88 complete rooms from the ongoing channel study still reproduce their private grade and perspective replay. Native clarification exercise and comparison remain pending.

## 2026-12-12 · Two pairs, first learned profile and a busy council

- [Assignment](../../experiments/allocation/README.md) compared task coverage under a shared view, missing information and unreliable trust. The high overhead of an exact assignment in some settings buys no guarantee of better coverage by independent observers. `9e47f4f` fixes the [six-arm care comparison](care.md). The preliminary count on the first 16 exploration starts was reproduced against the closed manifest.
- `7b7488f` preserves a legal vote with a full, multilingual earshot. Under wire, JSON or aggregate pressure, installed policies may name [a bounded list of complete turns](../autonomy.md#keep-an-actionable-observation-when-its-history-grows). The world, event priority and data expiry stay intact. The complete offline suite passed 2,691 checks plus 120 subtests, with five optional tests skipped. Elapsed time was 173.12 s.
- [Four-client dialogue](listening.md#две-пары-на-одной-площади) passed on 1.3.0, including two agreements, separate private histories, a restatement and an audible lead that became a confirmed visit. Eight autonomous and three scripted utterances. Controlled timing and short duration limit inference about incidence.
- `3deba38` publishes [the social fit](counsel.md#какие-решения-удалось-выучить-в-игре) and [an installable hybrid](../../examples/vigil/hybrid.json). Two fits agree exactly. All 16 held-out variants instantiate from the published records in the frozen training revision. No outcome from the new starts contributed to training. Next verify the held-out panels and the installed runner separately.

## 2026-12-12 · Wake deadlines, owner receipts and the first complete communication comparison

- `7767896` set up an [episode rotation measurement](architecture.md). `833381e` wakes on completion and then the actual restart deadline. At 20 ms cooldown without new frames the median excess fell from about 365 ms to 3.3 ms. `e8fa5d0` adds [wall-clock attribution](../autonomy.md) with an independent parallel meter. Check [the wake run](results/rotation-wake/report.json) and [the instrumented replay](results/rotation-meter/report.json).
- `309fba9` supplies thirteen rule topics to guests. `e28aa17` protects the receipt of a just-finished purchase when the inventory change unlocks an inspection. `ed83b05` tracks item changes even if no receipt is collected. `ba0eb5c` adds a paired development check. Keep the real inquiry starts unopened until that check.
- [Channel study](channels.md) completed 54 games per shard with `79de5d4`, the same 1.2.0 executable and 12 matching initial fingerprints. The scorer verified 108 manifests. The [additional replay](results/vigil-channel-beliefs/manifest.json) verified all 432 personal histories. No original grade changed. The ordinary evidence policy won twice for the village, its repeat four times, and the last-four-accusations policy nine times. Six false switches on the latter are a reason to examine repeated accusations independently. Changes in clock timing also make a two-win difference unconvincing in this test.
- Offline Python at this point, including the reader tests, passed 2,736 tests and 120 subtests with five skips in 170.26 s. Continue the language policy comparison on starts 840–847 and run an independent follow-up to the memory result. Keep the reference policies fixed.

## 2026-12-12 · Reproducing decisions before a vote

- `749c44d` adds the [offline reader](explorer/README.md). The four widths 1280, 768, 375 and 320 px passed the offline Chrome check with 88 selectable comparisons each. Readers can reproduce every interval from public scores.
- [Repeated accusations](channels.md#откуда-взялись-шесть-неверных-голосов) explain why removing only the first speaker did not change the six mistaken votes in the recent-memory arm. `6f3af35` registered an independent 2 × 2 [timing test](../../experiments/vigil-social/timing.json). `f8e0672` checks receipt order, endorsement and support diagnostics.
- [Development repeats](supply.md#when-an-inspection-outruns-its-own-purchase-receipt) on the 1.3.0 executable confirmed the six expected receipts without the bell. With the bell a purchase still interrupted by discussion left stock unchanged. The other start produced an identified mirror sight before the buyer voted. The nine-game report excludes a failed launch before guest 3 connected. After preserving that directory the same frozen runner started all four guests. `7920676` distinguishes an early exit from a bridge or lobby timeout on future code.
- Two interleaved shards of the 16-policy comparison are active on `bc4c238`. The commands use the recorded strategy and fit archives. No new remote model calls. Keep every private participant history under ignored build output. The next score is admissible only after all 128 watches pass.

## 2026-12-12 · One model per participating seat

- `701f91d` meters a bounded advisor across objective episodes. `3eb813d` registers [vigil-local](../vigil-agents.md) and a pinned offline scorer. [Eight cold starts and 48 queries](counsel.md#загрузка-модели-в-матче) agreed on all 24 input pairs. The median worst scheduler gap during load fell from 144.2 to 12.15 ms in the separate process configuration. This measures responsiveness, not wins.
- Installed the `0.8.0` wheel in an isolated Python 3.12 environment with dependencies shared from the development environment. From outside the checkout `actorctl doctor` registered all four Vigil brains. An isolated child loaded the verified weights on Metal in 4.36 seconds, chose an allowed intention using 168 input tokens, exited normally on EOF and released a second child interrupted during loading. No broker or remote model participated. The full Python suite at `3eb813d` passed 2,775 tests plus 120 subtests with five optional skips.
- Added two installed-provider controller tests with a deterministic child. Both metered 142 tokens across an episode change, only the timely response produced a command while walking. Losing earshot, a silent observation and a form change now discard pending suggestions. The last affordable result stays eligible and the next invitation gets an immediate rule answer. The affected set passed 483 tests. A four-client terminal CLI run is still pending on a free native slot. Frozen comparisons keep the code they began with.

## 2026-12-12 · Retrospective client checks

[The diagnostic inventory](../../experiments/vigil-social/history.json) names 154 earlier rooms with 575 guests. [The second pass](results/vigil-history-logs/report.json) found runtime exceptions in 155 guest logs across 48 rooms and zero authority logs. Of those 48 rooms, 40 had already been excluded (28 tactical runs, four with the bell and eight route comparisons). Three more were an abandoned hybrid prefix. The folder for its fourth start was empty, with no game to count. The remaining five were two early pilot launches and three exploratory watches. The earlier records above now carry explicit withdrawals. Discard the **whole** four-room exploratory series. Check replacements on the current production code before relying on the pilot launcher.

- No such signature appeared in the 20 two-seat training and validation rooms and 12 four-seat tests of provision skills, the 12 short altar reproductions, the 36 corrected tactical and route runs, the 24 social training watches or the later four-seat social CLI pilot.
- A [separate audit](results/vigil-channel-logs/report.json) verified the [published cell hashes](results/vigil-channels/cells.json), frozen settings, channel flags and seeded authority acknowledgement in all 108 rooms. Zero flagged process logs out of 108 workers and 432 guests. Missing, extra, aliased or empty guest logs reject the check. A clean log cannot establish match completeness or successful learning.
- [Recheck procedure](../../experiments/vigil-social/README.md#rechecking-native-process-logs). Keep private logs in the ignored build directory. The public digest covers an ordered cohort and its process contents. There was no commitment to the raw logs before this retrospective scan.

## 2026-12-12 · Time-limited transfers

[Route design](../../experiments/transit/README.md) registered in `3991412`,
then `c747c7b` measured the steering. `e05fae5` implements the portable
cost comparison. `7d8333b` fixed nine stalls on the road from the ferry
while preserving the other 1,927 travel times. `497a869` adds an
owner-only skill and a second, shorter approach where proximity alone
is insufficient. [Route results](transit.md) selected the more conservative
policy on the second approach. It cost 6.49 seconds on average against
7.90 walking and 9.18 for the nearest roost. The registered first pass
rejected all flight choices due to blocked access. Repeat checks on seed
1701 produced identical score files. Independent layouts of altars 1702
through 1704 gave the same selection. Full client timing and the 128-game
strategy panel are pending. No in-flight change enters a frozen comparison.

## 2026-12-12 · Archive, replay and source verification

- `482fd1f` preserved the original four incomplete releases as checksummed subsets. The replay of learned delivery programs matched the reference through every one of 1,152 recipe attempts across 96 shared test starts. `actor-research archive` and `match` handle publication and independent replay respectively. All 2,868 Python tests passed with 120 passing subtests and five optional skips. All 38 targeted tests in the separate PettingZoo environment passed. The clean Unity copy passed 558 assertions across eight suites, including a new map check, with no exceptions.
- `8859e39` fixed the measurement code before eight CPU and Metal queue tests. [The results](counsel.md#срок-ответа-на-компьютере-игрока) in `f77d6f0` confirm 48/64 and 64/64 timely direct decisions respectively. The two initial exploration archives have a recorded intermediate worker hash with no exact match among committed sources. They remain separate. No new remote calls.
- [Verification instructions](reproduce.md) cover the full release inventory. At this checkpoint 47 manifests, 147 files, 90 omitted hashes and seven older diagnostics passed. Git matched 365 module records, with two declared earlier gaps and two external PettingZoo entries. The complete code digest of the 108-room channel panel matches `79de5d4`. The initial 21 offline comparisons regenerated 69 matching files. The repeated queue test added three more. A separate wheel installation with just base requirements passed `pip check` and all 14 default offline replays.
- The strategy panel is still running with `bc4c238` and the original native build. The client built for subsequent functional checks includes the steering changes. Its Assembly-CSharp SHA-256 is `2835e0253f7e9f7d80546eeac6f17b58f5baa29c63c58009ed62eee2b3fd8e5e`. Never add it to an existing comparison.

## 2026-12-12 · Private records and reproducible calculations

- `ef210bd` measured repeated forms within each listener's own deliveries across 108 verified watches. `cd79ee9` and `63132d5` connected withdrawal of a request to cancellation of the approach. The Python suite passed 3,018 tests plus 120 subtests with five optional skips. A clean installation without model weights reproduced 19 offline studies. Full client checks are still pending.
- `f836fd5` and `1b6b3fe` added offline token reconciliation. The original 15 remote calls totalled 89,803 tokens, including cached input. The second series ended 1,063 above its 45,000 soft stop as the last batch completed. No new provider requests, no inferred billing rates.
- `ea85058` replaced private transcripts as a requirement for repeating the Q fit. A fresh run on per-game counts matched all 35 decisions or fallbacks. Only seven of 14 definite choices survived every leave-one-room-out fit. The [sensitivity report](counsel.md#как-устойчиво-решение-если-исключить-одну-партию) records alternate signals, discount and update limits. Another offline replay reproduced all four files exactly. The original held-out series remains on its frozen weights and code.

## 2026-12-12 · First held-out strategy comparison

All 128 games from `bc4c238` completed on builds with the original 1.2 observations. No exceptions in the native logs of 128 authorities and 512 guests. Each of the 16 arms used eight new starts. The [report](counsel.md#один-и-тот-же-дозор-с-16-стратегиями) includes the full treatment table. `beaa495` reproduced all 2,759 advisory decisions, including seeded selection. Q and ensemble each reached five village wins, rules one. Q produced ten more correct civilian votes and four more errors. The 48 exploratory tests in `c638de7` gave a minimum Holm-adjusted probability of 0.75. The comparison cannot establish a superior model.

The [witness transfer](witnesses.md#первая-проверка-на-новых-стратегиях) improved Brier error by 0.251 on fixed testimony, adding 12 mistaken virtual accusations. This fails the rollout condition. Preserve this test and its untouched thresholds for coordination and timing. Replaying [different phrasings](listening.md#независимая-проверка-формулировок) on 6,865 deliveries decreased form collisions, with no change to decisions by design. All results remain local and independent of the current HUD changes.

## 2026-12-12 · Reading time and conflicting requests

- `672ca68` records the four-person request withdrawal on seed 704. The bystander could not cancel another speaker's request. The traveller kept a purchased bandage and stopped 26 pixels from the start. An independent later approach ended within 22.8 pixels of the shop.
- The original placement could give a long warning only 125 ms in the pilot. `733b5c8` preserves screen order and visible time, with a bounded age. Unity passed 176 online checks. After an incomplete launch in the original comparison, `b2cca93` introduced verified room checkpoints and we repeated the full comparison. Both desktop series replay from archived frames. [All 64 revised reads](spatial.md#matched-desktop-results) met the conservative minimum. One isolated 130 ms repaint gap remains unexplained.
- `11dcfc5` froze the follow-up test for witness advice. `90d8233` and `84850ac` added an optional agreement check and offline evaluation. In discovery the first 310 votes yielded 18 additional correct decisions without an extra mistake. This is a retrospective calculation. Both independent cohorts remain pending. The coordination pilot on 910 and 911 completed, and the first 40 of 80 scheduled conditions are running with `db5d5d1`.

## 2026-12-12 · Speech decisions and ballots

- `629414f` permits the ordinary client to load a strategy restricted to speech or ballots. `da48e5b` fixed the [four-way intervention](../../experiments/vigil-social/README.md#what-transfers-from-the-learned-social-policy) on starts 1500–1511, including paired comparisons and a separate count of excluded opportunities. It binds the original 24-room model to its original content and action masks. No held-out games from this design have run yet.
- Two isolated launches on the development client (660 and 661) reached an authoritative result at all four seats. Metal was ready after 4.71 and 4.50 seconds respectively and accepted one and three choices. These are diagnostics. Run the new [installed-client checks](reproduce.md#проверка-установленного-клиента) on a consistent wheel and client for release evidence. The distinct live language panel is running against the earlier `bc4c238` snapshot.

## 2026-12-12 · Outcomes for coalesced commands

- `ce48ed7` and `5d02d7a` isolate [Python queue latency](architecture.md#what-happened-to-my-command). Replacements and pre-dispatch expiry resolved locally on all 128 trials with no increase in wire results. The new regression tests reproduced three failures before the fix. The focused suite passed 75 tests afterward.
- The ongoing context-sensitive model and coordination panels use their original frozen runtimes. Bridge rejections in those logs cannot be counted as Python replacements. A separate measurement needs to identify whether the bridge displaced a stop or a movement command.

## 2026-12-12 · Millisecond-sensitive legacy classifier

- The first full Python run after `1a6f4b0` had one failure, 3,203 passes, 5 skips and 120 subtests passed. Real MiniLM v7 received the active plan and selected the preplanned response. In the derived example without that response it missed review on a 3 ms own-state and 2 ms field sample. Keeping observations intact and changing two wait descriptions affected review scores substantially.
- [Check before changing any projection](../../scripts/minilm_age.py). The proposed short seconds notation retains exact wait durations. Compare the old stringified dictionary, seconds, integer milliseconds for these whole-ms cases, and a sentence. Keep the same weights, threshold, renderer, owner and observed ages. The development set tests 40 clock pairs. Additional checks vary the durations, omitted steps and clock offsets. Reject a new default if it introduces false reviews for covered plans, regresses any duration group or still misses a review on the integration durations. This probes one legacy plan contrast only.

## 2026-12-12 · New measurements

- [Sixteen completed context-sensitive games](counsel.md#когда-вопрос-зависит-от-текущего-разговора) on `bc4c238`. All 64 guest logs and all 16 authorities passed. Qwen used 37 direct and 37 cyclic answers, at 199 and 611 tokens per usable response. No deployment change. Both coordination shards are running on `db5d5d1`.
- [Three staged hand-offs](care.md#delivery-and-interception) on `ff25f65` demonstrated direct and whispered agreements and interception. Next measure actual contact in open play.
- [MiniLM synthetic paired probe](results/minilm-age/report.json) on `ef7724e`. With eight wait configurations and 72 age pairs the old representation missed 381 of 576 uncovered cases. The longer sentence missed 432. Both short forms missed zero and no method triggered a false call on the covered examples. Keep the seconds form to retain non-integral milliseconds. This is a lexical sensitivity check on one legacy event, not an independent estimate of MiniLM accuracy.

## 2026-12-12 · Full regression and tactical coverage

- With `e1108c8` both integration modes and the original failing 3/2 ms contrast passed. The full offline Python suite passed 3,215 tests and 120 subtests with 5 skips. This includes the existing MiniLM checkpoint.
- The [choice support audit and new protocol](../../experiments/vigil-morning/README.md) address a limitation of behavioural cloning. All 3,074 decisions with several possible top-level jobs in the 236 initial social and strategy games took the first ranked candidate. The new experiment varies one early decision and records time with a usable bandage after the public work requirement. Both coordination shards remain on their original code.


## 2026-12-12 · Installed openings and first council records

- `700b7dd` fixes the first-job collector before observing the experimental starts. `2c7ad69` and `7595940` bind new room tests and the installed `vigil-company` profile to a verified training report. The first selection survives an episode boundary within the same watch. At `7595940`, 3,271 Python tests passed, 5 skipped and 120 subtests passed. This is implementation coverage. No opening is recommended from it.
- The [council protocol](verdict.md) was committed at `11b8597`. The collector at `274357e` restricts each owner to its own choice, the public totals and a final reason code. All 3,412 ballot assignments on two to five seats passed a separate enumeration of whether changed votes could affect the verdict. At `267ba74` the three predeclared contrasts are available through `scripts/vigil_contrasts.py --panel verdict` once the native panel is complete.
- The offline reader in Chrome passed 322 selections on each of four viewport widths, including a 320-pixel mobile view. It contained the channels, agents and live panels. New studies appear only after their paired inputs pass the independent reconstruction.


## 2026-12-12 · A real wheel outside the repository

- `b4eb6f1` gives the development wheel its own identifier `0.8.0+vigil.1`. No published assets or services changed. The older package probe rejected any second game profile and lacked several fixtures. An initial clean run then exposed a mock asking the host for the versions of two absent ML libraries. The fixture now models those versions and forbids looking them up on replay.
- The [isolated wheel check](reproduce.md#установка-из-wheel) passed 2,805 tests with 8 skips and no failures or errors. The probe detected 2 game profiles, 51 Skills, 18 Brain providers and 40 event rules, including Vigil 1.3.0. No model provider, Torch or PettingZoo was installed for this check. A second environment with optional dependencies accepted the same wheel and `pip check` reported no conflicts.
- The verified local file had 730,510 bytes and SHA-256 `1f8f54f704bbfce842014333cc4d24267af9d10acab0037b0178f74b11ff1a48`. The release checker compared all source payloads, metadata, entry points and RECORD checksums. A rebuild may have a different ZIP timestamp and digest. Do not use this digest for later revisions.


## 2026-12-12 · Voluntary exchange and opportunities for care

- [The first unscripted exchange](care.md#four-unscripted-watches) occurred in one of four free pilot watches on `e5972e4`. The recipient had a confirmed unit but no confirmed later rescue. Both ordered pairs in reach involved that one recipient. Keep the distance and privacy rules unchanged. The follow-up at `0cdeed1` crosses access to private speech and permission to offer a spare over 48 watches on new starts. It includes all starts, even those with no need.
- [Night observer](care.md#when-an-injured-person-is-visible) at `94cad9b` separates kit shortage, health, proximity, threat and availability of a direct command. It captures the condition at the end of an interrupted approach. Missing sightings stay unresolved. The two pilot watches record command receipts and first-day verdicts as well. Aggregate results are pending.
- The offline verifier accepted 74 archives with 224 recorded result files. Confirmatory channel, strategy and live panels still cover 252 complete rooms at this checkpoint. Short interventions, controlled exercises and pilots have separate status.


## 2026-12-12 · Quiet test clients and a local human seat

- Paused the two test runners to disable audio at the user's request. Kept 40 + 26 completed coordination rooms. Moved incomplete 931 standard and the interrupted motion pilot out of the scoring roots, then restarted with the same code and seeds. [Audio settings and scope](reproduce.md#как-запускать-матчи-без-звука).
- For three empty menu samples the macOS CoreAudio property `kAudioProcessPropertyIsRunningOutput` was 1 for the original test client and 0 for each variant with audio disabled. It stayed 0 in checks of both authorities and all eight guests after restart, including at council time. No sound was recorded and no system volume control was changed.
- `a6269c4` adds a local human seat or a view through a single agent. Hidden clients and the private authority get a per-process quiet flag. Only agents have an Actor endpoint. 29 launcher, join and broker tests passed. Native acceptance of this path remains separate.


## 2026-12-12 · Navigation and care pilot

- On `94cad9b` the [motion collector](architecture.md#two-complete-watches-with-a-private-motion-trace) reconciled 2,206 commands including 36 replacements at the bridge. All ten displaced steering updates were followed by cancellation stops. Keep the distinction between receipt, arrival and confirmed effect.
- The same [two watches](care.md#two-different-dawns-under-the-same-council-result) exposed 46.67 observer-seconds with a visible casualty and no bandage in the lost watch. Four of six cancelled approaches across both games ended in contact. Public verdict and ending checks passed. These are exploratory measurements, excluded from the planned factorial comparisons.

## 2026-12-12 · Playable local seats and route accounting

- [Two complete watches on the editable install](results/vigil-play-smoke/report.json) with `13a4926` and the silent test client covered four agents under `--watch` and three agents beside a fourth, ordinary unbridged guest. Both reached the result and all seven agents observed it. The room logs were clean. The seats made 326 decisions, 63 active completions and 32 of 34 immediate reactions. Four reactions overlapped longer work. The ordinary seat accepted no automated inputs. Keyboard and window interaction require a separate check.
- The [route pilot](tactics.md#when-an-interrupted-walk-ends-in-aid) motivated tracking the immediate successor of a repeated approach. `aac3666` separates the walk from its effect. Fourteen tests cover identity, segment boundaries, totals and incomplete traces. Keep both pilot sets outside the registered comparisons.

## 2026-12-12 · Rechecking care, coordination and testimony

- `8b90bda` reconciled 518 [rescue attempts](care.md#how-long-did-helpers-wait-for-a-rescue-outcome) across the initial 236 games. The new `monitor` and `attentive` modes are opt-in. `fe11b7c` pins the intervention and its 48-room plan. The full Python tree passed 3,410 tests and 120 subtests with 5 skipped. Two more real queue cancellations passed subsequently. The runtime package must be rebuilt for these additions.
- [Coordination](coordination.md) finished on `db5d5d1`. All 320 guest and 80 authority logs passed. One incomplete standard room was isolated when silencing the tests. Excluding the affected start did not change the recommendation. The viewer passed 394 comparisons at each of four viewport widths. Rebuild it before running the evidence verifier.
- [The first independent corroboration check](witnesses.md#перенос-на-координацию) added 72 correct votes and zero errors in 196 eligible decisions. Hold the live trial until the timing study also passes. Do not treat unconfirmed bell tasks as broken promises. Determine the caller from the owner's authoritative view on the next client and verify competing calls.

## 2026-12-12 · Council ownership across a phase boundary

- `db0711f` exposes one private receipt to the caller in Vigil extension 1.4.0. No change to the room protocol. Online verification passed 179 checks. `f6641d4` matches optional postconditions across a cancelled one-call goal without reusing the old lease. `fde7f25` adds a [four-seat contention case](coordination.md#кто-действительно-созвал-сход). Batch verification runs with audio disabled.
- The first pass of owner reconciliation passed 787 focused tests. Regrading the private trajectories matched all 332 published room scores plus the first 21 route rooms. They contain no caller receipt. The contention case and a prospective pilot still need to run on the 1.4.0 client before comparing promise fulfilment.

## 2026-12-12 · Model choice and prompt order

- [Two pinned model families](families.md) completed 12 local batches. Qwen exactly repeated all four corresponding older batches. The evidence prompt always selected A in 35 discretionary decisions for both models. `45e7768` recovered 37/37 first choices in live direct responses, 58/58 for the precomputed table and 14/37 with cyclic averaging. Six offline replays matched without loading either model.
- Three additional CPU instruction reuse checks preserved all tested choices. [Prospective native trial](families.md#план-игровых-испытаний) reserves 2152–2159. [Calibration](calibration.md) compares corrections on separate templates before considering any alternative for play. All these runs are local. Warmup is charged separately in new panels.

- `01c4cc8` completed 2,176 CPU forwards for [label calibration](calibration.md#результаты). No single-call correction passed. All three archive files reproduced offline. A two-order average looked promising only on one Qwen instruction. Keep the locked in-game comparison intact and test scoring the text of each action directly on fresh tasks.

## 2026-12-12 · Owner checks and scoring answer text

- `b19b58b` passed 1,141 Vigil tests. In the live [three-way contention check](coordination.md#что-изменили-после-пилота) one of three callers received credit. Four guests observed the same meeting. In [two pilot games](results/vigil-bell-instrument/report.json) each volunteer kept one promise with a verified owner receipt. The development archive preserves a known distance bug. Do not use its proximity counts. `58769ab` uses the same observer's daytime landmark while jobs are hidden and adds missing-data checks. Run 2068–2069 before the main comparison.
- `4d48ae0` ran 195 synthetic questions per model. [Scoring answer text](calibration.md#что-изменилось-без-букв) passed its numerical cross-check but failed the paired diagnostic. The 32 posterior questions favoured short numeric answers. `python scripts/vigil_shortcuts.py` independently checks the source scores before measuring this shortcut. Three files matched offline.
- `f514d04` measures departures from the actual entry at the top of a shuffled menu and predefines the paired comparisons for [families](families.md#план-игровых-испытаний) and [cover](coordination.md#план-до-новых-партий). The matrix, contrasts, viewer and position tests passed 71 cases with asyncio in auto mode.

## 2026-12-12 · Routes, interrupted pursuit and rescue

- [60/60 completed](tactics.md#route-renewal-across-60-completed-watches) with client 8 on `d167091`. Logs, beliefs and next-action checks ran from `f514d04`. The viewer passed 466 comparisons at each of four widths. Marked renewal had a large descriptive association with fewer civilian survivors, adjusted sign-flip value 0.125. In 71 of 85 cancelled renewed pursuits the next job was a confirmed lunge. Nine of 67 renewed approaches immediately preceded a confirmed rescue of the same injury.
- Keep both sides on identical route settings in other studies. The inquiry series uses frozen `ed83b05` and client 9. Future panels continue to use separate seeds and silent local workers.

## 2026-12-12 · Matching answer surfaces

- `3c6d8b9` matched the complete answer menus across 104 [balanced cases](calibration.md#итог-сбалансированной-проверки). Every question-independent rule had to get exactly 32. Raw answer likelihood also scored 32 on each model. Neither local model solved any block fully under these readouts. All three replay files matched. This check supersedes interpretations of earlier posterior scores as evidence of numerical reasoning.

## 2026-12-12 · Avoid stale follow-up commands

- `100c4fa` passed 1,181 checks including interrupted standby in `actorctl`. In the [stale receipt probe](architecture.md#when-a-rejection-arrives-before-the-next-observation), the adapter change reduced duplicate steering requests from 24 to zero over 32 controlled schedules. Both versions confirmed all 32 ballots. The Vigil, portable autonomy and Vigil script test selection passed 1,393 cases. The ongoing inquiry series remains on `ed83b05`.

## 2026-12-12 · Public council results

- A civilian could read a werewolf ending after voting out a vampire. Use species-neutral results for expulsion and loss of majority, and a neutral defeat title for civilian guests. The research verdict parser accepts old recordings. The Play Mode online suite passed 187 checks, including four three-seat verdicts through the actual projection, two outcomes for each hidden form. The 35 Python verdict tests passed. Older experiments keep the original clients and strings.

## 2026-12-12 · Equal council limits for people and agents

- The meeting accepted 90 characters from an agent but both human editors stopped at 80. Desktop typing, mobile normalization and the authority now share the meeting limit. Local speech remains at 80. Play Mode passed 102 council and 35 touch checks including a 91-key Cyrillic draft and both native input filters. The mobile test runs in the Editor, without a physical phone.

## 2026-12-12 · One clock and one speech catalogue

- [Handbook v2](vigil.md#как-обновлять-знания) now exports the active scene's day length, watch thresholds, council and patrol timers, audibility and speech limits. Protocol 4 and Vigil extension 1.4.0 are unchanged. `vigil.consult` 1.2.0, navigation, reaction helpers and prompt limits consume the same public data. A deliberately modified cycle in the tests changed both the time estimate and the eligibility for travel.
- Play Mode ran all 48 jobs and checked 168 routes at three speeds with no stalls. The online suite passed all 187 checks. The Python Vigil, autonomy and script selection passed 1,406 tests. Frozen panels retain their historical catalogue and client.

## 2026-12-12 · Indexed operations from one player's view

- `9959752` exposes `vigil.consult` 1.3.0 with `options` and `jobs.indexed_operations`. No polling of all menus on every movement frame. The [market parity audit](supply.md#replaying-each-trade-in-unity) compared 11,776 separate calls to the Unity handler, twice. The projected choices, final stacks, selection and coin counts all matched. The offline run matched three files. The expanded test selection passed 1,432 cases. The installed client exercises now include the menus and are still pending.

## 2026-12-12 · Reading the trade menu

- `4ba7a64` completed [1,024 forwards](supply.md#reading-the-menu) on matched Unity receipts. No single-pass condition solved a complete pair. Two passes helped on some repairs for SmolLM2 but the bag size alone explains the labels on the repair subset. Keep the deterministic feasibility test. Replay matched all three files, bringing the registry to 98 archives.

## 2026-12-12 · Trade refusal and speaker attribution

- `3bec903` exposes `vigil.consult` 1.4.0 with [offer diagnostics](supply.md#diagnosing-a-refused-offer). Tests checked the new responses against all 11,776 Unity attempts. Five funded refusals are addressable by one selection in the draft. The combined Python run passed 3,633 tests and 120 subtests with five optional environment skips. Running the three affected suites with PettingZoo supplied separately passed 36 tests including those five. macOS built successfully. The new installed menu and refusal checks still need a room.
- The [repeat audit](listening.md#кто-повторяет-просьбу) separated extra speakers from a second request by the same traveller. Rechecked both sets of private trajectories and compared their anonymous histograms byte for byte. Across 236 rooms, every repeat by one speaker in the same group followed a new observed injury. This gives no reason to add a blanket mute for repeat intentions.
- A proposed warning when nobody in view can hear the caller has little support on this map. `FordVillageOnline.NetSightRadius` is 560 pixels. The largest voice radius is 256. The spatial model attenuates sound around obstacles, while active participants within that radius are in the network projection. A listener in a changed form can hear without being addressable. We keep the existing requirement for at least one plausible addressee in the default warning policy. The authority still accepts an undirected call with no visible audience.

## 2026-12-12 · Independent check of single-pocket remedies

- `38d5951` ran [45,522 counterfactual market attempts](supply.md#diagnosing-a-refused-offer) twice in Play Mode. Both sets of receipts and all 47 checks were identical. All five suggested changes of hand succeeded at the engineer, and the authority found no other single changes that would help. The digest includes rejected attempts. The offline replay matched all three files. Menu and replay tests passed 14 cases.

## 2026-12-12 · Historical travel rules

- The full offline replay agreed on 39 studies but five travel experiments failed hash comparison after the v2 handbook change. The only changed report field was the configuration hash. Comparing the entire public v1 export in `c747c7b` with the v2 data excluding its two new sections verified the earlier schema. The replay now [selects that schema](transit.md#повтор-после-обновления-справочника) explicitly. The five repeated runs matched 15 files. The test changes movement speed and the clock to make sure the check detects a relevant difference. No archived result changed.

## 2026-12-12 · Workshop asset title

- A second title check included binary assets. The building exporter had the current name but the committed GLB still carried the previous scene label. Two exports reproduced the same 9 models and 1,023 triangles. The JSON outside the scene name and the entire binary payload matched the prior asset. The three release checks now read the committed GLB, too. The subsequent scan found no old title strings in 3,701 tracked files across UTF-8 and both UTF-16 byte orders.

## 2026-12-12 · Mirror panel

- `ed83b05` completed [60 new watches](supply.md#mirror-results-across-60-watches) on a frozen extension 1.3.0 build. All 240 guest logs and 60 authorities passed. Cumulative completed panel count is 452. The explorer passed all six tables at 320, 375, 768 and 1,280 pixels, including 76 comparisons for the new table.
- No useful separation of spending policies. The single timely personal clearing under each policy came from the same start. The first [ballot analysis](results/vigil-findings/report.json) used `80ba477`. `8f20927` added assignment and interruption diagnostics after seeing identical purchases. All earlier counts agree. The 15 quote holders per policy were restricted to two occupations and none of the confirmed cards offered a mirror ingredient. Future comparison should rotate professions independent of directory position. Offline replay matched three files.

## 2026-12-12 · Two short instrument checks

- [Bell distances after the fix](coordination.md#проверка-положения-у-звонницы) matched both owner-only ring confirmations and were available for all six civilian views. [Conversation matching](listening.md#проверка-уточнений-на-двух-стартах) aligned 19 of 19 directed turns and identified two successful clarifications. These four watches are development data. Both scored panels use disjoint starts.

## 2026-12-12 · Restored replays and a balanced profession schedule

- The full offline pass with PettingZoo and the CPU extras matched every selected reference file across 46 studies. This includes the five historical travel configurations and the new trade analysis. The reader was checked again across four viewport widths with all six current tables.
- `ac4d59f` freezes a [second investigation panel](../../experiments/vigil-social/README.md#do-mirror-policies-choose-different-routes-when-professions-rotate). For each seed the same assignment holds across all three interventions. Each lobby seat sees each trade twice. The observer records the first feasible offer privately, then computes alternative routes after the match. Fifty-five tests covered market probes, matrix scoring, replay and reader selection. These are implementation checks. The follow-up sample is pending.

### Interpreting idle time

- The follow-up on trades will run with `0f91bd3`. This update precedes both pilots and scoring. The plan from `ac4d59f`, agent policies, client, seeds, trade rotation and endpoints stay fixed. The additional [measurement](architecture.md#interruptible-observation-between-jobs) records how a pause ended, including which observation caused reconsideration by event class alone. The 502 targeted tests passed. Historical studies keep their frozen runners.
- The first attempt at `1102-original` in the reword series timed out before the second client connected to the bridge. Only one admission was logged and the game never started. Preserved the incomplete run outside the scored folder and resumed the same shard with no changes. The second attempt admitted all four guests.

- `7baa879` audited 200 completed watches and reconstructed [bounds on field time with no goal](tactics.md#how-often-was-there-no-task-in-the-field) from 800 private summaries. This extends analysis of the existing cohorts. It adds no matches. All nine studies in the witnesses group replayed exactly. Git verification reported 108 archives and 319 retained files. The overlap for marked characters exceeds the civilian upper bound in all three cohorts. Its strategic value remains unknown.

- `0c7f90c` exposes the start of each normally completed wait to an optional owner-only recorder. `b9f7e6b` supersedes the instrumentation at `0f91bd3` before any trade pilot. The [additional diagnostic](../../experiments/vigil-social/README.md#what-was-available-at-the-start-of-an-empty-field-pause) records how much time began with a visible immediate control, and separates waiting for night from a cooldown. No parameters, role assignments, policies or primary endpoints changed. The local session test starts with three runes, an available workshop and an empty agenda. The observer records the opportunity and sends no action.

### Checking a live run

- `4ad7575` introduces `--varied` and `--lineup` in [local play](../vigil-agents.md#как-собрать-разных-агентов-за-одним-столом). The settings are immutable for one game. Repeated profiles open separate perspectives. There are now four background acceptance cases for the play path, including verification of each controlled seat's strategy digest. These extra native cases await the final installed wheel.
- A full test during source edits failed two matrix integrity checks. The focused rerun passed. A new full run at `4ad7575` without tracked source edits passed 3,730 tests and 120 subtests. The five optional skips ran in a 36-test PettingZoo pass with the local extras.
- The [progress command](reproduce.md#как-проверить-ход-серии) rechecked 452/452 archived rooms and 64/64 complete starts from local raw captures across all six completed panels. It shows unfinished games separately from bad receipts, without surfacing current winners. Eight tests cover a missing manifest, invalid data, native exceptions, aliases and mismatched settings.

- `faa5fe2` fixes the [pre-vote forecast](perspective.md) and the timing holdout. `b59be19` applies it to the previously observed 188 games. Personal address adds one correct forecast above public discussion in 1,128 ordered pairs. A large deficit appears when the listener is the sole first-hand witness in the pair. All 11 witness-group replays matched. No new rooms are counted here.

- `3d811a6` specifies a variant that treats first-person claims as a clue to their author's vote. `be62583` implements and replays [316 games](perspective.md#слово-и-голос-в-316-партиях) across three existing panels. On the strategy comparison 33 previously correct predictions became wrong, all under Q, hybrid or random control. In both learned arms the marked player abstained after every observed false identification. The primary prospective evaluation is the professions cohort. The timing cohort assesses transfer. A separate exploratory contrast on the speech × ballot transfer panel tests the apparent failure mode. All 14 witness-group replays matched.

- `vigil.consult` 1.5.0 now offers [two estimates](perspective.md#подсказка-в-игре) of someone's possible vote from a caller's own bounded history. It declines on gaps or an open ballot. The native council check now requires a forecast of a speaker who later abstains and a second read after voting opens. The quiet variant requires the latter read. Native results will be recorded with the installed wheel.

- `068ed2e` silences the Unity process of headless Vigil guests, local research servers and frame probes. Interactive windows still opt into `--mute`. All ten running study processes reported zero audio output in a separate Core Audio check on the pinned muted copies.
- `79c7ebc` captured [a full pending buffer with expired work](architecture.md#can-a-waiting-script-lose-its-place-on-time). `fae1c4f` freed all 360 expired tickets before the admission check and accepted 80/80 replacements. No stale operation ran in either version. 86 job, Director and Vigil adapter tests passed.

- `e47d68a` adds bounded progress updates per attempt and closes the stall watchdog race. The Python suite at that revision passed 3,817 cases plus 120 subtests. Five cases skipped for optional PettingZoo dependencies passed with those dependencies in a separate 36-test run.
- `3b01a08` defines [a paired transcript check](perspective.md#можно-ли-однозначно-предсказать-голос-по-репликам). `e0e7305` applies it to 32 existing matches from the strategy panel. There were 72 conflicting ballots for equal summary inputs but no pair with a fully matching shared conversation. All 15 witness replays matched. The registered transfer check remains pending.

- The [pilot check](reproduce.md#как-проверить-ход-серии) regraded 11 games and 44 guests across the dialogue, inquiry, routes, partners and corrected standby probes. Two earlier batches had clean process logs but a different scoring schema. Four spare-stock games match the original `e5972e4` scorer. The development bell pilot lacks `caller_near` and `ring_unlocated` and retains its existing warning. All 63 focused audit, progress and matrix tests passed, including rejection of a log reused in different rooms.

- Rechecked 452 native games, including 1,808 guest logs and 452 authority logs, with `e59ae77` across all six completed panels. A fresh full offline run matched all 55 selected studies. `3b1d745` adds optional [sensitivity summaries](reproduce.md#насколько-результат-зависит-от-стартов) for five panels.
- `5281447` and `6008ca2` measured the [handoff between stale advice and urgent action](architecture.md#how-long-does-a-phase-change-wait-for-advice). Cleanup taking 260 ms had blocked the next dispatch by a median 201 ms. The revised median is 0.335 ms with the same 20 provider quarantines. A separate 20 of 20 late choices are now rejected. 92 focused tests passed.

## 2026-12-12 · Restatement and follow-through

- Frozen `bde2d27`, 12 paired starts × five [dialogue treatments](listening.md#что-дала-пауза), 60 watches, 240 guests. One incomplete start (`1102-original`) timed out during guest admission before play. The partial directory was kept outside the sample and the same cell restarted. No native exceptions in the 60 scored rooms. All 536 directed turns aligned. Independent audit of the seven complete panels covered 512 rooms and 2,048 guests.
- Moving listeners recovered 6 of 17 requests to clarify and made 16 promises. Waiting listeners recovered 14/14 and made 24, at 5.56 person-seconds of extra listening per room. The paired difference was +0.67 promises at 8/12 positive and four tied starts, exact two-sided Holm p = 0.0234. The four contrasts concern promises only. Subsequent action evidence supports 13 and 17 completions respectively. No general claim about winning, free conversation or deliberate deception.
- `05afb0b` audited and scored the companion reports. The Git check covers 121 archives and 357 files, retaining two legacy unresolved modules. The offline reader passed all seven panels at 320, 375, 768 and 1280 pixels.

## 2026-12-13 · A selectable listener

- `03e43e0` recalculates four groups of studies from released blocks and binds both input archives to the correct series. All 15 offline witness-group studies matched. The repository suite passed 3,858 tests and 120 subtests, plus five skips for missing optional PettingZoo dependencies. All 36 environment tests passed with the extra dependencies on the path.
- [Profile controls](../vigil-agents.md#как-позвать-агента) expose `off`, `passing` and `pause` to a single installed `vigil-company` Brain. Existing v1 and v2 profiles retain their byte representation. Version 3 can also carry a first-job policy. The sample adds no weights and requires no remote provider.
- A test replayed an identical observation after its local clock advanced. The listener kept waiting for an update. Cached frames now release expired conversation waits without adding receipts, counting the same observation twice or changing earlier frames. 241 focused tests passed, including the ordinary Brain, fast session path, changing danger, source audit and CLI regeneration. The new `listener` case in `vigil_checks.py` additionally requires a live monitoring decision and all four profile digests in a full native watch. That installed check is pending.

- `d4731aa` reconstructed the [first decision after a promise to stay together](coordination.md#что-означает-идём-вместе). All seven panels matched their audit and belief records. No new `accompany` task followed any of the 53 confirmed acceptances, even though 34 of 70 such tasks succeeded elsewhere. The old records cannot establish proximity. The prospective check measures contact from one guest's visible samples and retains unseen and excluded time separately. All three offline files matched and 122 archives verified.

- `e04f6cc` adds an opt-in [companion profile](../vigil-agents.md#как-идти-вместе), a guarded walk and a contact measurement. The test collection initially found two modules named `test_vigil_partners`. `7340629` disambiguates the offline one. Combined repository run at `e04f6cc` passed 3,926 tests and 120 subtests with five PettingZoo skips. Native contact checks are pending.
- The [adapter exercise](../autonomy.md#check-your-adapter-before-training) tests a single transition on a disposable fixture. The same checks passed on a garden simulator, Relay, a small AEC exchange, classic PettingZoo tic-tac-toe and the Vigil SkillPort with an in-process shop response. The expanded portability group passed 294 tests with PettingZoo installed. The [runnable example](../../examples/autonomy/garden.py) then executed a three-step macro without Unity. This validates the supplied transitions only.

## 2026-12-13 · Confirming a walk and checking the first market decision

- The suite at `7c63189` passed 3,956 tests and 120 subtests. Six PettingZoo cases skipped by the base installation passed in a separate run with their optional dependencies. All 56 offline replays matched, including the two training studies on an external turn environment. A separate private audit regraded all 512 games in seven panels, covering 76 matched starts and 2,048 player histories.
- `576800f` checks the offer, first attempt, confirmation and outcome of each [mirror investigation](supply.md#changing-the-profession-at-each-lobby-seat). The 60 original blocks, report and configuration matched byte for byte. The rotating version agreed with the market totals of both pilot rooms, 2259 and 2260. Neither pilot enters the evaluation.
- A guest who had agreed to walk with a neighbour continued to hold the agreement after an explicit request to split up. The regression test failed before `4ebe032`. Either party can now end the walk through a directed request. Declining the walk preserves other tasks. 3,980 tests and 120 subtests passed with six optional PettingZoo skips. No remote inference was used.
- [Companion card](../vigil-agents.md#как-идти-вместе) in `vigil.consult` 1.6.0 gives the volunteer their own acceptance number, time left and a range band from the current observation. It cannot disclose the position of an unseen participant. The four-room comparison requires the other three rule lookups to return no acceptance. The movement and speech channels remain separate. The native check is pending.

## 2026-12-13 · Professions and votes

- The eight completed panels contain **548 games**. The profession panel ran at `b9f7e6b`, 36/36 rooms, 144 guests and zero flagged processes. Pilots 2259–2260 and the earlier fixed-seat panel remain separate. All clients in this series ran with sound disabled.
- [Mirror routes](supply.md#results-across-36-matched-watches) diverged on five starts in each arm. The number of timely findings was two, three and four per twelve watches. Correct civilian ballots stayed at 18/36. All three paired contrasts had adjusted `p = 1`. The secondary account of offers, spending and ballots used `dd484a5`.
- [Joint timing](tactics.md#what-the-idle-player-could-do-in-the-moment) measured 3,060.76 field seconds with an empty agenda. In 455.24 seconds a listed immediate control was available when the pause began. Torch accounted for most of that time. No policy is rewarded here for performing an arbitrary available action.
- [Ballot prediction](perspective.md#проверка-прогноза-при-смене-профессий) using personal declarations raised accuracy from 267 to 384 out of 432 directed pairs. The paired check passed, with 11 improved starts and one tie. The simplest accusation-only comparison made 393 correct predictions but overturned 39 correct baseline predictions. Neither comparison changed a live vote.
- All 19 offline witness replays matched at `dd484a5`. The report browser passed on eight panels at 1,280, 768, 375 and 320 pixels. A separate installed CLI probe found stale distribution metadata shadowing an editable installation. `3afc7cc` reports the loaded version and any disagreement separately.

## 2026-12-13 · Consenting companions in native rooms

- At `f9c8684` the two [four-case exercises](coordination.md#два-прогона-с-одним-напарником) used the same room setup and movement policy. The volunteer rejoined once in each uninterrupted companion case. Contact was 11.37 and 11.15 seconds out of 12, against 0.66 and 0.78 for the ordinary profile. Both the third party warning and the leader's withdrawal interrupted movement in each run. There were no gaps over the 0.5-second cap.
- All 32 consultations returned without a game command. The volunteer held the only usable acceptance number. After exit we rechecked all 40 process logs, including their recorded digests. The verifier rejects unrelated settings or repeated logs across these exercises. These short exercises do not add to the count of completed matches.
- A rerun with PettingZoo and the same stale metadata present now passed **3,995 tests** plus 120 subtests with no skips. The extended archive and contact group passed 31 tests. A full check over the published files includes both runs.
- The care instruments passed 1198–1199 with four seats each. The first launch of 1211 greedy stopped before the second guest joined, with no log from that guest. Preserved the incomplete room separately under `build/autonomy/quarantine-carepanel-1211-greedy-guest-2-timeout` and restarted the same condition and seed. No game result was counted for the incomplete launch.

## 2026-12-13 · Joint decisions on a second host

- `663ef73` adds one validated joint step for a simultaneous PettingZoo game. A cancelled submitter drops the uncommitted round and wakes peers. The direct async path also works with AEC. The established Director path remains available. Strict end flags, changing rosters, invalid masks and observation isolation have separate tests.
- At `a7083cc` two [200-game runs](duel.md#when-should-agents-decide-simultaneously) returned identical reports. Each checked 9,600 observations and decisions. Two concurrent 5 ms waits brought the median for 24 rounds from 270.75 to 135.88 ms. With immediate choices the AEC adapter was faster. The benchmark charges the truncating round even though Director jobs can be cancelled on reaching the limit.
- The offline PettingZoo group regenerated the original training and held-out matches, frontier action table and new joint-step study. All 11 selected files matched. The full Python run with the optional environments passed 4,057 tests and 120 subtests. Verification covers 131 archives with 1,252 matching in-tree source records, four external references and the same two older source gaps.
- `953de7e` fixes the [resident model test](../../experiments/vigil-social/README.md#four-simultaneous-requests-on-one-resident-model) before measuring alternatives. Timer overlap alone cannot establish a speedup for four requests backed by the same weights.

### Four concurrent questions, one local model

- `a71b510` completed [the CPU and Metal tests](counsel.md#четыре-одновременных-вопроса-к-одной-модели). Four separate 192-token rows were stable under changed neighbours. Two raw Metal choices disagreed with the individual model. Rechecking close scores fixed both. With checks included, the last response was on average 793 ms slower on CPU and 115 ms slower on Metal than the strongest existing serial method. Neither projection passed the adoption criteria. All 25 offline language studies replayed from receipts.
- `6c93fe2` shares one resident local worker across the players in `scripts/play_vigil.py --local`. Each player keeps separate observations, history and allowance. `50e0919` removes expired work before submission. A warm-up and three eight-player bursts on Metal returned 22 of 24 replies, 21 within 900 ms, and reconciled 3,501 input tokens. This was a worker integration check. Installed-client tests with a human seat and a full room remain separate.

## 2026-12-13 · Time for human replies

- `74db615` gives the village 60 seconds at the fire and keeps voting at up to 18 seconds. Extension 1.5.0 reports the authority's duration. Handbook v3 documents it. Earlier studies used 23 seconds, including pending runs pinned to their original builds. Five travel matrices and 512 market cases matched their original hashes.
- A person can type a suspicion with a public name. The listener distinguishes an opinion from a reported sighting. The standard company leaves room for a late reply. A negotiated-session test delivered a suspicion five seconds before voting, saw exactly one defence and received a valid ballot in the next phase. This used a real controller and simulated observations.
- The council and ballot can show the current traveller's personal journal. Keyboard and touch tests check draft retention, consumption of the closing Enter, selection before casting, phase changes and switching travellers. Isolated Play Mode passed 110 council, 39 touch and 192 online checks. The next check is a full local room with a separately running speech lane and four recorded views of one recipient. No human study is implied.

### One listener for council speech

- `4cd3a9d` measured 37 overlapping pairs in nine fixed scenes. `479667a` queued up to eight simultaneous statements and preserved all 72 without collision. The last long message can still spend 24 seconds waiting at the narrowest width. The journal receives it immediately.
- `10871a9` measured foreground decisions on fixed schedules. `7ee9a93` repeated the comparison after introducing separate listening in bound company agents. The repeat used 120 instead of 281 foreground decisions across twelve pairs. Both runs retained every timely defence and ballot. [Test conditions and latency](architecture.md#one-listener-during-a-minute-of-discussion).
- The inventory initially rejected the first score because the report lacked its schedule hash. `dac30e6` recomputed both from the unchanged rows. The archive retains the originals' source and file digests. The full Git check covers 135 archives and 1,338 module matches. All nine core studies replayed. The meeting and inventory subset passed 104 tests.

### Last five seconds at the fire

- [Local room 665](spatial.md#reading-and-composing) passed on a silent copy of the updated desktop player. Four loopback clients observed a 60-second discussion followed by an 18-second ballot. The responding agent denied one late accusation with 4.693 seconds left. Four scripted abstentions were confirmed. Both speech and voting respected the phase boundary and the native log audit passed. Retained the [exchange](figures/vigil-council.png), [personal history](figures/vigil-heard.png) and [ballot](figures/vigil-vote.png).
- After the label change, Play Mode passed the 110 council and 39 touch checks again. The next historical matrix compares memory and opening timing on short meetings. Its frozen client cannot validate the new minute.

- Two further online Play Mode runs each passed 207 checks. A synthetic keyboard in a real guest scene sent a local question, a late opinion and a named vote to a separate authority scene. Actual snapshot updates preserved both drafts and the tentative vote. The second player could read the opinion and reply. Their adapter received no ballot target. [Reproduction](spatial.md#reading-and-composing).

### Declined player names

- `5351a33` passed 4,145 Python tests and 120 subtests with the optional backends present. The separate language patch passed a 292-test subset. The [case-form fixture](listening.md#кого-подозревают) changed 0/208 to 208/208 on scripted suspicions and left 364 controls uninterpreted. It covers the guest list and the public resident names. Collisions between a direct handle and somebody else's accusative stay ambiguous. A late reply can defend the listener, but an opinion still carries no first-hand evidence.

## 2026-12-13 · Who receives help

- All [72 care watches](care.md#results-across-72-watches) completed under `9e47f4f` on the older clock. One unsealed admission failure was set aside and retried. [Checks](results/vigil-care-logs/report.json) covered 288 guests and 72 authorities. The main scorer and the private trajectories agreed.
- `da0e7ec` records the one cancelled approach to a wounded anonymous form. `fac9821` preserves that effort separately in coverage v2. The observation has no stable patient identifier. Across all six conditions, 69 treatments reached 47 recipients counted once per watch. Standard and pledges each recorded 15, with ten and eight different recipients respectively. None of the eight contrasts survived the small paired check. Keep standard care.
- Rechecked 620 private rooms across nine panels and 100 starts, plus all 20 secondary replays. Verified 139 archives against Git. Checked the offline reader at four widths. Next steps are to guard the live planner against treating a visual form as a persistent patient and to finish the memory × timing panel.

### A wound without a name

- Reproduced the observation in an isolated Unity projection. The five assignment modes chose the anonymous figure in ten test scenes and memory held a stale destination. The revised planner and skill exclude temporary handles from persistent aid. The generic hotkey still sees ambiguity and the explicit target still reaches its intended resident. The game does not expose a civilian link.
- All 1,018 adapter tests and 208 online Play Mode checks passed after the patch. The first draft of the role instructions exceeded the existing 2,048-character limit. The revised guidance takes 1,903 characters and the original lifecycle checks pass. Historical samples remain unchanged.

## 2026-12-13 · Third-party Python game

- Replayed 65 studies with zero mismatches. `ed8a28b` updated both copies of actor-play, validated both skill manifests and exercised their command examples. `ab68954` makes the requested game profile and local client integrity separately visible. `8840746` left the two existing room formats intact and allowed a case-sensitive format in a new plugin.
- `31e9195` added a [sequential game peer](../autonomy.md#connect-a-python-turn-game-over-the-bridge) and game-aware availability predicates. A reconnect test initially took the just-cancelled server session. It now observes that session closing before admission of the next. The focused suite passed 94 tests.
- [Rill](../../examples/rill/README.md) is a separate package. The first local trial docked but failed the Runtime match because the terminal directive lacked an episode key. `9a22831` includes that identity. From local wheels installed in a disposable environment, 16/16 runs alternating the two course labels reached their berth in five steps with the expected opposite corrections. The local pilot uses feedback and no language provider.
- All 16 reports contained nine unused inboxes. A two-message collision test showed an unrelated plugin could cap the selected game's history at one. `0f74d94` now keys retention to the negotiated event type and extension. The 1,160-test subset passed. Another 16/16 matches had the expected tracks, authorities and cleanup, with zero unrelated inboxes. The median serialized session record fell from 1,953 to 779.5 bytes with Python's default JSON spacing. Median match duration was 22.27 then 23.77 ms under concurrent activity. These unmatched timings do not support a speed claim.
- The first detached wheel test reached 3,357 passes, 13 skips and 12 failures. Its signal-interruption fixture used a partial launch profile. With a real GameLaunchProfile, all 12 paths exercised the new label check. A fresh install passed 3,369 tests with 13 skips. Both installed Rill crossings then passed with two distinct sessions, ten commands, twelve frames and successful cleanup. This run predates the named question change.

### Current desktop build and rules

- The disposable Play Mode run with Unity 6000.6.4f1 passed 610 checks across guild (93), online (208), jobs (6), market (45), council (110), monster (79), patrol (30) and touch (39). The generated handbook matched the installed rules. The run took 259 seconds including import. The latest gameplay change is `479667a`. `67fed7d` is the last change to a Unity verification fixture in this build.
- The local Vigil 0.14.0 Mac archive passed signing and architecture checks before and after extraction. Both x86_64 and arm64 are present. SHA-256 `ef6937d8ffbb1c4d1c5fa47f00e1d9dd1aa8971a4c56d5a73fb06e2d295da75e`. The test player is a separate copy with audio disabled. The Windows x64 archive has SHA-256 `5b1450f43e0d7ac1f22d5de24edf72130fbad1f45dd44685b80dc6d31a64e273`. The installer passed 17 checks with that archive under .NET on macOS, including rollback. Running the Windows player on Windows remains unverified. The local landing page passed at five screen sizes. No remote release or update service was changed.

### A named witness question

- A direct question using the exact public name can prompt an answer without attributing suspicion or changing who hears it. The initial 16 failures now pass. Five further checks cover fallback range, an overheard statement, the cooldown, priority of a defence and a consistent bluff.
- [Room 665 with the interview enabled](listening.md#проверка-с-настоящей-комнатой) passed on the muted copy of the new Mac build. The asking client saw a non-identifying answer with 38.648 seconds left and a defence at 4.701 seconds. The listener confirmed three single-command utterances. The four guests confirmed separate abstentions. No guest or authority errors were reported. This check uses scripted input and an autonomous responder.
- Full optional-environment regression at `bb8e643` passed 4,220 pytest cases and 120 subtests in 210 seconds. The [restart table](reproduce.md#параметры-длинных-серий) identifies the historical players and source revisions for the remaining comparisons. All seven existing matrix plans matched their recorded source byte for byte. Morning training and its subsequent full-watch test use separate starts. At this checkpoint 44/48 timing rooms have closed. The unscored transfer rehearsal on 1498 with the speech-only table passed regrading and native log checks for all four guests.

### Council speech in the rule book

- The watcher exposes street voices under `earshot.available`. The council uses its own `SPEAK` action. The [speech card](../vigil-agents.md) used to show an empty list even when a resident could address the meeting. `vigil.consult` 1.7.0 now reports the same permission as the contacts card, the public interval and two fixed examples. The examples contain no player text. After correcting incomplete test rosters, all 1,586 Vigil and runner checks passed. The installed-room checks also require the card before speaking, during the pause and on the sealed ballot. Their new assertions still need a run against the final wheel.

## 2026-12-13 · Who speaks first

- `c5cc0d3` lets a speaker address the first witness after someone else testifies. Six failing cases passed after the change. All 1,592 Vigil and harness tests passed. [The public example](listening.md#как-вернуться-к-первому-свидетелю) distinguishes a named clarification from a new sighting.
- [48 timing watches](channels.md#когда-блеф-начинается-раньше) at `6f3af35` completed in two shards. The scorer verified the twelve matched starts. No guest or authority exceptions in 240 logs. Early access to a bluff changed its observed position only with evidence memory. Recent minus evidence increased wins by 3/12 at each timing while increasing mistaken votes by 8/36. All four pre-specified adjusted tests gave `p = 1`. These watches used the old 23-second discussion.
- The prospective [forecast](perspective.md#прогноз-при-раннем-блефе) found zero changes from adding known local exchanges to public statements. Using the speaker's own declared target corrected 99 of 576 forecasts across all roles. The second [corroboration test](witnesses.md#проверка-на-раннем-блефе) added 16 correct and zero mistaken ballots on fixed histories. The table alone tied the guarded variant. This allows an optional prospective test. There is no change to the default vote.
- 24/24 witness replays matched. The local reader passed at 1280, 768, 375 and 320 pixels across ten panels. The complete private verification counted 668 matches, 112 starting blocks and 2,672 guests. Public verification checked 147 archives and 1,452 source entries in Git. The ballot rehearsal on 1499 passed with four matching guests, a recomputed summary and clean logs. Both halves of the transfer panel have started.

## 2026-12-13 · Moving witness advice into the vote

- `6b8edaf` fixed the new [eight-start protocol](../../experiments/vigil-social/README.md#when-an-additional-ballot-changes-a-live-verdict) before running any rooms. `d19c73a` compiled the original frequencies and coefficients into a 1,132-byte local profile. The public test reconstructs the same file and checks every row permutation on the anonymous equivalents of 614 prior ballots. Applying the selector directly to the corresponding local ledgers reproduced the correct/mistaken/abstained totals of 101/0/209, 132/0/64 and 50/0/58. Those are shadow results.
- Two simulated verdicts differing by one first-day ballot changed the white-stone threshold in both directions. Tests also count a deliberately wrong recommendation, a missing vote, an unconfirmed command and receipt tampering. All 1,651 Vigil tests passed. The installed trial at 2497 and native comparison on 2500–2507 remain unmeasured.

## 2026-12-13 · Entry checks on a busy event loop

- `49cc88a` rechecks ownership, deadlines, goals, pending cancellation and preemption when the macro actually enters the adapter. In the [paired handoff test](architecture.md) all 1,000 cancelled and all 1,000 preempted commands reached the test adapter before the change. Both counts fell to zero. All 1,000 unrelated fresh cases completed. The full local suite then passed 4,310 tests plus 120 subtests.
- The same gap existed in the Skill scheduler and the short-lived model selector. With a 200 ms allowance and a 250 ms clock advance, 50/50 expired requests started a test selector before the change, 0/50 after. An expiry before the first turn took Skill entries from 50/50 to 0/50. Cancellation and a changed guard yielded the same drop. Advancing inside the Skill before issuing a command prevented all 50 late movement commands. Advancing after issuance rejected all 50 late successes, with no claim to undo the earlier send. Every admitted case still issued one neutral cleanup command. All 50 controls issued both commands and succeeded.
- Eight regression cases in `runtime/tests/test_skills.py` and `runtime/tests/test_autonomy_inference.py` exercise the boundaries, including equality and a selector that catches cancellation. All 110 focused tests passed. The probes used local doubles, with no paid inference or Unity timing claims.

## 2026-12-13 · Transport compatibility and build retention

- The source suite at `14e930e` passed 4,317 tests and 120 subtests with one failure. A loopback server refused the test peer before the first frame, but gRPC 1.82.2 occasionally returned `INTERNAL` to the writer. The synthetic refusal case produced 64 such errors in 360 attempts (120 sequential, 120 four at a time, 120 sequential). No callback ran and no session was accepted.
- Waiting for transport connection alone still lost 14 of 125 statuses. Yielding one loop turn after connection lost 46 of 125. Waiting for initial response headers preserved all 125. The game-side turn adapter now requests [optional early headers](../autonomy.md) from the runtime and retains a bounded path for older servers. It neither guesses an error code nor retries. The same three batches produced 360 explicit refusals and zero other errors. All 33 gRPC and turn tests passed.
- In 80 fresh authorised loopback sessions we ran a single movement with confirmed readback and explicit disconnect. The 20 sessions per combination used the current adapter and server or their sources from `f24fbee`. Median time to first observation was 5.04 ms for the current pair, 4.71 ms for the old client with current server and 4.50 ms for the old pair. The new client on the old server took 205.92 ms because the old server waits for the manifest. These are local compatibility checks on a busy development machine.
- Retired 60 generated macOS bundles in ignored build directories, scratch Unity import data, the obsolete Windows baseline and two extracted copies of 222 Windows files each matched byte for byte to retained ZIP payloads. The current macOS app passed strict recursive signature verification. Both desktop archives retained their recorded SHA-256 and passed entry checks. Keep the signed app and both archive files. Use just one temporary muted copy per client hash still needed by live tests. Historical build paths in this log describe their original runs. Rebuild from the recorded revision for a fresh experiment. Public evidence and local per-seat study directories are independent of the disposable players.

## 2026-12-13 · What the player wants to know

- `beba474` passed all 4,321 source tests plus 120 subtests including the optional PettingZoo environments. The offline replay matched 69 studies. The registry covered 147 archives, 432 files, 668 games and 1,452 module matches. The two [legacy source exceptions](reproduce.md) remain explicit.
- Separated an addressed [question about suspicion](listening.md#подозрение-и-свидетельство) from an invitation to testify. An unambiguous name works without the comma. Opinions use the informal wording even on a table with formal endorsements. The question itself contributes no accusation or vote. The answer can repeat an existing public bluff, but cannot use a local conversation alone to name a suspect. Thirteen initial regression cases failed before the change. All 1,671 Vigil and study tests passed afterwards, including private, whispered and open conversations, deceased or cleared candidates, duplicate names and limited speaking slots.
- Expanded `--interview` in the four-player council scenario. The fixture now asks two different questions before a last-minute dispute. It checks the two personal message sequences independently. The original three-statement fixture remains documented with its own result. Native confirmation of the new exchange is pending.

## 2026-12-13 · One local player for every seat

- Both the Unity build menu and its second-player command use `build/ford-flat/Vigil.app`. The original local profile missed it. `actorctl doctor --game vigil` reported `client_unavailable` even with a valid signed 0.14.0 client there. Moved the current app to that directory without duplication. Rechecked the signature, executable and assembly. The assembly starts with `78d2ce6094ad`.
- The profile now finds the Unity defaults on macOS and Windows and keeps the earlier `build/vigil` layout as a fallback. The [private table](../vigil-agents.md#сыграть-с-агентами-на-одном-компьютере) uses the same resolver when `--player` is omitted. All five new cases failed before the change. All 31 table launcher tests passed afterwards. The actual doctor and both launcher modes selected the same executable on macOS. The Windows paths were tested with fixtures. A local path without a release manifest still reports `unverified_local`.

## 2026-12-13 · Live follow-up at the fire

- The [two-question test](listening.md#два-вопроса-за-минуту) ran at `0bb7214` using a muted 0.14.0 client, extension 1.5.0 and four ordinary guests on seed 665. The questioner received distinct answers with 38.60 s and 21.65 s remaining. The accused guest replied again with 4.72 s left. All four agents confirmed abstentions after the first ballot was checked for privacy. All five native logs passed. The speaker used all four of its conversational slots. Human typing time remains unmeasured.

## 2026-12-13 · A second cancellation during stream shutdown

- The next source run passed 4,345 tests and 120 subtests with one failure during old-server teardown. The session was marked closed before it was removed from the two server registries. Of 180 new local turn connections, ten were still registered when the game saw closure. Two remained until server shutdown. The trigger was cancellation while awaiting reader and heartbeat cleanup.
- Two [forced interleavings](../../runtime/tests/test_grpc.py) reproduced the leak both before and after a controller took the session. The server now removes the session and records its summary before yielding to the worker cleanup. Both regressions passed, together with 33 other stream and turn tests. Repeating 180 standard and 24 old-header exchanges left no closed session registered at the first check. The server still keeps at most sixteen completed summaries.

## 2026-12-13 · Transfer to a new assembly

- At `6caba76` all 4,348 source tests and 120 subtests passed. The two [witness pilots](witnesses.md) outside the panel at 2498 and 2499 passed log checks and exact private replay. The first had two conflicts under shadow advice. The second confirmed two supported votes under the guard. Neither counts as evidence of effectiveness.
- [48 four-seat transfer matches](counsel.md#что-выучила-таблица-при-выборе-между-репликой-и-голосом) on 12 complete starts using frozen `da48e5b`, assembly `3abe2f1a00b9` and the prior fit. All 240 native logs clean. The ballot effect on correct votes per civilian was +0.4722, adjusted `p = 0.0078125`. Its advantage over the speech effect was +0.5, adjusted `p = 0.01171875`. The aggregate shift from 44 abstentions to 34 more correct and ten more mistaken ballots, together with worse final Brier scores, rules out a default policy change on these data. Replay confirmed 1,052 proposals and all 65 changed ballot choices.
- [Predicting another seat](perspective.md#как-правило-голосования-меняет-смысл-блефа) from that speaker's declaration lost 39.58 percentage points of incremental accuracy when Q chose the ballot. In 11/25 matched common histories a peer voted differently. Rebuilt both analyses byte for byte from public counts. Rechecked 716 local matches, 124 complete starts and 2,864 private seat trajectories. The offline reader passed all 11 panels at four widths. Git verification covered 153 archives, 449 files and 1,513 module matches.


## 2026-12-13 · Two ballot policies on the same first council

- Registered the [offline procedure](verdict.md#which-side-benefits-from-a-different-ballot-rule) in `116234b` while the eight-start witness trial ran, before the first verdict room. Reuse the transfer model and all 80 planned histories. Exact inference uses only the four original wording conditions and 16 paired starts. Missing votes cannot supply a hypothetical improvement.
- Verified the previous 192 live choices from either policy against the audited transfer receipts. An independent count from individual slips reproduced every outcome in 1,296 six-seat scenarios. The first test run caught two incorrect fixtures. Resident testimony already reached the suspicion threshold, and an attempted negative check supplied the existing abstention count. Corrected both. All 81 focused checks passed.


## 2026-12-13 · One minute to weigh testimony

- All 4,374 source tests and 120 subtests passed at `0a79d8c`. Verified no active audio output on the ten native workers. The fixed [witness trial](witnesses.md#когда-свидетель-изменил-исход-схода) ran with `f24fbee` on assembly `78d2ce6094ad` and the original fit. Sixteen complete rooms, 64 guests, all 80 native logs clean. Four agreed supplements and zero erroneous replacements. Two starts accounted for all four. The village won four games versus three. All four Holm-adjusted values were 1. Keep the guard optional.
- Rechecked all 732 matches, 132 starting blocks and 2,928 participant histories across 12 native comparison panels. The registry verified 156 archives and 1,535 source matches. The interactive comparison passed 48 combinations of panel, width and theme.
- In the first attempted wording room, guest two exited with status −13 before bridge connection. There was no match or choice. Kept the unsealed attempt separately in `quarantine-verdictpanel-1800-plain_both-bridge-sigpipe-01`. The unchanged setup established all four connections on retry and passed the first room check.


## 2026-12-13 · Which beliefs were available when voting?

- A diagnostic on the witness panel found the same mean error at the first vote despite a gap at game end. The night is absent after an early expulsion. Added a separate [decision-time audit](../../scripts/vigil_cutoff.py) without changing any frozen client, rule, primary measure or original score.
- Rebuild each observer's beliefs through the confirmed vote's observation revision. Compare with that same observer at the end. Verify the complete records against the parent scores and process audit. Record exclusions before calculating either mean. The browser presents paired comparisons only if every controlled civilian in every room has a complete first decision. In a private inventory the 732 completed rooms had 2,196 confirmed civilian decisions and no receipt gaps. This is an exploratory diagnostic motivated by known results. It does not add independent games.
- The first outer test fixture mistakenly supplied a Python method in place of its value. Corrected that fixture and verified 103 checks including the two-time replay, absent votes and source attribution.


## 2026-12-13 · Before and after the first vote in 732 watches

- Ran the [cutoff analysis](perspective.md#что-игрок-знал-до-голосования) at `d288020`. All 2,196 civilian votes had complete histories through the decision revision. Brier error averaged 0.3351 at the vote and 0.2924 at the end. After 14,477 later receipts, 242 estimates improved, none worsened beyond the tolerance, and 1,954 were unchanged within tolerance. Added an adversarial fixture where a later false accusation worsens the estimate. All 22 cutoff tests passed.
- In the witness trial, the two arms had identical means on all eight starts at the vote. More early victories left fewer opportunities to observe later events. In the exploratory four-start local inference trial, live prediction and recorded decisions traded places between the two measurements. Neither comparison licenses a claim about a general advantage.
- The first runs called the imported Python function. The history checker flagged that the registry specified a CLI entry. Repeated all 12 analyses through the CLI and verified that all public blocks and reports matched before retaining only the CLI archives here. The registry verified 168 archives and 1,703 module matches.
- The first desktop probe found a pair of negative values wider than the cell for start 708. Widened numeric cells and checked 982 comparison rows on each of four sizes in the local viewer. Every metric links to its corresponding verified report. All 1,047 local documentation targets resolved.


## 2026-12-13 · A secret ballot and a public nomination

- Replayed 83 studies offline with matching outputs at the cutoff checkpoint. All 732 native comparison rooms still passed their personal and process checks. Five new [private speech regressions](listening.md#что-можно-сказать-у-костра-после-личного-разговора) failed on the previous implementation. A player could publicly accuse the sender of a private falsehood even when that aside was the only grounds for suspicion. Found no such case among the 26 related public statements in the earlier rooms. No delivery or authority change was required.
- The listener now branches the evidence behind public nominations when an aside first matters. It retains its full assessment for the sealed vote. Four memory modes agreed at all 2,560 intermediate checks. In a separate diagnostic, 128 synthetic 64-entry histories per mode on eight seats agreed with one explicit second pass in `f24fbee`. For evidence memory the median total processing time per entry was 13.04 µs on the incremental path versus 14.40 µs for one replay. For mixture memory the corresponding times were 31.66 and 31.13 µs. These are local diagnostics under load. Incremental state avoids another full pass for each new speaking opportunity. There is no claim of an overall frame rate improvement.
- 1,730 Vigil tests passed after the policy change. The new four-seat exercise requires independent speech and ballot receipts. The acceptance gate and social tests passed 192 checks. Still pending the native exercise and installed package checks. Retired the temporary muted copy of the latest client after comparing it with the signed local build. Current launchers request per-process silence. The pinned earlier clients still require their own temporary copies for the historical protocols.

## 2026-12-13 · A public answer leaves the ballot open

- Across the 12 sealed panels through witness, three personal histories contained a council echo from the speaker with intent `caution`. Two recorded a subsequent successful named ballot that day and one recorded abstention. The archive stores intent, so this does not identify the literal words. None of the four current formulations promises a particular ballot. The listener accepts all four older forms. The new regression assertion failed before editing the dialogue. All 242 social, expression and reword checks passed afterwards.

## 2026-12-13 · A reason for a public suspicion

- [Named questions](listening.md#почему-ты-так-думаешь) can refer back to an agent's last public claim. The answer uses earlier testimony from the same discussion. A change of subject or a subsequent relay cannot supply a new personal confirmation. An answer does not count as another sighting or another source. The new options are outside the fixed strategy questionnaire.
- Before adding this behaviour, 28 of the first 48 tests failed. Four further cases caught references to an older assertion after the speaker had changed their story or repeated a rumour. All 54 now pass. The full Python integration run passed 4,474 tests and 120 subtests. The new four-client exercise requires two different witnesses, a spontaneous nomination, two questions, one public explanation, four independent journals and the speaker's own ballot. The native exercise and installed wheel checks are pending.

## 2026-12-13 · When information arrives after a choice

- At `3f2d2b5`, 12 new [late evidence archives](perspective.md#ночные-находки-в-первых-732-партиях) reconciled with all 732 first-vote blocks. Among 242 improved civilian role estimates, later speech alone reproduced the terminal distribution 75 times and later sightings alone 167 times. Averaging marginal contributions in both orders assigned 0.00752 of the error reduction to speech and 0.03523 to sightings. This is exploratory fixed-history accounting.
- First changes in the suspected identity came from 125 observed transformations and 14 messages. The new candidate matched the marked traveller in each of those cases. Of 2,196 civilians none had a second confirmed vote. A strictly later task appeared 124 times, with 47 immediate successes. Assess what happened after a change of route before treating a cancelled approach as missed aid.
- All 90 targeted checks passed. The registry now verifies 180 archives and checks 1,883 source module entries against Git. In addition to the earlier failed launch, guest two exited with status −13 during bridge setup on `1804-formal` and `1804-plain_both`. Neither attempt recorded gameplay. Preserved both unopened runs separately and restarted only the interrupted shard on the same configuration.

## 2026-12-13 · Why test a warning before starting an approach?

- An [audit of all 3,698 first-night approaches](care.md#where-an-interrupted-walk-leads) identified 643 immediate transitions from a cancelled approach to shelter among 681 starts in the 36 revisions beginning at the first incoming warning. The discovery calculation covers the same 732 games. A first pass omitted walks without subsequent messages or sights. The regression suite covers that case and 24 others. Replaying the released blocks reproduced the report and the full registry passed with 181 archives.
- Registered [96 fresh watches](care.md#is-an-early-warning-worth-waiting-for) to separate early attention to a warning from a delayed comparison, ordinary decisions and a repeat. No changes to the frozen runs already in progress. The planned comparison may fail, and its primary outcome measures movement. Survival is tracked separately.

## 2026-12-13 · Listener clocks and interrupted walks

- The [three-second pause](care.md#checking-the-listeners-timer) only changes whether a civilian can begin a new approach to someone outside immediate reach. The delay and the no-op controls use the same recorder. A priority regression initially interrupted ongoing work. Direct treatment, taking shelter, expiry without a new packet, repeated calls, separate listeners and a second night have dedicated tests.
- In a development check on 2,952 shuffled observations, the instrumented control kept the same goals and beliefs as ordinary play. Immediate and delayed attention suppressed only approach goals, on 384 and 348 frames respectively. With 2,844 timed samples per condition, median observation and agenda construction was 320, 324, 324 and 324 microseconds for ordinary play, recording, immediate and delayed attention. This is a local timing check under load. It cannot predict frame rates.
- Reconstructed first receipts in memory from 732 historical rooms with the timer off. Counts matched the separate audit in every room, including 1,323 listeners and 1,958 immediate retreats. Of those retreats 1,794 reached shelter and 1,085 had another walk toward the same person as the next care action. No historical file changed. This check gives no estimate of the treatment effect.
- Python suite with optional environments enabled passed 4,595 tests and 120 subtests. After adding the planned paired contrasts and checks for actions dated before a call or on a different night, 145 focused tests passed. The 181 published archives still verify. The new controls remain experimental pending independent matches.

## 2026-12-13 · Simultaneous starts and resume

- A four-writer diagnostic used a copy of the current verdict plan on 30 fresh paths. A separate existence check and write raised 88 file collisions and one incomplete JSON read in 120 attempts. A repeat produced 82 collisions and two incomplete reads. These are deliberate simultaneous starts, not an estimate of the failure rate during play. They occurred before opening a client and do not explain early native exits.
- [Pinning the plan](reproduce.md#как-проверить-ход-серии) allowed all 120 writers to read identical settings. With four separate Python processes submitting conflicting source hashes, each of 30 paths kept one entire plan. All 60 matching writers continued and all 60 mismatches stopped. Numeric and Boolean changes now fail even when Python equality would treat them as identical. 116 focused tests passed. Rechecked 732 historical rooms, 2,928 guests and all 181 published archives.
- Checked 63 local copies of the early model worker in source snapshots and packages. None matched the development digest in `local-cpu` and `local-mps`. Those two historical records remain labelled. Use the [independent repeat](counsel.md) from `8859e39` to reproduce the queue comparison.

## 2026-12-13 · Wound recovery after the job is cancelled

- At `4e3a608` all 4,618 tests and 120 subtests passed. A subsequent review found [29 recorded attempts at self-care](care.md#when-stopping-a-job-is-part-of-getting-well), all cancelled. In eight cases the next job began with no wound. The older records do not include the necessary inventory and timing evidence to count these.
- Ten new regressions failed before the fix. Seven exercised overly broad evidence in the direct Skill, including a neighbouring player's recovery. Three showed the same missing transition for a villager, a werewolf and a vampire. The separate observation keeps cancellations intact. 441 focused tests passed, with successful regrading of 732 rooms from their private files. Five diagnostic starts are specified in the recovery protocol. Existing comparisons keep their frozen policies.

## 2026-12-13 · One first decision per participant

- Python at `9197bec` passed 4,685 tests and 120 subtests. Before collecting the [opening policy](../../experiments/vigil-morning/README.md), adversarial summaries exposed seven ways to count an invalid or repeated opening and a missing acceptance check. One participant can start several objectives in a watch, each with its own Brain. The room report now allows at most one choice across that participant's episodes. The installed-profile test will require at least one observed decision, at most three across four seats and only the three eligible actions. It publishes no seat identities. All 170 focused tests passed.

## 2026-12-13 · Who heard the accusation?

- Two [four-client exercises](listening.md#две-проверки-в-игровых-комнатах) on the current signed game passed. Start 684 delivered a private falsehood only to the pair. It affected the listener's own ballot without naming the speaker in public. At 686 two requests for reasons led to one explanation with 34.65 seconds left. All eight guests and two authorities passed log checks.
- Completed the [80-room wording comparison](verdict.md#what-the-form-of-an-accusation-changed) using the original runner `274357e`, its original client and the earlier discussion length. All 320 controlled ballots agreed with the public verdicts. The first attempt at 1800 plain both and two at 1804 stopped before joining. Three unscored attempts retained for diagnosis. No errors in 320 guests or 80 authorities in the analysis.
- Across four main conditions the civilian switch to a conversational phrase reduced correct ordinary resident votes by 1.406 per watch [−1.719, −1.031], Holm p = .000366. The repeat changed this count by +0.063. The server counts a specific accusation once per speaker. The [player guide](vigil.md#как-повлиять-на-решение-жителей) now explains how that differs from expressing an opinion and casting one's own ballot.
- The [fixed recount](verdict.md#frozen-ballot-substitutions) reproduced every public block. Replacing only controlled civilians' votes increased sole marked leads from 20 to 32 of 64 while making 50 ballot errors. Replacing only the marked vote reduced sole leads to 16. No adjusted recount contrast passed 5%. Keep the learned selector optional.
- Verified 187 archives, 13 comparison series, 812 rooms, 148 matched starts and 3,248 guest logs. The reader passed 1,066 selections at each of four widths. Collection has started on the 144 short watches with balanced first-job assignments.

## 2026-12-13 · Let a Brain distinguish speech, endorsement and voting

- A read-only `vigil.consult` request for speech or council rules now supplies the same `formalAccusation` template as the travelling agent's own dialogue code. It is separate from the opinion and from the secret choice. No live handles, speaker history or vote are embedded in the template. Both variants parse as a suspicion. 294 focused tests passed, including the 2 KiB bound on the speech response and council permissions. The native council acceptance check will also read back the template.

## 2026-12-13 · Measuring the one-minute discussion

- Registered the [replication](verdict.md#independent-repeat-with-a-full-minute) at `11b7124`. Its observer requires an explicit 60-second duration from every participant at the first council. Read the clock at the choice, before waiting for a command result. Keep failed or withheld speech out of the totals. Preserve complete watches with no council.
- The 366 focused checks include the exact 23- and 48-second boundaries and a direct question through a real Perspective. A fixture that placed the agent's own last sentence at the current instant correctly triggered its delay. The corrected exercise leaves six seconds before the question. The original 80-watch ballot substitution replay still matches. The new series has no results yet.

## 2026-12-13 · Looking for a listener when the agenda is empty

- The discussion recorder and earlier behaviour passed all 4,725 Python tests and 120 subtests at `aa5dfad`. The [visit plan](tactics.md#is-there-someone-to-talk-to-before-the-bell) was fixed separately at `c6de949`. Experimental movement only uses the traveller's current observation and personally held beliefs. It does not send a message. [Skill arguments and local play](../vigil-agents.md#поиск-собеседника-перед-сходом).
- The first nested argument was refused by the portable job contract. Keep its scalar arguments and use `visit_after` and `visit_late` in `vigil.navigate` 1.5.0. Job selection, reaction, guard and receipt matching are distinct. At a new observation the same guard runs inside the installed Skill. The arrival count cannot credit an interrupted route.
- 4,832 Python tests and 120 subtests passed. Rechecked the source records and process logs for 812 earlier rooms, 148 blocks and 3,248 participants. All 187 archived studies and measurements verified, with the two earlier development worker digests still unresolved. The reader passed its existing controls at four widths. Do not assume that a selected trip will end in a conversation.

## 2026-12-13 · Counting complete starts without interim decisions

- [Overview](reproduce.md#как-проверить-ход-серии) checks the published index, the exact schedules and optionally private captures for unpublished comparisons. Reject duplicates. A single unsealed room can leave a whole start unfinished. Without an explicit local folder only archived games are counted.
- At this checkpoint the 20 fixed full-match schedules totalled 1,268 planned rooms. Of these 812 games in 148 complete blocks had published records. The short opening study was still in progress, so its as-yet undetermined full-watch comparison was outside this denominator. This fraction describes scheduled comparisons only. All 36 progress, audit and overview tests passed.

## 2026-12-13 · Cost of parallel rooms

- Verification and offline replay passed for the [six-minute macOS sample](spatial.md#два-коротких-дозора-одновременно). Two simultaneous four-guest training rooms occupied up to 1.94 GiB in summed RSS. Persistent processes across adjacent samples used 0.55 CPU cores on average. Neither number covers the Python workers. No process spanned the entire sample.
- All 930 Unity logs inspected across three cohorts recorded a ComputeBuffer warning during shutdown. The check is distinct from the native exception gate. A single-session memory leak is still untested. The second sample is reserved for full-length matches with the new council.

## 2026-12-13 · The same wheel with and without research dependencies

- The [Runtime packaging check](reproduce.md#установка-из-wheel) at `fe72794` produced `actor_runtime-0.8.0+vigil.3-py3-none-any.whl`, 816,881 bytes, SHA-256 `d43176fc55298086043857265bf718454c31db6f29014dfa9360c39b06e246ad`. In a fresh base, dev and broadcast environment 3,845 tests passed and 13 were skipped. A second clean installation of the identical file with `--research` passed 3,861 tests with no skips in 188 s. Some optional modules collect multiple tests. The new mode also confirmed the basic import probe before installing any model tools.
- These tests ran outside the checkout with PyTorch 2.14.1, Transformers 4.57.6, MiniLM 0.2.0, Gymnasium 1.4.0 and PettingZoo 1.28.0. No Codex or Jev SDK was installed by either clean check. Each run verified two independent [Rill](../../examples/rill/README.md) courses under `actorctl` with twelve observations, ten commands and successful cleanup. A separate local installation sharing non-Actor dependencies also passed all 3,861 tests. The packaging and release checks passed 35 focused tests, including invalid wheels and conflicting output paths.
- The [direction of paired readiness changes](../../experiments/vigil-morning/README.md#plan-before-collecting-new-starts) was specified at `84f2cc4` before training was scored or full-watch test runs began. `70b776a` preserves the direction and the size in seconds as distinct estimates. 91 focused tests passed, including a case where two small improvements and one large drop point in different directions.

## 2026-12-13 · Opening fit and held-out plan

- The first integrated run after archiving the footprint left one failing assertion. It expected every measurement in the rendering group to use frame files. `599a4ba` checks each of the two exact commands and replays the footprint from another working directory without a game. All 20 focused tests, all 4,876 Python tests and 120 subtests passed. The three rendering replays matched their records.
- Scored the [48 training starts](../../experiments/vigil-morning/README.md#what-the-48-starts-taught). One pre-start disconnect was set aside and repeated with the original assignment. All six trades chose a bandage. Order and purchase averaged 7.19 and 14.11 seconds ready, respectively, with less time after public work for the purchase. The plan and deployable profile landed at `09cc4db` before starting any full-watch evaluation. Fitting on the trade yielded no separate policy to evaluate. The 21 fixed full-watch schedules now comprise 1,340 rooms.
- 138 focused tests passed. Installation checks now require an actual first purchase choice from one to three controlled villagers, and rebuild both the complete test plan and the profile from the same public records. The profile is opt-in pending full-watch results.

## 2026-12-13 · Recovered while the job was cancelled

- [Five diagnostic watches](care.md#five-diagnostic-watches) at `9197bec` passed the whole-room check with 20 guests. In six of six self-care attempts the owner lost one bandage and no longer had a wound or bleeding. All six jobs were cancelled with no acknowledgement. Four attempts were made by villagers and two by one werewolf. There was no vampire attempt. Fourteen independently confirmed rescues of others are a separate count.
- The exact Runtime wheel also passed the source and isolated import checks for all six acceptance groups at `954a8ab`, including the first-job profile. This identifies the controllers for 37 scenarios. Each actual game still needs its own receipt.

## 2026-12-13 · Does replaying the same conditions give the same winner?

- Under the [repeat comparison](reproduce.md#повтор-с-теми-же-настройками) in `7c55ed6` the first 80 matched starts gave 37 and 35 village wins with the same controls. The winner changed on 18 starts, the number of correct civilian votes on six. Seven changes of winner came from the [first accusation series](explorer/index.html#verdict/village_win/repeat). This analysis uses previously published matches.
- The reader verifies identical settings and distinct records before treating a condition as a repeat. Pick a different treatment to see how often its measurement lies outside both controls, including individual starts. The export stayed at 145,389 bytes. It contains no additional records. All 72 focused tests passed. Checked the selected condition, repeat, comparison counts and displayed precision across 1,066 choices at each of four widths in offline Chrome. The link check covered 1,137 local references.

## 2026-12-13 · Bandages first on 18 new starts

- All 72 complete watches, 288 guests and 72 authorities on `fe11b7c` passed audit. [The transfer](../../experiments/vigil-morning/README.md#transfer-to-72-complete-watches) yielded +0.38 s of joint readiness for buying, 95% paired interval [−2.18, +2.63]. Search instead of an order reduced readiness on 15 starts, increased it on one and tied twice, Holm p = .00104. Orders remain the default.
- [First ballots](results/vigil-cutoff-morning/report.json) covered all 216 civilian voters. Of these, 173 had later evidence. [Replaying later changes](results/vigil-later-morning/report.json) found nine new correct suggestions from words and nine from sights. These are post-vote changes, so they cannot explain the first ballot.
- At `fb52da2` all 4,889 Python tests and 120 subtests passed. One hundred archived analyses reproduced their selected files byte for byte. The private audit now covers 884 games on 166 starts with 3,536 participants. The offline report passed 1,117 selections per viewport at four widths after adding this panel.

## 2026-12-13 · Separating a player's return from a village's return

- The [group analysis](../../experiments/vigil-morning/README.md#whose-readiness-changed) reproduced all 72 whole-room scores. The villagers making a choice contributed +2.676 seconds and the others −2.300. Eligibility depended on the actual situation at the beginning of a watch. All 60 focused tests and offline replay passed. The archive contains sums and group sizes only.
- Using the shared reward on the original training starts kept the purchase only for the Lamplighter. [The new protocol](../../experiments/vigil-morning/README.md#next-test-of-a-shared-reward) reserves 16 new starts with this profession in the roster. The question is whether the selection survives full matches on the current build. Training, the first complete panel and this test remain separate.
- [The shared-reward runner](../../scripts/vigil_steward.py) reproduces the [profile](../../examples/vigil/steward.json) from 71 matched seats. Tested the extra decision counter against all 72 previous whole watches and kept their original summaries intact. The 22 scheduled comparisons now cover 1,388 games on 282 starts. Of those, 884 games on 166 starts are published. Training and smoke tests are separate.
- Froze the steward runner at `20eeb0f`. The check against an independent export produced the same plan (`5f91cc2192a4`). The full run reported 4,917 tests and 120 subtests passed. The separate 15-case steward suite also exercised the counter on an unchanged room report. At four widths all 1,117 current comparison choices were reachable. The installed `0.8.0+vigil.3` package passed its dependency check and loaded the 38-case plan across six groups. This preflight checks the installation and the plan. Native acceptance still requires actually playing those rooms.

## 2026-12-13 · Per-role outcomes in the offline comparison

- [Role tables](explorer/README.md#чем-закончился-дозор-для-каждой-роли) tie the perspective archive to its score before showing the two selected variants. Checked all 884 watches. Villager victories use starts as their denominator, survival and duration use controlled seats. The tables omit absent roles and include silent players. Every pair shared the same marked role. Blocks are checked before aggregating to prevent a role swap from escaping through identical totals.
- 84 focused tests passed. The browser check read all four rows of every role for 1,117 selected comparisons per viewport, including bookmark reloads at widths 320, 375, 768 and 1,280. Inspected the narrow dark and wide light tables. No private captures are needed to regenerate them.

## 2026-12-13 · Exchange and rescue checks

- Offline replay reconstructed the selected files for all 103 registered calculations at `5a5d437`. One shared-supply room (`1905-open`) failed before guest three joined the bridge, exit status −13. Only two guests were ready. There were no decisions and no completed outcome. Retained the attempt separately in `quarantine-sharingpanel-1905-open-guest-3-sigpipe-01` and resumed the same shard without overwriting any finished room.
- The [two response checks](care.md#two-checks-of-rescue-timing-before-the-comparison) retained 8 confirmations and separated an ambiguous spend from an observation timeout. All 8 guest records and both rooms verified. The held-out comparison keeps all 12 planned starts. No tuning based on preliminary outcomes.

## 2026-12-13 · Carrying and offering supplies

- The [48-watch comparison](care.md#no-eligible-exchange-in-48-watches) recorded 77 treatments. Exchange brought no eligible pairs at the same revision. No items were transferred. The adjusted paired test gave 0.531 for the effect on treatments. This leaves the effect of a physical hand-off unknown.
- Of 144 civilian histories, 108 had later evidence. In the [post-vote reconstruction](results/vigil-later-sharing/report.json) subsequent testimony alone moved nine predictions from undecided to correct, direct observations alone moved fourteen. None of those changes preceded a second ballot. The public index now has 932 complete games. Next check whether opportunities were missing on the supply or the demand side.
- [Opportunity audit](care.md#which-side-was-missing) at `7d77add`. All 48 games showed a surplus. Just three games, all controls, showed a qualifying shortfall. Even those events did not share an observed revision with a potential supplier. The publicly replayable archive omits identities, inventory lists, times and locations. All 75 focused tests and the additional two-parent check passed. The viewer now verified 1,192 comparisons per width.

## 2026-12-13 · Treatment and approach checks

- [Response](care.md#timing-results-on-12-unseen-starts) added 48 games, bringing the public comparison set to 980 watches. No client or authority errors in the completed series. Monitoring treatment changed unconfirmed time by +0.077 s per watch. Monitoring the approach as well changed travel by +1.730 s relative to treatment monitoring alone. Both intervals include zero.
- The [coverage check](care.md#one-successful-action-on-a-temporary-appearance) stopped on a completed job with an unidentified target. Earlier scorers counted a target outside the roster as a resident. Rechecked the exchange table, where three of 77 successful actions had a temporary handle. The original measurements remain unchanged. A separate account of anonymous interventions and historical target categories is required.
- [Coverage v3](care.md#whom-did-the-helpers-reach) at `cbfe246` found 49 named recipients, 17 subsequent named treatments and one anonymous completion. It verifies the historical off-roster count before reporting it in two groups. All 26 coverage tests passed. Both the v2 archive for 72 watches and v3 for 48 watches replayed identically. The 16-series browser test passed 1,264 selected comparisons per width.

## 2026-12-13 · A temporary appearance cannot identify a recipient

- At `4082dc8` regraded 980 watches on 190 starts directly from the checked private trajectories and published only [counts by treatment and room](care.md#treatment-targets-in-the-first-980-watches). All 1,391 successful operations reconcile with their original scores. Identified 761 controlled targets and 602 resident targets, with 28 anonymous. These are counts of actions.
- Removed 21 anonymous jobs in an independent reconstruction of all six early timing windows. Of 75 remaining observation timeouts, 27 had another helper's confirmation within 24 revisions. There were 28 such flags for 81 timeouts before correcting the target criterion. 99 tests passed. A public replay matched the private calculation exactly. The remaining six planned series have a separate `followup` audit.

## 2026-12-13 · Live advice controls

- All three [compatibility watches](families.md#три-проверки-до-сравнения) passed host and guest audit. On different setups Qwen used six of eleven proposals and SmolLM2 ten of nineteen. The first-position control changed eleven defaults in twelve decisions. The local position checks put all 28 applied choices at the first presented position. These pilots stay outside the 56-watch study.

## 2026-12-13 · A bounded restart before any participant can act

- A second guest exited with status −13 before bridge connection on `2075-equipped`. Separated the original folder as `quarantine-standbypanel-2075-equipped-guest-2-sigpipe-01`, preserved its logs and resumed the same frozen runner. The recheck found the same 22 finished rooms before continuing. No changes to the running assignments.
- [Opt-in lobby repeats](reproduce.md#если-клиент-вышел-до-подключения) accept only this specific exit with no log for the missing guest. A typed error, the stage before yielding sessions, complete cleanup, verified earlier logs and a budget bound the repeat. Earlier versions use zero by default. No retry is attempted for a game, a timeout, a state transition or a cancellation. The successful capture records previous attempts in a checksummed journal.
- A simulated join with copies of all five preserved pre-connection logs (1800, 1804 twice, 1905 and 2075) reached a replacement lobby once in each case, after cleanup. Separate tests checked the first failure, exhaustion, cancellation, a late failure of the same type, invalid native logs, changed receipts and the distinction between lobby attempts and games. This did not induce a crash in a running player.

## 2026-12-13 · Preparing a bandage vs moving closer to the bell

* [48 paired watches](coordination.md#что-успели-сделать-до-первой-ночи) at `100c4fa`, starts 2070–2081. All 192 guests and 48 hosts passed. One guest exited before the first lobby completed. Preserved that incomplete attempt separately and resumed at the same cell. All scored watches have exactly one bell attempt. No missing ring coordinates.
* The three planned differences per start were +1.50 players ready at night (adjusted p = .0117), +.417 nearby at ringing (.125), and −.25 early aid completions (.75). Preparation changed item selection. Moving in did not establish a rescue advantage. Keep both behaviours optional. Action boundaries only give a lower bound on wounded owners.
* Reader and registry now cover 17 comparative studies, 1,028 games. [Late information check](results/vigil-later-standby/report.json) found two word-only and eight sight-only switches from abstention among 144 civilian records. Each is a retrospective counterfactual, never an extra vote.

## 2026-12-13 · A complete watch with a lobby retry allowance

[Seed 2989](reproduce.md#если-клиент-вышел-до-подключения) ran on `603602c` with four real local guest processes and a muted 0.14.0 player. One room, four guests, zero retries, 48 confirmed operations, 19 lines and one council. The audit accepted the empty retry journal. No deliberate interruption or automatic restart of a live game. This pilot is outside the paired studies.

## 2026-12-13 · Installed client and movement checks

* The `20eeb0f` isolated installation matched runtime, autonomy, research, Vigil and generated extension trees. Checked the six group plans, totalling 38 cases and 164 guest seats. Each group requires independent native logs and a fresh verification of its results. These are functional checks outside the paired panels.
* [Travel](transit.md#полёт-и-ходьба-в-игре) passed four rooms and 16 guests with no flagged logs. The two trips took 2.397 and 2.383 s vs 13.319 and 14.009 s for walking. Both options reached their destination. Only the flyer incurred a cooldown. The three other guests saw no private pads or timers in the checked views.

## 2026-12-13 · Installed room launcher

[Four play cases](acceptance.md#место-для-человека-и-наблюдение-за-агентом) on `20eeb0f` completed with 16 guest processes and no detected native errors. The command-line path reserved the last seat in two cases, assigned every seat in two and confirmed terminal results for all 14 agents. They completed 150 tasks with commands and 74 of 79 reactions. The harness supplied no keyboard or camera input. These cases exercise the seating and lifecycle paths. They do not measure the experience of human participants.

## 2026-12-13 · Two local model families against a first-option control

* [56 complete four-seat watches](families.md#что-выбрали-в-56-настоящих-партиях) at `f514d04`. Rechecked the 224 guest and 56 host logs. Live CPU advice was used on 216 of 446 requests, with 169 stale and 61 expired. Computation covered 51,348 input tokens including 19,662 cached, plus 3,080 for startup. No remote inference.
* Recovered the [per-start option order](results/vigil-position-families-live/blocks.json) from the public seed and legal labels. Of 216 used answers 200 matched the first option. The brief SmolLM2 prompt accounted for 15 of the 16 exceptions on five starts. Eight were deliberate silence. Only nine of the 15 also changed the rules default. Neither planned difference of +1.875 non-first decisions per game survived correction (Holm p = .25).
* The control got five correct ballots out of 24 eligible. No local guide beat it here. The strongest contrast in local speech (+3.25 per game with full Qwen) had adjusted p = .0625. Keep the models optional. Timing and the use of rule fallback differ between arms. Count 1,084 comparative watches across 18 studies.

## 2026-12-13 · Six independent motion profiles and the public reader

* The [motion traces](architecture.md#who-replaced-a-navigation-command-in-ordinary-play) from `94cad9b` cover 6,675 commands. Every one of 18 replaced steering updates was followed by a cleanup stop. Two further steering outcomes remain unclassified at 1832. [Five states](care.md#time-with-a-visible-patient-in-six-watches) accounted for every measured second with a visible patient. A single eight-seat start contributed all the night data for that group. Combining it with the four-seat runs as a seat-count effect would be misleading.
* Strengthened the successor checks in `aa2ca64`. Re-read the private process logs of all eight motion watches including pilots and confirmed channel and study markers. No flagged process errors among 40 guests and eight servers. Rechecked the published traces and their care partitions.
* The longest token comparisons in the 18th study exceeded their 193 px column by up to 7 px in the initial 768 px reader check. The interval can now wrap as a unit. All comparisons passed at four screen widths, with the model study also checked at 381, 720, 721 and 881 px.

## 2026-12-13 · Distinguish blocked approaches and actual idle time

Four [pre-panel checks](care.md#warning-pilots-before-the-paired-watches) at `4e3a608` on seeds 2596–2599 passed, 16 guests and four hosts. Eleven civilians heard the first call, four met the approach restriction. A single person waited for 1.413 seconds. A listener can continue surveying under that restriction. Keep the two counters separate. Started the two fixed shards for 2600–2623 on the current 60-second clock.

## 2026-12-13 · Two concurrent full watches on the 60-second clock

[Six-minute capture and replay](spatial.md#две-полные-партии-с-минутным-обсуждением) matched exactly. On 169 of 181 samples the two four-seat rooms had ten player and authority processes in total. Summed RSS was 0.92 GiB at the median and 1.60 GiB at the peak. CPU time observed across pairs of samples averaged 0.552 cores. These values cover only headless native processes. All ten were silent on an independent check of active audio outputs. Their lifetimes do not support a conclusion about memory growth over a long session.

## 2026-12-13 · Separate counts for collected data and published checks

* [Progress summary](reproduce.md#как-отличить-собранные-данные-от-проверенного-результата) has an optional `--with-checks` view. The original JSON contract is unchanged without it. The current index contains 1,084 archived watches on 210 starts, plus 8 installed-client cases and 32 guest seats across two groups. Seven more checked rooms on disk completed one more start at the time of the local inspection.
* `--require-complete` correctly returned 1 for this partial inventory. It requires archived records and validates shared build and runner inputs. The 38 focused cases cover missing plans, incompatible sources, changed weights, repeated logs, a full inventory, return codes and privacy. The preceding broader Python run passed 5,031 tests and 120 subtests before the overview extension.

## 2026-12-13 · A disconnection after every seat entered the lobby

* In `2611-delayed` all four guests entered, but an owner disconnected while the runner was still waiting for everyone to observe the full roster. The context had yet to yield control to an agent. The five native logs contained no recognised crash, so the cause remains unknown. Kept the failed setup separately and restarted the interrupted shard on the same frozen code and plan. The replacement room completed. Earlier rooms were verified and skipped.
* The current [room helper](../../scripts/vigil_room.py) now watches session closure and subprocess exits while waiting for the full roster. It rereads all views together before handing out control. A guest can disconnect without another world update. The caller receives a seat number and stage instead of inferring the failing seat from the last line printed. No extension of automatic retry eligibility. Corrected the launcher notes to put the human entrant in the last seat.
* Sixty-five focused tests passed. They include a stale earlier view, an already counted guest closing silently, the external participant exiting, expiry, cancellation, and a change during monitor cleanup. The 18 published studies and ongoing scheduled runs use their original versions.
* The preceding independent replay matched all 115 available studies by SHA-256. Regrading the private recordings reproduced 1,084 complete watches with 4,336 controlled seats across 210 starts.

## 2026-12-13 · Native confirmation of roster handoff

* The three [targeted reruns](acceptance.md#передача-управления-после-подключения) on `d5c9fd7` passed for the all-agent lobby, an externally launched agent and a reserved human seat. Re-read the three private receipts and checked 11 guests with three authorities. Keep these apart from the six acceptance groups pinned to `20eeb0f`.
* At `2616-delayed` a second warning setup ended early. Guest 2 exited with status −13 before its first bridge connection. No log existed for that process. The failed setup was kept separately, the same shard resumed with its original frozen code and the same cell passed. Neither incident produced an agent decision.

## 2026-12-13 · Warnings before an attempted rescue

* [96 complete watches](care.md#should-a-listener-stop-at-the-first-warning) and 384 guests at `4e3a608`. The immediate three-second restriction changed cancelled approaches followed by shelter by −0.50 per game against notice and +0.125 against the delayed check. Holm-adjusted p = .828 and .864. Control drift was +.583. No default change.
* Of 33 immediately eligible civilians, 14 registered rest. Twelve of 35 delayed listeners waited. All 212 first warnings had civilian sources, as expected from the speaker policy. These results say nothing about deceptive callers. [After the ballot](results/vigil-later-warnings/report.json) twelve word-only and 34 sight-only changes appeared in replay among 288 controlled civilian records.
* The public registry covers 19 comparable studies and 1,180 watches. Two earlier setup failures in this series are documented separately above.

## 2026-12-13 · Clock checks before the full-minute comparison

[Two pilot watches](verdict.md#clock-and-reply-checks) verified the 60-second clock at `aa5dfad` using ordinary public speech. Of 19 confirmed council decisions, 14 preceded the previous 23-second limit. One of five later decisions replied to an earlier line. Both pilots are outside the comparison. Started the fixed arms on 2700–2715. The public reader passed all 19 prior panels at four widths in light and dark configurations.

## 2026-12-13 · Human practice and missing measurements

A private human playtest raised three questions. Do agents answer ordinary council questions, keep moving when a pursuer follows them to a post and tell others about a rune they witnessed? The launcher printed a result and decision totals. Its native logs contain no transcript, witness count or path history. No retrospective speech count or attribution of a particular stop is possible. Player sessions are excluded from all scored studies. Two unsealed partial watches were set aside when the automated work paused. Completed receipts stay valid.

The [practice launcher](../vigil-agents.md#как-сыграть-за-оборотня-или-вампира) selects a first draw available only to a local broker. For `seeded-v1`, `Draw.Roles` draws the monster type then a zero-based index among sorted peers. At watch 1, seeds 2632 and 2614 both draw the last index for 2–8 peers. A standalone evaluation of [StudyStreams](../../Agents%20Arena/Assets/FordFlat/VigilStudy.cs) checked all sizes. Six muted native starts with all seats instrumented used `vigil_room.room`, `start_watch` and both seeds at sizes 2, 4 and 8. Every earlier guest saw a villager role, the last saw the expected monster type, and all 28 started with three coins and empty bags. Normal human play has no control bridge on the last seat. 83 launch, roster and acceptance unit cases passed after updating the fake connection to support the roster monitor.

## 2026-12-13 · Counting speech in a private game

[Local counters](../vigil-agents.md#сводка-после-дозора) count accepted council echoes by speaker on each listener's own timeline. Copies of the same public turn do not increase the count. The launcher writes a summary only after a completed outcome and clean native logs. No private messages, routes, votes or account names enter the file. 73 targeted tests passed for the launcher, counters, acceptance scoring and previous offline debrief.

Reproduction at the checkpoint introducing [the scripted guest](../../scripts/vigil_conversation_check.py) uses `python scripts/vigil_conversation_check.py --player "$PLAYER" --seed 2602 --output build/table-before`. This guest asked three general questions at 7, 22 and 39 seconds of a 60-second meeting. Three independent `vigil-company` travellers had the same varied profiles as the practice launcher. The scripted seat contributed three public turns. Each agent spoke once in the meeting, residents twice in total. The first two nine-second windows contained zero responses from agents. The last contained two unrelated offers of bandages at +7.04 and +7.10 seconds. All three prompts were unrecognized by the parser. This is a baseline scenario with a scripted player. It cannot reconstruct any previous human game. The nine-second window measures proximity in time, so content and answer intent matter as well.

## 2026-12-13 · Installed controls

The frozen install now has 23/38 [verified cases](acceptance.md), 101 guest processes over play, travel and controls (including the two unbridged seats). Controls contributed 15 cases with 69 guests. One pre-bridge exit in `reasons` was set aside before resuming. Only the subsequent complete attempt entered the scores. Rechecking the inventory found 242 archives and 691 payloads. The previous two unresolved development hashes remain documented.

## 2026-12-13 · Making room for replies

[General invitations at the council](../vigil-agents.md#как-начать-обсуждение-без-имени) allow volunteers to speak in order of public participation. A fresh answer, change of subject or expiration closes the opportunity. The words don't assert a sighting, force a vote or give access to previously private remarks. A direct witness and a defence retain priority. Offers of bandages are staggered. 313 targeted tests passed across dialogue, varied phrasing, requests, turn taking and the installed Brain interface.

The first revision on the same 2602 scenario as `fbee532` returned a distinct relevant answer to each prompt at +1.43, +1.37 and +1.41 s. The three agents made 1, 2 and 1 statements overall. Compare with the baseline of 1, 1 and 1, with zero matching replies. We adjusted the nearly identical waiting times using question type and past public participation.

The second rehearsal used `--seed 2614`, a distinct initial draw with the same questions. One topical answer followed each at +1.27, +1.77 and +1.67 s. It had the same per-agent counts and two resident turns. Both watches reached a confirmed result. The scenario checks a small set of public exchanges. It does not rate conversational naturalness or prove a survival advantage.

## 2026-12-13 · A conversation on the street

After the human playtest we added [open requests](../vigil-agents.md#разговор-с-соседями) without selecting a listener. The first locally audible answer can dissuade other volunteers. No agent gets a list of who heard the question. Only its own delivery receipt gives it a job. The request expires after six seconds, a walk after twelve. A new agreement can follow a parting. Urgent dangers, nearby patients and loss of visual contact take priority. The language recognizer covers short requests and greetings, with conservative abstention on ambiguous or compound instructions.

Run `python scripts/vigil_street_check.py --player "$PLAYER" --case walk --output build/try-walk`. Repeat with `kit`, `order`, `bell`, `hello` and `passing` in fresh directories. The fourth guest makes a request. The first three run the normal varied match controllers. These are short scripted probes on draw 2632 with no human or remote provider. They are outside the frozen research panels.

* A fixed eastward destination for the leader proved unsuitable. The partial path to the mill gave 94 px for the leader, 57 for the volunteer and 43 remaining between them. Revocation reached the volunteer. One neighbour accepted each of the three work requests. We confirmed a purchase from the volunteer's purse, one delivered order and caller identity at the council.
* A stationary greeting got one greeting back. While walking, two respondents at 80 and 123 px answered within 0.09 s of each other. They had different audiences. A departing traveller now prefers informal exchanges inside 96 px, without reducing anyone's actual hearing range. Three subsequent probes each had one answer. The last measured +1.77 s at 80 px. A lack of mutual audibility can still produce overlapping turns.
* 2,484 checks passed across the Vigil runtime, scripts and play launcher. The probe records aggregate outcomes, with no transcript of private speech. We have no counts or trajectories from the earlier human session.

## 2026-12-13 · Seeing and reporting a rune

Run `python scripts/vigil_sighting_check.py --player "$PLAYER" --output build/rune-probe --seed 2614 --council`. Add `--near` for an ordinary conversation, or `--baseline` for measurement without requiring the initial public alarm. The setup walks a scripted guest to a rune, brings a witness to their side and keeps the other two outside the 76 px observation radius. Only the witness runs a standard varied controller. Its input excludes the fixture and the other seats.

* Before the change, draw 2632 at 12 / 133 / 472 px from the collector produced one private observation and one directed talk receipt audible to both nearby participants. Moving the listener to 187 px left both without a report for the observation window of six seconds. The only local candidate was the person taking the rune.
* The first fix produced a public call after 0.18 s with the listener at 195 px. The listener and collector both heard it. The far guest received matching council testimony. We then added a short stagger, deference to another audible eyewitness and kept the choice to stay silent, the private question path and the dedicated audience policy.
* On draw 2614 the witness walked closer. An intermediate probe required a shout for a listener starting 190 px from the collector even though both heard ordinary speech at +1.47 s. We corrected the assertion to check real delivery of a public statement with the right speaker and subject. At 13 / 216 / 375 px the same draw again yielded one public statement at +1.47 s, two confirmed recipients and subsequent council testimony. In both draws only the witness got the sight. These are new fixtures, not a reconstruction of the human encounter.
* 2,499 targeted runtime, script and launcher checks passed, including 15 tests for direct evidence, discretion, reach and restraint.

## 2026-12-13 · Installed participants

The [frozen controller checks](acceptance.md#участие-разных-стратегий) finished all ten cases with 39/39 terminal results. This brings the installed suite to 33/38 cases and 140/164 clients. The inventory now checks 243 archives and 693 payloads. As before, two development hashes lack a source mapping. Tests of changes after the playtest stay separate from the frozen install.

## 2026-12-13 · A mobile villager stopped in sight of the beast

Run `python scripts/vigil_escape_check.py --player "$PLAYER" --output build/try-escape --seed 2632 --follow`. Use a fresh directory for each run. Omit `--follow` for a stationary pursuer. Add `--baseline` on an older policy to allow a motionless result. Two ordinary clients walk into position. The game controls the night transition, so final distances differ slightly. The third seat is a herbalist with no equipment and an ordinary local sharing policy. The last seat collects three runes, transforms and optionally follows a visible participant for five seconds. It never attacks. Each row covers about twelve seconds with no wound, forced pause or outcome claim.

| Draw and stage | Initial gap (px) | Time to move >5 px | Max displacement (px) | Longest still within 130 px |
|---|---:|---:|---:|---:|
| 2632, prior | 88 | no movement | 0 | 12.076 s |
| 2614, prior | 45 | no movement | 0 | 12.115 s |
| 2632, short escape | 91 | 0.153 s | 163 | 0 s |
| 2614, short escape | 45 | 0.310 s | 159 | 0.026 s |
| 2632, followed | 93 | 0.098 s | 490 | 0.006 s |
| 2632, followed and resumed rounds | 88 | 0.099 s | 520 | 0.009 s |
| 2614, followed and resumed rounds | 45 | 0.126 s | 436 | 0.014 s |

On 2632 the mobile witness remained within 45 px of the workshop for the entire baseline. On 2614 the encounter happened away from that radius. Neither had a valid post in the direction of retreat. A short waypoint solved the immediate stop. In the first pursuit a new 4.256 s pause appeared farther away. Allowing unstocked villagers to look for supplies and take a detour reduced the longest overall stop to 0.101 s on a repeat of 2632, 0.014 s on 2614. The same human playtest cannot be reconstructed from these fixtures. Displacement, route length, survival and continuous separation from a moving player are different quantities.

The first waypoint rule missed 157 of 10,448 grid samples at map margins. We added a longer lateral option, then corrected the outermost strip on a separate 6,421-sample grid. [The geometry tests](../../runtime/tests/test_vigil_escape.py) require an in-bounds goal farther from the sighting in all 16,869 cases. This only tests endpoints. Collision avoidance belongs to the actual client. A personal observation can interrupt a journey up to four times per game day. Near the boundary use hysteresis and a limited number of new bearings during a stall. 2,516 focused checks passed after resolving a duplicate test module name during collection.

With `--follow --place shop --seed 2632` the initial refuge was the workshop itself. From a 90 px gap the herbalist started after 0.079 s, passed within 45 px of that building for 1.029 s and continued. No stationary interval was measured over 91 observations. The pursuer covered 382 px from its starting position. The fixture requires actual pursuit, first movement, displacement and increased distance from the initial encounter.

## 2026-12-13 · Installed checks complete on the frozen snapshot

All 38 [installed scenarios](acceptance.md) at `20eeb0f` now have verified reports across 164 clients. The last five included two single-scorer participants and three rooms sharing a local Qwen3-0.6B process. In the shared rooms 35 requests yielded 28 completed scores and 20 accepted responses. Each of the 15 agents got service. This measures availability and uptake. No remote completions were requested. The archive check found 245 archives, 697 payloads and the two previously documented development hashes. Changes after the playtest have separate checks.

## 2026-12-13 · Getting to the same place and hearing back

[Meeting up in the village](../vigil-agents.md#как-назначить-встречу) uses four known public places. The local request must name exactly one of them. An agent checks its time, trust, obligations, proximity and view before it can agree. It cannot be steered to supplied coordinates. Its confirmed words must name the same landmark and use the same voice. A private or whispered request stays in its original mode. Timeouts, loss of a landmark, danger, treatment and an audible parting end the task. A confirmed order or actual bandage can prompt a short follow-up when the original player is near. The ordinary activity answer accepts only public task categories. Heard public turns inform the order of volunteers for another question.

* `scripts/vigil_street_check.py --case mill` on draw 2632 gave one volunteer at +0.59 s. The volunteer started 314 px away and came within 35 px. The caller came within 33 px. The caller heard the same volunteer acknowledge arrival.
* `--case cancel` revoked a different walk to the mill. The route cleared with 186 px remaining after starting at 316 px. `--case kit` verified a purchase with three coins, a bandage and the subsequent report heard by the player at the shop.
* `--case passing` gave one work-related answer at +1.50 s from 80 px. The active task was a field order. The policy never reads a model's internal task description aloud. These scripted exchanges use no remote inference.
* 2,576 targeted tests passed, including 92 focused tests across neighbour decisions, progress reports and appointments. These examples cover short phrases. Spontaneous human phrasing and timing still need player feedback.

## 2026-12-13 · Speaking in a crowd

A first pass counted only direct replies. Measuring other audible speech exposed an independent burst of evening questions. [Thirty controlled scenes](listening.md#общая-просьба-на-площади) use 4 or 8 stationary, mutually audible participants. Run the same `scripts/vigil_group_turns.py --repeats 5` from `c436ea0` with each installed version. Each run exercised 750 first decisions and 26,250 subsequent ones. Runs shared this machine with other trials. Timing is diagnostic, without a speed improvement claim.

| Local wheel | Situations with the expected reply, of 24 | Direct replies across all 30 situations | Heard on an idle eight-seat square | Warm median / p95 / p99 µs |
|---|---:|---:|---|---:|
| `+vigil.3` | 0 | 4 clarification requests | 7 questions and 6 answers | 246 / 603 / 883 |
| `+vigil.4` | 24 | 48 | 7 questions and 6 answers | 269 / 646 / 952 |
| `+vigil.5` | 24 | 24 | 1 question and 1 answer | 276 / 640 / 873 |

The other six situations are silence, negation and quotation at each table size. In the eight-seat mixed case six neighbours declined before the seventh offered the only affordable errand. After `c436ea0` only the offer was heard at 4.2 s. When everyone lacked funds just one declined at 4.8 s. An earlier refusal cannot claim the task. Directed invitations, actual aid and reports from a witness retain their priority. Agents without mutual hearing can still speak at the same time. Simulation does not estimate the frequency of that overlap in play.

## 2026-12-13 · Installed process ordering

The first local `+vigil.4` package check passed 4,014 tests with 13 optional skips, then failed to join the second Rill course. The same checkout passed a clean retry. The retained wheel SHA-256 was `2c14bc6e1730a3bab8b06be5177539c1c3a6d3ee9f10ea6889c141d479648f05`. Running the [two courses](../../examples/rill/README.md) ten more times under concurrent load gave five false launcher failures out of 20 crossings. Each had docked and reported a completed Runtime match. The game returned from its process before the launcher saw the final Runtime exit.

`b3c73ca` gives a clean client exit up to two seconds for the Runtime to finish. An interrupted, stalled or failed participant still cannot pass. The shutdown and actorctl tests passed 24 cases. A second isolated package run at `a3d9ede` passed 4,033 tests with 13 optional skips and both external courses. The `+vigil.5` wheel SHA-256 was `194799da1d049483fb0ac664daa7aaa809ccbbc68d1829bc56e0721f1b70b3fd`. Twenty additional pairs of course runs with that wheel verified **40/40** separate sessions, including the full path, match outcome and cleanup. Compare counts as replications of an intermittent fault. Do not infer a guaranteed failure rate.

## 2026-12-13 · Leaving time to type

In the first two-turn tests, greeting a group and waiting three seconds before asking about work, a walk or a bandage always switched respondents. The rule giving priority to the quietest neighbour also moved the greeting partner to the back of the queue. A visible traveller who returned a greeting can now keep the conversation open for up to five seconds. The next request in the same voice can go to that traveller first. No one is assigned a task by the greeting.

At both table sizes all three scripted follow-ups received an answer from the original speaker. Both silent continuations released the speaker. The [interrupt tests](../../runtime/tests/test_vigil_chats.py) include wounds, a new patient, a visible threat, broken contact, a different voice, day ending, incomplete observations and a frozen frame. Native movement checks `scripts/vigil_street_check.py --case chat` and `--case resume` are separate from this evidence.

## 2026-12-13 · A public name and a private address are different

The [local form reader](../../runtime/actor_vigil/street.py) now recognises complete, single requests such as “Народ, кто со мной?” and “Ива, зайди за бинтом”. A spoken vocative selects a potential respondent. It does not rewrite the wire target, increase the distance a voice travels, change evidence or grant a movement command. The receipt check for walking independently checks the name again. Conflicting targets, ambiguous names and reported or negated invitations receive no such permission. The public discussion also recognises plural questions such as “Всем привет! Что думаете?”.

The focused run passed 522 tests. A replay of `vigil-intents` reproduced all three file hashes. An earlier checkout at `a3d9ede` reproduced all 117 studies then present. These deterministic checks do not demonstrate unrestricted Russian conversation. Unsupported turns can still go unanswered.

## 2026-12-13 · Choosing a destination while walking together

The first street test switched speakers again when a player invited an existing companion to a public landmark. An accepted walk occupied the traveller's only slot. On 4- and 8-seat fixtures all four follow-ups concerning the mill or shop recruited someone else. Preserve that exclusivity for unrelated errands, but let an active companion consider a waypoint from the same sponsor in the same voice. Until the traveller's second acceptance returns, the original agreement remains active. A confirmed meeting invalidates the old tracking receipt. Revoking it cannot revive the previous walk.

The [group fixtures](../../scripts/tests/test_vigil_group_turns.py) now keep the same speaker in all four waypoint cases. A bandage request during an active walk still went to a second neighbour at both table sizes. The focused runs passed 96 movement and 42 group tests. The [native check](../../scripts/vigil_street_check.py) includes `--case detour` to exercise the actual route, sight of arrival and speaker identity.

## 2026-12-13 · Passing the invitation to another Brain

`vigil.consult` 1.8.0 adds `street` to the existing typed topics. It reads one guest's current contacts and up to six seconds of local receipts. It can identify an open invitation, its original voice, whether that voice is available and the public landmark. It emits only fixed examples and reply options. The caller must decide whether to speak. It never starts work, copies a player's message or grants movement authority. The new `openings` on the speech card also cover questions to the whole council.

After the 5,380-test and 120-subtest source run, `a26a5e7` verified the preceding `+vigil.6` base wheel with 4,119 tests, 13 optional skips and both Rill courses. The subsequent card and packaging selection passed 599 tests. The rule card and its public redaction were tested through the scheduler for open speech, whisper and aside. Both project copies of `actor-play` passed the skill validator and matched byte for byte. Local verification uses no remote model.

## 2026-12-13 · Replaying conversations in the installed package

The base wheel at `150f4cd` (`0.8.0+vigil.7`, SHA-256 `f2619512aaa6849a98f6cfc4094083537c35f7187cbceb3bb30f5767986798c0`) passed 4,140 tests with 13 optional skips, resource and import validation and both external Rill courses. A separate local environment in `build/vigil-env` checked this version, both game profiles, the local Vigil 0.14 executable, the play command syntax and dependency consistency. The older user environment is untouched.

`c579f24` added named requests and two-turn exchanges to the [group benchmark](listening.md#что-изменилось-в-группе). The same 44 scenarios on this wheel and from source gave identical configuration and decision checksums. Timing is machine-dependent. A separate `--only vigil-turns` replay matched both files. The inventory now validates 246 archives with 700 payloads and the two previously documented unresolved development hashes.

## 2026-12-13 · Cross-checking the next home watch

The research installation of the exact `+vigil.7` wheel passed 4,156 tests without skips. Both .NET suites passed 451 tests in total (409 SDK and 42 control plane), with pre-existing nullable and test warnings in the older arena code. The 66 generated protocol files matched. The only native app under `build` was `ford-flat/Vigil.app`, version 0.14.0. Its local signature passed `codesign --verify --deep --strict`. This is a local validation only.

The first whole-source run found one stale assumption about the list of permitted offline programs (5,415 passed, one failed and 120 subtests passed). `699370d` made the 44-case study mandatory and checks its exact command and scope. `5222121` added [counts of public invitations](../vigil-agents.md#сводка-после-дозора) to the local debrief. The rerun passed 5,422 tests and 120 subtests. The first message from a different traveller within nine seconds is a timing observation. A stock reply to an invitation is a subset of those events. Neither measurement establishes causality. The scripted council check now compares the guest's own windows to the other travellers' independent counts. Nothing here recovers the earlier human session.

## 2026-12-13 · Could an invitation give away a hidden role?

In a four-seat daytime fixture at clock 0.38 with three coins, one nearby speaker and no emergency, the two hidden roles declined all four open invitations to walk, meet, buy a bandage and call a council. With an explicit target they accepted walks and purchases but went back to their previous agenda. A villager made and scheduled the same two commitments. The first 40 regression cases yielded eight passes and 32 failures. Allowing all three roles to travel exposed a second problem. In a group of two or three, a villager always rejected a walk because the uniform prior alone reached the risk threshold.

The [daylight checks](../../runtime/tests/test_vigil_day_company.py) cover both forms of address, a competing private goal, completed work, return to the interrupted plan, simultaneous requests for help and the size of the table. They now also test kit availability and space in a full bag. Daylight social consent cannot clear a suspect, sidestep a specific sighting or carry a hidden role into a night walk. An agent with a hidden role can keep a promise to call the council after collecting its runes. A request for supplies or a field order can interrupt its route for up to twelve seconds. An expired task does not issue a completion message. Plans are still local to the actor who heard the invitation and their own acceptance.

For the [native street check](../../scripts/vigil_street_check.py), the ordinary first-round draws 2607 and 2609 place the hidden role in the first seat instead of the last (2632). Verification reads the first seat's role after the exercise. No controller receives the seed or another participant's role. This is a targeted regression exercise. The existing multi-room comparisons remain pinned to their earlier policies.

The 105 final daytime fixtures gave 34 passes and 71 failures when explicitly loaded against the isolated `+vigil.7` installation. All 105 passed on the new source. These are selected regressions, with many parameter combinations of the same story. They do not measure a population win rate.

One of 2,850 wider checks failed once on the market advice card. Its original assertion did not capture the reason. The 18 isolated cards passed, as did 120 reads in a single local session. Median registry discovery was 20.851 ms and maximum 82.539 ms. The market call took 0.619 ms at median and up to 1.612 ms. These observations cannot explain the original failure. `1e7e2ae` discovers plugins before the only delivered test snapshot and includes diagnostics. All four deliberately aged inputs failed with `stale_world_state` and recovered on a new snapshot. The runtime freshness threshold remains one second.

## 2026-12-13 · What a local agent heard from the human

`0363e14` produced `actor_runtime-0.8.0+vigil.8-py3-none-any.whl` with SHA-256 `8eb515bab073c59b5a7759a814c303e0de944ea21ebcfa0b0cb0cfd2d44424c8`. The base installation passed 4,249 tests with 13 optional skips. The private practice environment in `build/vigil-env` uses this exact wheel and passed dependency checks. Both game profiles load there. A separate reference installation remains available for the earlier policy comparison.

The [debrief](../vigil-agents.md#сводка-после-дозора) records counts of the human's local words independently for each agent. Only direct replies to the speaker, with matching voice and subject matter within six seconds in the same ear, count as answers. The counter is conservative. A shortened history, a second utterance or a change of voice can lose an otherwise valid match. Never pool the incoming counts. The street rehearsal supports `--counts` to verify that its scripted guest heard the same number of acceptances and answers as the other seats sent. Sixty-eight practice and stats checks passed.

## 2026-12-13 · A pause to type

The same `+vigil.8` wheel passed 4,265 checks without skips in a second clean installation with research extras. Replaying `vigil-turns` reproduced both evidence files. Two live probes on `+vigil.5` and `+vigil.8` nevertheless found a volunteer 74 pixels away after three seconds. `VigilObservations` suppresses addressable modes during a speaker's own 2.5 second cooldown. Losing that mask cancelled a conversation even when the person was still visible. Three of eight new cooldown fixtures failed before the fix.

Wait at most five seconds after hearing one's own greeting. The other speaker must remain visible within the smaller of 96 pixels and the channel range. A fast follow-up from that speaker on the same channel can hold the listener until the cooldown ends plus 0.4 seconds, within the original limit. Sending still requires fresh delivery permission. The controller also leaves a short interval for the greeting acknowledgement before taking new work. A first fast probe exposed an order being started and immediately dropped while the second utterance was pending.

Three follow-up probes on the corrected source measured no displacement while typing for three seconds, a 55 pixel return to work in the no-question condition and no displacement for an early second turn at 1.92 seconds. In the last case the same speaker followed for 56 pixels and honoured release without the spurious order. Two further directed probes used the public first seat name. On seed 2607 that volunteer walked 58 pixels and released. On 2609 the volunteer spent three coins and confirmed a kit. These are pilots. The [street check](../../scripts/vigil_street_check.py) now separates the first connection from the first willing speaker and exercises early follow-ups with `--case quick`. The focused chat, neighbours, counts and group-turn suite passed 183 checks.

## 2026-12-13 · Home-game acceptance plan after the first playtest

The base installation of `1173fdf` (`0.8.0+vigil.9`, wheel SHA-256 `75026c64f46bc784bc13f6f5d256a2427a473307ae253226dadfc4279933a834`) passed 4,263 tests with 13 optional skips. Rill completed two courses. The local `build/vigil-env` installation now uses that wheel. It passed `pip check` and the normal and isolated source checks against the tree. Doctor reports a direct local Vigil 0.14.0 executable. The new [26-room plan](acceptance.md#как-проверить-игру-с-соседом) separates the current practice policy from the original installed cohort. The three matched kit requests use the same seed, addressee and request text with different starting supplies. These are targeted behavioural checks. They cannot isolate the effect of coins from elapsed time or inventory. The [scorer tests](../../scripts/tests/test_vigil_practice.py) and local counter checks passed 99 tests including tampering with private logs, missing responses, failure to act, mixed settings and deliberate silence.

## 2026-12-13 · Distinguishing a slow fixture from failed cleanup

The first research-extras check of the retained `+vigil.9` wheel passed 4,278 of 4,279 cases. `test_all_execution_paths_cleanup_zero_and_revoke_rights` had one failure. The summary discarded the parameter ID and cannot identify which path failed. The verifier now reports the occurrence within the named test without copying the parameter text, trace or console output.

The synthetic successful drive sleeps for ten milliseconds. On the installed wheel, 100/100 normal trials succeeded under a 30 ms limit (median 11.56 ms, maximum 15.29 ms). Pausing the event loop for 40 ms five milliseconds after the first command made 12/12 time out at that limit. All 12 succeeded under the registry fixture's default 200 ms limit. A further 12/12 with a 25 ms pause succeeded there. All 136 runs performed one cleanup, issued two commands and left a zero direction. This demonstrates sensitivity to scheduling. It does not identify the original failing path. The 30 ms real deadline remains in the hanging fixture and the exact admission, command and completion boundary checks still use a controlled clock. No runtime deadline changed. All 55 skill and package-verifier checks passed.

## 2026-12-13 · What followed acceptance

The home [debrief](../vigil-agents.md#сводка-после-дозора) now distinguishes words of agreement from observed changes in the volunteer's own game. Count at most one effect per matched acceptance. The evidence for a walk requires sight of the leader, both displacements, the original agreement and renewed proximity. The record contains only totals. The observer drops its live reference on a gap, missing receipt, a conflicting agreement or the end of its scope. A simultaneous inventory increase and coin decrease is a proxy for buying an item. Neither this nor a shared trip implies causality. All 255 focused checks passed. The installed exercise will require consistency between its independent action checks and the new counters in the 20 street rooms. The altar counter has a synthetic before-and-after check.

## 2026-12-13 · One action can change who sees the next one

The second clean installation of the retained `+vigil.9` wheel with research extras and fixtures at `292303d` passed all 4,279 tests with no skips, plus the external turn-game check. Before starting the home-game series, expand the plan from 26 to 27 rooms. In `sight-invited` the marked guest asks a nearby traveller to check the altars. The volunteer starts 90–144 pixels from the guest. The guest waits for the volunteer to agree and approach a charged altar before collecting the rune. The observer must record the acceptance and the trip. The traveller must then be the sole eyewitness, speak publicly to the person making the request and another listener and name the collector at the council. The controls for near and far listeners retain their scripted initial positions. All 261 focused tests passed. This is an integrated exercise with a deliberately staged opportunity, not a measure of how often unprompted visits occur.

## 2026-12-13 · Separate readiness counts

The [progress command](reproduce.md#как-отличить-собранные-данные-от-проверенного-результата) now checks the current 27 home encounters separately from the frozen 38 installed checks and the scheduled match comparisons. The pre-capture run reports 0/27, 0/108 for the home game and 38/38, 164/164 for the earlier checks. No partial capture becomes an archived case. The archive inventory checks runner and helper signatures, the private batch digest format, exact counters and case coverage. The Git audit also reconstructs the home runtime tree. The focused inventory, overview and scoring suites passed 139 checks.

## 2026-12-13 · Reproduce the listener's real cooldown in a group

The original stationary harness used a six-tick delay and left targetable voices visible. That made a speaker's premature departure invisible in the group tests. The `--client-timing` variant reads the per-voice delays from the handbook, clears all address options during the owner's cooldown, and checks responses to a second question at the first legal 200 ms tick, three seconds and 4.6 seconds after the reply. With no follow-up it observes the whole five-second interval. The first metric caught a late request still awaiting its own answer at the exact expiry of the initial greeting. The corrected check examines the original hold at expiry and the general wait after the second acknowledgement. All 51 group tests passed. An isolated control using the retained `+vigil.8` wheel for imports matched the words but held for none of the 20 typing intervals after greetings. Use the same runner and switch packages to reproduce that control.

`8fee24c` ran 32 stationary single-turn and 32 two-turn or silent fixtures with the client-specific pauses. Both `+vigil.8` and `+vigil.9` produced all expected words. The greeting hold changed from 0 to 324 of 324 intermediate samples across 20 fixtures. Both controls without a follow-up had stopped waiting at five seconds. The new [archive](listening.md#дождётся-ли-собеседник-второй-реплики) records the current decisions and timing. Both v1 and v2 matched the archived configuration and report by SHA-256. The wider source run passed 5,671 tests and 120 subtests before adding this timing variant and the inventory assertions. Removed the temporary `+vigil.4`, `+vigil.5` and `+vigil.7` test installations after verifying package records, retained wheel checksums and no open files. The current installation and retained wheels remain available.

## 2026-12-13 · Check that a volunteer stays to watch

The first installed `+vigil.9` run of `sight-invited` timed out. The witness answered a directed invitation, then carried on walking to an order. No room in that attempt qualified for the home archive. Replaying with one owner's local state showed that a directed acceptance set the duty but failed to wake the route manager. Keeping the receipt fixed the route. Collecting a rune immediately worked, but a two-second pause exposed a second issue. The witness had already left on an errand and was 158 pixels from the collector. A separate client exited before connecting and supplied no observation. In one trial two callers also raced at the bell.

The active policy now allows a short delivery interval, reviews a route only on the accepted echo, and gives a villager up to 3.5 seconds at an altar (three in the earlier partner variants). Evidence, injury, a danger or help signal and losing the site release the lookout. A diagnostic repeat at seed 2614 showed an 82-pixel trip and 29 pixels of separation after 2.07 seconds. Neighbours heard the report after 1.38 seconds. The witness called the gathering and testified. The scenario now gives that witness the first opportunity to ring and checks mutually exclusive personal receipts even when a fallback caller acts.

In the first regression run 25 of 1,927 checks failed. When a request and an already delivered answer arrived together the new wait could block ordinary travel. A same-channel reply from the owner now closes the wait even on the first observation. The partner variations and the general policy share one timer. The wider Vigil and practice selection passed 2,070 checks. The focused day suite also passed 131 checks including eight new reconnect and timer cases. All measurements here use scripted players, separate from the human game and from the frozen comparisons.

## 2026-12-13 · Reading a private watch at home

The same wheel from `f8c0a61`, `0.8.0+vigil.10`, SHA-256 `aff700cddad72af781feb2a90bf019cec19ccfc0f7b05419f8302bb6a04808a9`, passed two isolated installations. The minimal setup ran 4,289 tests with 13 optional skips. The research setup passed all 4,305 and both runs exercised the external Rill adapter. The local game environment passed `pip check`. Both public group dialogue studies replayed with byte-identical configurations and reports. The first installed test of the corrected altar policy confirmed the approach from 127 pixels, a two-second delay, one witness at 29 pixels, an audible report after 1.39 seconds, the witness's own ring and a council statement.

The [offline debrief reader](../vigil-debrief/index.html) opens files the home launcher already writes. It never contacts the running room. It separates missing observations from silence and the council day from the whole-game counters of each seat. Clearing the page drops the file selection and rendered data. Older local summaries are readable without fabricating actions. Test the page using `python3 scripts/check-vigil-debrief.py` with Playwright and Chrome. The offline run passed four viewport widths, alternate days, an eight-seat observer, twelve malformed inputs and a previous scripted game. Screenshots in this check contain fictional counters. No private game is bundled with the reader.

## 2026-12-13 · Measure visits before the bell

All [four unpaired pilots](tactics.md#four-checks-before-comparing-visits) at `67aa79e` passed the native checks. The two conditions that allow travel exercised a walk toward the bell and one toward a traveller. A single quiet report was confirmed by its addressee. No arrival was confirmed. Keep travel, receipt, immediate suspicion and the eventual vote separate. The pilot archive inventory passed with 251 archives, 711 files and the two historical development exceptions. The registered [16-start plan](../../experiments/vigil-social/visits.json) uses new draws and keeps the control repeat separate.

## 2026-12-13 · Eighty one-minute councils

[Clock, wording and recount](verdict.md#what-filled-the-extra-time). The `aa5dfad` schedule finished 80/80 watches. Two unsealed attempts were paused to free the machine for a human game. One guest disconnected in another lobby. We retained those attempts separately. Scored native logs had no guest or authority exceptions. Verified 1,260 scheduled games in 20 studies. The independent minute repeat found 42 correct resident votes out of 64 under official civilian wording and zero under plain wording. The adjusted p-value was .000366. In the main four arms 40/64 councils had no agent decision for a successful line in the middle 25 seconds. These observations predate the feedback from the human game.

The separate frozen ballot recount gave the civilian change a +0.266 main effect on the sole marked lead (Holm p = .046875) and introduced 62 civilian ballot errors. It cannot establish a gain in games won. The archived vote-time audit and later belief rows use `3e936a4`. The substitution report replayed using only public blocks. The Git audit passed 257 archives with two historical development exceptions.

## 2026-12-13 · Where the pursuit actually began

The installed `f8c0a61` policy passed the street and sighting checks. The first attempt in each of `detour` and `kit` lost one native guest to SIGPIPE before its bridge was available, with no guest log or exercise result. We kept both folders separate. The pursuit from the shop passed. The doorway test on draw 2614 **failed** despite movement at +0.153 s, 912 px travelled and 6.069 s near a visible pursuer. None of the 12.034 observed seconds were near the workshop. That draw gets the dusk patrol (0.171565 < 0.24 using `Draw.Patrol`, first watch and day). Its ceremony relocates the villagers. No direct phase receipt was collected in this first version of the exercise. Do not count this run as a workshop success.

Keep that draw as an additional test that must now see `patrol_briefing` and start more than 45 px from the door. Use 2620 for the doorway, also a vampire on the fourth seat with a patrol draw of 0.556242. Retain 2632 for a pursuit from the shop past the door. Require a real pursuit, observed proximity to the same workshop in both non-patrol runs and less than 2.5 s of continuous stillness while mobile anywhere, including after breaking contact. These tests cover the scripted opening of a chase, not its eventual outcome or the human player's earlier session.

Separately the public follow-up check will use an opening guess and an opening claim, each with the feature on and off. Stage just the line from the third traveller about the second. Run three ordinary agents thereafter with a silent caller, through the first 43 s of the minute. Require all four guests to hear the same turns, one relevant question and a delayed reply from the named guest with the feature enabled. In the control there should be no such question. The opening claim is scripted and cannot validate sight, guilt or a real witness. Check sight separately in the altar exercises.

## 2026-12-13 · Checking a quiet council

The last two `+vigil.10` rehearsals finished, bringing that build to 26/27 accepted scenarios. No overall pass or release for the failed set. Both simulated guests uttered three open prompts, all six with an answer in 1.31–1.84 seconds. Agent totals per seat were 1, 2 and 1 and the residents added two lines in each. The offline debrief reader passed at four viewport sizes using the first rehearsal.

`e12c308` enables questions in the varied lineup. The two provisional four-client probes on seed 2632 agreed across all ears through second 43. After a guess at 0.16 s the challenged player asked why at 26.06 s and the first speaker acknowledged uncertainty 1.34 s later. After the scripted report the third-party listener asked for an opinion at 25.23 s and the accused declined to give a name 1.23 s later. In the second room three earlier turns appeared at 3.10, 3.15 and 3.20 s. This is an obvious weakness in timing, despite the successful follow-up. Compare the same openings with the previous profiles in the installed suite. Do not claim a naturalness gain from these examples.

The focused regression run passed 3,124 tests. The controls, pursuit, public timing and integrity subset passed 202 checks including equal-stamp cases. Both old turn-history experiments reproduced their archived payloads. In a preliminary audit the game reported some identical decision times. Treat order at the same millisecond as uncertain and enumerate ties within each observed history.

`6858eb8` produced and replayed the [secondary pause analysis](listening.md#когда-вернуться-к-показанию) with three matching SHA-256 payloads. The 30 s category stayed the same across all permutations of same-millisecond decisions in 36/64 main and 6/16 repeat histories. At 30 s the count of eligible histories was 49/64 and 13/16 respectively. The archive verifier passed 258 archives, 731 released files and 3,125 module references with the same two historical exceptions. The method and practice provenance subset passed 27 checks.

## 2026-12-13 · Time to read the previous turn

The first attempt at spacing long council responses added the new delay on top of the old opening order. This left 0.15 s between a denial and a challenge in a four-seat replay. Once the first traveller has spoken, use only the public turn order. Give the accused or named player the first opportunity, then consider who has spoken least. An unspecific challenge gives the last public eyewitness time to reply. Open invitations keep their own queue and the last two seconds remain available for a defence.

[Three independent local clocks](../../runtime/tests/test_vigil_quiet.py) rehearse the first ten seconds of a guess and a report with 24 seat permutations and three clock/delivery settings (160/170, 200/350 and 310/520 ms). This is a deterministic sensitivity test. No native clients or human typing. Old rules produced consecutive decisions less than 650 ms apart in 32, 18 and 31 of 48 scenarios respectively. A 580 ms stagger still produced four collisions at the slowest setting. With 860 ms the counts were zero at all three settings. The three or five utterances including the opening were preserved by second ten. At the slowest setting four conversations needed more than eight seconds. Real clients can still differ. Require a 650 ms minimum observed gap in the two new native examples, with no such filter on controls. 282 targeted tests passed.

## 2026-12-13 · Recalling a personal stop

The [daytime recollection](listening.md#что-можно-вспомнить-о-своём-пути) supports both a private street question and an open or named council question. Ask about today, credit one grounded location, or decline. A reported stop cannot enter the witness, belief or alliance channels. A home debrief now requires the first answer type to fit the actual question. New informal invitations and phrases for parting use the same agreement checks as before.

A test of the whole vocabulary caught that unspecified landmarks used to fall back to “nearby”. A remembered visit has no such form. Reject the incomplete proposal both for rendering and speaking, keep every valid place round-trippable, and exercise the negative case explicitly. The street and cooperation subset passed 343 tests and 238 checks passed for debrief counts, release integrity and the three new scenarios. Both public turn-history payload pairs still replay. The installed suite now has 35 planned exercises, including the absence of a stop at spawn, a question at the mill and an open one at the fire. Native checks remain outstanding.

The small memory update was timed separately from the full controller. Use `scene()` from `runtime/tests/test_vigil_social.py`, at y 180 with x starting at 330 and stepping 11 px towards 506 then back over 32 samples. Keep the default shop and belfry and set the engineer to (700, 220). Cycle at simulated 125 ms intervals, calling `LastStop.observe` sequentially on eight independent objects. Skip the initial 32 batches. On this host, during local matches and tests, 12,000 batches took 15.42 μs median, 33.83 μs p95, 55.67 μs p99. This excludes frame assembly, display and transport. All eight remembered the shop. This is a diagnostic, not a frame-rate result.

First full run before publishing this change had 5,939 passes plus 120 subtests and one failure in the archived language comparison. One question about a rune had accidentally moved from the request layer to the literal baseline. Keep the new wording in the request layer. Compare both readers on all 794 rows of `experiments/vigil-language/*.tsv` against `592a3cb`. Zero differences after the correction. 319 targeted tests passed including both prior verdict transfers, the new forms and negative cases. No recorded answers or thresholds were changed.

## 2026-12-13 · One clean retry before the human window

Two retained failed lobbies from the private practice run match the early SIGPIPE signature. Share the study's checks on the actual log set and allow at most one fresh room in normal home play, only after teardown. Require a signal exit before the invisible guest created its first log during bridge connection. Never retry for another status, a late failure, explicit output, spectator mode, cancellation, native diagnostics or any human window. Keep both folders. Ran 137 tests in the play, progress, frames, lobby and join modules including fault injection. This checks the decision to retry. The cause of the macOS client exit is still unknown.

## 2026-12-13 · A spare is different from a purchase

Use one finite set of complete sentences for the listener and the action guard. A short direct request like “Дай бинт” is about existing stock. It cannot trigger a purchase or a unilateral drop. After a short pause a nearby trusted giver may offer one of two, keep the last one and decline, or remain silent. The refusal does not disclose whether the speaker has zero or one. Keep the same or a quieter voice, suppress the immediate request back and wait for the real directed receipt before moving a single item. The older scripted handoff now waits for the opportunity instead of assuming a zero-time response.

Ran 573 tests for social behaviour, inventory, guidance, policy and language including silence, cold starts, interrupted exchanges and unselected listeners. The two language readers agree with the previous release on the same 794 phrases. Two additional native scenarios with a scripted fourth player are still to be run.

## 2026-12-13 · Stock controls for the installed game

Lock two more cases in the home exercise plan before launch. With the same four seats and the same directed whisper, buy one or two real supplies. Switch the first agent from preparation to its normal brain, then require one answer in both listeners' timelines. For a gift check the physical pile and ordinary pickup. For a refusal allow time for any accidental second action. Compare all four final bags, empty ground and the original purchases. This brings the plan to 37 rooms and 148 guests, separate from the match panels. The assessment, overview and archive checks passed 156 tests. No claim of a native result yet.

## 2026-12-13 · Did the volunteer put a bandage down?

Keep purchase, speech and a physical drop separate. In the private debrief, only accept a directed spare request and a reply no louder than the question within three seconds. Require the giver's valid offer, one fewer bandage and one new nearby pile of quantity one while the same agreement is current. This does not identify the recipient, and a missing sample may miss a real handover. The new practice cases require agreement between that personal counter and the separate four-bag outcome. No additional private identifiers are saved.

182 debrief and practice tests passed. The offline debrief also passed headless Chrome at 320, 390, 840 and 1,280 pixels including a pre-counter document, observer view, incomplete records, 12 malformed inputs and the earlier scripted council. The renderer hides the new line in older reports.

## 2026-12-13 · Keep the full cooperation card under the existing limit

Adding a refusal made an ordinary installed `vigil.consult` response 2,070 bytes with a limit below 2,048. This was the single failure alongside 6,062 passes and 120 passing subtests. Shorten the instructions, keep all examples and add real scheduler checks for both give and take with receipt 2,147,483,647. In a separate measurement the complete envelopes were 1,818 bytes without an offer, 1,876 to give and 1,874 to take. Serialized durations can vary. All 174 match and sharing checks passed, including redaction. No budget was raised.

## 2026-12-13 · Informal questions and speaking to one person

28 informal formulations found in a manual probe now route to the intended greeting, activity, room question or named opinion. These are regression cases chosen after finding misses. The separate 794 archived rows still have identical literal and request readings. In the square a named opinion can invite a discreet answer without an accusation. At council it asks for the addressee's view. A conflicting game target can request clarification but cannot answer on the named player's behalf.

One bystander started a different errand with the caller during the answer. Leave a 2.6 second gap before an unsolicited introduction to a recent speaker or addressee. The first draft included private speech and failed both existing channel-isolation tests in a run of 6,101 passes plus 120 subtests. Base this delay only on ordinary talk and calls. The two failures and 659 other tests passed after the fix. No movement is reserved for this pause. An eight-person synthetic council gave a first open answer at 1.5 s. When the first player declined it came at 3.3 s from a different seat. A named question received no substitute.

Independent size check with a packed five-slot inventory, seven visible neighbours, an eight-person directory and receipt 2,147,483,647 asking for a meeting by the engineer, using `SkillScheduler` over the test connection. Ran all 18 `vigil.consult` topics, repeating item and offer for each of the 16 item identifiers. Of 48 envelopes, the largest was 1,819 bytes. Active street advice measured 1,557 bytes. Active exchange sizes are checked separately above.

## 2026-12-13 · Staggering new errands in a crowd

Compare `226c9d7` with two intervals between pairs in [a stationary opening](../../runtime/tests/test_vigil_crowd.py). Six or eight seats, seven observation intervals from 100 to 400 ms, ordinary speech echoed after two ticks, five seconds of opportunity. In each condition 14 starts have no prompt, 14 ask one person by name and 14 ask the room. Only follow ordinary speech here, to isolate the timing of new offers from private accepts and movement. The first attempt used floor division on the number of samples and missed the four last opportunities at 4.8 s for the two coarsest clocks. Use every tick strictly before 5 s. Repeat for all three versions.

| Delay between pairs | Gaps below 600 ms among the 105 adjacent proposals | Offers before 1.5 s without a prompt | Answers to the 28 prompts | Last proposal |
| --- | ---: | ---: | ---: | ---: |
| No stagger | 71 | 49 | 28 | 4.16 s |
| 720 ms | 2 | 28 | 28 | 4.48 s |
| 860 ms | 0 | 28 | 28 | 4.80 s |

All three produced 147 proposals. Latest response 640 ms for each. Choose 860 ms when at least four other people are in speaking range. Keep existing timing in smaller groups. Recheck the peer, allow a new approach to lapse if they walk away, and never reserve movement for the spacing. Only ordinary speech and calls affect the brief additional delay. This can cost an introduction if the group disperses. To reproduce, import `openings`, `LINES` and `STRIDES` from the test with `runtime/tests` on the search path. Place `runtime/actor_vigil` from `226c9d7` ahead of this checkout for the first row. For the middle row change only the spacing term in `neighbours.engaged` in a private copy. The test verifies the final row. A separate [eight-client check](../../scripts/vigil_crowd_check.py) measures movement, delivery and hearing in actual play and is still pending.

The offline suite matched 123 studies by SHA-256 before this timing change. These compare replayable data and do not start new matches.

## 2026-12-13 · Home package and independent checks on the released counters

Built `0e78915` (version `0.8.0+vigil.11`) into an 841,698-byte wheel, SHA-256 `737c486fefb24c056287b7af4a1434d3cca1902778a9de49721fa472cd45629d`. The base installation passed 4,579 tests with 13 optional skips. The same bytes with the research dependencies passed 4,595 without skips. The clean installation loaded 18 brains, 51 skills, 40 event rules and two game profiles. Both Rill courses ran. Installed those bytes in `build/vigil-env`, checked dependency resolution, the game profile and the home launcher. The source suite before the version increment passed 6,159 tests plus 120 subtests. These checks do not attest to the 37 scripted encounters with Unity.

Added an [offline reader](../../scripts/vigil_home_results.py) to the inventory check. It rejects extra fields even inside a trip, a private string in a measurement, booleans used as counters, mismatched effects and invalid totals after a fresh manifest has been generated. It can check consistency of the public record. Only the local scorer can re-read each observer's delivery and the underlying player logs. All 37 projections exercised by fixtures. The five targeted test files passed 235 tests.

## 2026-12-13 · Eight listeners, fixed comparison before the native openings

Use [the same collector](../../scripts/vigil_crowd_check.py) for `226c9d7` and `0a56fe2`. Verified the hashes of all thirteen listed modules in the two local installations. Only `actor_vigil.initiative` and `actor_vigil.neighbours` differ. Same executable, game assembly, seven profile hashes, seat count, seed 2632, five seconds and prompts. The [public checker](../../scripts/vigil_home_results.py) requires this pairing. The crowd, inventory and overview tests passed 104 cases.

One start per prompt and policy. Count consecutive proposals separated by less than 600 ms across senders, independently of how many listeners heard them. Also count close events in the visitor's own hearing, the number of listeners who heard any close events, first answer delay and how many agents left the starting spot by at least 48 px. Fewer close proposals would be promising only if people still answer and keep moving. A five-second pilot cannot establish a general improvement to conversation or how natural it sounds to a person.

## 2026-12-13 · Two sides of a conversation and a comparison at home

[Separate listeners](../../scripts/tests/test_vigil_split_hearing.py) on a clear line can answer the same visitor independently. With delivery after 200 or 400 ms, four or eight participants and three prompts, all 12 compact groups produced one answer while all 12 separated groups produced two. Addressing one participant by name or client selection still reached just the intended respondent. This is a controlled input to the real policy, with positions fixed and no Unity transport. The 18 test cases include range boundaries, independent budgets and changes of voice.

The [private report viewer](../vigil-debrief/index.html) now compares listeners without merging their observations. Four topics cover personal replies, requests and physical outcomes, rune reports, and night stops. Selecting a seat opens its evidence. Offline Chrome passed at widths of 320, 390, 840 and 1,280 pixels using fictional reports, a scripted earlier rehearsal, eight observers, older fields, partial measurements and 12 invalid inputs. Checked that unknown fields do not render, a missing interval stays distinct from zero, and clearing a file removes the comparison as well. The viewer requires no extra in-game telemetry.

## 2026-12-13 · How to test whether a conversation feels natural

The [optional paired comparison](impressions.md) holds the starting draw and three neighbours fixed. A seed determines which order the first anonymous slot receives. Adjacent slots alternate the order. The second arm enables both follow-up questions and pacing at a minute-long council. It is not an ablation of a single delay. One explicit `play` runs one muted home watch. Ratings are recorded separately before counts are shown. Report within-person preferences on each ordinal question, ties, abstentions and realized order.

Two local preparation checks with the installed `+vigil.11` package verified the same build, six distinct profiles between the two conditions, opposite order and no window. The 31 tests use a stand-in for the human launcher, including a changed build or ballot, no opportunity, early close and withheld counts. Across five related test files 277 passed. No human rating has been collected. The earlier unscripted game preceded these controls.

## 2026-12-14 · A promise could lose a race with the next errand

Source `33a5dd0` passed 6,259 tests and 120 subtests. The first installed `+vigil.11` exercise nevertheless failed. The donor promised a spare after 420 ms and no transfer was confirmed within the following four seconds. Stopped on this first case. Kept that run separate. In two instrumented repetitions one donation succeeded and one failed. In the failure the voice started at 23.311 s, the monitor finished at 23.354 s, a field order started at 23.363 s and speech succeeded at 23.412 s. The donor's own matching receipt was visible at 23.517 s. By 23.953 s the offer was no longer available. Neither inventory changed. A later deadline in the checker would not help.

Reproduced the race with the same observation read by both planners. The ordinary movement agenda contained an order even after choosing to volunteer. Reserve the movement slot for up to one second from the first eligible offer, including any speech cooldown before the echo. Keep speech available for that specific promise. Only an echoed, currently feasible gift may interrupt an older journey. Use the distinct transaction ticket so a flickering action mask cannot interrupt twice. The acknowledgement, custody and last-item checks in the runner are unchanged. The 125 targeted sharing tests pass after the fix. Preserve the earlier eight-seat experiment independently at its two planned source revisions.

## 2026-12-14 · Installed retest with bounded movement hold

Three diagnostic runs reached the donation, each with one item in the intended recipient's bag and one left with the donor. A fourth lost a guest during roster confirmation before the request. Its logs were kept separately and it provided no exchange measurement. On the final source, two additional uninstrumented rooms verified the spare and last-item decisions with all eight clients. Nothing was left on the floor. These checks do not enter the installed cohort.

Version `0.8.0+vigil.12` from `08c18a1`, 842,071 bytes, SHA-256 `d5e34739d42bda92ece729fc5f3eca0270360bf3b31a1b4fcc867830ab749f0f`. Same wheel in both installations. Base suite 4,583 passes with 13 optional skips. Research extras 4,599 passes with zero skips. Installed those bytes in `build/vigil-env`, confirmed dependencies and Vigil availability. Restarted the entire home verification under a new root. Checkpoints for both inventory cases and both active discussion cases passed. Continue with the negative controls, personal memories and physical encounters before counting the cohort.

## 2026-12-14 · Looking for a listener

[All 80 watches](tactics.md#looking-for-a-listener-after-three-runes) at `67aa79e` completed. No errors in 320 client logs or 80 authorities. The paired delivery contrast for permitting travel was +0.09375, adjusted p = 0.75. No confirmed late delivery, eight completed trips, no shift to the named player at any of 38 receipts and no such ballot from the addressee. Keep the standard policy. Published both horizons and the [later observations](results/vigil-later-visits/report.json). Across 21 comparisons there are now 1,340 watches. Started the first shard of the last comparison with the locked assignment from `20eeb0f`.

The first `+vigil.12` home cohort passed 17 cases, then stopped on `quick`. All three had received the initial greeting. The caller observed no qualifying reply during the following eight seconds. Kept the private directory intact. This happened during concurrent scoring. The logs cannot establish why. Three separate instrumented attempts heard a greeting after 0.62, 0.68 and 0.57 s and completed the invitation and walk. Repeating the complete installed series in a new directory with the same package, checks, order and deadlines. The initial timeout remains a failed attempt regardless of the outcome.

## 2026-12-14 · When a false report points back to its author

After collection, added a [single-receipt removal](tactics.md#can-a-whisper-make-its-author-more-suspicious) to distinguish a change of probability from a named suspect and an actual ballot. All 38 allegations raised the subject's risk. In 26 cases the speaker repeated the report at the council, so the ballot-time error was the same with or without the whisper. In 12 cases the model identified the speaker only with the whisper present. All 12 were from three starting layouts. No simulation of an alternate vote. Private regrade and public replay agree. Passed 83 tests of replay and time boundaries, 50 archive tests and the extra check changing either parent. The registry covers 264 archives with two unresolved early module hashes.

## 2026-12-14 · Observation delays before the first answer

The eight-second timeout was before the follow-up. The native client log contains no timeline of decisions for that attempt. Do not ascribe it to a specific system pause. In a [separate stationary probe](../../scripts/vigil_greeting_check.py) a gap exceeding six seconds correctly made the prompt stale. Shorter pauses exposed another problem. At 1.2 s several eligible neighbours could wake on the same tick. With `6fe3431`, 254 of the 372 schedules produced one greeting, 118 produced several and none were silent.

Compared restarting the delay at first observation with letting a missed turn expire. Restarting together worked when all returned together, but a tardy first neighbour could then speak with the second. A fixed rotation also needs time to hear the preceding line. In a separate copy, allow 400 ms for delivery and let the last speaker use the remainder of the original six seconds. Try it only for group conversation. Direct messages and volunteering for errands follow their existing rules. The probe then had one reply on every schedule. This geometry has full mutual hearing. Overlapping groups that cannot hear each other are a different case.

For the [native check](../../scripts/vigil_delayed_greeting.py), let three controllers start when all four clients have received the greeting and its age is at least 1.2 or 1.8 seconds. Record the measured age and normal movement at the square. Allow any number of answers. Record both the players' own echoes and what the visitor actually heard. Repeat with only the timing module changed. Keep these four short scenes separate from ordinary play and the eight-player check.

## 2026-12-14 · Independent run of the original 37 encounters

Kept the first timeout. In a new directory (`practice12b`), the same installed `+vigil.12` wheel passed 37/37 including the fast invitation. Its reply took 0.71 s. No native errors among 148 guest logs and 37 authorities. The two guest rehearsals each had three questions, four agent lines distributed 1/2/1 and two resident lines. First relevant replies arrived at 1.27/1.80/1.72 s and 1.30/1.87/1.73 s. These were scripted questions in separate rooms. No estimate of the number of messages in the earlier human game is possible. Local score SHA-256 `9af2026f666d8be2ae39b0fe4a6cad5946334bdcb55cbbeb7fd97ccd3f7ddda5`. Keep the archive for the final installed policy distinct.

A dawn simulation exposed an interaction with unsolicited invitations outside the original stationary check. One invitation consumed the remaining turn on a greeting first observed after 5.4 s. Blocking all introductions until an answer arrived also blocked someone who had already lost contact with the questioner. The existing test of stale advice caught this. Discarded that implementation. Extracted the original predicate at both call sites in `7c410be`. Both now check an actual, addressable opportunity before deferring another conversation. The 459 targeted tests passed. Use that extraction as the common starting point for both timing comparisons.

The extracted control produced byte-identical configuration and results to `6fe3431` in all 372 greeting schedules. The revised turn check applies only to unaddressed public small talk, using the age of the receipt and a local estimate of who could respond. No global listener list, extra movement hold or change to the speaking budget. With the revised gate 647 tests passed, including fresh and delayed starts, immediate invitations, private advice, directed calls, quiet offers, recovery and timeouts.

## 2026-12-14 · A missed turn expires

Registered [two stationary speech runs](listening.md#что-происходит-после-пропущенного-хода). In 372 schedules per version, simultaneous or repeated offers to greet dropped from 118 groups to zero. No unanswered prompts in the tested range. The last simulated start is at six seconds. An older message expires. Tested dawn interruptions, directed and whispered calls, the greeting and two open questions separately. Seven negative archive checks passed. Published hashes differ only for the timing module. Started verification of the `+vigil.13` distribution at `8d56544`.

## 2026-12-14 · Slow observations exposed two separate test conditions

The first `+vigil.13` wheel check stopped at 4,580 passes, 13 optional skips and three failures. The verifier kept no wheel and the home environment stayed on `+vigil.12`. Two failures reproduced at a 320 ms observation interval. The 230 ms reply opportunity could fall between adjacent observations, pushing the first reply to 4.8 s. Preserved the [narrow window](results/vigil-greetings-narrow/report.json) separately. At `51f7a19` the turn is 810 ms, including 410 ms to answer. Only group small talk uses it. Round a received float age to microseconds before selecting the turn. All 372 schedules still yielded one reply. The earlier dawn test now spans [62 additional combinations](listening.md#почему-понадобилась-ещё-одна-проверка) of observation interval and table size.

The third failure did not reproduce in isolation. With a controlled snapshot time the same memory check passed at 0.994 s and reproduced a monitor decision at 1.002 s. The failing harness had run six plugin discoveries on a single aging observation. Its report did not record the age at failure. At `9aa0019` compare all six evidence sources at 200 ms, 999 ms and one second. The last must refuse to act, even with a valid earlier sighting. The runtime observation deadline is unchanged. The 137 targeted cases passed. Started a fresh wheel verification with a separate output.

## 2026-12-14 · Installed the longer reply window

Rebuilt the distribution from `51f7a19` after the failed attempt. The 842,572-byte `0.8.0+vigil.13` wheel has [one recorded checksum](reproduce.md#установка-из-wheel) for both checks. The base install passed 4,585 tests with 13 optional skips. The same wheel passed 4,601 with the research dependencies, zero skips. Each run also installed a separate Rill package, executed two courses, counted ten commands and twelve frames, and verified cleanup. No provider credentials used. `pip check` passed in the home environment. The doctor found Vigil and Agents Arena. The signed local Vigil application passed a deep, strict check.

Replayed `vigil-turns`, `vigil-turns-timing`, `vigil-greetings` and `vigil-whispers-visits`. All four reproduced the deterministic files. Timings are measured anew. The native validation of the new home policy uses its own 37-case plan and output directory. Keep the earlier installation checks and the full watches at their original revisions.

The broader run of `runtime/tests`, `scripts/tests`, `deploy/ford` and `classifiers/minilm/tests` passed 6,378 tests and 120 subtests in 311.40 s with the optional environments enabled. It overlaps the package checks. This run preceded publication of the last comparative and home-game results.

## 2026-12-14 · All planned identical controls

Closed the [repeat comparison](reproduce.md#повтор-с-теми-же-настройками) on all 13 plans with an identical second control. The last plan for the morning policy has three different assignments and no repeat. Among 186 paired starts already counted in the panels, 34 changed winner only, four changed the correct civilian-agent vote count only, eight changed both and 140 changed neither. Omitting the mixed audio start 931 leaves 41 winner changes in 185 pairs. The labels do not encode run order. The second control provides an estimate of variation under the same policy. On starts 2707 and 2708 the village won all four watches. Each reference had three correct agent ballots and each repeat had one.

## 2026-12-14 · A promise to ring is different from ringing

The `+vigil.13` home run at `51f7a19` reached 27 verified encounters. In the next one the visitor heard an acceptance of “Можете созвать сход?” and a council began. The volunteer's own discussion view lacked `called_by_self`. The check failed. Preserved the folder without a receipt. All four guest logs and the host passed the native error scan. They do not identify the caller. Continue the nine independent cases and leave this cohort incomplete. Do not replace its bell outcome or infer an action from an echo.

In a separate setup with the three home profiles, ordinary speech and whispers, put all three within ringing range at the same clock, with the same audible invitation and directed acceptance. Both bystanders could ring immediately. Directed pairs already let a cooperating neighbour allow time for the volunteer. A public invitation was tracked only by the volunteer. This reproduces a possible race. It cannot identify the sequence in the failed native room.

For a new installation, test a brief grace interval on a witnessed group exchange. The observer needs the offer and a timely directed reply on the same channel. No alliance, job, delay of approach or restraint on a volunteer's own promise. Recheck personal evidence, trust and the backup deadline. Preserve the caller check. Use a new directory, with the bell first and all 37 cases on the same installation. Retain the failed attempt for comparison. The ongoing morning series, delayed greetings and crowded starts use their earlier frozen revisions.

## 2026-12-14 · Late starts in four native rooms

The [four-room pilot](listening.md#сколько-приветствий-услышал-игрок-после-паузы) at `7c410be` and `51f7a19` used the same three strategies and the same installed Runtime. After 1.2 s two greetings became one. After 1.8 s three became one and the first response came 99 ms later. The visitor heard every confirmed answer. All sixteen guests and four authorities passed the native scan. The two versions have the same plan digest. Registry and history passed with 269 archives and two legacy exceptions. One run in each cell cannot estimate an ordinary player's chance of hearing a duplicate.

## 2026-12-14 · A brief first chance at the bell

All nine remaining `+vigil.13` encounters passed in their original directory. The incomplete cohort stays at 36/37. In its two scripted councils each visitor gave three prompts and received three recognisable responses in 1.27–1.98 s. Agents had 1/2/1 and 1/2/2 lines. Two additional resident lines per watch. The human playtest predates these counters.

Six of the first nine [controlled checks](../../runtime/tests/test_vigil_bell_turn.py) failed before `ad21107`. After the change 506 tests passed, including all twelve bell cases. Bystanders who heard the complete exchange on the same channel can [defer ringing](../vigil-agents.md#кто-созвал-сход) for the existing grace period. Roles, jobs, alliances and the server rule are unchanged. A person with low trust can still ring. Of the historical local logs, none identifies the alternate caller.

While the remaining checks were running, built `0.8.0+vigil.14` in an isolated source copy. Compared 550 paths against the checkout including both test files and packaging scripts. No differences. [The same bytes](reproduce.md#установка-из-wheel) passed the base and full dependency checks, including Rill. Installed `f76cdda` into the home environment. `pip check` passed. Started the separate 37-case cohort. In the first room the volunteer accepted after 0.58 s and received the server's own-call confirmation. One success cannot exclude future races. Both guest and original volunteer conditions remain mandatory.

## 2026-12-14 · The last 48 policy comparisons

The [shared readiness transfer](../../experiments/vigil-morning/README.md#shared-readiness-in-48-new-watches) at `20eeb0f` completed 16 starts and three assignments on the minute client. All 192 guest and 48 authority logs passed. There were 12 purchase decisions among 25 eligible choices in the selective arm. Readiness improved over orders by 2.50 s, higher on 14/16 starts, Holm p = .00836. It improved over universal buying by 0.50 s with a 95% interval from −1.49 to +2.79, higher on only 7/16. The 12.37 s gain at 2939 exceeded the sum of gains and losses against buying. Start 2927 had a different number of actual choices and remains in both contrasts. Controlled civilian survival was 22/48 compared with 33 for orders and 26 for buying. Keep the agenda unchanged.

Registered all 22 panels with 1,388 original comparisons, including the repeated controls. The last comparison used no live tokens. Scored contributions, ballot-time estimates, later sightings and personal evidence separately. No room from the installation checks, the scripted home runs or the delayed greeting pilot enters that total. The register at this point contains 275 archives. Two early development files still lack matching Git sources.

## 2026-12-14 · Final recipient audit

The [remaining six series](care.md#treatment-targets-in-the-remaining-408-watches) contributed 408 watches. The private check and public replay agree on 849 interventions, with 337 completed on guests, 323 on residents and four on an unidentified appearance. Of 2,055 completed treatments in both groups, 32 still have an unidentified target. No identity recovered from an appearance. The archived inputs passed history verification.

## 2026-12-14 · Home acceptance on the corrected wheel

The [37-case plan](acceptance.md#что-показали-37-сцен-с-игроком) completed at `f76cdda` on one `0.8.0+vigil.14` installation. Regraded every encounter and its logs from disk. All 37 hosts and 148 guest processes passed. A new council receipt identified the actual volunteer. The scripted guest's three general prompts drew recognisable replies on both starts. Each guest had three lines, the agents 1/2/1 and ordinary residents two. The first matching answers came 1.21–1.86 s after the prompts. No count was reconstructed for the earlier human game.

Observed all three rune cases, including the journey to an invitation, a move past the herbalist's door, flight from the door and a separate patrol assembly. In the three pursuits, movement over five pixels began within 0.242 s. In the two encounters at the door no stop there was recorded. The tests cover about twelve seconds each. The two-turn greeting worked with both a short and a longer typing pause. A whispered request for a spare produced a verified handoff with two bandages and a refusal with one. All checks on earlier failed attempts remain separate.

All 131 offline studies matched the specified deterministic files. The private audit matched 5,552 guest records across 1,388 watches and 282 starting blocks. The results viewer passed 22 comparisons at each of 320, 375, 768 and 1,280 pixels.

## 2026-12-14 · Four eight-seat openings

[Paired opening observations](listening.md#восемь-участников-на-площади) now include the original five-second window for one public and one named question per policy. The first two attempts with `226c9d7` each ended with an early controller stop, one in the second room and one in the first. They retain private logs and no manifest. Another diagnostic got `WatchChanged` at the owner's start. Both questions also ran separately with all seven controllers cleanly cancelled. No proof that the owner rejection caused the earlier stops. The diagnostic observations remain outside the comparison.

At `ceab5e5` the collector requires one newer view of the same full lobby after selecting trades, before the visitor speaks. A stop still fails the study and now reports only a fixed set of aggregate lifecycle codes. After 83 checks passed, we ran both eight-seat designs again from scratch, one room at a time. The first question went from four short gaps to zero in the visitor's own timeline. The named question had two short gaps in both conditions. The visitor heard one direct answer in every room. No universal speed or legibility claim. An independent scan passed all 32 guest and four authority logs. The browser check of the home debrief also passed at four widths with 12 invalid inputs, incomplete speech and observer mode.

The first history check correctly objected to a new `__main__` on the old policy revision. The two pilots record the identical measurement entry revision separately. The verifier still checks every other source against the original policy with no new exceptions. The register now contains 279 archives and 784 published files with two legacy development gaps.

## 2026-12-14 · Local verification before sharing the branch

The [coverage check](reproduce.md) with `--require-complete` returned zero. All 22 registered comparisons have records for all 1,388 watches in 282 groups of starts. The [installed client](acceptance.md) checks cover 38 earlier rooms and 164 guest seats. The separate [home trials](acceptance.md#что-показали-37-сцен-с-игроком) cover 37 rooms and 148 guest seats on `+vigil.14`. A script took the human seat for those trials. Keep the cohorts separate when evaluating changes. The [eight-seat comparison](listening.md#восемь-участников-на-площади) is a pilot and contributes to none of these totals.

| Check | Local result |
| --- | --- |
| Python checkout with optional dependencies, Runtime, scripts, Ford deployment tools and MiniLM | 6,398 tests and 120 subtests passed in 286.09 s |
| [Installed wheel](reproduce.md#установка-из-wheel) with full dependencies | 4,613 passed, no skips |
| .NET Release | 409 SDK and 42 Control Plane tests passed |
| Generated protocol | 66 files matched |
| `scripts/vigil_results.py --check` | 293,817 bytes of paired scores matched |
| `scripts/verify_research.py --history` | 279 archives, 784 files, 3,365 module matches and 32 runner trees |

These suites overlap. The two older `local-cpu` and `local-mps` development records still lack the exact intermediate source for `actor_research.live`. They remain outside the registered comparisons. The local macOS 0.14.0 app passed strict signature verification. This check covers neither Apple notarization nor Windows execution. No public server was changed.

For another play session start with the [first watch](../vigil-agents.md#что-попробовать-в-первой-партии). The remaining questions concern [players' own impressions](impressions.md) and closely spaced messages heard after a named question. Keep private logs on the host. The first human watch predates the new counters and cannot supply a baseline for individual line counts.

## 2026-12-14 · Refit the witness model across platforms

The [first Linux run](https://github.com/fpetrov/Actor/actions/runs/49185574322) for `5854144` passed MiniLM and provider policy. The main Python job stopped at the witness profile export with one failure, 6,341 passes, 16 skips and 120 passed subtests. The same export passed locally on arm64 macOS. Training used 260 anonymous ballots and 320 gradient steps. Replacing the system exponential with `float(Decimal.from_float(x).exp())` at precision 60 changed 13 coefficients, at most two binary64 steps. Moving each nontrivial exponential one step below or above that reference raised the worst discrepancies to four and three steps. All three exports reproduced the original profile bytes.

[The refit check](witnesses.md#как-сравнивать-веса-на-разных-платформах) allows at most eight binary64 steps per nonzero coefficient. Zero, sign, type, model set, column order, manifests, reports and decision thresholds retain separate strict checks. Replay keeps the computed values and identifies a numerical match separately from the SHA-256 count. Gameplay keeps the verified archived values. The general artifact comparison remains exact. The 45 focused checks passed, including a rejection at nine steps. The local four-study replay matched all 13 selected files by SHA-256. The workflow now runs these same four studies on Linux.
