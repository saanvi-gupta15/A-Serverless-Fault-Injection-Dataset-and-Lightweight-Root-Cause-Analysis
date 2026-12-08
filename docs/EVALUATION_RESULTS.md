# Evaluation Results — Block 4 local simulation

**Status:** Two small local evaluations were run on 2026-12-07. The first was exploratory; the second used fresh seeds after one documented score-rule revision. These are synthetic in-system results, not AWS or external-system accuracy claims.

## Protocol and definitions

Each evaluation used three predeclared seeds, two orders per case, concurrency one, and seven cases per seed: one healthy control plus each of the six single-fault scenarios. Thus each has 18 fault cases and three healthy controls. Transient faults used the default one-shot injection; this experiment did not study persistent faults or manual replay. Cold starts used the default 35 ms simulated initialization and 100 ms deadline.

All five ranking methods and the no-graph ablation received the same versioned **feature** cases and ten candidate components. The evaluator wrote the complete label-free prediction file to a unique path and flushed it before opening label files. It then joined by case ID. A report records the prediction file's SHA-256. No method sees injector scenario, target, mode or ground-truth component.

- **Top-1 / Top-3:** fraction of fault cases whose labelled component appears in the first one / three positions; an abstention scores zero.
- **MRR:** mean of `1/rank` for the labelled component, with zero for an abstention.
- **Fault-class accuracy:** fraction of fault cases whose observed-symptom classifier names the injected class.
- **Detection sensitivity / healthy specificity:** fractions of fault cases marked incident / healthy cases marked no observed incident.
- **Wilson 95% interval:** a descriptive binomial interval around Top-1. These cases share one simulator, so the interval must not be read as uncertainty across independent production systems.

The [RCAEval paper](https://arxiv.org/abs/2412.17015) and [official repository](https://github.com/phamquiluan/RCAEval) motivate matched-case, multi-source RCA evaluation. Our four simple comparators are **local diagnostic baselines**, not reproductions or numerical comparisons with RCAEval's published algorithms/datasets.

| Comparator | Signal used |
|---|---|
| Error-count | Failure log count by observed component, with worker-attempt fallback if logs are missing |
| Latency-only | Mean logged operation duration, queue wait and initialization delay |
| Graph-neighborhood | Number of explicit graph edges touching failure spans |
| Seeded-random | Deterministic shuffled candidate order from the saved case seed and ID; chance reference |
| Proposed-no-graph | Same proposed score with its graph-support term removed; ablation |

## Exploratory run: seeds 11, 23, 37

The initial proposed ranker achieved Top-1 **15/18 (0.8333)**, Top-3 **18/18 (1.0000)** and MRR **0.9167**. It missed all three cold-start cases: sequential processing inflated queue wait, and the indirect queue signal outranked the direct initialization-delay signal. The original sealed report remains under `outputs/eval-41fcffde739849e5.*` locally. After examining this failure, the queue-wait score cap changed from 2.0 to 1.0. This is a documented post-observation design revision; the exploratory cases are **not** independent validation of that rule.

## Fresh-seed confirmation: seeds 41, 53, 67

The revised rule was evaluated on newly generated cases. Local report: `outputs/eval-ee79dfda561c43d9.report.json`; chart and summary are also preserved as small [portfolio samples](samples/block4_confirmation_report.json), [CSV](samples/block4_confirmation_summary.csv), and [SVG chart](samples/block4_confirmation_chart.svg). The local sealed prediction file's SHA-256 is recorded in the report.

| Method | Top-1 | Top-3 | MRR | Descriptive Top-1 Wilson 95% interval |
|---|---:|---:|---:|---:|
| Proposed | 18/18 (1.0000) | 18/18 (1.0000) | 1.0000 | 0.8241–1.0000 |
| Proposed without graph | 18/18 (1.0000) | 18/18 (1.0000) | 1.0000 | 0.8241–1.0000 |
| Error-count | 15/18 (0.8333) | 15/18 (0.8333) | 0.8500 | 0.6078–0.9416 |
| Graph-neighborhood | 15/18 (0.8333) | 15/18 (0.8333) | 0.8500 | 0.6078–0.9416 |
| Latency-only | 0/18 (0.0000) | 12/18 (0.6667) | 0.3722 | 0.0000–0.1759 |
| Seeded-random | 3/18 (0.1667) | 7/18 (0.3889) | 0.3484 | 0.0584–0.3922 |

The proposed method ranked the labelled stage first in **3/3 cases for each fault**: throttling, timeout, cold-start storm, downstream 5xx, IAM denial and poison message. The simple fault classifier named the injected class in 18/18 fault cases; incident detection was 18/18 and healthy specificity was 3/3. This classifier relies on explicit synthetic failure categories, so those numbers do not show general fault recognition. The no-graph ablation tied the proposed method on all ranking metrics: **the graph term did not change ranks in this experiment**. The graph still records handoff evidence for investigation, but this experiment provides no measured ranking benefit from that term.

## Interpretation and limits

The confirmation is a small, controlled demonstration of a working pipeline. All cases came from one local simulator with explicit error-stage logs; a real incident may hide the failing stage or propagate an error to another component. Seeds reproduce workload inputs and retry jitter, while IDs, scheduling and timings vary. There was no external-system holdout, simultaneous-fault case, noisy/missing-telemetry stress test, or statistical test of superiority. The score cap was revised after inspecting the exploratory results, then checked once on fresh seeds. Do not describe 18/18 as general accuracy or claim research novelty. The ranking baselines are intentionally lightweight and do not reproduce RCAEval methods.

## Pytest portfolio cohort after fault-model refinement

The separate `tests/test_portfolio_experiment.py` protocol uses fixed seeds **101 and 211**, two orders per case, and for each seed one healthy control plus all six faults. It runs actual local workloads, exports label-free features and separate ground truth, seals predictions, and then scores them. The test independently recounts Top-1 hits from saved predictions and labels. Its observed run printed **12/12 Top-1 fault cases** and all **2/2 healthy cases abstained**. The same focused test printed 12/12 on a prior run during refinement. The full 48-test suite passed after the final code changes.

This Pytest cohort provides direct reproducible evidence for the fixed resume's local diagnostic-accuracy wording. It is smaller than the 21-case CLI studies above, uses the same synthetic simulator, and has no independent-system holdout. The refined local throttle, logical cold worker slots and permission rule change the simulator; the earlier CLI results remain historical and must not be presented as a post-refinement benchmark. The graph-ablation finding above also remains a limit on claims about graph-derived accuracy.
