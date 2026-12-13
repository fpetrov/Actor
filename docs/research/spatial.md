# Who can hear whom in Vigil

[Four ways to communicate across 108 games](channels.md) · [Verified game scores](results/vigil-channels/report.json) · [Private replay diagnostics](results/vigil-channel-beliefs/report.json)

The [current rules](vigil.md) already make movement, sight, the bell and ballots consequential. Speech must preserve a choice between finding a witness, talking quietly where the group cannot follow and asking the village for help at the cost of revealing something. A room-wide transcript would erase that choice. There is no microphone, speech synthesis or audio capture.

## Design evidence

[Project Winter](https://projectwinter.co/about.html) combines proximity with private radios. [Goose Goose Duck](https://store.steampowered.com/app/1568590/Goose_Goose_Duck/) also uses proximity, and [BetterCrewLink](https://matadogames.itch.io/bettercrewlink) exposes wall blocking. For Vigil there are already scarce supplies, short watches and multiple places to rendezvous. Buying a radio or managing another inventory slot would confound the first comparison. Use an addressed, face-to-face aside. Keep whispers interceptable by a third person nearby. The bell remains the way to convene everyone.

[IC3Net](https://arxiv.org/abs/1812.09755) motivates a decision to speak or withhold. [TarMAC](https://proceedings.mlr.press/v97/das19a.html) separates addressing from payload. Here the game adjudicates which listeners can actually receive the message. A learned preference for a target grants no delivery rights. A [study of deception in Among Us](https://arxiv.org/abs/2603.26635) finds equivocation as well as overt lies. Silence, a false report and a selective disclosure need separate measures. [Auditing belief-conditioned Werewolf agents](https://arxiv.org/abs/2607.10814) motivates a private belief trace and checking whether a change in judgment actually changed an action. See [the broader review](literature.md) for MTGBench, Mafia, Avalon, graph inference and accusation effects, and [the controlled testimony tests](testimony.md) for unreliable sources. Published scores from those settings are not Vigil baselines.

## Acoustic model

The unit is a ground-plane map pixel. Use the authoritative feet positions at acceptance, independent of sprite orientation, projected screen distance and the camera. A rectangular wall rejects any segment touching it, including a tangent or a sub-pixel wall. Endpoints outside the map fail closed. Whisper and aside have one straight segment only. Talk and call can spend distance to reach one or two exterior corners, charging 14 pixels for every turn. The maximum geometric distance can never exceed the nominal radius. These radii and losses are explicit design parameters, without a claim to physical calibration.

| Mode | Budget | Who may receive within the budget |
|---|---:|---|
| Talk | 144 | Local listeners, including around a short corner |
| Whisper | 48 | All listeners with a clear line, including bystanders |
| Call | 256 | Wider warning with up to two bends |
| Aside | 26 | One selected nearby participant on a clear line |
| Council | — | Participants of the current discussion |

[Steam Audio](https://valvesoftware.github.io/steam-audio/doc/capi/guide.html) distinguishes direct sound and pathing. [Triton](https://www.microsoft.com/en-us/research/project/project-triton/) illustrates why occlusion and diffraction matter. The game needs a deterministic yes/no answer on a headless server. A static visibility graph is enough for the actual outdoor map. Full wave simulation and an audio plugin would be hard to justify for text. A longer route through three bends may therefore be silent. Buildings currently have no traversable interiors. Four continuous walls seal a test courtyard. Adding a working door will require invalidating the graph on a door change.

[Source](../../Agents%20Arena/Assets/FordFlat/VigilAcoustics.cs) reads the same footprints, flips and y offset as the village generator. Twenty-two solid structures yield 88 exterior nodes. The belfry, shrine and fences cost 10 per crossed segment. A woodpile, boulder, cart or well costs 6. The witch's stall costs 12. Water, bridge gaps and small props do not seal air. Precompute edges once, cache one speaker's two-hop costs and check only on send. No client positions, expensive per-frame pathfinding or omniscient history are required.

## Map comparison

Run `python3 scripts/verify-vigil.py --suites online` with a fresh output path. Search the Unity log for `VIGIL_SOUND`. The [Play Mode fixture](../../Agents%20Arena/Assets/FordFlat/VigilAcousticVerification.cs) uses seed 601253 and 4,096 walkable pairs with independent offsets in ±280 px. For this comparison alone every possible altar is solid during point selection and movement checks. This removes the variation caused by the randomly drawn altars. LOS excludes only solid buildings. Walking uses the existing `OpenSegment` test with the same range gate. Around counts heard pairs without a clear straight line.

| Mode | Radius only | LOS | Walking | Chosen | Around | p95 µs | p99 µs |
|---|---:|---:|---:|---:|---:|---:|---:|
| Whisper | 128 | 128 | 118 | 128 | 0 | 0.1 | 3.8 |
| Talk | 1,010 | 983 | 717 | 980 | 9 | 4.0 | 9.0 |
| Call | 2,846 | 2,614 | 1,424 | 2,716 | 137 | 20.7 | 44.8 |

No sampled pair was asymmetric or audible beyond its radius. The measured model can both lose LOS pairs to attenuation and recover others around a corner. A .03 px partition, a sealed courtyard, a single fence, one and two bends, an invalid coordinate and the inclusive distance threshold have separate assertions. These are comparisons of rules, without ground truth from player judgments. In particular the movement test rejects many crossings of water.

Unity 6000.6.4f1 Play Mode, M3 Pro, two other local room studies running. First graph construction took 4.399 ms. In 512 bursts eight speakers called across two clusters on opposite sides of a real obstruction. Of 28,672 directed queries, 23,248 passed. The entire 56-query burst took 346 / 481 / 531 µs at p50 / p95 / p99. The calibrated recorder saw no GC.Alloc events on the calling thread in the warmed acoustic loops. These stopwatch samples exclude message encoding, transport, bots and drawing. Many quick range misses fall below clock resolution. Do not treat timings as a CI limit.

## Editable art

[Voices.aseprite](../../art/ford-flat/hearth/Voices.aseprite) is a new 48 × 80 master designed at the existing Galmuri bitmap grid. The page uses walnut ink, a leather lining, a stitched rim, two pointing folds, seals and an empty retouch layer. Each 20 px row contains a 20 px frame with 6 px protected corners, two 11 × 8 pointers and a 16 px emblem. Read rows top down as a gold speech scrap, sage leaf, ember horn and mauve clasp. The bell's own birch paper and portrait art remain in use.

The [script](../../art/ford-flat/hearth/voices.lua) uses [Aseprite batch parameters](https://aseprite.org/docs/cli/#script-param), [Sprite](https://aseprite.org/api/sprite) and [Image](https://aseprite.org/api/image). The first draw was scripted in Aseprite. `draw` only creates a new file at an unused path. Use `export` after hand edits. It reopens the layered source and writes both the regular and the linear Hearth texture, preserving alpha. Keep the Unity .meta files. With Aseprite on PATH, from the root run

```sh
aseprite -b --script-param mode=export \
  --script-param src="$PWD/art/ford-flat/hearth/Voices.aseprite" \
  --script-param out="$PWD/Agents Arena/Assets/FordFlat/Resources/FordFlat/Hearth" \
  --script art/ford-flat/hearth/voices.lua
```

Reopening the master reported six layers and eight slices. A second export into an empty directory reproduced both PNGs byte for byte.

## Authority and personal observations

The room broker and Netcode worker agree on admission protocol 4. The voice opcode binds the authenticated peer, watch, strictly increasing input sequence, day, meeting phase and daylight state. The authority checks room permissions, current form and incapacity, target, distance, cooldown and the bitmap alphabet. A fresh authority uses all channels. Only an explicitly loopback-bound test operator can set `FORD_STUDY_CHANNELS` to `meeting`, `local`, `both` or `personal`. A silent meeting still runs its bell, discussion timer, sealed ballots and verdict. It cannot contribute hearsay to NPC ballots. Self-witnessed information remains usable.

An accepted outside line reaches active travellers in earshot and returns a copy to its author. A directed talk, whisper or call names a listener and leaves the bystanders eligible. An aside names one nearby target and suppresses all bystanders. A changed form cannot speak or be directly named, but can listen on the ground. An incapacitated traveller can still call. Flight, death, disconnection and spectator status do not grant remote hearing. A client may read its own old observations after walking out of range. A bystander walking in later cannot catch up. In local two-traveller play the books are separate, though people sharing a physical screen can of course see it.

Per-recipient bounded books use independent sequence numbers. New lines ride the next reliable recipient snapshot once. The legacy shared council slots carry empty strings. The guest reconstructs meeting bubbles from its own book. No address list is returned to the speaker. Age and day are attached at the source. The client gets the same first-hand cues used for NPC council testimony. Seeing an attack without identifying a change does not identify a civilian. The Actor extension is `vigil` 1.5.0, additive to the v1 protobuf field numbers. Bindings and schema hash must agree. [Agent commands and information scope](../vigil-agents.md).

The channel, guide, live, coordination and route panels use the archived 1.2.0 guest. Version 1.3.0 introduces private mirror findings. The server resolves use before issuing an owner-only sight. Neither an address nor a speech command can manufacture a finding. When the target is changing, including a departing traveller handed over to the simulation, the reflection has no name or person number. The room uses the same binary layout (protocol 4), but its voice codes grew. Rebuild both ends together before evaluating these new findings.

A clear reflection excludes a candidate in all four memory conditions. An identified mark dominates testimony. A claim about the mirror is weighted like other signed testimony. Repeating one source does not add an independent witness. A bystander can hear the claim at physical range, and an accuser can receive a private correction. The speaker's own private observation is never copied. A contrary report can lower trust even if it arrived before the owner checked. Neither a conclusion by elimination nor a report grants permission to tell others one personally saw a mark.

The Unity projection suite passed 128 checks including packet-level absence, phase and rematch boundaries, location changes after acceptance, stale and malformed input, repetition, ineligible recipients, rejoining, 8 simultaneous senders, bounded eviction and the Actor projection. The tests use two live scenes, with a simulated transport. Native loopback trials additionally run the worker, broker, separate Unity guests, separate Runtime instances and the actual Skill scheduler. From an installed environment and a fresh build, use a new private output directory for each invocation.

```sh
python scripts/vigil_room.py --player "$PLAYER" --scenario speech --channels personal \
  --seats 8 --seed 611 --output build/voices-personal
for mode in meeting local both
do
  python scripts/vigil_room.py --player "$PLAYER" --scenario speech --channels "$mode" \
    --seats 4 --seed 611 --output "build/voices-$mode"
done
```

The initial test destination depended on trade and fell inside the call radius. The fixed watermill entrance is a public destination. Across separate clients on the M3 Pro (seed 611), the full-room burst delivered all 64 copies including eight echoes to authors. The measured time to all eight owners' readbacks was 141 ms. The addressed whisper had six additional listeners. The aside had just two participants. A traveller who walked 305 px away missed the call received by the other seven. The local and combined arms each delivered 16/16, with two bystanders, zero personal copies and 3/4 warning recipients after the walk. The meeting-only arm rejected all four local commands. These samples test delivery. Inference quality and player outcomes require independent matches.

## Time to answer

Discussion lasts 60 seconds. The vote still allows 18 seconds and may end once everyone has voted and at least two seconds have elapsed. A public message sent at second 55 reached the other guest in Play Mode. A half-written line also survived the old cutoff. The council timer pauses village time, so an extra 37 seconds per meeting increases the wall-clock budget needed for a full watch.

Protocol 4 snapshots append one byte with the duration only in discussion. Updated guests read 23 seconds from old recordings without that suffix. Earlier guests can show the wrong countdown on a new server. Update server and guests together. The owner observation adds `WatchObservation.phase_duration_seconds` at field 38. Use the live duration for the opening stagger, initial questions and timing of deceptive reports. Short recordings still follow the original 23-second policy.

Existing game studies use the build recorded in each manifest. Their short meetings cannot establish how extra writing time affects a human's decisions. To reproduce the travel and shop receipts, the offline tools project handbook v3 to the recorded versions 1 and 2. This restores only the old discussion length and, for v1, omits the later clock and speech sections. Replays still check the other public rules and recorded output hashes.

## Reading and composing

The same 24-entry personal record is available during discussion and voting through **Page Up** or **Услышано**. Opening it holds the unfinished message or tentative ballot in place. Closing it consumes that input. A change of phase or author closes the page. Spectators and rooms without council speech have no tab. The countdown remains visible.

`python scripts/vigil_room.py --player "$PLAYER" --seats 4 --scenario council --channels personal --seed 665 --council-display 1280x720 --output build/council-pictures` requests four local screenshots. One graphical guest records its own early statement, a late exchange, the open journal and the ballot. The other participants run headlessly. The optional flag requires a display and a client supporting `--vigil-council-proof`. Omit `--council-display` to exercise the same conversation without a window.

In the [four-client run](figures/vigil-council.png) on build `479667a`, the first guest sent a claim about a rune, then a suspicion naming a different resident with five seconds left. The second guest's speech task decided on one denial. The first guest observed it with 4.693 seconds remaining, reopened the [personal record](figures/vigil-heard.png) and saw a separate [18-second vote](figures/vigil-vote.png). All four deliberately abstained. The second guest could confirm neither the first guest's choice nor a tally before the verdict. The two additional portraits belong to village residents. No guest or authority log reported an error.

This test exercises ordinary player commands on loopback. The accusation and the four votes were scripted. The reply was autonomous. A human typing study would be needed to judge comfort.

The [guest keyboard test](../../Agents%20Arena/Assets/FordFlat/VigilGuestLettersVerification.cs) loads two Play Mode scenes. A virtual keyboard types a map question, then drafts an accusation and visits the journal with five seconds left. The first Enter returns to writing. Only the second sends the message. After an answer from a scripted neighbour the guest selects that neighbour, checks the journal again and confirms the vote. The authority receives the actual command bytes from the guest's writer. It sends separate snapshots to the voter and the selected person. Updating the snapshot while composing or reading preserves the draft and selection. The voter alone sees the return value. This covers the UI and packet codecs without opening a socket. Touch input and connected players are tested separately.

Run `python scripts/verify-vigil.py --suites online council touch` with the configured Unity editor. Both isolated online passes produced 207 checks each, including 15 for this path.

![A four-player view of the village, a private draft and three simultaneous public voices](figures/vigil-draft.png)

[Player controls and map view](vigil.md#разговор-в-деревне). The game draws the existing bitmap alphabet into nine-slice plates from the editable atlas. The speech marks, feather, horn and lock identify the four modes even without color. The meeting retains its separate hearth layout. The name and an optional addressee stay on the first line. An unanchored line can outlive a speaker moving offscreen. A newly transformed player cannot be tracked by the tail of their last letter.

Up to four plates fit, or three below 640 logical pixels. The search penalizes crossing heads and rejects collisions between plates. An existing line stays for 3.9–7.4 seconds depending on length. Calls get priority for new slots. A second line from the same speaker queues. Entries too old to surface still have their place in the personal 24-entry journal until displaced. Losing speech permissions discards a draft. A stale addressee blocks sending until the player changes their selection.

`python scripts/vigil_voices.py --player "$PLAYER" --display 1280x720 --output build/voices-pictures` opens one window and three headless guests on loopback. The room script moves characters and sends authored lines through ordinary Skills. The optional client flag `--vigil-voice-proof` captures five actual frames, including an unsent draft and the journal. It only runs in desktop Actor mode against a loopback broker. It requires a display. The 960×540 and 1280×720 runs produced personal counts of 5, 4, 3 and 4. The figures show the 1280×720 trial. These are rendering tests, independent of the social policy.

The extended `online` Play Mode suite passed 161 checks. It enters Cyrillic through the Input System, changes audience, injures a writer, reaches a market, replaces a watch, detaches a line after transformation and queues eight speakers on 560×310, 640×360 and 967×541 boards. After warm-up 512 four-line layout passes took 42.7 / 50.2 / 52.9 µs at p50 / p95 / p99 with zero GC.Alloc events on the calling thread. This timing excludes networking, text arrival and drawing. Use `VIGIL_LABELS` in the log to compare machines.


### Eight speakers at the fire

The previous meeting HUD drew the latest words on each portrait. It assigned a high cost to collisions but still accepted the cheapest overlapping placement. Two lines by one person could also replace one another before a reader finished. Commit `4cd3a9d` adds a repeatable Play Mode probe to the online suite. It fixes eight heads on an ellipse around a protected fire, then delivers eight equal-length statements together. The short phrase has 23 letters, a sentence has 86 and the width stress case has 90 capital Cyrillic Ш characters.

| Logical view | Overlapping pairs before, short / sentence / stress | Overlapping pairs after | Last appearance starts at second, short / sentence / stress |
| --- | --- | --- | --- |
| 560 × 310, touch | 1 / 10 / 13 | 0 / 0 / 0 | 10 / 24 / 24 |
| 640 × 360 | 0 / 4 / 6 | 0 / 0 / 0 | 5 / 8 / 8 |
| 960 × 540 | 0 / 1 / 2 | 0 / 0 / 0 | 5 / 8 / 8 |

The new parchment layout uses the same bounded queue as the map and the original wax seals for identity. Only lines from the current recipient's book and the current meeting qualify. The test advances in one-second steps. All 72 statements reached the screen, none were clipped and two consecutive statements by one person kept their order. The control inserts a local line to catch leakage into the council layout. These are placement checks on fixed geometry, independent of network latency or frame rate.

The cost is waiting for space, especially on a phone. The journal receives the latest statement immediately. **Ещё** shows how many lines are waiting for a panel. Late statements can remain in the journal when voting starts. Open the journal to read them without changing the ballot.

## Cost of a crowded room

[Full Play Mode measurements](results/vigil-wire/online-metrics.json) · [Fixture](../../Agents%20Arena/Assets/FordFlat/VigilTrafficVerification.cs) · [Wire code](../../Agents%20Arena/Assets/FordFlat/VigilSpeechWire.cs)

The first Mono allocation readings were invalid. `GC.GetAllocatedBytesForCurrentThread` returned a zero delta for eight newly allocated 4 KiB arrays. The [Unity current-thread recorder](https://docs.unity.com/en-us/engine/6000.6/script-reference/unity/profiling/profilerrecorderoptions/collectonlyoncurrentthread) on the `GC.Alloc` marker measured all eight allocations, and a control with an empty interval measured zero. All timing and allocation results on this page now use the rerun with that positive control. Counts measure allocation events. They give no byte total or whole-process memory figure.

In this Unity Mono build each `BinaryWriter.Write(float)` caused one managed allocation. Writing the same IEEE-754 bits as a little-endian integer avoided all 128 temporaries in a 128-float test. A cached recipient filter also avoids creating a predicate for every state snapshot. The comparison below isolates the change of writer. Both variants have the same recipient filter. The fixture compares bytes for eight seats at each load and checks guest 1 throughout the run. It checks compatibility separately for finite, subnormal, signed-zero and non-finite float values.

| New entries per listener | Max bytes per packet | Stock writer, 8 guests p95 µs | Current writer, 8 guests p95 µs | Stock → current events per 8 | Read 1 packet p95 µs | Project 1 watch p95 µs |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 878 | 120.3 | 85.3 | 1,010 → 0 | 11.7 | 17.7 |
| 8 × 80 Cyrillic letters | 2,358 | 151.2 | 115.0 | 1,074 → 0 | 18.1 | 26.5 |
| 24 × 90 three-byte glyphs | 7,958 | 281.1 | 240.1 | 1,202 → 0 | 37.1 | 29.5 |

In `e73c9cf` both writer paths encode the same world, alternating order. After four warm-ups there are 128 uninstrumented timing samples and 128 separate allocation samples per load. Packet size changes with the random world. The last row fills every slot directly to stress the encoder. Real speaking cooldowns prevent this burst in a single tick. Even these packets fit under 32,768 bytes in the measured scene. The client's bounded personal journal retains up to 24 entries. Projecting it into the agent Watch message produced a maximum size of 7,551 bytes. The decoder still allocated 15, 33 and 65 objects per sample, and the Watch projection 24, 51 and 51 respectively. This is a remaining cost at snapshot frequency.

The fixture exercises the game's state serializer and decoder. It excludes the actual socket, packet fragmentation, gRPC, graphical drawing, managed collection stalls outside the measured intervals and model latency. The results do not imply a specific FPS on desktop or mobile. For an independent run use `python3 scripts/verify-vigil.py --suites online --output build/voice-profile` with a fresh output folder. The verifier writes `online-metrics.json` with aggregate values only and fails even on a successful exit if an exception appears in the Unity log.

## How many lines actually appear on screen?

An eight-way delivery is useful only if a human can read it. The [desktop probe](../../Agents%20Arena/Assets/FordFlat/VigilFrameProof.cs) measures spacing between real repaints and elapsed CPU-side time inside the label layout and draw call. It samples a rendered participant in a seeded loopback room with seven other clients and an authority. It leaves display settings and gameplay unchanged. It records no names, message text or physical positions. An ordinal bit masks the bubbles visible to the one receiving player, using their own delivery sequence. The script writes timing data after 46 seconds.

The [fixed exercise](../../experiments/vigil-social/frames.json) keeps all eight participants on the starting square. At second 5 each speaks a different short line. At second 21 all call with lines of 70–77 characters. Every guest must receive all 16 lines in order with each source represented once per burst. The quiet control uses the same trades, seed and screen without any utterances. A separate busy pilot checks the protocol. Four paired starts alternate quiet first, busy first, busy first, quiet first. Repeat the control when changing resolution or implementation.

Primary measures are p95 time between repaints and the fraction above 25 ms after the first three seconds. Use one value per room for the paired comparison. Keep p99, maximum gap, skipped repaints, generation-zero collections, CPU cost for labels, number of lines displayed, time to first appearance and total time on screen. A missing bubble counts as zero screen time and has no measured onset. Compare to the intended 3.9–7.4 s reading interval. A capped display can hide CPU differences. Repaints provide neither the physical presentation time on a monitor nor a direct GPU measurement.

```sh
python scripts/vigil_frames.py measure --player "$PLAYER" --pilot --output build/frames-pilot
python scripts/vigil_frames.py measure --player "$PLAYER" --display 1280x720 --output build/frames
python scripts/vigil_frames.py replay --path build/frames --output build/frames-replay
```

### Uninterrupted time on screen

The initial pilot exposed a placement defect. All sixteen receipts appeared at least once. Two long warnings lasted only 0.300 and 0.125 seconds. A second pilot showed a different failure mode. A line disappeared and came back after another speaker's turn, although its timer kept counting down. A delayed receipt could jump ahead of letters already on screen when placement reverted to arrival order on the next frame.

The pilot also exposed an analysis problem. Unity supplied the platform default `-1` for `Application.targetFrameRate`. The initial parser rejected it. `6c0fbe6` accepts this value only for that display field. The pilot stays outside the comparison.

Before repeating the four pairs with changed placement, add a [continuity check](../../scripts/vigil_readability.py). For each receipt record how many times it appeared and the length of the longest uninterrupted display. Unseen receipts count as zero. The timing trace omits the order of authors, so compare each duration with the **shortest** intended reading time within its burst. Compute it from the same clamp of `2.7 + 0.058 × UTF-16 length` as the client. Allow 50 ms of tolerance for frame boundaries. A shortfall proves underexposure under this criterion. Passing cannot establish that the longest sentence got its full time or that a human read all four simultaneous lines. Compare aggregate shortfalls and interruptions per busy room, plus p95 CPU time and repaint gaps. Include the quiet control on each build. Chronological comparison across builds is susceptible to machine load.

### Retry after an incomplete watch

Keep a new output name for a new treatment. The measurement command writes one private checkpoint after each successfully closed room. If a process stops before scoring the series, repeat the original command with `--resume`. The runner checks the build, plan, code, original timing file and native logs. A new attempt uses a separate directory. A changed file in an already measured room stops the run. Use a fresh series when the code or build changes. Publication retains only the numerical timing traces, setup digests, scheduled lines and aggregate delivery counts. Native logs stay in the local diagnostics folder.

The first series lost a connection before observations from the sixth lobby were complete. All eight admissions appeared in the logs. There was no diagnostic exception identifying the cause. That run predated checkpoints, so all eight conditions were scheduled again with the same initial build.

### Matched desktop results

[Before](results/vigil-frames-before/report.json) · [Revised client](results/vigil-frames/report.json) · [Placement](../../Agents%20Arena/Assets/FordFlat/VigilVoiceLabels.cs) · [Unity regression](../../Agents%20Arena/Assets/FordFlat/VigilVoiceHudVerification.cs)

The first client used `dabffa4` and the second used `733b5c8`. The analysis program and checkpoint code for both were `b2cca93`. In both groups the graphical guest ran at 1280 × 720 with Metal on an M3 Pro, VSync 1 and platform target −1. There were seven headless guests in that room. A second four-seat study ran on the same machine. The 16 matched watches cover 82,208 post-warmup intervals. All scheduled lines reached all eight participants. The display measurements refer to the one graphical guest.

| Per build | Original | Revised |
| --- | ---: | ---: |
| Busy watches / quiet controls | 4 / 4 | 4 / 4 |
| Lines displayed | 64 / 64 | 64 / 64 |
| Interrupted reads | 1 | 0 |
| Below burst minimum with 50 ms tolerance | 1 | 0 |
| Shortest continuous short line, s | 3.900 | 3.899 |
| Shortest continuous warning, s | 0.342 | 6.766 |
| Maximum wait before first display, s | 13.811 | 7.166 |
| Mean of room p95 CPU times for labels, busy, µs | 416.6 | 384.1 |
| Mean p95 repaint interval, quiet / busy, ms | 8.996 / 9.285 | 9.083 / 9.124 |
| Mean p99 repaint interval, quiet / busy, ms | 13.471 / 9.600 | 9.371 / 11.288 |

In the revised client a letter retains its position in the reading order, regardless of its arrival number. It can stay in its current rectangle if the speaker remains visible in the same form and all layout checks pass. An occluded or hidden letter keeps its remaining time. The queue drops unseen messages after 18 seconds. A letter already started can stay in memory for at most 26 seconds from receipt. The personal journal retains its own separate bounded history.

Across the same four busy starts, the longest wait per watch decreased by 6.48 seconds on average, paired bootstrap interval [6.38, 6.63]. Mean p95 CPU time for the labels fell by 32.5 µs [21.8, 43.2]. The revised busy-minus-quiet p95 interval difference was +0.042 ms [−0.402, 0.486]. Both builds averaged 9.25 collections while busy and 8.5 in the quiet controls. The separate warmed Unity layout check placed 2,048 panels over 512 calls, measured 14.3 µs p95 with zero managed allocation, and checked eight long warnings for at least 6.7 contiguous seconds each. All eight reached 6.9 seconds on the 100 ms test grid.

There were 54 gaps over 25 ms on the original quiet run 1462 and one on the revised busy run 1465. The latter reached 130.485 ms at 18.041 s between the speech bursts. Its trace has zero displayed labels, 1.2 µs of label work and no change in the collection counter. Repository work ran concurrently. The trace cannot attribute the stall to a particular process. Maximum latency remains an open performance question. No phone, Windows display or physical screen refresh was sampled in this test.

```sh
python scripts/replay_research.py --group render --output build/replay-paints
python scripts/vigil_readability.py --before docs/research/results/vigil-frames-before --after docs/research/results/vigil-frames
```

## Нагрузка нескольких игровых комнат на macOS

[Измеритель](../../scripts/vigil_footprint.py) наблюдает за уже работающими копиями указанного исполняемого файла Vigil, включая локальные игровые серверы. Он не запускает и не закрывает процессы. Для сравнения предусмотрены два шестиминутных отрезка с шагом две секунды. Первый захватывает короткие тренировочные дозоры, второй относится к полным партиям с минутой на обсуждение. Оба рассчитаны на две одновременные комнаты с четырьмя гостями и сервером в каждой. Профиль не включает Python, брокеры и сторонние приложения.

```sh
python scripts/vigil_footprint.py --player "$PLAYER" --intervals 180 --output build/observed-load
```

Сумма RSS отражает объём резидентных страниц по процессам. Общие страницы могут учитываться несколько раз. Для оценки загрузки процессора складываем прирост CPU-времени только для процессов, которые наблюдались на обеих границах интервала, и делим на длительность замера. Короткие процессы и работа до первого или после последнего наблюдения в эту оценку не входят. Сохраняются относительное время, порядковые номера процессов, их возраст, CPU-время и RSS. В системный журнал, список аргументов и данные игроков измеритель не заглядывает. Отдельно нужны игровые замеры частоты кадров. По двум отрезкам с разными версиями игры нельзя оценить влияние длины схода на нагрузку.

### Два коротких дозора одновременно

[Первый замер](results/vigil-footprint-morning/report.json) занял 360,004 с. Десять процессов работали одновременно на 136 из 181 отсчёта. Минимум составил пять. Суммарная RSS в медиане составила 1,48 ГиБ, на 95-м процентиле 1,74 ГиБ, на пике 1,94 ГиБ. На смежных отсчётах собрано 198,30 с работы процессора, в среднем 0,55 ядра за весь отрезок. Запуски между отсчётами в это число попадают не полностью. За шесть минут в выборку попали 70 разных процессов, из них 60 уже не было в последнем отсчёте. Ни один процесс не присутствовал во всех отсчётах. Такой замер подходит для оценки нагрузки на машину при серийных запусках. Он не проверяет рост памяти в долгой сессии одного участника.

При разборе исходных журналов отдельно проверили первые 90 коротких дозоров (старты 1650–1679), 80 партий с разными формулировками обвинения и 16 партий с показаниями свидетелей. Во всех 930 журналах клиентов и серверов есть предупреждение `GarbageCollector disposing of ComputeBuffer` после `CodeReloadManager destroyed`. До этой строки оно не встречалось. Поиск по C# внутри `Assets` не нашёл прямого обращения к `ComputeBuffer`. Эти наблюдения не устанавливают источник предупреждения или наличие утечки во время игры. Для проверки нужен профилировщик выделений в длительной сессии.

```sh
python scripts/vigil_footprint.py --replay docs/research/results/vigil-footprint-morning \
  --output build/observed-load-replay
```

### Две полные партии с минутным обсуждением

[Второй замер](results/vigil-footprint-council/report.json) относится к началу серии [предупреждений](care.md#warning-pilots-before-the-paired-watches) с четырьмя местами в каждой из двух комнат. Сборка 0.14.0 работала в фоновом режиме без графики и аудио. В поле зрения попали 25 процессов Vigil. На каждом отсчёте работало от шести до десяти процессов. На смежных отсчётах удалось учесть 198,89 с процессорного времени за 359,994 с.

| Что измеряли за шесть минут | Короткие дозоры | Полные партии |
|---|---:|---:|
| Одновременно десять процессов | 136 из 181 | 169 из 181 |
| Медиана суммы RSS, ГиБ | 1,48 | 0,92 |
| 95-й процентиль, ГиБ | 1,74 | 1,37 |
| Наибольшее наблюдение, ГиБ | 1,94 | 1,60 |
| Средняя загрузка в ядрах CPU | 0,551 | 0,552 |
| Сколько процессов завершилось до конца замера | 60 | 15 |

Например, если оставить только отсчёты с десятью процессами, медианы составят 1,51 и 0,95 ГиБ. Эта дополнительная проверка отделяет паузы между запусками. Длительность жизни процессов, сборка и сцены в игре по-прежнему различаются. Уменьшение RSS нельзя приписывать изменению времени обсуждения. За эти шесть минут ни один процесс не наблюдался от начала до конца. Профиль подходит для оценки нагрузки нескольких комнат в серии. При открытом окне игрока отдельно учитывайте [отрисовку кадров](#cost-of-a-crowded-room).

```sh
python scripts/vigil_footprint.py --replay docs/research/results/vigil-footprint-council \
  --output build/full-watch-load-replay
```

По [исходным отсчётам](results/vigil-footprint-council/blocks.json) можно проверить, как меняется оценка при отборе отсчётов с десятью запущенными процессами. В каждой строке наблюдения хранится время от начала замера в миллисекундах и набор числовых записей процессов.

```python
import json
from pathlib import Path
from statistics import median

for run in ("morning", "council"):
    path = Path(f"docs/research/results/vigil-footprint-{run}/blocks.json")
    rows = json.loads(path.read_text())
    full = [sum(item[3] for item in sample) / 2**20
            for _, sample in rows if len(sample) == 10]
    print(run, len(full), round(median(full), 2))
```
