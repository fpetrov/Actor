# Public replies in an external strategy game

Study `duel.v1`. Test how much independent Q benefits from sharing
rotations and reflections, whether an explicit opposing reply improves
decisions against a stronger opponent, and whether accounting for missing
replies helps on top of that. This is a transfer test of the Actor control,
feedback, learning and evaluation contracts on a public game. Do not apply
its privileged post-game graph to hidden-role play.

## Fixed comparison

* Collect two disjoint corpora per fit, each of 4,096 real
  `pettingzoo.classic.tictactoe_v3` games through the Actor Director. The
  first uses uniform play from each seat. The second updates a shared
  rival-aware Q table after each self-play game, with uniform exploration
  falling linearly from 85% to 15%. Use independent seed ranges for four
  fits. Outer training starts cover both corpora contiguously.
* Use ten policies. Two references choose uniformly or apply immediate
  win, block, centre and corner priorities. Learn independent Q on raw
  boards and on symmetry groups, imitation from the tactical rule's labels,
  and alternating Q on symmetry groups. Also break ties in the largest
  **lower** bound with alternating Q or imitation. All six tables or
  combinations use only the first corpus. Compare them to the online
  self-play table and its offline re-fit. Nine synchronous passes cover
  the maximum game depth. A win is +1, a loss −1 and a draw 0.
  No discount, shaping, private data, LLM or per-move cost.
* Check all 4,520 reachable nonterminal positions, weighting positions
  equally. Measure expected loss in minimax value, probability of lowering
  it and the worst expected score against a best response in each seat.
  Check every graph interval against independent search. These diagnostics
  are for fixed checkpoints only. Do not use them to select weights.
* Freeze the last checkpoint. Run all policies in both seats against
  uniform, tactical and exact-search opponents on the same 128 fresh
  random streams. Group by test stream, averaging the seat pair and
  four fits inside each block. Report paired mean differences from
  alternating Q with 95% percentile intervals, conditional on these fits.
  These seeds change tie breaks and exploration. Every game starts empty.
  Record variation across training fits separately.
* Primary comparisons are minimax loss and held-out score against
  tactical and exact-search play. A high score against an exploratory
  opponent alone is insufficient. Commit to the full sweep regardless
  of whether the most complex policy wins. All observed moves and terminal
  results must be replayable, with seeds and package versions recorded.

## Reproduction

Install [the optional extra](../../docs/pettingzoo.md). From the repository root run

```sh
actor-research duel --config experiments/duel/v1.json --output build/duel-v1
actor-research verify build/duel-v1
```

The study is offline and uses one CPU process. A full sweep includes 32,768
training games and 30,720 held-out games. Use a new directory on each run.
