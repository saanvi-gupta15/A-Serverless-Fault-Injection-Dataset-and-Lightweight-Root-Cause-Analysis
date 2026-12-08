# Technical Decisions

**Status:** Approved policies; Block 2 implementation recorded
**Scope:** Approved delivery/retry/replay policies apply only to the local simulation.

| ID | Decision | Status |
|---|---|---|
| TD-001 | Local Windows simulation in approved D: folder; refresh free-space check before setup. | Confirmed |
| TD-002 | Work queue stores commands; outbox stores committed events; router dispatches events to subscribers. | Confirmed concept |
| TD-003 | At-least-once work delivery; worker effects deduplicated by message_id. | Approved locally |
| TD-004 | At-least-once event delivery; subscriber dedup by (subscriber_id,event_id). | Approved locally |
| TD-005 | Three automatic total attempts per work message and independently per subscriber delivery; initial plus two retries. Lease expiry increments original counter; no reset. | Approved locally |
| TD-006 | Retry waits 100 ms then 200 ms nominal, seeded jitter 0–50 ms, cap 250 ms per wait. | Approved locally |
| TD-007 | Clearly permanent failures quarantine; exhausted transient failures enter DLQ. | Approved locally |
| TD-008 | One explicit, bounded, audited manual replay per exhausted message after inspection/remediation; preserve IDs/history/counters; failure becomes inspect-only. | Approved locally |
| TD-009 | Standard-library graph structures first; OpenTelemetry deferred. Begin with standard-library JSON logs and explicit trace/span context. | Approved |
| TD-010 | Evaluate component ranking, fault identification where applicable, and per-fault results. | Required |
| TD-011 | Preferred <=2 GiB; setup preflight stop 2.5 GiB; absolute <=3 GiB including runtime, environment, packages, caches, temporary files and outputs. | Confirmed |

## Beginner explanation

A work message says “process order O-42.” An outbox event says “O-42 shipped.” A worker handles commands; an event router sends facts to subscribers.

At-least-once means a delivery may repeat if a crash makes completion uncertain. Worker idempotency by message_id stops a command effect from being applied twice. Subscriber dedup by (subscriber_id,event_id) protects a later event effect. The keys differ because they protect separate stages.

A lease is a timed claim. It makes a message eligible after worker crash; lease expiry increments the same original attempt counter. Acknowledgement marks completion and occurs after durable effects. If the effect committed but ack did not, redelivery checks the idempotency key, skips the repeated effect, and acknowledges. This is not exactly-once delivery.

## Retry choices and approved values

Immediate retry is simplest but may hammer an unhealthy component. Fixed delay is predictable but can synchronize retrying workers. Exponential backoff with jitter spreads retries but adds parameters. Approved local setting: three automatic total attempts (initial plus two retries), nominal waits 100 ms then 200 ms, seeded jitter 0–50 ms, 250 ms cap. Work and subscriber counters are independent. This is not an AWS default.

## Fault classification

| Scenario | Simulator category and action |
|---|---|
| Throttling | Transient; retry then DLQ. |
| Timeout | Transient injected timeout; retry. Invalid configuration is permanent. |
| Cold-start storm | Delay only; retry only if it causes timeout. |
| Downstream 5xx | Transient; retry then DLQ. |
| IAM denial | Clearly permanent; quarantine. |
| Malformed poison message | Permanent; quarantine. |
| Worker crash/temporary DB lock | Transient; lease redelivery counts against original counter. |
| Invalid event route | Permanent; quarantine. Temporary router/DB outage is transient. |

These categories are simulation policies, not AWS service classifications.

## Option B manual replay

After inspecting an exhausted DLQ entry and addressing its cause, an operator may explicitly request one replay attempt. Record operator action/identifier, timestamp, reason, request/replay ID, and outcome. Preserve original message_id/event_id, counters, attempt history, and dedup keys. If the work or subscriber effect already completed, skip it without duplication. If replay fails, mark INSPECT_ONLY; reject another replay. Never automatically replay. This is not an AWS guarantee.

## AWS learning track and mappings

| AWS concept | Local analogue | Support investigation practice |
|---|---|---|
| API Gateway | FastAPI | Inspect status, validation and request correlation. |
| Lambda | Python handlers/workers | Follow invocation, timeout, cold-start and error evidence. |
| SQS | SQLite queue | Inspect depth/age, lease, attempts, ack, duplicates and DLQ. |
| EventBridge | Outbox + local router | Follow event ID, route, delivery and subscriber dedup. |
| DynamoDB | SQLite adapter | Query state and learn transactions; not DynamoDB behavior. |
| IAM | Named-action policy simulation | Separate authentication/authorization; inspect principal/action/resource. |
| CloudWatch | JSON logs + local metrics | Correlate errors, latency and backlog; not CloudWatch alarms/service. |
| X-Ray | Correlated local spans | Trace request/async hops; not X-Ray integration. |
| EC2 | Separate eligible Skill Builder lab/material | Learn instance and host troubleshooting; no EC2 required by project. |

Support learning runs alongside four project blocks: incident triage, request/message tracing, log/metric investigation, SQL state inspection, access-denied troubleshooting, recovery verification, incident summaries, and practical Linux navigation/search/permissions/processes/environment/networking. Use eligible Skill Builder Premium labs where available; otherwise official material and local analogues. WSL/Linux install requires separate size review and approval. No AWS resource without eligibility/cost review and explicit approval.

## Storage and setup gate

The approved initial setup plan projected 325-930 MiB retained and 500-1,100 MiB peak including downloads, extraction, caches, one environment and bounded outputs. After Python/dependency installation, the measured project footprint was 178.96 MiB with 48.81 GiB free on D:. Recheck before each install, experiment, and dataset run; include temporary downloads/extraction/caches and projected output. Preferred <=2 GiB, setup stop 2.5 GiB, absolute <=3 GiB. No full RCAEval, Docker, large datasets, or silent spillover.

## Block 2 implementation choices

| Area | Implemented choice | Reason and limitation |
|---|---|---|
| Injection model | One `FaultConfig` and local `FaultInjector` per experiment | Keeps one-fault-at-a-time experiments reproducible and leaves a boundary for later multi-fault composition. It is not an AWS fault-injection service. |
| Dependency failures | In-process payment dependency stub | Makes 5xx and timeout conditions controlled without network calls or added packages. It does not reproduce real network variability. |
| Capacity pressure | Reject a first leased attempt when observed queue depth exceeds configurable local admission capacity (`--throttle-capacity`) | Default capacity zero makes the small fault demo deterministic; capacity one with multiple orders demonstrates pressure dependence. Rejection consumes a bounded worker attempt. This is not an AWS throttle quota. |
| Cold starts | Bounded initialization delay on first invocation of each logical worker slot | A delay is observable without mislabeling every slow start as failure; later work on that slot is warm. Slots are processed by the local drain loop, not concurrent Lambda instances. Timeout policy applies only if the deadline is crossed. |
| IAM/poison | Exact local principal/action/resource allow-rule evaluation and command validation failure | An absent permission rule denies `worker-role` / `order:process` / order ID; the structured attempt detail records those fields. Both permanent failures quarantine before business effects. This is not AWS IAM evaluation. |
| Retry jitter | SHA-256-derived seeded jitter keyed by run sequence and attempt | Repeatable 0–50 ms jitter without randomness tied to OS timing. This is deliberately simpler than a distributed production backoff scheduler. |
| Telemetry | Standard-library JSON logs, SQLite experiment metrics, explicit IDs | Avoids a second telemetry system and new dependencies. OpenTelemetry remains deferred; these are not X-Ray spans. |
| Schema migration | Additive columns/tables, preserving existing rows | A copy of the existing database retained all original row counts and passed SQLite foreign-key check before the live workload migration. |

Transient one-shot faults demonstrate recovery; persistent mode demonstrates the three-attempt DLQ boundary. The explicit one-time manual replay remains separately audited, preserves automatic attempts and becomes inspect-only on failure. No run silently deletes data.

## Block 3 implementation choices

| Area | Implemented choice | Reason and limitation |
|---|---|---|
| Case format | One completed experiment per `case-1` JSONL feature and separate JSONL label; CSV is a label-free index | Small, inspectable and versioned. A crash between three direct file writes can leave a partial export; files are never silently overwritten. |
| Leakage boundary | Explicit allowlists and recursive hidden-key validation | The ranker sees exported observations only. Legacy logs whose component was copied from injector target are excluded; raw logs/DB remain restricted diagnostic sources. |
| Graph | Standard-library nodes/edges with message/event-ID evidence | Keeps asynchronous relationships inspectable without NetworkX. Missing retained logs reduce graph completeness. |
| RCA | Fixed operational-stage candidates and transparent capped heuristic | Deterministic explanations make failures debuggable. Stage-specific synthetic error records may simplify localization; weights, accuracy and fairness against baselines are still untested. |
| Storage | In-memory assembly, byte measurement and existing preflight before exclusive writes | Fits the 25 MiB per-run, 250 MiB outputs and 3 GiB project caps without new dependencies; no automatic cleanup. |

## Block 4 implementation choices

| Area | Implemented choice | Reason and limitation |
|---|---|---|
| Comparators | Error-count, latency-only, graph-neighborhood and seeded-random; same case features and ten candidates as proposed | Simple, inspectable local baselines. They are not RCAEval algorithm reproductions and must not be compared numerically with its published results. |
| Ablation | Proposed score without the graph-support term | Tests whether that term changes ranks. It tied the full score on the fresh-seed local cases, so no graph ranking benefit is claimed. |
| Metric protocol | Fault cases only for Top-1/Top-3/MRR; healthy controls for specificity; each of six faults reported separately | Avoids inflating component-ranking scores with healthy abstentions. Wilson intervals are descriptive only for one simulator. |
| Label boundary | Persist and flush label-free predictions before reading ground-truth files; include prediction SHA-256 in report | Makes the scoring order auditable. An invalid label after sealing leaves a prediction file for inspection rather than silent deletion. |
| Exploratory correction | Reduce queue-wait score cap from 2.0 to 1.0 after the first run exposed a cold-start miss; test on new seeds | Queue wait is an indirect symptom inflated by sequential local processing. The first run remains documented as exploratory, not reused as independent confirmation. |
| Chart | Small standard-library SVG | Gives a shareable visual without Matplotlib/Pandas or another environment. |
