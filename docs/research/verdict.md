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
