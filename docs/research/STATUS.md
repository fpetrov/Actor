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
* In `match --seats 4` the four independent `vigil-pilot` controllers saw the same monster victory after 165.972 s. They made 103 decisions including 77 monitor calls. The per-Skill reports contained 12 event preemptions and one destination change. This measures one unseeded room. Calls to monitor do not directly measure idle time. The next experiment needs a wall-time breakdown and matched policies.
* The focused guest, episode and launcher run passed 88 tests. The later negative rescue cases verify a missing bandage and a person replaced during treatment. Build the wheel locally with `python -m pip wheel --no-deps --no-build-isolation --no-index ./runtime -w build/wheels` after installing the pinned build dependencies. Source-tree egg metadata from an earlier wheel can mask new entry points when working inside `runtime/`. Build from the repository root and verify installed plugins outside the source tree.

In a second room, `--scenario actorctl --seats 3` launched the third independent player via `actorctl join --game vigil`. All three observed a monster win after 171.15 s. The CLI ownership record confirmed completion and cleanup of both child processes. The first report included that participant's 18 decisions but omitted its per-Skill breakdown. Replaying the aggregation with the retained local `cognitive` report gives 3 terminal results and 70 calls including 56 monitor, 3 runes, 3 interact, 2 craft, 2 navigate, 2 field orders, 1 market and 1 rescue. Six were preempted and two hit the observation deadline. No match conclusions can be drawn from two unpaired watches. A common aggregator now handles in-process and CLI participants.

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

[The exploratory round](results/vigil-runes/discovery.json) finished four watches and confirmed 83 of 96 operations. It exposed long periods on lookout and four observation timeouts. Keep its training data out of subsequent policy comparisons. In isolated reproductions, the guest offered interaction as it crossed the outer edge of the altar. A bridge acknowledgement there did not reliably lead to an increased rune count. The final failed attempts were at rounded guest distances 28, 30, 28 and 29. The server position was not measured and these distances alone do not establish the exact mechanism.

`python scripts/vigil_runes.py --player "$PLAYER" --seeds 410 411 412 413 414 415 416 417 --output build/runes` runs one assigned traveller and three still guests in each four-seat room. [Initially](results/vigil-runes/before.json) zero of the first four finished. Require a stop within 21, a newer eligible view within 24, and an observed increase after one interaction. [Now](results/vigil-runes/after.json) four of four repeats and four of four additional seeds reached three runes. All 24 attempts were at rounded distances 18–21. The skill tests pass 42 cases, including a rebound after stop and acknowledgement before readback. Training is restarting on these eight seeds, with separate evaluation seeds and unchanged gameplay rules.

## 2026-12-12 · Model roles and evidence

`a57a9d5` adds bounded language choices, recorded labels and validation-based criticism. [Results and replay](language.md). Eight completed SDK requests consumed 43,740 total tokens. The requested Astra 6.3 and Sol 6.2 were absent from this account's list. Terra 6.1, Sol 6.1 and Astra 6 all reached the ceiling on the brief diagnostic set at low and high effort using evidence prompts. Qwen3-0.6B on CPU was sensitive to answer order. The planner's option policy earned .286, validation-based selection .500 (all ties), and eight correct labels on the option learner .380. A fresh offline run reproduced the exact 3,456 match rows, SHA-256 `4ff87f9eec8805195b81843208c0458333bf32a68bf1c4eee9274b168d8b6561`. The committed archive retains only the scored choices, metadata, results and hashes. Platform and language tests pass 28 cases. Next test dependence and misleading reports, and compare to actual gameplay.

## 2026-12-12 · Order bias and private beliefs

`23cee1b` tests every local choice in every position. The semantic choice survived cyclic input changes on both 32-item splits. Diagnostic accuracy dropped, the sign of the effect on demonstration-based play reversed and evaluation cost roughly 2.7 times the tokens. Keep cyclic scoring optional. All three archived language experiments replayed without providers.

[Private testimony](testimony.md) compares six observers on 768 matched seeds per condition and two additional distribution shifts on a new set of 768 seeds. A flexible prior reduced the damage from a mostly truthful hidden player, with residual error versus pooled fidelity. Explicit relays and independent witnesses have different semantics. Two runs of the first three conditions produced identical scene and report digests. Fourteen tests include exact enumeration, order independence, contradictions, numerical extremes and separation of examiner labels from private inference. Validate in live Vigil with information that each player actually receives. No synthetic accuracy implies real gameplay performance.

## 2026-12-12 · Spatial delivery

`d7a5d75` compares four geometry rules on 4,096 pairs, includes 512 crowded bursts and fixes a flaky interest-radius fixture. `27aaa22` supplies the original layered Aseprite master and repeatable export. [Mechanics and measurements](spatial.md). The room protocol changes to 4. Keep old client experiments on a frozen source snapshot with their original descriptors. A long-running v3 hybrid arm stopped before its last seed when the regenerated descriptor no longer matched the loaded class. Its partial output is excluded and all four seeds are rerunning on the sources from `8df0465`. The eight-client v4 smoke check delivered 64 copies, isolated a personal exchange and excluded the participant who walked away. Local tests passed 127 Python cases including 27 new receipt, authority and knowledge checks. Next verify live councils and UI, then compare social policies.

## 2026-12-12 · Held-out tactics

[All five arms](tactics.md) verified. The frozen hybrid rerun succeeded. All 20 held-out watches ended for the marked side. Field care improved controlled civilian survival to 11/12 from 8/12 and confirmed operations to 126 from 76. It also produced 34 interrupted jobs and just one rescue. Do not promote on aggregate activity alone. `3c82fcc` adds private v4 delivery. The complete additional four-seat loopback council checks retained four votes in each of the combined and silent-meeting arms. Four attempts at speech were rejected in the latter.

## 2026-12-12 · Readable speech

[Actual client frames and Play Mode timings](spatial.md#reading-and-composing). Four distinct personal histories across four guests at two desktop sizes. Added input isolation, a fallback journal for late lines, mobile composition and market priority. A wound could have widened a pending whisper to a call. The fixed build discards the draft and passes 147 Play Mode checks. Next compare autonomous exchanges and practical changes to work, warnings, aid and ballots.

## 2026-12-12 · Speech during work

`5e0b462` and `5242453` together passed all 504 checks in eight Play Mode suites. The cold imports sometimes printed UnityEditor.Search index exceptions at startup, before game execution. The first guild test raced the prior pocket transition. The second ran through the source-settle assertion and measured an intermediate focus of 1.05 between 1 and 3 in a separate repeat.

The extra four Keeper watches with bell enabled (seeds 630–633) had 145/182 confirmed operations, 31 interrupts, 12/12 controlled civilian survivors and four losses. No confirmed rescues. Some approaches were interrupted by shelter and did not resume. Track interrupted movement and access to the last known location in further experiments. `e39b2e6` lets a trusted host explicitly partition command ownership. Extension 1.2.0 separates speech from steering and ordinary actions. The four-client seed 626 trial delivered a message during a single 305 px trip with 14 route commands and rejected a second directed message out of range. All 66 generated artifacts passed freshness checks.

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
