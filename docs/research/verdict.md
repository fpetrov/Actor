# Whose votes decide the first night?

A controlled villager can vote correctly and still lose. [Ordinary residents also vote](../../Agents%20Arena/Assets/FordFlat/FordVillageCouncil.cs). A candidate must strictly beat abstentions. The largest remaining total wins, with a draw among tied leaders. One observation that prompted this study was two losses in the [agent comparison](counsel.md) despite three confirmed votes for the marked traveller. The older records do not contain complete verdict tallies.

## Protocol fixed before the first room

Use [16 fresh starts × 5 conditions](../../experiments/vigil-social/verdict.json) and four independent participants. Keep the first control repeat separate. Exclude smoke tests on 1797–1799. Everyone uses the usual evidence memory, spoken invitations, testimony and vote rule. No language generation service is required. The server uses the same rules throughout.

The intervention changes only the **form of a public endorsement**. The official “Под подозрением — Имя” assigns a suspect in the server's resident voting rule. “Мне кажется, это Имя.” makes the same accusation without that action. Neither phrase presents a suspicion as a sighting. Travellers decode both identically. A villager may choose not to endorse, and a marked traveller may choose not to divert suspicion. Keep these rooms in the comparison. The two factors change the wording independently for controlled villagers and the marked traveller. NPC testimony stays as it was. Agents do not receive assignments of other speakers. Wording can be a tell in a mixed condition. There is no cross-room memory here.

**Primary measure** is ordinary residents' votes against the marked participant at the first day's verdict, per assigned game. Report two main effects of switching to informal wording and their interaction. For these three contrasts use two-sided paired sign flips on whole starts with Holm adjustment. Report paired percentile intervals, the spread in the control repeat and the number of accepted endorsements. Secondary outcomes include abstentions, votes for an innocent person, direct expulsion, the final server reason and team wins. Choosing a phrase may influence the whole discussion. The comparison includes any such effects.

Use public seat totals at the verdict plus each participant's own returned choice. Join them only after play. Subtract all controlled ballots to find aggregate counts for the remaining residents. Never infer an individual resident's choice. Require identical public records, returned choices compatible with confirmed action receipts, and a valid official verdict. If no council occurred, count zero votes per assigned game and leave that game out of the conditional analysis. Treat a missing verdict after observed voting as an instrument failure. Record the reason for each watch ending from the official finished state only. A dawn loss does not identify the person who fell.

For each observed tally, hold other ballots fixed and enumerate subsets of the controlled villagers who could switch to the marked candidate. Report how often a single switch could **guarantee** expulsion, and how often even unanimity could only produce a draw or could not put the candidate in a winning draw. This is arithmetic on the completed vote. It assumes perfect knowledge for the switching voters, gives them no new voice and cannot predict the outcome of the night.


## Reproduction

Use the client and Python checkout bound by the experiment manifest. [Local setup](reproduce.md).

```sh
python scripts/vigil_social.py --player "$PLAYER" --channels personal --seeds 1797 1798 \
  --endorsement both --output build/council-smoke
python scripts/vigil_matrix.py run --config experiments/vigil-social/verdict.json \
  --player "$PLAYER" --root build/council-games
python scripts/vigil_matrix.py score --config experiments/vigil-social/verdict.json \
  --root build/council-games --output build/aggregates/vigil-verdict
python scripts/vigil_contrasts.py --panel verdict --results build/aggregates
```

[The recorder](../../runtime/actor_research/verdict.py) accepts only a completed verdict, own choice, terminal result code, day and public work count. It checks the official ending with an exact versioned vocabulary and discards the displayed text. The room scorer rejects a disagreement between owners or a ballot count that could not contain all confirmed private votes. Unacknowledged votes are counted separately. An observed day-one verdict uses the final returned choices, including timeout abstentions. Standard strategy metrics use the last confirmed command and may differ. All 3,412 legal schedules of votes in councils of size two through five are [tested](../../runtime/tests/test_vigil_verdict.py) against a separate enumeration of changed slips for a fixed controlled group.

## Which side benefits from a different ballot rule?

This is a separate **offline** analysis on the planned verdict panel. The [48 transfer watches](counsel.md#что-выучила-таблица-при-выборе-между-репликой-и-голосом) motivated it. There, advice applied to both sides. More correct ballots coincided with the marked speaker abandoning their own public accusation at the urn. The old records lack a full resident tally. Here we can change only one side at a time while holding other ballots fixed. We registered the following procedure before playing any of the 80 verdict watches. The original live wording comparison above remains unchanged.

1. Use the [four treatment arms and the separate formal repeat](../../experiments/vigil-social/verdict.json) on starts 1800–1815. Analyse the first day's council. From each traveller's day-one private observations and received statements before voting, recompute the existing default, the legal alternatives and the action recommended by the frozen [24-match Q fit](results/vigil-social-fit/values.json). Use the same support threshold and fall back to the default as in the transfer experiment. Each selector knows only its own role, the participants and the visible seating. Freeze choices before joining to the official totals and hidden role labels for evaluation.
2. Check the reconstructed default against that traveller's verified receipt and the official readback. Reconcile all four accounts of the public tally. Treat inconsistent records as errors. Count missing first councils and unconfirmed ballots separately. Assign zero change and retain those rooms in the denominator. Never infer an unobserved vote.
3. Recompute the tally four ways. Keep everyone's original choices, change the three controlled civilians only, change the marked traveller only, or change both sides. Ordinary residents' votes stay as recorded. Report how often the marked traveller leads **alone** above abstentions. Show ties involving the marked traveller, innocent leaders and no exile separately. Never simulate a random tie break. Also report correct, mistaken and abstaining civilian ballots and how often each side changed its choice.
4. Average across the four original wording conditions within each start. Compare the effect of changing civilians averaged over both marked choices, the reverse effect and their interaction. For those three contrasts on sole marked leads, use exact paired sign flips on 16 starts, with Holm adjustment. Show sensitivity to omitting each start. Exclude the second formal watch from these estimates and report it separately.

A larger sole-lead count establishes only the change in the first tally under these fixed histories. It cannot establish the result of a replayed match or whether a different opponent would have adopted the same story. The [live transfer experiment](../../experiments/vigil-social/README.md#what-transfers-from-the-learned-social-policy) and the table audit answer different questions.


### Reconstruction checks

The decision [replay](../../runtime/actor_research/substitutions.py) uses the receipt order and the successful voting command's observation revision. It retains a late receipt already visible at that revision. Later testimony, the night, the traveller's final suspicion and other players' records cannot supply a candidate. Direct private sightings and known exclusions keep the original rule. An unsupported proposal leaves the ballot unchanged. After selection, the checker reconciles the full trajectory, the confirmed vote and the public result. No per-voter slips are released.

Before opening any verdict rooms we checked this implementation against all 192 confirmed first votes of the 48 transfer matches. All matched the live policy, including the 22 civilian and 9 marked changes with table voting alone, and the 24 civilian and 10 marked changes with table speech as well. No resident testimony requiring an unrecorded seat occurred in that sample. Those rooms cannot support a recount. With the full private captures this check is repeatable from the repository root.

```sh
PYTHONPATH=scripts python -c 'from pathlib import Path; from vigil_substitutions import verify_transfer; print(verify_transfer(Path("build/autonomy/transferpanel")))'
```

An independent [enumeration](../../runtime/tests/test_vigil_substitutions.py) compares the four new tallies against the individual slips for all 1,296 legal original choices of four controlled voters on six seats, sampling two fixed resident votes per example. For example, a 2–1 lead with one abstention disappears when the lone opposing voter abstains. Two abstentions prevent exile even with no other named candidate.

Use `python scripts/vigil_substitutions.py --scores SCORES --logs LOGS --root PRIVATE_VERDICT --output NEW_DIRECTORY` on the verified original runs. With a public archive, replace `--root PRIVATE_VERDICT` by `--replay PUBLIC_SUBSTITUTIONS`. The latter verifies the starting counts and repeats all contrasts from anonymous observations. It cannot authenticate the underlying speech or derive different decisions.

## What the form of an accusation changed

[Paired starts](explorer/index.html#verdict/resident_correct/plain_village) · [Counts and intervals](results/vigil-verdict/report.json) · [Room checks](results/vigil-verdict-logs/report.json) · [First-day ballots](results/vigil-verdict/cells.json)

These runs use extension 1.3.0 with the earlier 23-second discussion. The current 60-second council has the same accusation rule. It allows more exchanges, so vote frequencies may change. All 80 games reached the verdict. Each council had four travellers and two ordinary residents. Each traveller returned a confirmed ballot, including abstentions. All 320 traveller ballots reconciled with the public totals. No authority or guest in a scored room logged an exception. Three initial attempts at two starts stopped before the second guest connected. We retained the diagnostics and restarted the same assignments. The first control and its repeat used independent runs.

**Ordinary residents voted against the marked traveller 45 times in 64 opportunities when civilian speakers used the official accusation and zero times in 64 when they expressed suspicion conversationally.** Those 128 ballots come from 16 paired starts. The repeat is excluded from that comparison. A form of words here also activates a server action. The result measures that mechanic. It does not show that listeners found one sentence more persuasive.

Each row below covers 16 watches. “Official” means the standard accusation. “Plain” means a sentence understood by the travelling agents. Endorsements count accepted speech acts by civilian travellers and the marked traveller respectively. The three numbers under resident votes count votes against the marked traveller, votes against an innocent person and abstentions. Controlled civilians never selected an innocent person in this experiment.

| Civilian / marked language | Endorsements | Resident votes | Correct civilian ballots / 48 | Exiles marked / innocent / none | Village wins |
|---|---:|---:|---:|---:|---:|
| Official / official | 26 / 8 | 21 / 3 / 8 | 26 | 5 / 1 / 10 | 8 |
| Plain / official | 28 / 9 | 0 / 12 / 20 | 28 | 2 / 5 / 9 | 5 |
| Official / plain | 28 / 9 | 24 / 0 / 8 | 28 | 8 / 0 / 8 | 9 |
| Plain / plain | 28 / 9 | 0 / 0 / 32 | 28 | 5 / 0 / 11 | 6 |
| Official repeat | 28 / 8 | 22 / 3 / 7 | 28 | 6 / 1 / 9 | 9 |

The paired main effect averages over both settings for the other side. The interaction is the difference of those differences. The unit is correct resident ballots per watch, ranging from zero to two. [Exact sign flips](../../scripts/vigil_contrasts.py) use all 65,536 assignments per contrast. The interval is a paired 95% bootstrap interval. Holm correction covers three tests.

| Switch to plain wording | Mean difference | Interval | Starts with fewer / same / more | Two-sided p | Adjusted p |
|---|---:|---:|---:|---:|---:|
| Civilians | −1.406 | [−1.719, −1.031] | 14 / 2 / 0 | .000122 | .000366 |
| Marked speaker | +0.094 | [0, +0.250] | 0 / 14 / 2 | .500 | 1 |
| Interaction | −0.188 | [−0.500, 0] | 2 / 14 / 0 | .500 | 1 |

Dropping any one start put the civilian effect between −1.500 and −1.367. The repeated control changed correct resident votes at two starts, one by −1 and one by +2, averaging +0.063 [−0.188, +0.375]. The main civilian change also increased resident abstentions by 1.125 and incorrect choices by 0.281 per game. The paired change in village wins was −0.188 [−0.375, 0]. Win comparisons are secondary.

### How much influence did the travellers retain?

Hold all other ballots fixed, even those of the two residents. The entries show the fewest civilian travellers who would have to switch their ballots to guarantee that the marked traveller alone leads above abstentions. The last two columns describe cases in which no subset could guarantee that outcome.

| Civilian / marked language | Already sole leader | One switch | Several | At best tied | Unable even to tie above abstentions |
|---|---:|---:|---:|---:|---:|
| Official / official | 5 | 4 | 6 | 1 | 0 |
| Plain / official | 2 | 0 | 2 | 5 | 7 |
| Official / plain | 8 | 2 | 6 | 0 | 0 |
| Plain / plain | 5 | 0 | 4 | 0 | 7 |
| Official repeat | 6 | 3 | 6 | 1 | 0 |

In four plain / official games and one plain / plain game all three civilians cast correct ballots yet the monster escaped the vote. With official speech on both sides or the repeat this never happened. The final server outcomes for the five rows were respectively 5, 2, 8, 5 and 6 expulsions of the marked traveller, 3, 3, 1, 1 and 3 watches completed with the village ready, and 8, 11, 7, 10 and 7 losses with wounds at dawn.

[At first vote](results/vigil-cutoff-verdict/report.json) mean multiclass Brier error across the 240 civilian observations was 0.2522. It was 0.2052 at the end. [Twenty-one first threshold crossings](results/vigil-later-verdict/report.json) followed the vote, 19 after seeing the transformation and two after hearing speech. All identified the right person. Nobody cast a second confirmed ballot.

### Frozen ballot substitutions

[Recount](results/vigil-substitutions-verdict/report.json) · [Anonymous blocks](results/vigil-substitutions-verdict/blocks.json) · [Calculation](../../runtime/actor_research/substitutions.py)

Every one of the 64 primary rooms could be recounted. We keep the personal histories, the residents' choices and the other side's votes fixed. We do not resolve a tie by drawing a new lot. There were no shared leads among exclusively innocent candidates.

| Changed private rule | Marked alone leads | Tied with marked | Innocent alone leads | No exile |
|---|---:|---:|---:|---:|
| Neither | 20 | 3 | 3 | 38 |
| Civilians only | 32 | 6 | 0 | 26 |
| Marked only | 16 | 0 | 0 | 48 |
| Both | 27 | 0 | 0 | 37 |

The frozen table changed 74 of 192 civilian choices. Correct ballots rose from 110 to 134, errors rose from zero to 50 and abstentions fell from 82 to eight. The marked traveller changed 35 of 64 votes, bringing their abstentions from 29 to 64. This explains why a reduction in innocent leaders can coexist with fewer sole marked leads. An extra white stone raises the threshold even when it costs an innocent candidate a vote.

The civilian main effect on a sole marked lead was +0.180 (6 positive starts, 10 unchanged, adjusted p = .09375). The marked main effect was −0.070 (5 negative, 11 unchanged, adjusted p = .125). Their interaction was −0.016 (one start each way, adjusted p = 1). Omitting each start in turn gave ranges [+0.150, +0.192], [−0.075, −0.058] and [−0.033, +0.017]. In the 16 control repeats the same four recounts produced 6, 10, 6 and 10 sole marked leads, respectively. Civilian ballots went from 28 correct, zero errors and 20 abstentions to 34 correct, 14 errors and no abstentions. Marked abstentions went from eight to 16.

**Decision.** Keep a distinct public accusation for agents that intend to involve residents. Preserve the conversational wording for answers about uncertainty. Keep the learned ballot selector optional. In the fixed recount it frequently substituted an error for an abstention, and the primary effects did not pass the adjusted 5% threshold. None of these arithmetic substitutions is a played match.

## Independent repeat with a full minute

[Fixed schedule](../../experiments/vigil-social/verdict-minute.json) for the client that lets people type for a minute. Use new starts 2700–2715 with the same five conditions, four autonomous travellers, no language service and the same primary outcome, contrasts, adjustment and separate repeat as above. The fixed ballot substitutions use the same frozen table as before. Two pilots on 2698–2699 test the recorder only. Reject mismatched first-day clock readings even if no guest speaks. No changes to the authority clock are made by the experiment.

How do agents use the time? For each successful first-day council line record the elapsed game time at the decision, rounded to the nearest millisecond. Count [0, 23) seconds, [23, 48) and [48, 60]. The first boundary was the old time limit. The last twelve seconds are when the agenda releases the fourth slot for ordinary statements. Retain silent players and watches without a council. Count how many travellers spoke from 23 seconds onwards, how often a line was linked to a previous council turn by someone else, and how often the line was a suspicion, a reaction other than a suspicion, a statement of caution or readiness, or something else. These last four bins are exclusive in that order. A link uses the same listener's own turn number and the observation revision. It can point to a resident. A reference to one's own earlier claim or a private conversation does not qualify.

Report the timing descriptively, with control repeats separate. Scheduled diversions by a marked traveller can land late without any exchange of evidence. An accepted command does not establish that a person read it. Different game versions, policies and starts prevent isolating the effect of changing the clock. Do not pool the two experiments or infer a human typing speed.

### Clock and reply checks

Both pilots on `aa5dfad` reported a 60-second first-day discussion, one council and one verdict. All eight guests and both authorities passed the log checks. The rows measure when the speaker made a decision for a successful line. They do not time a reader or a human reply.

| Seed | Wording | Before 23 s | 23 to under 48 s | Final 12 s | Speakers from 23 s | Replies from 23 s |
|---|---|---:|---:|---:|---:|---:|
| [2698](results/vigil-minute-pilot-0/report.json) | Formal | 7 | 0 | 1 | 1 | 0 |
| [2699](results/vigil-minute-pilot-1/report.json) | Informal on both sides | 7 | 1 | 3 | 3 | 1 |

The two starts exercise the intervals, a late reply and a late statement with no reply link. Their different assignments preclude a paired comparison. These pilots are outside the main study.

```sh
python scripts/vigil_social.py --player "$PLAYER" --seats 4 --seeds 2698 --seconds 360 \
    --channels personal --endorsement formal --discussion-seconds 60 --output build/clock-2698
python scripts/vigil_social.py --player "$PLAYER" --seats 4 --seeds 2699 --seconds 360 \
    --channels personal --endorsement both --discussion-seconds 60 --output build/clock-2699
```

### What filled the extra time

[Room counts](results/vigil-verdict-minute/report.json) · [First-day decisions](results/vigil-verdict-minute/cells.json) · [Compare starts](explorer/index.html#verdict-minute/middle_lines/plain_village) · [Native log audit](results/vigil-verdict-minute-logs/report.json)

All 80 games on `aa5dfad` reached the first verdict, with a 60-second discussion confirmed by every controlled player. There were 320 guest ballots, 160 resident votes including abstentions, and no logged authority or guest errors in the scored rooms. Two unsealed attempts were interrupted to free the machine for a human playtest. Another lost a connection in the lobby. All three assignments ran again from the beginning. No observations from the interrupted rooms enter the results.

**In 40 of the 64 main games no agent chose a public line between seconds 23 and 48.** The four agents made 564 of their 672 successful speaking decisions in the opening 23 seconds, only 24 in the next 25 seconds and 84 in the final twelve. The middle interval was empty in another 12 of the 16 control repeats. This helps explain how a minute with ten messages can still feel quiet. It cannot tell us what happened in a particular human game. Residents' lines are outside these timing counts. This revision predates the home agents' new answers to general questions.

| Villager / marked wording | Before 23 s | 23 to under 48 s | Final 12 s | Games without a middle line | Speakers from 23 s | Linked replies from 23 s |
|---|---:|---:|---:|---:|---:|---:|
| Official / official | 144 | 7 | 21 | 9 | 25 | 7 |
| Plain / official | 141 | 5 | 21 | 11 | 23 | 5 |
| Official / plain | 139 | 6 | 21 | 10 | 24 | 6 |
| Plain / plain | 140 | 6 | 21 | 10 | 24 | 6 |
| Official repeat | 137 | 4 | 19 | 12 | 21 | 4 |

A speaker counts once per game. Of 108 late decisions across the main rows, 84 expressed suspicion, 12 were other linked reactions, none expressed caution or readiness, and 12 fell outside those categories. Twelve of the suspicions were also linked replies. The repeat had 19 suspicions, two other reactions and two other lines. The same draw, 2705, had no late line in any condition. A line in the last seconds can use a slot the policy reserves for a final accusation. Simply extending the timer leaves the middle of the discussion largely unused.

### What the residents did with the accusations

An official accusation from a civilian speaker again mattered to the server's rule. The two residents cast **42 correct votes out of 64** under official civilian wording and **zero out of 64** with ordinary phrasing. The controlled villagers cast 96 correct ballots, 96 abstentions and no mistaken ballots across the four main rows. The counts below cover 16 watches per row.

| Wording | Civilian / marked endorsements | Residents correct / mistaken / abstained | Civilians correct | Expelled / ready / fallen at dawn | Village wins |
|---|---:|---:|---:|---:|---:|
| Official / official | 21 / 8 | 21 / 3 / 8 | 26 | 5 / 1 / 10 | 6 |
| Plain / official | 18 / 7 | 0 / 6 / 26 | 22 | 2 / 1 / 13 | 3 |
| Official / plain | 20 / 7 | 21 / 0 / 11 | 24 | 4 / 2 / 10 | 6 |
| Plain / plain | 20 / 7 | 0 / 0 / 32 | 24 | 3 / 3 / 10 | 6 |
| Official repeat | 19 / 6 | 19 / 3 / 10 | 22 | 3 / 2 / 11 | 5 |

Every expulsion here targeted the marked traveller. Holding all other votes fixed, the fewest civilian switches to secure a sole marked lead were as follows. There were no cases where a tie above abstentions was the best possible result. In two games with plain civilian wording all three voted correctly without securing expulsion.

| Wording | Already sole leader | One switch | Several | Unable even to tie above abstentions |
|---|---:|---:|---:|---:|
| Official / official | 5 | 5 | 5 | 1 |
| Plain / official | 2 | 0 | 5 | 9 |
| Official / plain | 4 | 6 | 5 | 1 |
| Plain / plain | 3 | 0 | 4 | 9 |
| Official repeat | 3 | 5 | 7 | 1 |

| Switch to plain wording | Correct resident votes per watch, change [paired 95% interval] | Fewer / same / more starts | Two-sided p | Holm p |
|---|---:|---:|---:|---:|
| Civilians | −1.3125 [−1.656, −0.938] | 14 / 2 / 0 | .000122 | .000366 |
| Marked speaker | 0 [−0.125, +0.125] | 2 / 12 / 2 | 1 | 1 |
| Interaction | 0 [−0.250, +0.250] | 2 / 12 / 2 | 1 | 1 |

Use `python scripts/vigil_contrasts.py --panel verdict-minute`. Omitting one start at a time kept the civilian effect between −1.400 and −1.267. The control changed at starts 2707 and 2708 by one fewer correct resident vote each. Its average change was −0.125 [−0.313, 0]. Switching civilian wording increased resident abstentions by 1.219 per watch and mistakes by 0.094. The change in village wins was −0.094 [−0.313, +0.125]. The resident vote effect does not establish an advantage in final wins.

[At first vote](results/vigil-cutoff-verdict-minute/report.json) the 240 civilian views across all five conditions had mean Brier error 0.2876. End-of-watch error was 0.2507. In [later evidence](results/vigil-later-verdict-minute/report.json), three newly decisive suspicions followed speech and twelve followed direct sightings. All identified the marked traveller. There was no subsequent confirmed ballot.

### Recounting the minute with the frozen voting table

[Recount and tests](results/vigil-substitutions-verdict-minute/report.json) · [Per-start values](results/vigil-substitutions-verdict-minute/blocks.json). All 64 main histories had complete receipts. Changing only the civilian rule raised correct choices from 96 to 120, introduced 62 mistakes and reduced abstentions from 96 to 10. Replacing the marked ballot increased abstentions from 35 to 64.

| Changed private rule | Sole marked leader | No exile | Sole marked leader in 16 separate repeats |
|---|---:|---:|---:|
| Neither | 14 | 50 | 3 |
| Civilians only | 34 | 30 | 10 |
| Marked only | 11 | 53 | 3 |
| Both | 25 | 39 | 9 |

No recount produced a tied lead or an innocent leader. The main civilian contrast on a sole marked lead was +0.266 (7 positive, 9 unchanged, Holm p = .046875). The marked contrast was −0.094 (6 negative, 10 unchanged, Holm p = .0625). The interaction was −0.094 (3 negative, 13 unchanged, Holm p = .25). Leave-one-start-out ranges were [+0.225, +0.283], [−0.100, −0.075] and [−0.100, −0.050]. In the repeat the table raised correct civilian choices from 22 to 28 and mistakes from zero to 18. It left two civilian abstentions and made the marked traveller abstain 16 times instead of ten.

**Decision.** Preserve the explicit official accusation for players who intend to influence the residents. Keep other wordings available. The recount favours a change to civilian voting for the first tally, but introduces many wrong choices and cannot predict the rest of a live game. Keep the learned rule optional. To improve the perceived silence, check a question followed by a response or by deliberate silence separately from raw line counts.

The [retrospective follow-up analysis](listening.md#когда-вернуться-к-показанию) considers which public claims, defences or denials a traveller could revisit after a pause. On the same 64 main watches at second 30, 2 left an unsupported accusation to question. A further 47 had a defender or a person denying the claim who had not given a view of their own. These are opportunities, independent of the ballot analysis above. No one received this policy during that study.
