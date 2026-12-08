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

## 2026-12-07 — Block 3 dataset and RCA

### Implemented

- `case-1` read-only export from completed experiments into separate label-free feature JSONL, injector-ground-truth label JSONL and label-free CSV index. Strict allowlists exclude hidden scenario/target/mode/configuration and free-form log detail. Earlier fault-target-named logs are excluded with an evidence-gap warning; current failure logs/metrics identify the operational stage that raised the error using a name distinct from the hidden target.
- Standard-library execution graph with observed span, work-message and outbox-event nodes. Async edges require persisted `message_id` or `event_id` evidence.
- Deterministic operational-stage component-ranking heuristic with score terms, evidence text, missing-evidence/tie disclosure and abstention for a case with no observed incident.
- PowerShell-friendly `dataset` and `rca` CLI commands. Both preflight storage, cap output at 25 MiB per operation, create files exclusively and never clean up previous results. No new dependencies or AWS resources were added.

### Verified

- Full Pytest suite: 36 passed. Ruff: all checks passed. The new stage-ranking test covers each of the six injected scenarios on a one-order local case; this is functional verification, not an accuracy estimate.
- One existing timeout experiment exported a 6,229-byte feature JSONL, 184-byte label JSONL and 115-byte CSV. Its 3,414-byte RCA result had eight explicit graph edges and ranked `order-worker` first with score 8, citing two observed failed attempts. Two older logs with injector-derived component names were excluded and disclosed.
- One existing healthy experiment exported a 5,708-byte feature JSONL, 142-byte label JSONL and 115-byte CSV. Its 2,872-byte RCA result had eight edges and returned `no-observed-incident` with no evidence gaps.
- A new one-order downstream-5xx CLI run (seed 73) exported a 4,107-byte feature file, 203-byte label, 115-byte CSV and 2,829-byte prediction. The prediction ranked `payment-dependency` first with score 4.1, citing one failed attempt and one explicit handoff edge. Its graph had five edges and no evidence gaps. This single synthetic check is not an accuracy estimate.
- After these small retained outputs and the final targeted check, the aggregate project footprint was 195.10 MiB, `outputs/` was 0.17 MiB, and D: had 48.78 GiB free. Test artifacts stayed on D:; no application output was overwritten or deleted.

### Open limitations

The ranker's weights have not been calibrated or evaluated against baselines. Synthetic failure logs identify the stage where an error was raised, which may make this benchmark easier than real incident diagnosis. Some Block 2 logs already used injector-derived component names and are filtered, reducing graph completeness for those older cases. JSON log rotation can remove spans; the exporter reports this but cannot reconstruct missing records. A crash during the three-file direct export can leave partial files requiring inspection. Block 4 must measure per-fault ranking and classification on independent cases with predictions sealed before reading labels. No research novelty or improved accuracy is claimed.

## 2026-12-07 — Block 4 evaluation and final local demo

### Implemented

- Four standard-library local baselines: observed error count, latency-only, graph-neighborhood and seeded-random. All use the same label-free cases and ten candidate components as the proposed ranker. A no-graph ablation removes only its graph-support score.
- Bounded `evaluate --case-id` command (2–24 distinct cases), which writes and flushes predictions before opening labels, checks case/label identity, scores Top-1, Top-3, MRR and fault identification, reports each of the six faults, records a prediction SHA-256 and produces JSON, CSV and SVG outputs. Its preflight reserves 2 MiB, and it never overwrites or cleans existing results.
- `scripts/run_block4_demo.ps1` runs one healthy control and all six single-fault scenarios for up to three distinct seeds, two orders per case. It preflights 8 MiB projected DB growth and 8 MiB outputs before starting; each underlying operation still preflights. No new package or AWS resource was added.
- Three small representative confirmation artifacts under `docs/samples/` for portfolio review; raw databases, logs, feature cases and larger generated outputs remain ignored by Git.

### Verification and measured results

- Full suite: **41 passed**; Ruff: all checks passed; `pip check`: no broken requirements. The PowerShell script parsed and completed both bounded runs. The saved prediction SHA-256 was independently checked, and the SVG parsed as valid XML.
- Exploratory seeds 11/23/37: 18 faults and three healthy controls. Proposed Top-1 was 15/18, Top-3 18/18 and MRR 0.9167; all three cold-start cases were missed at Top-1 because queue age was weighted too strongly. The output remains retained locally.
- After that observation, the queue-wait score cap changed from 2.0 to 1.0. Fresh confirmation seeds 41/53/67 generated **new** cases with the same balanced protocol. Proposed Top-1, Top-3 and MRR were 18/18, 18/18 and 1.0000. Error-count and graph-neighborhood were each 15/18 Top-1; latency-only 0/18; seeded-random 3/18. The no-graph ablation tied the full ranker, so no graph ranking benefit is claimed. All six faults had three cases each. The explicit-symptom classifier named all 18 fault classes, and the three controls abstained. See `EVALUATION_RESULTS.md` for intervals and limits.
- The confirmation's evaluation step took 62.894 ms **excluding workload generation and exports**. The local prediction file digest was `9b5aa14b7de9ee8f074b00f02868db5a1cfc11d243683cd3805d7661cd591aad`. This is a small in-memory computation time, not end-to-end benchmark runtime.
- Final measured project footprint: **194.70 MiB** on D:, with **48.78 GiB** free; the retained `outputs/` directory was **1.02 MiB**. These include both local evaluation runs and existing project artifacts. No cleanup was performed to make room.

### Limits

The single simulator exposes diagnostic error-stage logs, so perfect Top-1 on 18 new synthetic cases is not a production accuracy or generalization result. The score cap was revised after the exploratory run; it was then checked once on fresh seeds. The graph ablation did not change ranks. No exact RCAEval method was reproduced, and simultaneous faults, missing/noisy telemetry stress and AWS deployment remain future extensions. Retained outputs are not automatically deleted or overwritten.

## 2026-12-07 — Finalization and handoff

### Completed

- Pushed the accepted Block 4 source, tests, documentation and three small representative evaluation samples to `main` at commit `953ae6870211042a1724649c70f67cee9f1282a0`. Runtime, environment, cache, temporary and raw output directories remain Git-ignored.
- Added nullable per-attempt injection start/end columns by additive SQLite migration. New exports put actual injector-call intervals, seed, configuration and affected/symptom metadata in a separate `ground-truth-2` label; observed features remain `case-1` and label-free. Earlier six-field labels remain accepted by the evaluator.
- Tightened feature checks for bounded workload settings, timestamps, finite nonnegative timings, unique record IDs and order/message/event associations.
- Added a selected-file cleanup preview with exact size and SHA-256. Removal requires a separate `--execute --confirm-sha256` command for one allowlisted regenerable file. Existing project outputs were not deleted.
- Expanded README fresh-clone/PowerShell instructions, learning notes, schema and testing documentation, and added `FINAL_REVIEW.md` with requirement evidence and honest resume boundaries. Corrected stale administrative status text in the approved PRD without changing scope.

### Verification

- Full suite: **44 passed in 135.91 seconds**. Ruff and `pip check` passed; `git diff --check` found no whitespace errors.
- All **46** retained feature/label pairs, including old labels, validated with the current code. The cleanup CLI previewed an existing 115-byte CSV and its digest without removal.
- Before live migration, a unique copy of the existing database was upgraded. Original row counts remained orders 98, work messages 98, outbox events 74 and work attempts 134; `PRAGMA foreign_key_check` returned zero violations. The copy remains in `.tmp`; no automatic cleanup occurred.
- A new bounded one-order IAM-denial run exported a `ground-truth-2` label with an injection interval. Its feature file contained no injector configuration, interval, target or scenario. This functional smoke check is not an accuracy result.
- Final measured D: project footprint: **198.56 MiB**, including `.runtime` 50.29 MiB, `.venv` 65.77 MiB, `.cache` 39.15 MiB, `.tmp` 41.62 MiB and `outputs` 1.02 MiB. D: free space: **48.78 GiB**. The preferred project limit remains 2 GiB; the absolute ceiling is 3 GiB.

### Remaining limits

The Block 4 evaluation predates the new interval labels and remains valid under its original label schema. New interval capture does not change the ranker or the reported evaluation numbers. Older experiments cannot reconstruct exact injection timing. The test suite and small synthetic study do not establish production/AWS accuracy, an improvement from graph scoring, or robustness to missing/noisy evidence. No AWS resources, extra packages or second environment were created.

## 2026-12-08 — Fixed-resume claim evidence

### Implemented

- Added a local queue-depth admission capacity (`--throttle-capacity`) so throttling depends on observed pressure, while preserving the approved three-attempt retry policy. The default zero capacity retains deterministic one-order fault demonstrations; capacity one distinguishes a single queued order from multiple queued orders.
- Replaced message-count-based cold-start behavior with logical worker-slot state. First use of a slot has the configured initialization delay; later use is warm. The local worker drain remains sequential and is not Lambda autoscaling.
- Added a small local principal/action/resource allow-rule evaluator. The IAM-denial scenario has no matching allow rule, records structured denial context in attempt history, and quarantines before business effects. No AWS IAM call or policy engine is implied.
- Added trace/request IDs and timestamps to observed graph span nodes and message/event/order references to handoff nodes. Existing edge construction still requires explicit parent, message or event evidence.
- Added `tests/test_portfolio_experiment.py` to run and score a complete two-seed, six-fault cohort under Pytest. `RESUME_EVIDENCE.md` maps the student's fixed resume wording to implementation and measured evidence without changing it.

### Verification

- Focused Pytest cohort, seeds **101 and 211**, two orders per case, six faults plus one healthy control per seed: **12/12 Top-1** component rankings and **2/2 healthy abstentions** in the observed run. The test independently recalculates Top-1 from saved predictions and separate labels; its assertion only guards a lower regression bound. It was run twice while improving the model and printed 12/12 both times.
- Full suite after the changes: **48 passed in 249.09 seconds** with `python -m pytest -q -p no:cacheprovider`. Ruff, `pip check` and `git diff --check` passed. Test temporary files stayed under the approved D: location.
- A bounded PowerShell CLI run with seed 307, two orders and `--fault throttling --throttle-capacity 1` recorded **3 work attempts, 1 retry and 2 acknowledgements** in a new unique experiment summary. It did not replace earlier outputs.
- The final measured project footprint was **200.18 MiB** on D:, including **1.03 MiB** of outputs and **43.13 MiB** of retained temporary files. D: had **48.77 GiB** free. The 113-byte full-suite transcript remains under `.tmp` and is Git-ignored; no cleanup was performed.
- No new dependency, runtime, environment, AWS resource or paid service was added. No existing output was deleted. The earlier Block 4 exploratory and confirmation reports remain historical measurements under their original implementation; the new Pytest cohort is a separate measurement.

### Interpretation

The fixed resume's local fault, telemetry and Pytest diagnostic-accuracy claims now have direct evidence. “Trace causal graph” means an evidence-backed graph of observed execution/handoffs, not proof of physical causation. The 12/12 result comes from one synthetic system with explicit failure-stage telemetry and does not establish general production accuracy or a ranking gain from graph scoring. Other PRD details not needed to substantiate the fixed resume remain listed in `FINAL_REVIEW.md`.
