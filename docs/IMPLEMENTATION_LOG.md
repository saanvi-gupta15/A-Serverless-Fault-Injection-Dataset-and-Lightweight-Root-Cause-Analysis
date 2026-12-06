# Implementation Log

## 2026-12-06 — Block 1 initial implementation

### Approved scope

Healthy local order flow only. No fault injection, RCA, generated dataset, dashboard, OpenTelemetry SDK, or AWS resources. The six fault scenarios and later data/RCA/evaluation blocks remain in the product scope.

### Implemented

- FastAPI request interface and basic order validation.
- SQLite order persistence, work queue, processed-message idempotency table, outbox, subscriber inbox and local subscriber effect table.
- Worker lease and post-effect acknowledgement.
- At-least-once local dispatch with subscriber deduplication and recovery from the publish-before-mark crash window.
- Correlated bounded JSON log rotation (5 MiB per file; at most three files).
- Bounded healthy workload runner (100 orders, concurrency 5, 25 MiB output/run, 100 MiB DB, 250 MiB outputs directory).
- Pinned `requirements.txt`, Ruff/Pytest configuration, Git ignores, PowerShell README instructions, and beginner teaching notes.

### Verified

- `python -m pytest`: 11 passed, including transaction rollback, durable acknowledgement, duplicate work delivery, crash after effect/before acknowledgement, outbox recovery/deduplication, subscriber deduplication, and workload bounds.
- `ruff check .`: all checks passed.
- `pip check`: no broken requirements. Installed versions verified: CPython 3.14.10, FastAPI 0.140.0, Starlette 1.10.0, Uvicorn 0.55.0, Pytest 9.2.0, Ruff 0.17.6. The approved environment contains 20 packages and no OpenTelemetry packages.
- A 5-order healthy CLI workload with concurrency 2 and seed 17 completed; five work messages were acknowledged and five outbox events published.
- A real local HTTP smoke check returned order acceptance (202), then the worker and router CLIs completed; `GET /orders/{id}` returned `PROCESSED`.

### Block 1 not implemented yet

Fault injection, labelled dataset generation/exports, causal graphs, RCA, baselines, evaluation metrics/charts, dashboard and simultaneous-fault experiments were not part of Block 1. They are now split between completed Block 2 and later Blocks 3/4.

### Storage

Final measured project aggregate for this milestone: 190.03 MiB; D: available space: 48.79 GiB. `outputs/` contains a 0.062 MiB SQLite file, a 0.008 MiB JSON log, and one 0.001 MiB run summary. No output cleanup is automatic.

### Storage incident note

One initial test command was accidentally launched from the Codex workspace on C: rather than the approved D: checkout. It collected no tests and created/updated a 532-byte `.pytest_cache` under `C:\Users\arcab\Documents\Codex\2026-12-04\x20`. Subsequent tests used the D: project and `.tmp` location. The C: cache was left untouched because cleanup requires explicit approval.

## 2026-12-06 — Block 2 fault injection and observability

### Implemented

- One-at-a-time seeded local fault configuration for throttling, timeout, cold-start storm, downstream 5xx, local IAM denial and poison messages.
- Transient retry execution with the approved three-attempt limit, deterministic seeded 100/200 ms backoff jitter (0–50 ms, 250 ms cap), DLQ exhaustion, permanent-failure quarantine and lease-expiry counter preservation.
- Explicit one-time operator replay for exhausted DLQ work messages, preserving automatic attempts and message identity, auditing operator/reason/time/outcome, skipping completed effects and ending failed replay as inspect-only.
- Experiment/run records distinguish `healthy` from `fault-injected`, retain seed/scenario/target/configuration and produce bounded JSON summaries.
- Correlated JSON logs include mode, fault context, queue wait, processing duration and identifiers across request, worker and event-router hops. Compact SQLite aggregates record queue depth/wait, attempts/retries, processing time, fault outcomes, cold-start delay/count and event publications.
- Additive SQLite migration for attempt history, experiments, metrics and replay audit was tested on a copy of the existing database before the live experiment; original order/message/event row counts remained unchanged and the foreign-key check was clean.

### Verification

- 24 Pytest tests passed; Ruff passed.
- A bounded real CLI timeout experiment (3 orders, seed 41) recorded 6 attempts, 3 retry schedules, 3 acknowledgements and 3 local event publications. These are observations from one synthetic run, not a general performance claim.
- The fault experiment summary is retained under `outputs/`; no existing output was overwritten or removed.

### Limits

Faults are controlled local simulations, not AWS implementations. Labelled datasets, graphs, RCA, baselines, evaluation, simultaneous-fault mode, dashboard and OpenTelemetry SDK remain out of scope for Block 2.

### Block 2 retained artifacts and storage

At final Block 2 measurement, the entire approved D: project footprint was 194.62 MiB, with 48.79 GiB free on D:. The `outputs/` directory measured 0.14 MiB and contains the pre-existing Block 1 artifacts plus three unique experiment summaries; no output was replaced or removed. A 106,496-byte database copy used for migration verification remains in `.tmp` and is included in the total.
