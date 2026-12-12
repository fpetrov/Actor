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

## Actively return to a missing reply

The [follow-up protocol](../../experiments/frontier/README.md) changed only
how the two training seats sought experience. They shared the initial
position, public action masks and the training goal. Every return used
normal moves through two independent controllers. A mismatched position
or mask invalidates the path. There is no simulator snapshot or search
engine in the learner. [Frontier](../../runtime/actor_autonomy/explore.py)
stores a short observed path per public position. The next plan visits an
incomplete position and tries a missing edge, then explores locally.
[Go-Explore](https://arxiv.org/abs/1901.10995) motivated returning to a
discovered state before seeking something new.

Four fresh fits per method. Every method trains the same bounded Q policy,
with one record per distinct deterministic edge. Stop after 2,048 episodes or
once all known positions have complete masks and every outgoing move is
observed. Search evaluates the frozen choices only.

| Collection rule | Games per fit | Complete graphs | Legal values resolved at 512 games | Final suboptimal choice probability | Losses to search / 512 |
| --- | --- | ---: | ---: | ---: | ---: |
| Uniform cells | 2,048 each | 0/4 | 39.93% | 2.05% | 7 |
| Untried legal moves here | 1,402–2,048 | 3/4 | 64.91% | 0 | 0 |
| Return to a missing reply | 638 each | 4/4 | 66.87% | 0 | 0 |

[Results](results/frontier-v1/report.json) · [Recorded hashes](results/frontier-v1/manifest.json) · [First learned table](results/frontier-v1/moves.json)

Return used 4,877–4,890 real moves per fit, including 2,419 to replay
prefixes. It covered all 627 canonical nonterminal states and 2,096
state-action groups. This count of games is empirical. We do not claim
it is minimal. Local exploration missed an edge in one fit but produced
the same final choices. Against uniform moves the fully covered policy
had 440 wins, 72 draws and zero losses. Uniform training actually had
more wins (454) and three losses. The score measures something different
from the ability to avoid a forced loss.

The move table is compiled **before** exhaustive grading from observed
positions, ranking by the lower bound first and Q second. The test
[reloads it](../../runtime/tests/test_research_frontier.py), checks that all
positions are covered, and verifies that the entire selected set matches
the best moves on every reachable decision. This fixes the earlier
second-player vulnerability on this game. Try two independent seats
using the archived data after installing the [optional extra](../pettingzoo.md).

```sh
python examples/pettingzoo/play.py --moves docs/research/results/frontier-v1/moves.json
```

The full follow-up used 17,823 training and 4,608 held-out games in 60.03 s.
On a second run (60.89 s), the configuration, both journals, learned table
and report matched byte for byte. Use runner `7d14fa9`. The strategy relies
on a small deterministic public graph with a repeatable start and control
of both seats during training. In Vigil, a player cannot replay a public
opening against an independent hidden role. Reuse the idea of measuring
missing opportunities there, without sharing routes or hidden data.

## When should agents decide simultaneously?

The two players in [Rock Paper Scissors](https://pettingzoo.farama.org/environments/classic/rps/)
can choose at the same time. We compared the AEC and
[Parallel](https://pettingzoo.farama.org/api/parallel/) interfaces in
PettingZoo 1.28.0. This particular parallel environment wraps the same
AEC game. The [conversion rules](https://pettingzoo.farama.org/api/wrappers/pz_wrappers/)
matter. Both policies have to be able to act from the previous joint
observation. Do not apply this conversion to alternating Tic Tac Toe.

We used [the two adapters](../pettingzoo.md#simultaneous-choices) with
separate seeded policies. On the first round each seat draws a random
gesture. On later rounds a private coin toss decides whether to draw
again or answer the opponent's last gesture. An independent payoff
calculation checks the previous gesture, legal set, action, immediate
reward, total, owner and end flags on every turn. Waiting on another
seat can change wall time. It must never reveal a current move early.

[Twenty seeds](../../experiments/simultaneous/v1.json) crossed five
conditions and both APIs, with 24 rounds per game. Each condition
occupied each position four times. Each API ran first on ten seeds per
condition. After four uncounted warmups the [200 games](results/simultaneous-v1/report.json)
passed all 9,600 decision checks. Every game hit the round limit. No
winner was inferred. A second run matched the report byte for byte.

| Policy and delay per seat | AEC median ms | Parallel median ms | Mean paired saving in ms, 95% interval |
| --- | ---: | ---: | ---: |
| Director, no added wait | 13.82 | 14.12 | −0.13 [−1.48, 1.24] |
| Async selector, no added wait | 1.57 | 2.04 | −0.43 [−0.52, −0.33] |
| Async selector, 5 and 5 ms | 270.75 | 135.88 | 134.77 [134.12, 135.42] |
| Async selector, 9 and 1 ms | 267.27 | 239.10 | 28.45 [27.31, 29.57] |
| Async selector, 1 and 9 ms | 267.71 | 238.78 | 28.62 [27.69, 29.62] |

The [timing samples](results/simultaneous-v1/profile.json) cover play
after reset and before the trace audit. We resampled 20 paired games in
each row 2,000 times. The equal-delay case overlapped 132.49 ms of
selector time per game at the median. Its repeat took 270.26 and 135.93
ms. With one slow seat there was only about 28 ms to overlap. Direct
selectors without an added wait paid a small extra cost. When using
Directors, the last truncation left a median of 46 confirmed jobs for
48 executed decisions on both paths. Use the turn history for rewards.

The wait is simulated cancellable I/O. No provider, GPU or network was
timed. This measures the opportunity to overlap independent requests.
Actual batching, shared inference queues and blocking host calls can
change the result. These are measurements on one machine while native
Vigil rooms were running. Use the [runner](../../runtime/actor_research/simultaneous.py)
to measure the target machine. A replay checks the deterministic report
and recomputes timings independently.

```sh
actor-research simultaneous --config experiments/simultaneous/v1.json --output build/simultaneous
actor-research match docs/research/results/simultaneous-v1 build/simultaneous
```
