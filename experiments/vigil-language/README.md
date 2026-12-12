# Understanding a passing traveller

A small bilingual test for an optional **second chance** after the existing Vigil vocabulary and short commands fail. No identity extraction, attribution of guilt, direct observation, arbitrary action dispatch or network access. A non-answer must remain possible. Pre-author the text and fix the evaluation before fitting any new system. The old grammar had already been counted when this plan was written (11/108 in-scope hits, no wrong answer on the base test).

## Data

The TSV files are new authored examples, with no game chat or model responses. Each physical line is one utterance, written independently in Russian or English. Case, spacing, е/ё and trailing !?. are immaterial for deduplication. Inputs have to fit the local 80-character font and protocol. No statistical representativeness or independent human annotation is claimed.

| Partition | Per supported act, per language | Out of scope per language | Total |
| --- | ---: | ---: | ---: |
| [Train](train.tsv) | 12 | 36 | 288 |
| [Calibrate](calibrate.tsv) | 5 | 20 | 130 |
| [Test](test.tsv) | 6 | 26 | 160 |
| [Near misses](contrast.tsv) | 0 | 36 | 72 |

- `alarm` means an urgent request for help for the speaker. `request` means help for another person, or unspecific need for a bandage now. `invite_kit` asks someone to fetch or stock supplies for later.
- `danger` warns of an immediate monster nearby. `ask` seeks a suspect or rune witness. `challenge` questions the basis for a claim.
- `stay` invites someone to stick together. `invite_bell` requests a meeting. `invite_watch` asks someone to check the altars.
- `unknown` includes historical and third-hand speech, negation, unrelated actions, suspicions, questions about logistics, offers to help and other unsupported inputs. A sentence may be meaningful to a human yet have no permitted effect in this layer.

Test every supported test utterance again with one deterministic character deletion and as a quoted remark someone else made. Score these separately. Also require case and whitespace invariance. No perturbation is an additional independent observation in the base test.

## Compared alternatives

1. Existing exact dictionary with its short grammar.
2. Character n-grams from the training set, nearest example and class centroid, for an inexpensive local option. Use character lengths 2–4 with IDF and L2 normalisation. Include `unknown` examples.
3. Probe the pooled representation of the bundled MiniLM encoder, then compare full supervised fine-tuning from the same cleaned-up input interface and initial classification head. Discard its original task head. Three CPU fits, seeds 170, 171 and 172. Evaluate a fixed endpoint. No user model is modified.
4. Probe a frozen Qwen3-0.6B representation from a verified offline snapshot if local resources permit. Do not generate completions or consult a cloud model.

All variants preserve an already parsed line. Measure correct activations / all supported lines, out-of-scope false activations, other wrong labels, precision among activations, and wall time. Report raw fallback behaviour and behaviour under the same conservative surface filter with an abstention threshold. The filter may reject ambiguous or multi-clause requests. Select the threshold per fit on calibration only, maximising the number of correct **extra** interpretations with no wrong ones. A tie favours a higher threshold. With no qualifying interpretation disable the fallback. Never select a fit by its test outcomes. Show separate language results. No guarantee about coverage outside these sets follows from a calibration pass.

Only consider a broad default if every fitted repetition improves both languages and adds **no** erroneous activation across held-out inputs, near misses and quotes. Otherwise pursue a narrower fallback or keep it opt-in, and test subsequent changes on fresh examples. In all cases require real guest and scheduler tests before recommending any change to play. Retain the original grammar as an explicit baseline.

Use one freshly initialised linear ten-way head on a normalised feature vector. For each fit use 12 passes in shuffled batches of 16, AdamW with head rate .003 and weight decay .01, and a rate of .00008 for all MiniLM encoder parameters when unfrozen. Use pooled CLS for MiniLM and the hidden state at the final newline following plain text for Qwen, then fixed row-wise layer normalisation. Frozen encoders run in evaluation mode. CPU training uses at most two intra-op threads. Cap tokenised text at 128 tokens. Use softmax confidence for the heads and cosine for the lexical models. A direct unknown prediction is an abstention. No hyperparameter tuning after the held-out evaluation.

## Additional single-turn transfer test

Use [travellers.tsv](travellers.tsv) only after v1. The 72 supported and 72 loosely paired near-miss phrasings are an authored second set, with 36 of each per language. The pair «Тут кто-то ранен» and «Тут кто-то ранен?» differs solely in punctuation. Neither is in the old data. This intentionally tests whether a question triggers an urgent detour. Some other pairs also use tense, subject or indirect speech.

Freeze four comparisons. Use the original grammar, a narrow full-expression extension inspired by v1 errors, a local Qwen probe, and the extension followed by that probe. For Qwen retrain on the original 288 rows, use all three original fit seeds and their original calibration thresholds. An addition needs at least two votes above their own thresholds for the same in-scope intent, after the surface veto. Do not optimise the threshold on this set. Compare individual and batched decisions separately and time warmed singleton inference. Exclude quote and urgency errors when judging default suitability. Any new wrong activation on the transfer set rules out moving a candidate directly into the default path. These sentences are visible to the author of the extension, so the manual alternative is developmental. Confirm runtime changes on actual packet delivery and preserve a fallback if a local model misses a deadline.
