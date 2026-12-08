# Project Context

## Goal

Build a reproducible, local-first serverless fault-injection dataset and lightweight root-cause analysis project. The end product will simulate an event-driven order workflow, preserve six independently testable fault scenarios, record correlated telemetry, separate injector ground truth from RCA inputs, create causal execution graphs, explain component rankings, and evaluate against documented lightweight baselines.

This is a simulation inspired by API Gateway → Lambda → SQS/EventBridge → DynamoDB. It does not deploy to AWS and must not be described as actual AWS service usage.

## Student and audience

The project is a college academic deliverable and interview portfolio for an Amazon Support Engineer Intern application. Teach and demonstrate troubleshooting, Python, SQL, transactions, asynchronous processing, telemetry investigation, Windows PowerShell and Unix/Linux fundamentals as the implementation grows.

## Approved constraints

- Windows 11 laptop, 8 GB RAM; zero project budget (₹0).
- Approved checkout: `D:\Serverless-Fault-Injection-RCA\serverless-rca`.
- Preferred aggregate footprint ≤2 GiB; setup preflight stop 2.5 GiB; absolute ceiling 3 GiB.
- CPython 3.14.10 x64 and one `.venv`; approved pinned dependencies live in `requirements.txt`.
- No unapproved installations, paid services, AWS resources, Docker, OpenTelemetry SDK, heavyweight monitoring, NetworkX, Pandas, pretrained model, or full RCAEval environment.
- Workload caps: 100 orders/run, concurrency 5, 25 MiB/run output, 100 MiB DB, 5 MiB per log ×3, outputs directory 250 MiB. Preflight before writes; never auto-delete or overwrite results.

## Four development blocks

1. **Application and workload foundation:** healthy order flow, persistence, work queue, worker, outbox/router, correlation, bounded load generation.
2. **Fault injection and observability:** throttling, timeout, cold-start storm, downstream 5xx, local IAM denial, poison message; richer logs/metrics/traces.
3. **Dataset and RCA:** schemas, separate labels, exports, execution graphs, interpretable rankings and evidence explanations.
4. **Evaluation and final product:** fair lightweight baselines, ranking/classification metrics, per-fault reporting, charts, demo, final review.

Simultaneous faults and a dashboard are extensions. They must fit the core model without a redesign.

## Current milestones — Blocks 1–4

Implemented: a local FastAPI order interface, SQLite order/work-command transaction, leased worker, idempotency by `message_id`, outbox, local event router/subscriber, subscriber deduplication by `(subscriber_id,event_id)`, bounded JSON logs, healthy workload runner, six independent local fault scenarios, bounded retries/DLQ/quarantine and audited one-time replay, experiment identity and compact metrics. Block 3 added separate feature/label exports, explicit-handoff execution graphs and an explainable operational-stage ranker. Block 4 added four lightweight baselines, a no-graph ablation, sealed prediction evaluation, per-fault metrics, a bounded PowerShell demo and a dependency-free SVG chart. Finalization added injection intervals to new separate ground-truth labels, stronger case validation, a selected-file cleanup preview, fresh-clone instructions and a final evidence review. The fixed-resume alignment adds capacity-based local throttling, logical worker-slot cold delays, a local principal/action/resource policy check, trace identifiers on graph nodes and a complete Pytest-measured six-fault cohort.

Verified: see `docs/IMPLEMENTATION_LOG.md` for actual test, lint, HTTP smoke-check, workload and storage measurements.

Not implemented: dashboard, simultaneous-fault experiments or AWS deployment (not a core requirement). The measured Block 4 results are limited to small synthetic cases from one simulator; see `docs/EVALUATION_RESULTS.md` before making any performance claim.

## Primary references

- `docs/PRODUCT_REQUIREMENTS.md`
- `docs/SYSTEM_ARCHITECTURE.md`
- `docs/DATA_FLOW.md`
- `docs/TECHNICAL_DECISIONS.md`
- `docs/TESTING_STRATEGY.md`
- `docs/LEARNING_NOTES.md`
- `docs/IMPLEMENTATION_LOG.md`
- `docs/EVALUATION_RESULTS.md`
- `docs/FINAL_REVIEW.md`
- `docs/RESUME_EVIDENCE.md`
