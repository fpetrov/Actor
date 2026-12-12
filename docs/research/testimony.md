# Private evidence and source reliability

[Implementation](../../runtime/actor_autonomy/beliefs.py) · [controlled generator](../../runtime/actor_research/testimony.py) · [base results](results/testimony-v1/report.json) · [second split](results/testimony-shift/report.json) · [related research](literature.md)

## Model contract

Use a new `Beliefs` or `Mixture` per ordinary observer and round, for a game known to have **exactly one** hidden role among the supplied candidate identities. Use only an eligible roster known to the observer. Known bystanders can report events without being eligible for that role. Opaque IDs are local to the game adapter. A player in the hidden role already knows the answer. A separate model of another observer must only be fed evidence they could have received. Emulating their beliefs does not authorize reading their runtime.

```python
from actor_autonomy.beliefs import Evidence, Incident, Mixture

observer = Mixture("me", "watch7", ("a", "b", "c"))
glint = Incident("square.42", "b", hit=.76, false_alarm=.18)
shift = observer.record(Evidence("me", "watch7", "r1", glint, "a", True, "claim"))
observer.record(Evidence("me", "watch7", "r2", glint, "c", True, "relay"))
observer.record(Evidence("me", "watch7", "r3", glint, "me", False, "observed"))
print(observer.event(glint.key), observer.trust("a"), observer.posterior())
```

Identity, witness status, observation quality, grouping key and receipt must come from the adapter. A participant's text cannot declare an observation verified. The ledger stores first-hand claims separately from observations. Receipts are idempotent. Repeated assertions by one person do not contribute again, switched stories are flagged, attributed quotations are inert and a changed receipt fails. A direct observation fixes **the event**, which can still be weak evidence about the role. Disagreement with a reliable observation can affect the speaker's credibility. No ledger is a verdict.

For a role hypothesis H, incident E has a Bernoulli prior with the hit rate if the target is H, otherwise the false alarm rate. Reports R have fidelity q conditional on sender and H. Sum over both possible E values once per incident. Multiply independent incident factors and normalize across H in log space. Apply a direct observation by retaining only its event term. `Mixture` also averages the posterior over possible game-long fidelities of the hidden role, weighted by the marginal evidence. The prior on hypotheses is uniform. Bounds are 64 other people, 256 incidents, 1,024 receipts and eight fidelity values. A full ledger refuses further evidence. The adapter owns lifetime and truncation reporting.

## Experiment

```sh
actor-research testimony --config experiments/testimony/v1.json --output build/testimony
actor-research testimony --config experiments/testimony/shift.json --output build/testimony-shift
```

768 paired scenes per condition, ten incidents, five candidates and one ordinary observer. The base and follow-up use disjoint seeds. For each target, two sources give reports, one repeats their own and two others echo the first. With probability .28 the observer saw the event. Ordinary speakers report accurately with probability .86. The latent hit and false alarm rates are .76 and .18. In `matched` the hidden role has .25 fidelity. `truthful_adversary` changes it to .80. `hidden_echoes` disguises both echoes as original reports. The second split tries .47 throughout and .93 switching to .21 halfway. These are **synthetic assumptions**. They are not estimates of actual Vigil players.

Lower multiclass Brier is better. The score sums squared errors across all five identities. Direct uses only observed events. Independent miscounts every report as independent. Shared groups evidence with the marginal speaker fidelity .738. Roles assumes .25 for the adversary and .86 otherwise. Cautious assumes .55 and .86. Mixture averages .25, .55 and .80. Two generator values lie exactly on the grid. We added mixture after observing the weakness under truthful play, then checked two new situations.

| Situation | Direct | Independent | Shared | Roles | Cautious | Mixture |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Matched | .667 | .664 | .509 | .151 | .180 | .177 |
| Truthful adversary | .667 | .609 | .483 | .708 | .537 | .508 |
| Hidden echoes | .667 | .664 | .563 | .469 | .438 | .454 |
| Mixed, second split | .667 | .652 | .494 | .302 | .283 | .289 |
| Switch, second split | .667 | .640 | .486 | .412 | .348 | .359 |

The first three conditions were replayed twice. Both aggregate and 11,520 per-scene rows matched byte for byte. The second split has 9,216 rows. Each report includes scene-paired bootstrap intervals, log loss, fractional top-one ties, confidence, Brier for future source fidelity and factual report consistency, false-report detection precision and recall at .5, and pre/post shifts for both accuser and subject. Detection scores use the two original reports per incident, even under hidden echoes. False statements include mistakes. Intention cannot be inferred from ground truth alone.

When the adversary usually told the truth, mixture still lost to shared by .025 Brier, paired 95% interval [.004, .046]. With a change of strategy it beat shared by .127 [−.150, −.105] in signed difference. Cautious slightly beat mixture on **both** new conditions. In matched scenes mixture increased suspicion of a marked accuser by .100 on average, while shared decreased it by .018. Explicit source modeling can prevent reflexive trust, but misspecified fidelity can misidentify a truthful adversary. The conservative response in a real game is to treat a claim as a reason to investigate, require corroboration before acting and keep an abstention option. Anonymity, strategic silence and undisclosed common causes remain important limits.

A local M3 Pro timing sample over 4,611 applied updates (matched seeds 800–999, 10 events, `perf_counter_ns` around `Observer.apply`, including Python overhead) gave median / p95 of 4.4 / 5.2 µs for Roles and 20.9 / 24.6 µs for Mixture. This measures small ledgers in isolation. It excludes networking, frame projection and text interpretation.
