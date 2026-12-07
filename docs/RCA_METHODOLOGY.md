# RCA Methodology — Block 3

**Status:** An interpretable, deterministic local heuristic is implemented. No accuracy, novelty or improvement claim has been measured. Baselines and research-style evaluation remain Block 4.

## Input boundary and candidate set

`python -m serverless_rca rca --features outputs/<id>.features.jsonl` validates exactly one `case-1` feature record, builds an observed execution graph, ranks a fixed candidate set, and saves `<id>.rca.json` exclusively. It never opens the label file or experiment configuration. Candidates are `api-handler`, `work-queue`, `order-worker`, `worker-admission`, `worker-initialization`, `downstream-call`, `payment-dependency`, `permission-policy`, `command-validator` and `event-router`. This same set will be used by Block 4 baselines. A healthy case with no failed attempt, failure log or initialization delay returns `no-observed-incident` and an empty ranking.

## Graph evidence

Span nodes come from allowlisted correlated logs. Work-message and outbox-event nodes come from persisted handoffs. A synchronous parent edge needs a known parent span and no asynchronous handoff identifier. An API→message→worker path requires the same persisted `message_id`; a worker→event→router path requires the same persisted `event_id`. Every edge retains its ID as evidence. Parent IDs and timestamps alone cannot assert asynchronous causality. If log rotation removes a span, the graph omits that edge and reports the missing-log gap.

This graph is a map of **observed execution relationships**, not proof that a component caused a failure. It does not model all possible causal confounders or AWS trace semantics.

## Provisional score

For each candidate, the transparent score sums these terms:

| Term | Current rule | Interpretation |
|---|---|---|
| Failed attempts | `4 × min(failed_attempts, 3)` for the operational stage named by its failure log; `order-worker` if the log is unavailable | Direct observed work failure; capped to avoid unbounded retry domination |
| Failure logs | `4 × min(failure_logs, 3)` where no work-attempt term applies | Observed error on another component or without attempt history |
| Initialization delay | `min(8, total_init_ms / max(cold_count,1) / 25)` | Cold-start latency symptom, including successful but slow work |
| Queue wait | If mean wait >100 ms, `min(2, log(1 + mean_wait/100))` | Backlog signal, lower weight because it can be downstream of another fault |
| Worker processing | If mean duration >100 ms, same capped log term | Slow execution signal, separate from queue wait |
| Graph support | At most 0.5 for explicit edges touching a failure span | Extra support from an observed handoff, not a causal proof |

The thresholds and weights are engineering starting points for the small local simulation. They were not fitted to labels. Results sort by descending score, then alphabetically for stable ties. Each row includes score terms and human-readable evidence; missing observations and top-score ties are disclosed. Missing evidence can change a rank. The score is deliberately simple enough to inspect and compare fairly with lightweight baselines in Block 4.

## Limits and planned evaluation

Current synthetic failures log the stage where an exception is raised. That is operational telemetry, not an injector target field, but it can make localization much easier than a real production incident. Fault category in attempt history is another strong diagnostic signal. Block 4 must report these benchmark limitations, give the same observed stage and category evidence to fair baselines, split control/treatment cases by seed where appropriate, and compute actual top-k, mean reciprocal rank, per-fault and applicable fault-classification results. Predictions must be saved before labels are joined. No generalization or superiority claim follows from the present tests. Older cases with excluded legacy logs may fall back to the broad `order-worker` candidate and rank the fine-grained stage incorrectly.

For a case with `L` log spans and `H` handoffs, current graph construction scans spans per handoff, so worst-case time is `O(L × H)` and memory is `O(L + H + edges)`; the 100-order run cap keeps this small. The ranker then scans a fixed candidate set and the bounded attempt/metric records.
