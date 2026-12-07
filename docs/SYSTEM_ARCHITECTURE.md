# System Architecture

**Status:** Approved architecture; Blocks 1 and 2 implemented within scope
**Product baseline:** Product Requirements Document v0.4
**Scope:** Local Windows simulation; no AWS deployment

The design preserves API Gateway → Lambda → SQS/EventBridge → DynamoDB conceptually. Local components model selected contracts; they are not AWS services and make no AWS delivery-guarantee claims.

## 1. Architecture

~~~mermaid
flowchart LR
 L[Bounded load runner] --> A[FastAPI / API Gateway simulation]
 A --> H[Order handler / Lambda simulation]
 H --> DB[(SQLite: orders, work queue, outbox)]
 DB --> W[Python worker / Lambda simulation]
 W --> DB
 DB --> E[Local event router / EventBridge simulation]
 E --> S[Local subscribers]
 S --> DB
 F[Six fault policies] -.-> A
 F -.-> H
 F -.-> W
 A -. telemetry .-> T[Logs, spans, metrics]
 H -.-> T
 W -.-> T
 E -.-> T
 T --> D[Dataset + separate labels]
 D --> G[Sync/async graph]
 G --> R[Interpretable RCA]
 R --> V[Evaluation + charts]
 D --> V
~~~

## 2. AWS-to-local mapping

| AWS concept | Local analogue | Boundary |
|---|---|---|
| API Gateway | FastAPI request interface | Models HTTP validation/routing, not managed auth, quotas, or scaling. |
| Lambda | Python handlers and workers | Models function boundaries, not Lambda runtime/lifecycle/scaling. |
| SQS | SQLite work queue | Models lease, ack, retries, DLQ, duplicate handling; not distributed SQS. |
| EventBridge | SQLite outbox plus local event router | Models committed events and subscriptions, not AWS event patterns/delivery. |
| DynamoDB | SQLite persistence adapter | Models selected keyed state, not DynamoDB consistency/partitioning/throughput. |
| IAM | Named-action local policy check | Models authorization denial reasoning, not IAM evaluation. |
| CloudWatch | Structured JSON logs and local metrics | Models inspection of events/counts/durations, not CloudWatch service/alarms. |
| X-Ray | Correlated trace/span records | Models request/async-hop correlation, not X-Ray integration. |

## 3. Component and data responsibilities

FastAPI validates orders and returns correlation IDs. Handler commits order plus work command. Worker claims commands under a lease. Successful processing commits the business change, processed-work key, and resulting outbox event together. Router dispatches outbox events to subscribers, whose inbox keys prevent repeated effects. Telemetry is bounded local JSONL/CSV. Dataset builder joins telemetry/config with injector-owned labels; RCA receives a label-free view.

One SQLite DB is proposed for order, queue, outbox, delivery ledger, inbox, and experiment state. Keep transactions short because SQLite supports one simultaneous writer. Atomicity applies only inside this DB, never across a future remote publish.

## 4. Approved local delivery/retry policy

- Work delivery is at-least-once; worker effects deduplicate by message_id.
- Outbox delivery is at-least-once; subscriber effects deduplicate by (subscriber_id,event_id).
- Work and subscriber delivery have independent automatic counters: three total attempts each (initial plus two retries).
- Delays are 100 ms and 200 ms nominal, seeded jitter 0–50 ms, maximum 250 ms per wait.
- Lease-expiry redelivery increments the original work counter and never resets it.
- Clearly permanent failures are quarantined immediately. Transient failures exhausted after attempt three enter DLQ.
- One explicit manual replay is allowed per exhausted DLQ message after inspection and remediation; it is audited and never automatic.
- These are local simulation rules, not AWS defaults or guarantees.

| Scenario | Local category and action |
|---|---|
| Throttling | Transient capacity pressure; retry, then DLQ on exhaustion. |
| Timeout | Transient injected operation/dependency timeout; retry. Invalid timeout config is permanent. |
| Cold-start storm | Latency symptom; retry only if it causes a timeout. |
| Downstream 5xx | Transient dependency failure; retry, then DLQ. |
| IAM denial | Clearly permanent authorization/configuration error; quarantine. |
| Poison message | Clearly malformed/schema-invalid is permanent; quarantine. |
| Worker crash/temporary DB lock | Transient; lease redelivery consumes original work counter. |
| Invalid event route | Permanent; quarantine. Temporary router/DB unavailability is transient. |

### Retry alternatives

Immediate retry is simple but can hammer an unhealthy dependency. Fixed delay is predictable but can synchronize retries. Capped exponential backoff with jitter spreads retries but adds parameters and timing variability. The approved local schedule above uses bounded short waits for observable, reproducible experiments; it is not a production recommendation.

## 5. Outbox lifecycle and duplicate delivery

The work queue stores commands. The outbox stores committed domain events. The router dispatches those events.

For a local subscriber sharing SQLite, subscriber effect, inbox key, and delivery marker commit in one transaction. Crash before commit rolls back and leaves event pending. After commit, restart observes the marker and skips it.

For an external broker, SQLite cannot atomically commit remote send and local status. If router publishes E-42 and crashes before marking it PUBLISHED, it retries the same event_id after lease expiry; duplicate delivery is possible. Subscriber dedup key (subscriber_id,event_id) prevents repeating the subscriber effect. This is at-least-once, not exactly-once.

## 6. State transitions

Work command:

~~~text
READY -> IN_FLIGHT (lease; increment work_attempt)
IN_FLIGHT -> ACKNOWLEDGED (effect + processed-work key committed)
IN_FLIGHT -> RETRY_WAIT -> READY (transient error)
IN_FLIGHT -> QUARANTINED (clearly permanent)
IN_FLIGHT -> DLQ (transient failure after 3 automatic attempts)
IN_FLIGHT --lease expiry--> eligible again; increment same work_attempt
DLQ -> REPLAY_PENDING -> REPLAY_IN_FLIGHT -> ACKNOWLEDGED or INSPECT_ONLY
~~~

Outbox/subscriber delivery:

~~~text
PENDING -> DISPATCHING (lease; increment subscriber_attempt)
DISPATCHING -> PUBLISHED (local effect + inbox/delivery record committed)
DISPATCHING -> RETRY_WAIT -> PENDING (transient error)
DISPATCHING -> QUARANTINED (clearly permanent route error)
DISPATCHING -> DLQ (transient failure after 3 automatic attempts)
DISPATCHING --lease expiry--> eligible again; increment same subscriber_attempt
DLQ -> REPLAY_PENDING -> REPLAY_IN_FLIGHT -> PUBLISHED or INSPECT_ONLY
~~~

## 7. Crash-before-ack example

1. Accept O-42 and commit its row plus work command M-42.
2. Worker leases M-42 and increments its automatic counter.
3. Worker commits O-42=PROCESSED, processed-work(M-42), and outbox event E-42.
4. Worker crashes before ack. Lease expiry redelivers M-42 and increments the same counter.
5. Next worker sees processed-work(M-42), skips the order effect, and acknowledges.
6. Router dispatches E-42. For an external send, crash before PUBLISHED may cause a duplicate.
7. Subscriber checks (subscriber_id,E-42) and skips an already-applied effect.

Worker idempotency by message_id and subscriber dedup by event key protect separate stages.

## 8. Option B manual replay

After an operator inspects the exhausted DLQ entry and addresses its cause, one explicit manual replay attempt is allowed per exhausted message. Preserve message_id, event_id, original counters, complete attempt history, and all deduplication keys. Record operator action/identifier, timestamp, reason, replay request/ID, and outcome. Replay never resets counters and is never automatic. Previously completed effects are skipped. If replay fails, set INSPECT_ONLY and reject another replay. This is a local simulation policy, not an AWS guarantee.

## 9. Support Engineer learning track

Alongside the four blocks, practice incident triage from a symptom; trace request/message IDs; use logs/metrics to separate API, worker, backlog, and downstream failures; inspect SQL state and retries; diagnose simulated access denial; verify recovery; write concise evidence-backed incident summaries. Learn Linux navigation/search, permissions, processes, environment variables, networking, and shell basics through an existing shell or eligible lab. WSL installation requires separate footprint review and approval. Use eligible Skill Builder Premium labs if available; otherwise use official material and local analogues. No AWS resource without eligibility/cost review and explicit approval.

## 10. Resource and limitation notes

Storage policy: preferred aggregate <=2 GiB; setup preflight stop 2.5 GiB; absolute cap 3 GiB. A fresh check before approved setup measured 48.81 GiB free on D: and 178.96 MiB in the project after Python/dependency setup. These are measured current values, not a future peak estimate. Installation and experiment preflight includes runtime/environment, dependencies, package downloads and caches, temporary extraction, logs, database, datasets, and outputs. Project-managed files stay on D:; no spillover is permitted.

OpenTelemetry is deferred by decision. Initial telemetry uses standard-library JSON logging and explicit request, trace, span, parent-span, message, event, and order identifiers; this is one local correlation model, not a competing telemetry stack. Standard-library node and edge records now represent the observed execution graph; NetworkX is out of scope unless reconsidered.

AWS IAM, Lambda lifecycle/scaling, distributed SQS, EventBridge matching, DynamoDB consistency, CloudWatch and X-Ray are not reproduced. Blocks 1–4 are implemented locally. The evaluation is a small synthetic demonstration, not evidence of production or AWS equivalence.

## Block 3 dataset and RCA boundary

A read-only case builder projects one completed experiment's SQLite state and retained JSON logs into a versioned, allowlisted feature record. Injector scenario, target and mode go to a separate label file. The ranker opens only the feature JSONL, builds a standard-library graph from observed spans and explicit message/event handoffs, then writes an explainable component ranking. No label is supplied to it. Runtime failure records identify the operational stage that raised an error; they never copy the hidden target into the exported feature. Synthetic stage diagnostics can make localization easier than real incidents, so Block 4 must compare fairly with baselines and disclose this limit. The score and graph are diagnostic hypotheses, not a claim of causal proof or measured accuracy.

## Block 2 fault and observability boundary

`FaultConfig` describes one selected fault, seed, persistence behavior and bounded timing parameters. The injected behavior is local and occurs in the worker processing path. Transient faults (throttling, timeout, downstream 5xx) use the approved three-total-attempt policy; permanent simulated IAM denial and malformed poison commands are quarantined before business effects. Cold-start delay remains a latency observation unless it exceeds the configured deadline. No AWS resources, paid services, extra dependencies, OpenTelemetry SDK or dashboard were added.

Each CLI run is stored as an experiment with healthy/fault-injected mode, seed and scenario target. Correlated JSON hop records and bounded SQLite metrics preserve experiment/request/trace/span/parent/message/event/order identifiers. Queue wait is measured separately from worker processing duration. Fault metadata is explicit so later dataset work can keep hidden labels separate from ranker features.

The Block 2 fault-injection experiment summary is compact JSON under `outputs/`. It is not itself a labelled dataset, RCA result, or evaluation result. Block 3 derives separate case files, graphs and rankings from completed experiments. Block 4 evaluates matched feature cases after sealing predictions. Simultaneous faults remain future work.

## Block 4 evaluation boundary

The evaluator first loads only allowlisted feature cases and runs the proposed method, its no-graph ablation and four local baselines on the same ten candidates. It writes a unique prediction file and flushes it to disk; only then does it open label files and compute Top-1, Top-3, MRR, fault identification and per-fault summaries. A SHA-256 digest connects the report to its sealed predictions. The report, CSV and SVG chart are bounded by a 2 MiB operation reserve and the existing project/output caps. A failed post-seal evaluation can leave a prediction file for inspection; it is never silently deleted or reused. No new service or package is required.
Block 2 final measured footprint: 194.62 MiB aggregate on D:, with 48.79 GiB free. This includes the approved runtime/environment/caches, retained project files, temporary migration probe, and bounded outputs. The latest paired control/treatment summaries are approximately kilobyte-scale; the complete outputs directory remains below 1 MiB.
