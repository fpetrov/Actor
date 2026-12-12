# Return to an untried move

Follow-up after the [public reply study](../../docs/research/duel.md).
A single training stream left the second seat exploitable even after
4,096 uniform games. Test whether a curriculum that actively seeks
unknown actions can reach a robust policy more economically.

The design draws on the idea of revisiting a discovered state before
exploring further in [Go-Explore](https://arxiv.org/abs/1901.10995).
Here both training seats cooperate on a known reset, replaying legal
moves with observation checks. They cannot restore a snapshot, call a
search engine or query the environment for hidden information.

* Use three collection policies on identical training streams from four
  fresh ranges. Uniform samples legal cells. Local exploration samples
  any untried currently legal move when possible, else uniform. Return
  chooses an incomplete state with the shortest observed path, samples
  one missing action, follows the path to it and uses local exploration
  thereafter. The training partners both see this public plan.
* Set the maximum at 2,048 games per fit. Stop early only after observing
  every legal response at every discovered position (closed graph).
  Never add moves from the independent evaluator. If a planned return
  fails to discover a new edge, the run fails. Validate every edge and
  end state against real AEC observations.
* Evaluate the identical policy in all arms, using the greatest lower
  bound and breaking ties with alternating Q. Refit this policy after
  each fixed milestone using all data to date. Hold the final table
  constant once the graph closes. Measure unique actions, episodes,
  actual moves spent, replayed prefix moves and exact interval coverage.
  The main test is whether the lower of the two best-response scores
  from empty is zero and the complete reachable-state audit finds no
  suboptimal action in any fit.
* On fresh streams with the same three opponents, measure final utility
  for both seats as before. 4,608 test games, paired by test stream.
  Publish one learned action map for the first return fit. Compile from
  observed masks and estimated values before running exact checks, even
  if it fails. Require legal choices after reload. Any remaining
  unknown positions must be reported. A perfect small graph gives no
  guarantee for stochastic or partially observed games.

```sh
actor-research frontier --config experiments/frontier/v1.json --output build/frontier
actor-research verify build/frontier
```
