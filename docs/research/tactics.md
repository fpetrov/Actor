# Testing longer jobs in a running Vigil watch

> **Historical observations only.** A later audit of the guest logs found repeated winter animation exceptions in at least one client of all eight training and twenty held-out rooms. Server outcomes and hashes were recorded, but timing and observation delivery could have been affected. Exclude these runs from policy selection. Repeat the training and evaluation with the winter drawing fix and the runtime log check.

## Original observations

The marked side won all eight training and all twenty held-out matches. The field-care alternative increased the number of confirmed operations. It kept 11 of 12 controlled civilian seats alive across four setups, yet the village lost in every setup. Saving one's own group is insufficient under [the actual rules](vigil.md). The supported Q policy and imitation are useful as bounded selectors, with no evidence here for replacing the rule agenda. No strategy became the default on the strength of four seeds.

| Held-out policy | Controlled civilians alive | Confirmed / operations | Confirmed per seat per minute | Interrupted jobs | Rescues | Orders | Non-first choices / choices |
|---|---:|---:|---:|---:|---:|---:|---:|
| Rules | 8/12 | 76/94 | 1.679 | 14 | 3 | 14 | 0/27 |
| Supported Q | 6/12 | 79/92 | 1.746 | 9 | 2 | 16 | 13/32 |
| Imitation | 7/12 | 80/96 | 1.768 | 13 | 2 | 13 | 1/28 |
| Q then imitation | 8/12 | 87/100 | 1.928 | 10 | 4 | 15 | 14/33 |
| Field care | 11/12 | 126/163 | 2.783 | 34 | 1 | 14 | 0/54 |

The comparison counts complete episodes including interruptions and cancellation. An operation is a scheduled Skill, potentially containing many movement renewals or workshop controls. An override here means selecting a non-first legal objective at a genuine choice point. With different policies, future choice sets change too. The extra operations in field care included 15 shelter actions and 11 searches. Its cancellation count and 1 confirmed rescue qualify the survival result. Mean civilian waiting excluding recovery was 103.6 seconds with field care and 97.2 with rules. It did not solve all downtime. One observation timeout each occurred under Q and field care.

[Matched blocks](results/vigil-tactics/blocks.json) and [aggregate scores](results/vigil-tactics/report.json) pair whole matches by setup seed, never individual seat wins. The paired bootstrap interval for the change in confirmed operations per seat per minute with field care was +0.85 to +1.40. Controlled civilian survival was +.25 with interval [0, .50]. Other throughput intervals included zero. These resamples of four blocks are descriptive and unstable. Both sides used the same harness, opponents could change their plans, and unseeded NPC motion, client timing and host load affect play. The experiment cannot attribute the survival difference solely to avoidance. No LLM tokens or external services were used for these native runs.

## Protocol and replay

This was a **room protocol 3** experiment, before the speech upgrade. Use the `8df0465` tree to repeat the study with its compatible worker, bridge and Python bindings. The original macOS arm64 player was built from `f7dce1b`. A launcher binary hash is a useful sanity check but does not attest every managed assembly. Training, rules, Q and imitation were developed in stages. The later controller permits incident-specific keys and an optional field-care agenda. The default strategy supplies no incident keys and the field-care agenda requires an explicit flag. Per-run manifests and [hashes](results/vigil-tactics/source-hashes.json) identify the inputs. No public room was used.

1. Install the runtime from that tree, build the desktop player and set `PLAYER` to its executable. Keep the Python sources and descriptors unchanged while running. Every room negotiates its own manifest.
2. Use a new output directory per run. Each seat has its own runtime, credential, private view and Director. `--seeds` controls the operator's random setup streams. A selector's exploration stream is separate. The role labels and other sessions are available to the evaluator only.
3. The [training harness](../../scripts/vigil_study.py) collected 158 jobs over 32 seats with 176/195 confirmed operations and 14 interruptions. [Training record](results/vigil-training/report.json). `Tape` scores observable effects and the room outcome at the end of a trajectory. `Tactics` makes 12 backward offline passes (1,896 updates) with a two-example support floor and keeps 61 supervised choices. The initial training run directory without a final manifest is not part of these results. The [policy](results/vigil-training/policy.json) contains the learned tables only.
4. Q chooses among at least two supported legal candidates. Cloning uses demonstrations. Hybrid tries Q then cloning. If neither can choose the current agenda retains control. Human and marked teams have separate keys. The alternative field-care rule agenda tracks newly observed patients and visited destinations, and seeks safety from a nearby visible threat.
5. Compare matching seeds on disjoint train and test sets. The comparator verifies manifests, recomputes summaries from individual rows, checks role and starting-state digests, action counts, policy digest, team outcomes and terminal links. The first hybrid process stopped before its fourth match when a protocol regeneration changed a resource. The sole reported hybrid run used all four seeds freshly on a frozen `8df0465` tree. No stitched run or missing-as-loss imputation.

```sh
python scripts/vigil_study.py --player "$PLAYER" --output build/tactical-train \
  --policy train --seeds 410 411 412 413 414 415 416 417 --seats 4 --seconds 285
for arm in rules q clone hybrid keeper
do
  mode=$arm
  set --
  case "$arm" in
    rules) ;;
    keeper) mode=rules; set -- --keeper ;;
    *) set -- --model build/tactical-train/policy.json ;;
  esac
  python scripts/vigil_study.py --player "$PLAYER" --output "build/tactical-$arm" \
    --policy "$mode" --seeds 510 511 512 513 --seats 4 --seconds 285 "$@"
done
python scripts/vigil_compare.py --train build/tactical-train --baseline build/tactical-rules \
  --arms build/tactical-q build/tactical-clone build/tactical-hybrid build/tactical-keeper \
  --output build/tactical-comparison
```

The archives include configuration, aggregate counts, matched blocks, weights and hashes. Full journals and private trajectories stay with the experiment operator. Re-running generates fresh trajectories under the same setup distribution. A fresh build at the current head uses different protocol and speech features. It is a new study. The next comparison should measure whether reporting an injury changes another traveller's route and the number of *actual* recoveries by dawn.
