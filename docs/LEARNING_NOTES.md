# Learning Notes — Block 1

These notes teach the implementation in small pieces. The local program models selected AWS concepts; it is not deployed on AWS and does not claim identical service behavior.

## 1. Request handling and the local API Gateway/Lambda analogy

**What and why:** FastAPI exposes `POST /orders`, validates a small JSON request, and calls a normal Python service function. This gives the project a real HTTP boundary while keeping the business rule independently testable.

**How it works:** Pydantic checks `sku` and `quantity` before the handler. The handler creates an order, a request ID, a trace ID and a message ID. Those identifiers let us follow one request even after the worker runs separately.

**Real system and alternatives:** API Gateway can route/guard an HTTP request before Lambda runs. This local FastAPI/Python arrangement models that separation only. A standard-library HTTP server would avoid FastAPI but provide less ergonomic validation and API documentation; the approved FastAPI stack is small enough for this project.

**What can go wrong and how to investigate:** A malformed request should fail validation; a database lock or disk error can prevent persistence. Check HTTP status, structured log fields, the order row, and its work-message row. Never infer that an accepted HTTP response means the background workflow is complete.

**Verification and limits:** Unit tests exercise service and durable flow; the `/health` route and PowerShell `Invoke-RestMethod` exercise the HTTP surface. FastAPI is not API Gateway, and the local process has no managed scaling, authentication, or gateway quotas.

## 2. SQLite transactions, commands, and the outbox

**What and why:** A transaction makes a group of database updates succeed together or roll back together. The order and its work command are committed atomically so the application cannot accept an order but lose the command that should process it.

**How it works:** SQLite `BEGIN IMMEDIATE` reserves the write transaction. The worker later changes order state, stores a `processed_work` idempotency record, and inserts an outbox event in one transaction. Its acknowledgement is committed with those local effects. The router and subscriber use separate transactions to make the crash-after-publish window observable and recoverable.

**Real system and alternatives:** A production system may use managed queues, event buses and databases. SQLite is appropriate for a small local learning environment, but it has one writer at a time and does not provide distributed transactions with a remote broker.

**Failure investigation:** Inspect `orders`, `work_messages`, `processed_work`, `outbox_events`, `subscriber_inbox`, and `order_events`. A missing work row after order acceptance points to intake atomicity; an acknowledged command without its processed-work row would indicate a serious invariant violation.

**Verification and limits:** The rollback test verifies all-or-nothing intake. Worker/outbox tests inspect the durable state. Local SQLite commits are atomic within that database; sending an event to a future remote broker could still be duplicated if a router crashes after send and before recording publication.

## 3. Leases, acknowledgement, at-least-once delivery, and idempotency

**What and why:** A lease temporarily gives one worker responsibility for a message. Acknowledgement tells the queue that durable processing finished. If a process stops before acknowledgement, lease expiry makes the command eligible again; so delivery may happen more than once.

**How it works:** Claiming a work item changes it to `IN_FLIGHT`, sets a 30-second lease, and increments its original attempt counter. The approved local automatic limit is three total attempts. The business effect and `processed_work(message_id)` key share a transaction. A repeated delivery with the same message ID checks that key, avoids repeating the effect, and then acknowledges.

Subscriber deduplication is separate: `(subscriber_id, event_id)` protects an event consumer after the worker has already completed. The keys are different because they protect different stages.

**Failure investigation:** Compare attempt count, lease deadline, status, processed-work key and acknowledgement time. In the recovery test, a router's subscriber effect commits, then the router stops before publication status is saved. Redelivery sees the subscriber inbox key and does not repeat the effect.

**Alternatives and limits:** Immediate, fixed and exponential retry schedules trade simplicity, predictability and retry spreading. The approved local policy is bounded and seeded for future reproducible faults; no fault injection is enabled in Block 1. These settings do not reproduce SQS or EventBridge guarantees.

## 4. Correlation and structured JSON logs

**What and why:** Logs are easier to follow when each record contains stable identifiers. A trace ID groups the whole request path; span IDs identify one operation; parent-span IDs record the observed handoff; message/event IDs identify asynchronous work.

**How it works:** The intake, worker and router write JSON records with UTC timestamp, component, operation, outcome, identifiers and duration. A 5 MiB rotating handler keeps at most three files. Context is passed through the persisted message/event payload instead of relying on thread-local state.

**How support engineers use it:** Start with an order or request ID, filter the JSON lines for the trace ID, then compare API, worker and router durations and the database statuses. If the API accepted but no worker span exists, inspect the work queue; if the worker completed but no router span exists, inspect the outbox.

**Alternatives and limits:** OpenTelemetry was deferred so the project has one telemetry model initially. This version provides correlated local log records and span-like IDs, not a full OpenTelemetry SDK, exporter, metrics backend, or AWS X-Ray integration.

## 5. Bounded workload and storage preflight

**What and why:** A student laptop needs predictable run size and retained output. The runner rejects counts above 100 and concurrency above 5 before database writes. It estimates DB growth and output, reserves rollback-journal space up to the projected database size, checks the D: drive, and enforces 25 MiB per-run output, 100 MiB DB, 250 MiB outputs directory, and 3 GiB aggregate project absolute limits.

**How to debug:** A rejected run should state the limit that failed. Reduce the count/concurrency or review retained outputs. The program never deletes older output to make room. D: is the only approved project location.

**Limits:** The row-size projection is conservative rather than a formal upper bound on every future schema. The seed deterministically controls generated SKU and quantity values; generated IDs and timestamps intentionally differ between runs. Dataset and fault experiments need their own estimates and preflight before those blocks are implemented.

## 6. Windows PowerShell and Unix/Linux learning

Use PowerShell commands to navigate (`Set-Location`), list (`Get-ChildItem`), search (`Select-String`), inspect processes (`Get-Process`), check ports (`Get-NetTCPConnection`), and inspect environment variables (`$env:TEMP`). Python commands run from `.venv` on D:.

The same ideas translate to Unix/Linux: `pwd`, `ls`, `find`/`grep`, `ps`, `ss`, and `printenv`. WSL is not required; installing it would need separate storage review and approval. Where available, use eligible Skill Builder labs for the AWS side; otherwise compare the local behavior with AWS documentation and explain the difference.

## Checkpoint questions

1. Why are an accepted order and its work message written in one transaction?
2. Why can the worker receive the same message more than once?
3. How does `message_id` dedup differ from `(subscriber_id, event_id)` dedup?
4. What evidence distinguishes a worker backlog from a slow API request?
5. Which guarantees here are local SQLite behavior, and which would require verification in AWS?

## 7. Fault injection and experiments

**What and why:** Fault injection deliberately introduces a controlled failure so we can test whether telemetry explains it and whether recovery follows policy. Each run has an experiment ID, seed, mode, one optional scenario, target and configuration. Healthy controls have `mode=healthy` and no fault scenario; injected runs have `mode=fault-injected`. The six original scenarios remain independent.

**How each fault enters this local flow:**

| Fault | Injection point | What to observe |
|---|---|---|
| Throttling | Worker admission after message lease, as a simulated capacity rejection | A transient failure, retry delay and queue-wait increase |
| Timeout | Local downstream-operation stub sleeps past its deadline | Separate queue wait from operation duration; retry then recover, or DLQ if persistent |
| Cold-start storm | First configured number of simulated worker starts incur initialization delay | Cold/warm state and delay; latency alone succeeds, deadline breach becomes a transient timeout |
| Downstream 5xx | Local payment dependency stub returns a simulated 503 | Dependency failure, retry count and recovery/DLQ |
| IAM denial | Local policy check for principal `worker-role`, action `order:process`, target order | Permanent authorization denial and quarantine without order effect |
| Poison message | Work-command schema validation before business processing | Permanent malformed command, quarantine, no order effect |

No network call is made to a dependency, and the IAM scenario does not evaluate AWS policies. The throttling point is deliberately after claim so the leased message consumes the approved attempt budget. The cold-start setting represents a bounded set of local invocations, not actual Lambda containers.

## 8. Retry policy, DLQ and manual replay

At-least-once delivery means a command may be attempted again if completion is uncertain. The automatic policy allows three total attempts, with waits of 100 ms then 200 ms, deterministic seeded jitter from 0 to 50 ms, and a 250 ms maximum wait. The first transient fault defaults to one failure per message so the following attempt can demonstrate recovery. `--persistent` repeats transient faults and exercises the DLQ. Permanent IAM and poison failures quarantine immediately. Lease expiry increments the original counter.

The CLI's `replay` operation is explicit and allows one attempt per exhausted DLQ message after an operator supplies identity and reason. It records request time and outcome separately from automatic attempts. A failed manual replay ends in `INSPECT_ONLY`. Replaying a completed message checks its existing `message_id` effect marker; the deterministic event ID derived from that ID keeps the original downstream event identity.

These are local policies. They do not claim to match SQS retry timings, Lambda retry behavior, EventBridge delivery, or AWS DLQ guarantees.

## 9. Reading the new telemetry

Each JSON record now distinguishes `mode`, `fault_scenario`, `fault_target`, experiment/request/trace/span/parent-span IDs, message/event/order IDs, outcome, operation duration and queue wait. Metrics are compact SQLite aggregates per experiment: attempt count, retry count, max queue depth, queue-wait sum/max, worker processing-time sum, injected failure counts, cold-start counts/delays, and published event count. Use an experiment ID to keep control and treatment results separate. Queue wait includes time before a retry becomes available; processing time measures the worker attempt itself.

For a timeout, first inspect `queue_wait_ms`. A high queue wait indicates backlog; a long `duration_ms` with timeout evidence indicates the simulated downstream operation exceeded its deadline. For a cold-start run, check `worker_state` and initialization delay before calling it a failure. For an IAM denial, inspect the principal/action detail and confirm that no `processed_work` or outbox effect was committed.

**Alternatives and limitations:** This telemetry uses Python logging, SQLite aggregates and explicit IDs. OpenTelemetry remains deferred. The records are correlated local span-like log entries, not OpenTelemetry spans or X-Ray traces. Timing is host-dependent, so seeds reproduce inputs and jitter, not exact wall-clock durations.

## Block 2 verification checkpoint

The automated tests cover each of the six scenarios, transient recovery, permanent quarantine, the three-attempt DLQ bound, successful and failed manual replay, replay-limit enforcement, effect deduplication after crash recovery, and healthy-versus-injected run labels. Read the concrete `pytest` evidence in the implementation log; do not treat synthetic fault results as production AWS behavior.

## 10. Block 3: building a labelled case without teaching the answer to the ranker

**What and why:** A labelled dataset pairs observed evidence with an answer known from the experiment injector. If the same file gives the algorithm the scenario or target, the reported ranking becomes meaningless: it is reading the answer, not diagnosing the incident. We therefore save a `case-1` feature JSONL record and a separate ground-truth label JSONL record, linked only by `case_id`. The Block 4 evaluator joins them after the prediction is saved.

**How it works:** The exporter reads a completed experiment from SQLite in read-only mode, selects allowlisted order, work, outbox, attempt and metric fields, and strips injector fields from correlated logs. It discards free-form log details and older failure records whose component name was copied directly from the hidden target. It measures all three output files before writing and runs the existing D: storage preflight. Existing files are never replaced.

**AWS relationship and alternatives:** A support engineer often has incident logs and metrics, while a test harness or postmortem provides the eventual answer. Real AWS CloudWatch/X-Ray data would need separate collection, permission and schema work. We use standard-library JSONL/CSV and SQLite here; Pandas, a telemetry backend or a large external dataset would add storage and obscure the learning objective. The seed reproduces order inputs and retry jitter, not thread scheduling or exact timings.

**What can go wrong and how to debug:** If an experiment is unfinished, export stops. If log rotation has removed its spans, `evidence_gaps` says so. Compare an exported feature file with its label file and confirm that `fault_scenario`, `fault_target` and `mode` are absent from features. `python -m serverless_rca rca --features <labels-file>` should fail schema validation. A crash during a three-file export can leave partial files; inspect them rather than deleting or overwriting automatically.

## 11. Block 3: execution graph versus causal proof

**What and why:** A graph lets us follow an order from API intake through a queued command, worker and routed event. A synchronous function call can use a parent-span relationship. An asynchronous handoff needs stronger evidence: the same durable message or event ID on both sides. Two close timestamps do not prove one operation caused another.

**How it works:** The builder makes nodes for observed log spans and persisted messages/events. It adds an enqueue/consume edge only with the same `message_id`, and a publish/deliver edge only with the same `event_id`. Each edge stores its supporting ID. The worker log's parent span is useful for correlation but does not by itself become a synchronous edge across a queue.

**AWS relationship and alternatives:** X-Ray or OpenTelemetry may show links across asynchronous boundaries when instrumented. Our small local graph represents the same *idea* of correlation and handoff, not AWS trace fidelity. Standard Python dictionaries/lists are sufficient for ≤100 orders; NetworkX would be reasonable for larger graph analysis but is unnecessary here.

**Investigation:** If a worker span is missing, first check the work message state and attempts. If an event node exists but no router span follows, inspect outbox status and subscriber inbox. The graph can show where observations stop, but missing logging or rotation is another possible explanation. Verification tests remove handoffs and confirm that asynchronous edges disappear even while timestamps and parent IDs remain.

## 12. Block 3: interpretable component ranking

**What and why:** The RCA method assigns each candidate component a score from visible symptoms, then explains each score term. This is a diagnostic hypothesis, not a guaranteed root cause. A fixed candidate set makes comparisons with Block 4 baselines fair.

**How it works:** Failed work attempts give the observed failing operational stage a strong capped signal. If its diagnostic log has expired, the broad worker receives the attempt signal and the evidence gap is disclosed. Cold initialization delay, queue wait and processing duration contribute smaller timing signals. Explicit graph edges touching failure spans add modest support. Fixed rules and alphabetical tie breaking make the result deterministic for the same feature case. A healthy case with no observed incident abstains.

**Trade-offs and limitations:** The synthetic exception source is visible in current error logs, so identifying the failing stage can be easier than in a production incident where symptoms propagate elsewhere. The attempt error category is also strongly diagnostic. Block 4 compares actual predictions with withheld labels and error-count, latency, graph and random baselines that see the same telemetry. The method uses no LLM or pretrained model.

**How to investigate a wrong rank:** Open the `*.rca.json` explanation. Check `score_terms`, the cited failure categories, queue versus processing time, graph edges and `limitations`. Then inspect the original case's logs and database state by trace/message ID. If the source telemetry is missing or misleading, changing the score alone will not fix the evidence problem. A correct-looking result on one synthetic run is not an accuracy measurement.

**Checkpoint:** Explain why `message_id` is necessary for an API→worker edge; why a label file must be separate; and why a high queue wait could be a downstream symptom rather than the original fault.

## 13. Block 4: fair baselines and ranking measures

**What and why:** A high-looking RCA score means little without a simple comparison. A baseline asks, “Could we get the same result from a simpler signal?” All methods here see the same feature cases and rank the same ten candidates. Error-count uses failure logs; latency-only uses durations; graph-neighborhood counts supported edges touching failure spans; seeded-random shows a chance reference. These are local comparators, not copies of the algorithms in RCAEval.

**How the measures work:** If the true component is ranked second, that case contributes zero to Top-1, one to Top-3 and `1/2` to reciprocal rank. MRR is the mean reciprocal rank across fault cases. Healthy controls do not have a root component to rank, so they are scored for incident detection instead. The report also separates each of the six fault types; an overall average could otherwise hide one consistently missed scenario. A Wilson interval gives a descriptive range for Top-1 with small counts, but the cases all come from one simulator, so it is not evidence of performance across independent systems.

**Leakage control and verification:** The evaluator computes and durably saves predictions before it opens the label files. The report stores a SHA-256 of that saved prediction file. A test wraps label loading and asserts that the prediction already exists. If a label is missing or invalid after sealing, the prediction remains for inspection; the program does not silently delete or overwrite it. Check `outputs/eval-*.predictions.jsonl` for rankings and `outputs/eval-*.report.json` for scored labels.

## 14. Learning from a failed evaluation

The first three-seed run missed every cold-start case at Top-1. The direct initialization signal was present, but `queue_wait_ms_sum` was large because orders waited while the single local worker processed earlier work. Queue wait identified a real symptom; it did not identify the origin of the delay. The score rule had allowed that indirect signal up to 2.0, above the 1.4 initialization score. We capped it at 1.0 and used three **new** seeds for confirmation. The first run stays documented as exploratory rather than being relabelled as independent validation.

The fresh-seed run ranked all 18 synthetic fault cases first, but the error-count and graph-neighborhood baselines ranked 15/18 first. Removing the graph-support term from the proposed score did not change any ranks. That is a useful negative finding: the graph records defensible handoffs, yet this benchmark does not show a ranking gain from its score term. The fault classifier also scored 18/18 because the local attempt records expose explicit error categories. Do not translate these numbers into AWS incident accuracy.

**Support Engineer practice:** Given a wrong ranking, compare the per-component score terms, queue wait and processing duration, work attempt state, and the exact handoff IDs. Ask whether a log describes the source of a problem or a propagated symptom. In PowerShell, `Get-Content -Raw outputs/<report>.json | ConvertFrom-Json` reads a result, and `Select-String` searches JSON logs. In a Linux shell, the analogous inspection uses `cat`/`grep`; no WSL installation is required for this project.

**Alternatives and limits:** Full RCAEval algorithms and telemetry datasets would require a different data protocol and additional dependencies; we did not install them. The current demo uses one local system, two orders per case and one fault at a time. To defend the project, explain the 15/18 exploratory result, the queue-wait correction, the fresh-seed result, and why the no-graph tie limits any claim that the graph improved ranking.

**Checkpoint:** Why is a rank-2 answer worth `0.5` in MRR? Why must healthy cases be kept out of component Top-1? What did the no-graph ablation tell us, and what did it **not** tell us?

## 15. Finalization: ground-truth timing and safe cleanup

**Ground-truth timing:** An experiment label should identify when the injector actually acted, not infer an interval from a later error log. The worker now records start/end timestamps around the injector call in its attempt history. A transient retry may create a separate interval; an injected cold-start delay may succeed without an error. The exporter puts these intervals, the seed and configuration in the separate `ground-truth-2` label. The ranker still receives only `case-1` observed features. Older retained cases lack these intervals, so their label says timing was unavailable rather than inventing it. A versioned label is analogous to a database migration: new fields can be added while old evidence remains readable.

**Safe cleanup:** A filename alone is not enough permission to remove a file. The `cleanup` command first checks that one selected generated feature, RCA or chart file lives in the approved outputs area, then reports its byte size and SHA-256. Execution requires that exact digest, so a changed file fails the second check. Database, logs, ground-truth labels, evaluation reports and source are excluded. No cleanup is automatic. This is useful in support work: preview the scope of a potentially destructive operation, identify exactly what will change, and retain an investigation trail. The operator still needs to authorize deletion; a hash check does not replace judgement about whether a result should be kept.

**How to investigate:** For a disputed fault label, join `injection_intervals.message_id` with the same work message and inspect attempt kind/number. Compare the interval with queue wait and worker duration; they answer different questions. For a cleanup preview, verify the exact absolute path, size and digest before considering execution. If a file changes between preview and execution, stop and preview again. No Linux installation is needed: PowerShell's `Get-Content`, `Select-String`, `Get-FileHash` and `Get-Item` cover the same basic file-inspection ideas as `cat`, `grep`, `sha256sum` and `stat` in a Unix shell.

**Limitations:** Wall-clock timestamps on Windows are not calibrated tracing clocks, and a timestamp pair alone does not establish causal links. The explicit `message_id` and persisted attempt record provide the join. A crash before the attempt record is committed can leave missing timing, which should be reported as missing evidence. The project still uses one local simulator and one fault per experiment.

**Checkpoint:** Why does an injected cold-start interval not necessarily imply a failed order? Why would putting `fault_target` or `injection_intervals` into the feature file invalidate the RCA evaluation? Which file categories can the cleanup CLI never select?

## 16. Defending the fixed resume description

**Fault models:** A throttle is an admission decision under a capacity rule. Our local worker now compares queue depth with a configurable capacity; a zero-capacity default makes a one-order demonstration reject deterministically, while capacity one lets a small multi-order run show pressure dependence. A cold start belongs to a logical worker slot: the first use of a slot adds initialization delay, and later use is warm. The local drain loop processes slots sequentially, so this demonstrates cold-start *delays*, not real Lambda autoscaling or simultaneous process startup. An IAM-style denial is a local policy decision over a principal, action and order resource. The rule evaluator can distinguish an exact match, a different resource and a different principal. The deny experiment records those fields in structured attempt detail and quarantines the command before its business effect.

**Trace causal graph:** Think of an edge as an evidence-backed “this operation handed work to that one” relationship. A parent span supports a synchronous edge; a durable `message_id` or `event_id` supports an asynchronous edge. Trace IDs and timestamps make the path inspectable, but two records close in time do not establish that one caused the other's failure. The RCA method combines this graph support with error and timing observations, then shows each score term. The earlier no-graph ablation tied the full method, so explain the graph's diagnostic value without claiming a measured accuracy gain.

**Pytest accuracy experiment:** A unit test can check arithmetic using invented ranks, but it cannot by itself show whether the whole diagnostic pipeline works. The new `test_portfolio_experiment.py` generates two seeded local cohorts, each with a healthy control and six fault cases, then exports telemetry, seals predictions, reads separate ground truth and checks the reported Top-1 against an independent count of saved predictions. It printed 12/12 Top-1 fault cases and 2/2 healthy abstentions in the observed run. This is a real measurement on a small synthetic simulator with explicit failure-stage logs. The test guards against a large regression; a different measured result would be printed and investigated rather than silently converted into a success claim.

**Interview investigation:** If a throttle does not occur, inspect `queue_depth` and `capacity` in the attempt detail, then check the queue state and retry counter. If a cold delay appears only once, inspect the logical slot and whether subsequent work reused it. If an IAM denial occurs, check principal, action, resource and whether a matching allow rule exists; authentication and authorization are different questions. If RCA ranks a surprising component, follow the message/event IDs in the graph, compare queue wait with processing duration, and read the explanation's score terms before looking at the hidden label.

**Checkpoint:** Why does `--throttle-capacity 1` need more than one queued message to show pressure? Why can a cold delay occur without a failed order? What does a 12/12 score from one synthetic system establish, and what does it leave untested?
