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


## Choosing an audience during a watch

[Audience](../../runtime/actor_vigil/audience.py) is an optional policy for
both roles. It can compare a short list of listeners before deciding what
to say. A listener model is an ordinary civilian with the sender's memory
rule. Reconstruct it from only the public roster and up to 48 of the
sender's own receipts with evidence of mutual access. A speaker knows
their own words. A named addressee heard a delivered direct message.
A meeting includes the people known to be seated. An unseen bystander,
the sender's private sighting, and the listener's real thoughts or ballot
supply no evidence to this model.

The policy predicts how much one additional first-hand claim would increase
the listener's suspicion of the named person. Crossing the usual 0.64
threshold adds one unit of utility. A listener who made the same claim, or
already heard it from this source, gets zero. While choosing a mode, give
potential bystanders half weight because their movement can change delivery.
Prefer the quietest equally useful mode. Avoid a mode that would reach the
visible suspect. If an unidentified creature is in view, restrict testimony
to a direct aside. Alerts and calls for aid use separate rules. These are
estimates before speaking. The authority still determines who hears.

A marked traveller can make a false identification privately after collecting
a rune. They avoid recruiting anyone they saw close by at the time, anyone
already accusing them, and people who claim to be witnesses. A confirmed
account constrains the story at the meeting. A potential witness could
have missed the incident. This strategy can be wrong even about who saw it.

### Cost and equivalence

`python scripts/vigil_audience.py --samples 128 --output build/audience`
runs a deliberately dense synthetic control. For each of seven possible
listeners, compare six potential claims. The reference appends each
proposed receipt to a full replay of the corresponding shared history.
The optimized path evaluates evidence once per listener, skips history
logging and branches the resulting model for the six alternatives.
It never changes the held evidence. All 42 predictions matched exactly
in each of twelve conditions, including repeated and conflicting reports.
Identical estimates do not establish that a real listener was persuaded.

| Memory | No history | 8 statements | 48 statements |
| --- | ---: | ---: | ---: |
| Evidence | 2.54 → 1.24 | 4.96 → 1.39 | 13.31 → 2.12 |
| Reporting mixture | 3.35 → 2.21 | 11.79 → 3.69 | 25.75 → 5.35 |
| Recent reports | 0.69 → 0.32 | 1.80 → 0.39 | 7.10 → 0.46 |
| Direct sightings | 0.61 → 0.28 | 1.39 → 0.30 | 5.10 → 0.42 |

[Wall times](results/vigil-audience/profile.json) are p95 milliseconds
per set of 42, alternating implementation order after four warm-ups on
the M3 Pro while two four-seat matches ran locally. These are CPU-side
decisions for one actor. This excludes host transport, rendering, the
initial selection of known statements and the cost of running a model.
The in-game selector also caches estimates within a receipt revision.
[Configuration and equivalence](results/vigil-audience/report.json).
