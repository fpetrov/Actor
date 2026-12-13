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
