# Public replies and learning from an external game

**Knowing whose turn comes next mattered more than adding data to the same
independent controller.** On the same 4,096 uniform games per fit, sharing
symmetric decisions reduced strategic errors from 30.69% to 6.77%.
Switching the Bellman continuation to the opponent's perspective brought
that to 0.68%. Guarding against missing replies, with the imitation model
as tie breaker, reached 0.06%. Even that agent had an exploitable opening
as second player in one of the four fits.

[Fixed design and commands](../../experiments/duel/README.md) ·
[Full results by training block](results/duel-v1/report.json) ·
[Source and journal hashes](results/duel-v1/manifest.json) ·
[Adapter](../pettingzoo.md)

## How to read the scores

We used [PettingZoo Tic Tac Toe](https://pettingzoo.farama.org/environments/classic/tictactoe/)
through two separate Actor controllers and queues for every match.
The [study](../../runtime/actor_research/duel.py) checks both seats'
receipts, moves, masks, rewards and final results. A second pass joins
each move string to its expected seat, seed, opponent and fit, recomputes
results and checks every control move against the declared opponent.
An [independent search](../../runtime/actor_research/board.py) checks all
4,520 reachable nonterminal positions and all 16,167 possible moves in
those positions. No search results train the policies. Perfect search is
available to the evaluator and one evaluation opponent only.

Regret is optimal utility minus the value after the agent's choice, with
perfect play thereafter. An error means any positive regret. Average over
uniform positions, then four fits. The final three columns give mean
held-out utility (+1, 0, −1). Each includes 1,024 games, with both seats
and all four fits on the same 128 test streams. All games start empty.
The tactical opponent prioritises an immediate win, a block, the centre
and then corners. The search opponent samples uniformly among equally
optimal choices.

| Policy | Regret | Error % | vs random | vs tactical | vs search |
| --- | ---: | ---: | ---: | ---: | ---: |
| Uniform moves | .6476 | 42.04 | .000 | −.910 | −.875 |
| Tactical rules | .0491 | 4.73 | .910 | .000 | −.113 |
| Independent Q | .4615 | 30.69 | .406 | −.812 | −.805 |
| Independent Q with symmetries | .0895 | 6.77 | .893 | −.515 | −.467 |
| Imitation of tactical moves | .0489 | 4.71 | .901 | .000 | −.031 |
| Alternating Q | .0091 | .68 | .878 | .112 | −.180 |
| Bounds then alternating Q | .0053 | .39 | .882 | .130 | −.055 |
| Bounds then imitation | .0006 | .06 | .906 | .000 | −.008 |
| Online alternating self-play | .1129 | 7.46 | .855 | .000 | −.172 |
| Offline re-fit of self-play | .1173 | 7.41 | .875 | .051 | −.192 |

The strongest policy depends on the goal. Guards with Q gained +.018
against tactical play over alternating Q (paired 95% interval +.011
to +.025). Guards with imitation gave up .112 against the same opponent
(−.148 to −.076), while gaining .172 against search (+.162 to +.183).
We resample held-out streams with both seats and all four fitted policies
inside each block. Training variation is separate. The +.125 shift for
bounds with Q versus alternating Q against search has a point interval
because every test stream had the same paired difference. **The entire
gain is from fit 70000.** Reading it as certainty after retraining would
be a mistake.

## Why near-perfect play still lost

The search opponent optimises its own minimax outcome and randomises
ties. An adversarial best response instead minimises the expected value
of this *particular* policy at every opponent node, including ties. It
knows the distribution over legal choices without seeing a future draw.
On fit 70000, search scored a mean −.031 for the agent using bounds and
imitation. A best response could force a loss whenever this agent went
second. The other three fits could secure at least a draw from either
seat. The unrestricted tactical policy can also be beaten as second.
This distinction is why a small average error rate and an apparently
strong head-to-head score do not establish a solved strategy.

The [partial graph](../../runtime/actor_autonomy/bounds.py) merges rotations
and reflections, including equivalent actions on symmetric positions.
At 128, 512, 2,048 and 4,096 uniform games it resolved 11.53%, 40.14%,
89.35% and 99.27% of all legal move values respectively. Every interval
contained the exact value. An unobserved reply can still lie on a crucial
line. Both online self-play and its offline re-fit had much higher regret
than alternating Q on uniform experience. That is evidence to investigate
how the agent seeks out unexplored situations.

## Applicability and reproduction

This is the small deterministic, alternating case of learning against
another player. [Bai et al.](https://arxiv.org/abs/2006.12007) analyse
self-play in a broader Markov-game setting. Our tables use the sign of
a public one-ply continuation with a single next mover. They do not
implement Nash V-learning. The interval check adapts the pessimistic
and optimistic values of [Cazenave and Saffidine](https://www.lamsade.dauphine.fr/~cazenave/papers/mcsolver.pdf)
to an observed acyclic graph without online search. Private or simultaneous
games do not satisfy these assumptions. For those, the SDK links rewards
to the same player's next observation. The [RPS test](../../runtime/tests/test_pettingzoo.py)
checks that boundary explicitly.

The first complete sweep used Python 3.12.3 on arm64 with PettingZoo 1.28.0.
It ran 32,768 training and 30,720 evaluation games in [171.10 seconds](results/duel-v1/profile.json)
including fitting, exhaustive checks and rescoring. The repeat took 173.02 s.
Both ran while two local Vigil rooms were active. Configuration, training
journal, held-out journal and report matched byte for byte. The timings
vary. Compare the regenerated file hashes to `omitted_sha256` after running
the [commands](../../experiments/duel/README.md). Version `282587f` contains
the runner. The stored report covers the first sweep only.
