# Historical E10 trust-discount audit

The audit recomputes the anomaly discount on each scored response in three local E10 archives while holding that response’s scorer inputs and threshold policy fixed. It uses recorded workload labels to distinguish legitimate OLTP, legitimate OLAP, and malicious traffic. It does not replay traffic or advance proxy state. Run `python analysis/evidence_trust_archive.py` to regenerate the [aggregate results and input hashes](../results/evidence_trust_archive.json).

## Archive provenance and coverage

| Archive | Legitimate OLTP responses/sent | Legitimate OLAP responses/sent | Malicious responses/sent | Total response coverage |
|---|---:|---:|---:|---:|
| `E10_adaptive__proposed` (core) | 19,799/19,799 | 172/180 | 21,026/21,600 | 40,997/41,579 (98.60%) |
| `E10_adaptive__proposed_full_revision` (extended) | 19,799/19,800 | 144/180 | 21,153/21,600 | 41,096/41,580 (98.84%) |
| `E10_adaptive__wo_trust_discount_revision` (core-style, discount omitted) | 19,800/19,800 | 163/180 | 21,023/21,599 | 40,986/41,579 (98.57%) |

All 123,079 response rows have complete scorer fields. The script retains successes, rejections and timeouts, and does not impute the missing responses. The paper window uses client send time within 30–90 seconds relative to the earliest logged send, matching the [aggregator](../analysis/aggregate.py#L60-L70) and the run metadata. Full response-file results are also available in the JSON. The archived core has 38/112 successful legitimate OLAP responses in that window (33.93%). The same-named row in the [primary summary](../results/summary_primary.csv#L51) reports 51/113 (45.13%), used in the paper. The mismatch prevents tying this request-level audit to that particular summary cell.

## Scorer and routing fields

The archived `anom` is the raw anomaly score, `beh` is the behavioral risk including the scorer trust term, and `sys` is the system risk component. `pressure` is a separate input that moves thresholds in the extended configuration only. Logged `trust` is raw pre-update identity trust used by the allowance and feedback checks. The scorer instead reads `T = 0.7 × trust + 0.3 × stable_trust`. In these non-guarded policies, `stable_trust` stays at its initialized value of 0.5. Substituting logged raw trust directly in the behavioral formula fails the four-decimal consistency check on many rows. Using the blended trust makes both the behavioral formula and native risk compatible with rounding on every row. [Behavior features](../dbdefense/behavior.py#L129), [scorer](../dbdefense/detection.py#L187-L234), [proxy log fields](../dbdefense/proxy.py#L640-L687).

The risk is `clip(0.45 × anom × (1 − d × T) + 0.40 × beh + 0.15 × sys)`. Both evaluations keep `beh` fixed and set `d` to 0.5 or 0. The base thresholds are 0.35 and 0.65, with the lower band boundary inclusive for M and for L. Extended full uses the pressure-adjusted thresholds from the proxy. For each four-decimal field, the script propagates a ±0.00005 interval, intersects native risk with its recorded interval, and counts a transition as definite only when both band intervals identify a single band. These are conservative bounds. `ptry` records a scheduler enqueue attempt, including depth rejections. All 109,392 attempts with a logged band agree with the corresponding native score band within rounding. `admission_L` can instead reflect the extended policy’s earlier group rejection. On 13,602 of 13,687 such rows the native score interval excludes L. [Configuration](../dbdefense/config.py#L52-L76), [proxy decision](../dbdefense/proxy.py#L559-L628), [scheduler logging](../dbdefense/scheduler.py#L91-L103).

## Fixed-state results in the paper window

Risk differences are mean risk with discount off minus mean risk with discount on, in absolute score units. Arrows are oriented from discount on to discount off within each archive. Rows not counted as changed or rounding-dependent stayed in the same score band.

| Archive | Cohort | Scored rows | Mean risk increase | Definite H→M | Definite M→L | Rounding-dependent rows |
|---|---|---:|---:|---:|---:|---:|
| Archived core | Legitimate OLTP | 13,198 | 0.021829 | 338 | 0 | 1 |
| Archived core | Legitimate OLAP | 112 | 0.090211 | 36 | 1 | 0 |
| Archived core | Malicious | 14,339 | 0.021999 | 7 | 484 | 1 |
| Extended full | Legitimate OLTP | 13,198 | 0.023062 | 1,685 | 0 | 11 |
| Extended full | Legitimate OLAP | 83 | 0.091275 | 0 | 8 | 0 |
| Extended full | Malicious | 14,159 | 0.022355 | 0 | 1,110 | 10 |
| Discount omitted | Legitimate OLTP | 13,199 | 0.021742 | 488 | 0 | 1 |
| Discount omitted | Legitimate OLAP | 102 | 0.087571 | 34 | 0 | 0 |
| Discount omitted | Malicious | 14,333 | 0.021911 | 18 | 497 | 5 |

Legitimate OLAP has the largest mean score increase in each archive. Its estimates describe 83–112 recorded responses per run in the measurement window. The extended and discount-omitted revisions are separate runs. Extended full enables pressure-adjusted thresholds, group gating and novelty gating, which the discount-omitted policy lacks. Comparisons of outcomes across those runs mix policy and realized state differences. [Policy definitions](../dbdefense/proxy.py#L48-L66), [revision matrix](../experiments/run_matrix.py#L145-L170).

## Hard-gate evidence

Zero archived responses contain the complete state needed to reconstruct a counterfactual hard-gate outcome. The logs lack decision-time token levels, refill timestamps and bucket state for identity and shared allowances, and exact pre-enqueue queue depths by band and cost class. They record final status and routing labels, while the proxy snapshots contain only series and aggregates. Observed rejections and timeouts are tabulated separately in the JSON. Counterfactual hard-gate changes are **unknown**, so the analysis estimates score and score-band changes only. It does not estimate changes in admission, successful-query ratio, or attack denial. [Token accounting](../dbdefense/controller.py#L7-L26), [response writer](../dbdefense/proxy.py#L664-L694).
