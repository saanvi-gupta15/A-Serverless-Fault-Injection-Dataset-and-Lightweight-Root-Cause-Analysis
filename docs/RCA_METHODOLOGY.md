# RCA Methodology — Blocks 3–4

**Status:** An interpretable, deterministic local heuristic, four simple baselines and a small measured evaluation are implemented. The results apply to this synthetic simulator and do not establish research novelty or production accuracy.

## Input boundary and candidate set

`python -m serverless_rca rca --features outputs/<id>.features.jsonl` validates exactly one `case-1` feature record, builds an observed execution graph, ranks a fixed candidate set, and saves `<id>.rca.json` exclusively. It never opens the label file or experiment configuration. Candidates are `api-handler`, `work-queue`, `order-worker`, `worker-admission`, `worker-initialization`, `downstream-call`, `payment-dependency`, `permission-policy`, `command-validator` and `event-router`. This same set is used by Block 4 baselines. A healthy case with no failed attempt, failure log or initialization delay returns `no-observed-incident` and an empty ranking.

## Graph evidence

Span nodes come from allowlisted correlated logs and retain their trace/request IDs and observed timestamp/duration. Work-message and outbox-event nodes come from persisted handoffs and retain the corresponding message/event and order IDs. A synchronous parent edge needs a known parent span and no asynchronous handoff identifier. An API→message→worker path requires the same persisted `message_id`; a worker→event→router path requires the same persisted `event_id`. Every edge retains its supporting ID as evidence. Parent IDs and timestamps alone cannot assert asynchronous causality. If log rotation removes a span, the graph omits that edge and reports the missing-log gap.

This graph is a map of **observed execution relationships**, not proof that a component caused a failure. It does not model all possible causal confounders or AWS trace semantics.

The resume calls this a *trace causal graph*. In this project, that phrase refers narrowly to supported execution and handoff relationships along a correlated trace. The RCA score uses a small graph-support term and separately weighs error and timing observations. The no-graph ablation tied the full ranker in the earlier synthetic study, so no measured accuracy gain from graph scoring is claimed.

## Provisional score

For each candidate, the transparent score sums these terms:

| Term | Current rule | Interpretation |
|---|---|---|
| Failed attempts | `4 × min(failed_attempts, 3)` for the operational stage named by its failure log; `order-worker` if the log is unavailable | Direct observed work failure; capped to avoid unbounded retry domination |
| Failure logs | `4 × min(failure_logs, 3)` where no work-attempt term applies | Observed error on another component or without attempt history |
| Initialization delay | `min(8, total_init_ms / max(cold_count,1) / 25)` | Cold-start latency symptom, including successful but slow work |
| Queue wait | If mean wait >100 ms, `min(1, log(1 + mean_wait/100))` | Backlog signal, capped below direct initialization evidence because sequential local processing can inflate queue age |
| Worker processing | If mean duration >100 ms, same capped log term | Slow execution signal, separate from queue wait |
| Graph support | At most 0.5 for explicit edges touching a failure span | Extra support from an observed handoff, not a causal proof |

The original queue cap was 2.0. The exploratory Block 4 run showed it outranked direct cold-initialization evidence in all three cold-start cases; the cap was changed to 1.0, then checked on fresh seeds. This is a visible post-observation change, not a pre-registered claim. Other terms remain fixed. Results sort by descending score, then alphabetically for stable ties. Each row includes score terms and human-readable evidence; missing observations and top-score ties are disclosed. Missing evidence can change a rank.

## Evaluation and limits

Current synthetic failures log the stage where an exception is raised. That is operational telemetry, not an injector target field, but it can make localization much easier than a real production incident. Fault category in attempt history is another strong diagnostic signal. The evaluator gives all methods the same candidate set and feature cases, writes predictions before opening labels, and reports Top-1/Top-3, MRR, per-fault results and simple fault classification. The `proposed-no-graph` ablation removes only the graph-support score. It tied the full method on the fresh-seed cases, so this benchmark shows no ranking benefit from that graph term. The graph still helps explain observed handoffs. Older cases with excluded legacy logs may fall back to the broad `order-worker` candidate and rank the fine-grained stage incorrectly. See [measured results](EVALUATION_RESULTS.md). No generalization or superiority claim follows from these small tests.

The four baselines are local diagnostic comparators: error-count, latency-only, graph-neighborhood and seeded-random. They are not exact adaptations or reimplementations of BARO, MicroRank or other [RCAEval methods](https://github.com/phamquiluan/RCAEval). Those methods require different data and evaluation protocols. Our comparison follows the [RCAEval paper's](https://arxiv.org/abs/2412.17015) general principle of matched RCA cases and explicit ranking metrics while staying within the approved local resource budget.

`tests/test_portfolio_experiment.py` also runs a complete, small two-seed cohort under Pytest: healthy control plus all six faults per seed, two orders per case. It checks trace continuity and graph handoffs, seals predictions before label scoring, and independently recomputes Top-1 from those saved predictions and labels. The observed 12/12 Top-1 is a **local synthetic measurement**. The test asserts only a lower regression bound, not a preprogrammed perfect answer; reruns print their actual score.

For a case with `L` log spans and `H` handoffs, current graph construction scans spans per handoff, so worst-case time is `O(L × H)` and memory is `O(L + H + edges)`; the 100-order run cap keeps this small. The ranker then scans a fixed candidate set and the bounded attempt/metric records.
