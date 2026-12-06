# Testing Strategy

**Status:** Block 1 and Block 2 automated verification implemented; future RCA/dataset/evaluation checks remain planned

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

The separate Block 1 HTTP/API smoke check and healthy control are recorded in `IMPLEMENTATION_LOG.md`. Full AWS equivalence, simultaneous faults, dataset leakage prevention, RCA evaluation and per-fault ranking measurements remain future verification.
A paired real CLI check also ran a 2-order healthy control and a 2-order timeout treatment with the same seed. The control recorded 2 attempts, 2 acknowledgements and no retries; the timeout treatment recorded 4 attempts, 2 retry schedules, 2 acknowledgements and 2 published events. The fault treatment's worker processing-time sum included the simulated timeout attempts. Each summary has its own experiment ID and explicit mode.