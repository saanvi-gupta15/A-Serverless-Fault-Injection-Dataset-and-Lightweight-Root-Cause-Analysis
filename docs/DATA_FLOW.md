# Data Flow

**Status:** Approved local flow; Block 2 fault injection and observability implemented
**Scope:** Local simulation only; no AWS guarantee is implied.

## 1. Roles

- **Work queue:** commands such as PROCESS_ORDER.
- **SQLite outbox:** committed facts/events such as OrderShipped.
- **Event router:** dispatches outbox events to subscribers.

Order acceptance stores the order and command in one transaction. Processing commits the business change, processed-work key, and resulting outbox event together. The router consumes outbox records; the outbox is not the work queue.

## 2. Lifecycle

~~~mermaid
sequenceDiagram
 participant C as Client/load runner
 participant A as Local API
 participant H as Handler
 participant DB as SQLite
 participant W as Worker
 participant R as Event router
 participant S as Subscriber
 C->>A: order + experiment/request/trace IDs
 A->>H: validated order
 H->>DB: order + PROCESS_ORDER row
 W->>DB: claim command, lease, increment work_attempt
 W->>DB: order effect + processed-work key + outbox event
 W->>DB: acknowledge after commit
 R->>DB: claim event, lease, increment subscriber_attempt
 R->>S: dispatch event_id
 S->>DB: effect + inbox key + delivery state
~~~

## 3. Separate state transitions

Work command:

~~~text
READY -> IN_FLIGHT (lease; increment automatic work_attempt)
IN_FLIGHT -> ACKNOWLEDGED (effect + processed-work key committed)
IN_FLIGHT -> RETRY_WAIT -> READY (transient failure)
IN_FLIGHT -> QUARANTINED (clearly permanent)
IN_FLIGHT -> DLQ (transient failure after 3 automatic total attempts)
IN_FLIGHT --lease expiry--> eligible again; increment same counter, never reset
DLQ -> REPLAY_PENDING -> REPLAY_IN_FLIGHT -> ACKNOWLEDGED or INSPECT_ONLY
~~~

Outbox/subscriber delivery:

~~~text
PENDING -> DISPATCHING (lease; increment independent subscriber_attempt)
DISPATCHING -> PUBLISHED (local effect + inbox/delivery row committed)
DISPATCHING -> RETRY_WAIT -> PENDING (transient failure)
DISPATCHING -> QUARANTINED (clearly permanent route failure)
DISPATCHING -> DLQ (transient failure after 3 automatic total attempts)
DISPATCHING --lease expiry--> eligible again; increment same counter, never reset
DLQ -> REPLAY_PENDING -> REPLAY_IN_FLIGHT -> PUBLISHED or INSPECT_ONLY
~~~

Each original work message and subscriber delivery has an independent automatic counter: three total attempts (initial plus two retries). Waits are 100 ms then 200 ms nominal, seeded jitter 0–50 ms, 250 ms cap per wait. These are local rules, not AWS defaults.

## 4. Atomic local dispatch versus external publish

For a local subscriber sharing SQLite, subscriber effect, inbox key and delivery marker commit in one transaction. Crash before commit rolls back and leaves the outbox event pending; after commit, restart sees delivery state.

A remote publish cannot be atomic with SQLite. If router sends E-42 then crashes before marking PUBLISHED, it may resend the same event_id. Subscriber deduplication by (subscriber_id,event_id) prevents duplicate effect. This is at-least-once, not exactly-once.

Worker command idempotency uses message_id. Subscriber dedup uses (subscriber_id,event_id). They protect separate stages.

## 5. Failure classification

| Fault | Local category | Action |
|---|---|---|
| Throttling | Transient capacity pressure | Retry, then DLQ. |
| Timeout | Transient injected timeout | Retry; invalid config is permanent. |
| Cold-start storm | Latency symptom | Retry only if it causes timeout. |
| Downstream 5xx | Transient dependency error | Retry, then DLQ. |
| IAM denial | Clearly permanent | Quarantine. |
| Clearly malformed poison message | Permanent | Quarantine. |
| Worker crash/temporary SQLite lock | Transient | Lease redelivery consumes original work_attempt. |
| Invalid/missing event route | Permanent | Quarantine; temporary router/DB outage is transient. |

## 6. Crash-before-ack example

1. Accept O-42; commit its order row and command M-42.
2. Worker leases M-42 and increments work_attempt.
3. Worker commits O-42=PROCESSED, processed-work(M-42), and outbox E-42.
4. Worker crashes before ack. Lease expiry redelivers M-42 and increments the same counter.
5. New worker sees processed-work(M-42), skips the order effect, and acknowledges.
6. Router dispatches E-42. A remote send followed by crash before PUBLISHED may duplicate it.
7. Subscriber checks (subscriber_id,E-42), skips an already-applied effect.

## 7. One-time manual replay: Option B

After inspection and remediation, an operator explicitly requests one manual replay per exhausted DLQ message. Record operator action/identifier, timestamp, reason, request/replay ID, and outcome. Preserve message_id/event_id, original counters, complete attempt history, and dedup keys. Do not automatically replay or reset counters. Already-completed work/subscriber effects are skipped. If replay fails, mark INSPECT_ONLY and reject further replay. This is a local policy, not AWS behavior.

## 8. Block 2 fault injection and experiment identity

Every bounded CLI experiment records an experiment ID, seed, mode (`healthy` or `fault-injected`), optional scenario, target and configuration. Healthy controls have no fault target. A run can inject only one fault at a time; simultaneous faults remain future scope.

| Scenario | Injection location and observable impact | Recovery classification |
|---|---|---|
| Throttling | Worker admission compares observed queue depth with configured local capacity after lease. Excess work is rejected; the message consumes an attempt and queue wait increases. | Transient; bounded retry then success or DLQ. |
| Timeout | Local downstream operation delays beyond deadline; operation duration and queue wait are recorded separately. | Transient; bounded retry then success or DLQ. |
| Cold-start storm | First use of each configured logical worker slot delays initialization; later work on that slot is warm. A delay is a latency symptom, not an error by itself. | Retry only if it exceeds deadline, then timeout policy applies. |
| Downstream 5xx | Local payment dependency stub returns simulated 503. No external call occurs. | Transient; bounded retry then success or DLQ. |
| IAM denial | Local allow-rule evaluation denies `order:process` for `worker-role` on an order and records principal/action/resource in structured attempt detail. | Permanent; quarantine before order/outbox effects. |
| Poison message | Malformed command fails validation before business logic. | Permanent; quarantine before order/outbox effects. |

One-shot transient injection is the default so a retry can demonstrate recovery. `--persistent` repeats transient failures to test exhaustion. The approved three total attempts, 100/200 ms nominal waits, seeded 0–50 ms jitter, 250 ms cap, original counter on lease expiry, one explicit audited manual replay, and inspect-only failed replay are unchanged. These are simulation rules, not AWS guarantees.

## 9. Correlation and compact metrics

Each run summary and persisted experiment separates healthy and injected mode. Request, trace, span, parent-span, message, event, order and experiment IDs cross the same boundaries as in Block 1; fault scenario and target are explicit fields. JSON logs include outcome, queue wait and operation duration. SQLite aggregates count attempts/retries/fault outcomes and retain queue-depth, queue-wait, worker-time, cold-start and event-publish measures. Ground-truth scenario metadata remains in experiment configuration for later dataset separation; no RCA ranker is present in Block 2.

Fault retries and local queue states are observable in `work_attempts`. Permanent failures are quarantined; exhausted transient failures enter the existing DLQ state. Manual replay uses a separate audit and attempt kind and never resets `attempt_count`.

## 10. Block 3 case and diagnosis flow

1. A read-only exporter selects one completed experiment's order, work, outbox, attempt, metric and retained log observations by experiment ID.
2. It writes a strictly allowlisted `case-1` feature JSONL file and a separate injector-ground-truth label JSONL file. The label-free CSV is a compact index. Hidden scenario, target, mode, configuration and free-form log detail do not enter features.
3. Persisted order→message and worker→event handoffs contribute explicit IDs. The graph builder joins these to matching spans; it never infers an asynchronous edge from timestamps alone.
4. The RCA command opens only the feature JSONL, ranks a fixed operational-stage component set and saves explanations plus the observed graph in a new prediction file.
5. Block 4 joins predictions to labels only after predictions have been saved. Missing/rotated telemetry is disclosed as an evidence gap; no missing span is invented.

Each export and prediction is measured and storage-preflighted before writing. A repeated filename is rejected, and no existing output is deleted.

## 11. Block 4 matched-case evaluation flow

The bounded PowerShell demo first reserves 8 MiB projected database growth and 8 MiB projected outputs, then runs each of three seeds with a healthy control and all six single-fault scenarios. Each two-order workload and case export repeats its own preflight. `evaluate --case-id` accepts at most 24 distinct completed case IDs. It loads feature files, obtains all method rankings and a symptom-based fault classification, writes/flushed a unique label-free prediction JSONL, **then** opens ground-truth label JSONL files. The final report records ranking metrics, per-fault counts, healthy detection, classifier results, seeds, workload settings, runtime, limitations and prediction SHA-256. CSV and SVG summarize the same measured report. All files remain under approved D: output paths and are never overwritten or automatically cleaned.
