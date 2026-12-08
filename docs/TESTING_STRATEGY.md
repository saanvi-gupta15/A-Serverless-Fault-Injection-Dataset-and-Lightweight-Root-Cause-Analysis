# Testing Strategy

**Status:** Blocks 1–4 automated verification implemented; synthetic evaluation results are documented separately from test assertions

| Layer | Checks | Small evidence |
|---|---|---|
| Unit | Faults, retries, queue/outbox transitions, idempotency, graph and ranking | Fixed seed/clock, tiny fixtures |
| Integration | Order → worker → outbox → router → subscriber | One/few orders, bounded SQLite |
| Fault | All six expected symptoms and labels | Healthy control plus one case per fault |
| Recovery | Crash-before-ack, lease expiry, duplicate delivery, quarantine, DLQ and replay | Injected failure points/state assertions |
| Dataset/RCA | Valid export, async evidence, blind input | Separate feature/label fixtures |
| Evaluation | Top-k/MRR, applicable classification, per-fault aggregation | Hand-calculated small ranking |
| Storage | Include install, download, extraction, cache and output projections | Mock free space; reject before write |

## Required manual-replay tests

These cases are implemented in `tests/test_fault_injection.py` and included in the current passing suite.

1. **Successful replay:** after inspection/remediation, explicit operator request permits exactly one manual attempt; preserves original ID, automatic counter, history and dedup keys; audit includes operator/action/time/reason/outcome.
2. **Failed replay:** a failed manual attempt ends INSPECT_ONLY and a further request is rejected.
3. **Duplicate prevention:** replay of completed work checks message_id; replay of completed subscriber effect checks (subscriber_id,event_id); neither repeats effects.
4. **Replay limit:** second manual replay is rejected without resetting counters or changing deduplication records.
5. **Automatic limit preservation:** lease-expiry redelivery increments the original counter and cannot create a fresh automatic budget.
6. **Independent counters:** work retries do not change subscriber attempts and subscriber retries do not change work attempts.

## Invariants

- Ack only after durable local effects and idempotency state commit.
- Worker key is message_id; subscriber key is (subscriber_id,event_id).
- Lease expiry increments original counter; no reset.
- Permanent failures quarantine; exhausted transient failures enter DLQ.
- Manual replay is explicit, one-time, bounded, audited, and never automatic.
- Completed effects are skipped on replay; failed replay becomes inspect-only.
- Ground truth never enters ranker features.
- Async edges cite handoff/message evidence.
- Over-budget operations are rejected before writes; cleanup is explicit.

## Block 2 results (2026-12-06)

The current suite has 24 passing tests. Fault coverage verifies: transient throttling, timeout and downstream 5xx recovery; cold-start latency without automatic failure and timeout only when its delay exceeds the deadline; permanent IAM denial and poison-message quarantine; persistent transient failure reaching the DLQ after three total attempts; successful and failed one-time manual replay; unchanged automatic attempt counts; inspect-only failure; replay-limit rejection; and duplicate-effect prevention after a crash-before-ack sequence. Healthy and fault-injected run summaries are checked for distinct mode/scenario labels.

A real, bounded local CLI timeout run used three orders with seed 41. It recorded `fault-injected`, target `worker.downstream_call`, six total attempts, three retry schedules, three acknowledgements and three published local events. These are one synthetic run's observed values, not a general performance claim. A read-only database copy was used to verify the additive schema migration preserved original table row counts and passed `PRAGMA foreign_key_check`.

The separate Block 1 HTTP/API smoke check and healthy control are recorded in `IMPLEMENTATION_LOG.md`. Dataset leakage prevention, RCA evaluation and per-fault ranking measurements were subsequently verified in Blocks 3–4. Full AWS equivalence is outside the local simulation; simultaneous faults remain future scope.
A paired real CLI check also ran a 2-order healthy control and a 2-order timeout treatment with the same seed. The control recorded 2 attempts, 2 acknowledgements and no retries; the timeout treatment recorded 4 attempts, 2 retry schedules, 2 acknowledgements and 2 published events. The fault treatment's worker processing-time sum included the simulated timeout attempts. Each summary has its own experiment ID and explicit mode.

## Block 3 verification (2026-12-07)

The full suite now has 36 passing tests and Ruff passes. New tests cover separate label/feature files, recursive hidden-key rejection, explicit async handoff IDs, removal of async edges when handoffs are absent, deterministic ranking, healthy-case abstention, exclusive no-overwrite outputs, missing-log disclosure, storage-preflight rejection before an export directory is created, and observed-stage ranking for all six injected scenarios. Small CLI checks exported one previously completed healthy case, one older timeout case and one new downstream-5xx case, then saved their predictions. The healthy case abstained; the old timeout case fell back to `order-worker` because two legacy target-derived logs were excluded; the new downstream-5xx case ranked `payment-dependency` first from an observed failure and handoff. These are functionality checks, **not** an accuracy estimate. Baseline and per-fault evaluation remain Block 4.

## Block 4 verification (2026-12-07)

The full suite has **41 passing tests**. Ruff passes, and `pip check` reports no broken requirements. Block 4 tests hand-calculate Top-1, Top-3 and MRR on three tiny records; check per-fault and healthy scoring; verify that each baseline returns the same complete candidate set deterministically; assert that a prediction file exists before label loading; verify the prediction SHA-256, CSV and SVG outputs; reject duplicate case IDs and over-budget evaluation before writing; and ensure a large indirect queue-wait observation does not outrank direct cold-initialization evidence.

The two bounded 21-case local demonstrations and their separately documented results are in `EVALUATION_RESULTS.md`. The first was exploratory and the second used fresh seeds after the queue-score correction. They are measured synthetic outcomes, not unit-test expectations, production accuracy or AWS equivalence. The SVG was parsed as valid XML, and the saved prediction SHA-256 was recomputed from its bytes. No package, AWS service or paid infrastructure was added. Simultaneous faults, external-system generalization and robustness to intentionally missing/noisy telemetry remain untested.

## Finalization verification

New focused tests check per-attempt injection intervals for all six scenarios, a successful cold-start delay, healthy-label emptiness, malformed feature joins/timestamps, and preview-only cleanup with a digest gate. An additive migration was first exercised on a copy of the existing SQLite database: all original order, work, outbox and attempt row counts remained equal, and `PRAGMA foreign_key_check` returned no violations. All 46 retained feature/label pairs, including earlier six-field labels, were read and validated under the current code. The final full suite has **44 passing tests**; Ruff and `pip check` pass. Details are in `IMPLEMENTATION_LOG.md`.

The cleanup test deletes only a disposable test file that it creates. The CLI preview was checked against one retained CSV and reported a byte count and SHA-256 without deleting it. No existing project result is removed automatically.

## Fixed-resume evidence verification

`tests/test_portfolio_experiment.py` runs a complete two-seed local cohort under Pytest: per seed, one healthy control and each of six faults, two orders per case. It checks trace-ID continuity, durable handoff graph evidence, separate feature/label export, prediction sealing and the evaluator's Top-1 result against an independent count from saved predictions and labels. The observed focused run printed **12/12 Top-1** fault cases and **2/2 healthy abstentions**. The assertion sets a lower regression bound rather than hard-coding a perfect score. This is a small synthetic diagnostic-accuracy experiment, not a production accuracy estimate.

Additional tests verify that local throttling depends on queue depth versus configured capacity; that logical worker slots start cold once and later become warm; and that IAM-style permission rules match principal, action and resource while denial details are recorded. Earlier retry, DLQ, replay, idempotency and storage invariants remain in the full suite. The updated full suite has **48 passing tests**; its exact command and timing are recorded in `IMPLEMENTATION_LOG.md`.
