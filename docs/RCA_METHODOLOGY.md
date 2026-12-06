# RCA Methodology — Planned (Block 3)

**Status:** Not implemented. No method performance or novelty claim is made.

The project will implement an interpretable, deterministic component-ranking method over observed execution evidence. Candidate signals in the approved requirements include error records, latency and queue-wait contribution, symptom overlap, execution relationships, asynchronous position, and failure propagation. Explanations must name evidence and disclose missing or ambiguous data.

Before implementation, define the candidate component set and label-free input, score terms, normalization, tie handling, explanation format, and complexity. Consider simple error-count, latency-contribution, graph-neighborhood, random, or majority baselines. Select only baselines that use the same cases, candidate set, and available telemetry. Do not expose injector labels to any ranker.
