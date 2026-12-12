# Testing longer jobs in a running Vigil watch

**The independent repeat with the winter fix completed all 28 rooms.**
The village won once with the rule agenda and never with the other four
policies on the same four held-out starts. All eight training games went to
the marked side. The field-care variant produced considerably more confirmed
operations but fewer rescues than the rule agenda. These results do not
support a switch to a learned default. They also show why an operation count
is an inadequate proxy for useful activity.

[Paired blocks](results/vigil-clean/blocks.json) · [arm totals and differences](results/vigil-clean/report.json) · [build and code hashes](results/vigil-clean/source-hashes.json) · [fitted policy](results/vigil-clean-train/policy.json)

## Held-out watches

| Policy | Village wins | Piloted civilians alive | Confirmed / attempts | Confirmed per seat per minute | Interrupted jobs | Rescues | Field orders | Non-first choices / opportunities |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Rule agenda | 1/4 | 6/12 | 80/98 | 1.769 | 15 | 4 | 14 | 0/26 |
| Supported Q | 0/4 | 5/12 | 78/91 | 1.725 | 12 | 1 | 16 | 13/32 |
| Imitation | 0/4 | 9/12 | 78/95 | 1.724 | 12 | 3 | 13 | 1/29 |
| Q then imitation | 0/4 | 6/12 | 87/100 | 1.926 | 9 | 3 | 15 | 14/33 |
| Field care | 0/4 | 9/12 | 130/164 | 2.872 | 31 | 2 | 14 | 0/54 |

The denominator for survival covers the three controlled civilians in each
room. A scheduled operation can contain a whole recipe or several route
renewals. The final column counts decisions among multiple eligible
objectives at the same priority. A learned choice can agree with the first
one. Each intervention also changes the future set of candidates.
The opponent used the same treatment. No model services were called.

| Policy | Share of time in work | Civilian wait except recovery, s | Of that, watch or lookout, s | Confirmed marked attacks |
| --- | ---: | ---: | ---: | ---: |
| Rule agenda | 27.1% | 85.1 | 82.4 | 13 |
| Supported Q | 28.5% | 72.9 | 70.1 | 10 |
| Imitation | 25.1% | 107.8 | 105.1 | 9 |
| Q then imitation | 28.0% | 81.7 | 79.0 | 12 |
| Field care | 31.9% | 97.7 | 95.0 | 9 |

Field care gained 1.10 confirmed operations per seat per minute over rules,
with a paired 95% bootstrap interval of +0.80 to +1.40. This came with
four additional interruptions per room (+2 to +6), 12 shelter actions
in total and a quarter more of the controlled civilian seats surviving
(0.00 to +0.75). No learned alternative had a throughput interval that
excluded zero. Waiting excluding recovery includes ceremonies, watching a
post and periods with no eligible job. This measure increased with field
care by 12.6 seconds (−14.0 to +51.8). Earlier elimination can also shorten
it. The intervals use four independent setup blocks. They are descriptive
and conditional on one fitted table. Changing scheduling or the path of an
NPC can change the outcome even on the same setup.

Two training operations and one held-out field-care operation hit an
observation timeout. A timed-out action does not count as a success. These
players still received the authoritative result. Separately, an entire
earlier Q cohort lost the terminal observation on start 511 and failed the
completion gate. It is excluded. All four Q starts were run again on the
same frozen code. No rows were spliced together.

## Protocol and replay

Use the `5559a57` tree for collection and the comparator from `73963c8` or
later. Room protocol 4, macOS arm64, four separate guests and a local
authority. The [config](results/vigil-clean/config.json) pins executable
and managed assembly digests. The setup generator, private exploration
randomness and learning code are independent. The primary tactical study
does not initiate meetings or local talk. Run the separate route comparison
to study re-planning when the bell and patrol can interrupt work.

The [training report](results/vigil-clean-train/report.json) covers 32 seats,
176 jobs, 190 confirmed operations out of 212 and 15 interruptions.
`Tape` labels actual effects and the terminal result. `Tactics` fits 12
offline passes (2,112 updates) with a support floor of two examples and 60
supervised choices. Team keys stay separate. Q requires at least two
supported candidates. The hybrid uses imitation when Q has no preference
and the local rule agenda if neither can decide. A verifier fits the policy
again from private trajectories, checks the disjoint starts, team outcomes,
terminal links, source digests and matching role assignments. A fresh build
is a new cohort. Keep local journals private.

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

## Excluded earlier series

The [protocol 3 scores](results/vigil-tactics/report.json) and
[original training](results/vigil-training/report.json) are retained to
explain earlier checkpoints. The guest logs revealed repeated animation
exceptions in at least one client of every one of those 28 rooms. The
earlier route scores also used the affected builds. Observation delivery
and timing could have changed. **Do not include those rooms in estimates
or policy selection.** Current launchers reject logged exceptions as well
as incomplete matches.
