# Native social panel

Protocol fixed after feasibility seeds 651, 652 and launcher 655 and before
opening any of the 12 evaluation rooms. All seats use the same treatment.
One independent unit is a start seed. A channel setting governs which voices
the **authority** delivers (including the behaviour of NPCs). All treatments
may call a meeting and vote. Silent suppresses generated player utterances
only. It does not turn off sight, the bell, NPCs or work. Repeat is an
independent A/A execution, not a second seed.

Primary comparisons are meeting, local and both against personal on village
wins and final villager role Brier score. Also compare the same two measures
of interest under memory alternatives and silence, and report the repeat
spread. The primary scale is one score per room. Additional metrics are
descriptive and include response, prediction of who can hear, overhearing,
claims, calibration, switches, coalitions, support and survival. A predicted
audience is fixed before sending. Exact alignment is limited to unambiguous
signatures. A change in suspicion measures influence on the observer.
Only a ballot after the shift can count as matching it. Correct attribution
scores the hidden identity, not the literal truth of an alibi.

Shuffle arms within each seed using the specified independent order seed.
Commit a cell only after all players report the same authoritative outcome
and native error checks pass. Stop on a mismatch. Retain failed attempts
separately. Do not discard inconvenient games or add seeds based on outcomes.
No policy is updated during the panel. Bootstrap whole paired seeds. Report
undefined rates without converting lack of exposure into perfect accuracy.
Wall time and scheduling can vary despite deterministic initial worlds.

```sh
python scripts/vigil_matrix.py run --player "$PLAYER" --config experiments/vigil-social/channels.json --root build/panel
python scripts/vigil_matrix.py score --config experiments/vigil-social/channels.json --root build/panel --output build/scores
```

The first command resumes by verifying existing finished cells. The root
contains private participant diagnostics and should never be published.
The second command only reads local data and writes aggregate results.
