# Glossary

This glossary explains terms used in the Serverless Fault-Injection Dataset and Lightweight Root-Cause Analysis project. The local implementation models selected behavior for study; it does not implement or claim to be AWS.

| Term | Meaning in this project |
|---|---|
| API Gateway | The conceptual front door that receives an HTTP request. The local API simulates this role. |
| Asynchronous execution | Work continues after the caller hands it off and may run in another worker or later. |
| Asynchronous hop | A handoff between components, such as putting a message on a queue for later processing. Correlation data links it across time and processes. |
| Baseline | A comparison method used to evaluate an RCA method. An adapted baseline documents differences from its original. |
| Causal graph | A graph of operations and observed execution or handoff relationships. It supports reasoning about causes but does not prove causation by itself. |
| Cold start | Initialization work a newly created worker performs before handling a request. This delay is simulated in this project. |
| Component | A named conceptual application part, such as API, worker, queue, event router, or persistence layer. |
| Correlation ID | An identifier copied across related records so requests, messages, spans, and logs can be joined. |
| Dataset case | One bounded experiment and its configuration, telemetry, labels, and references. |
| DynamoDB | AWS managed key-value and document database. The local persistence layer models only selected storage behavior. |
| Dead-letter handling | A separate holding or terminal path for messages that fail after a configured bounded number of attempts. |
| Duplicate message | A message delivered or processed more than once. Queue handlers often need to tolerate this possibility. |
| Event-driven architecture | A design where components communicate by publishing and handling events, often asynchronously. |
| Fault injection | Deliberately introducing a controlled failure to study its effects and diagnosis. |
| Fault identification/classification | Determining which fault category occurred, such as throttling or timeout. |
| Ground truth | The known injected fault, target component, and timing recorded by the experiment harness. Hidden ground truth is excluded from RCA inputs. |
| Label leakage | Accidentally giving a diagnostic method the hidden answer or an injector-derived equivalent in its feature input. It can make evaluation misleading. |
| Feature case | The allowed observations supplied to the RCA method, such as attempts, timings, metrics, correlation IDs and handoff evidence. It excludes injector labels. |
| Evidence gap | A recorded limit in the available observations, such as a rotated-away log span or a filtered legacy record. |
| EventBridge | AWS managed event-routing service. A local event router models selected publish and route behavior. |
| IAM denial | A simulated rejection of an action by a local authorization policy, not an AWS IAM call. |
| Idempotency | A property where repeating an operation does not create unintended extra effects, useful when handling duplicate messages. |
| Lambda | AWS's managed function service. This project uses a local Python worker to model selected function behavior. |
| Message acknowledgement | A signal from a consumer that a message was handled. Its timing affects whether work can be redelivered after a failure. |
| Metric | A numeric measurement over time, such as queue depth, duration, error count, or retry count. |
| Observability | Using traces, metrics, and logs to infer what a system is doing internally. |
| Poison message | A message that repeatedly causes processing failure, perhaps because it is malformed or triggers a permanent error. |
| Queue depth | The number of messages waiting in a queue at a point in time. It can indicate backlog but does not by itself explain its cause. |
| Retry | Another attempt after failure. Retries must have a documented upper bound and delay policy. |
| Retry backoff | A delay policy that spaces retry attempts, often increasing the wait after repeated failures to reduce pressure on an unhealthy component. |
| Root-cause analysis (RCA) | The process of ranking or identifying components that may explain an observed failure. |
| SQS | AWS's managed queue service. The local queue simulates selected message and retry behavior. |
| Span | A timed record of one operation in a trace, often with a component, status, and parent or causal reference. |
| Throttling | Rejecting or delaying work when a configured capacity limit is reached. |
| Trace | A collection of related spans representing work associated with a request, including linked asynchronous work where supported. |
| 5xx error | An HTTP server-side error response. A simulated downstream dependency can return one in this project. |
| Top-k accuracy | Fraction of cases where the true responsible component appears among the first k ranked components. |
| Reciprocal rank | For one case, the reciprocal of the true component's rank; higher values reward placing it nearer the top. |
| Mean reciprocal rank (MRR) | Average reciprocal rank across fault cases; an abstained or absent true component contributes zero. |
| Ablation | A comparison that removes one part of a method while keeping the rest fixed, to test that part's contribution. |
| Sealed prediction | A saved, label-free prediction written before ground truth is opened for scoring. A digest can identify the exact saved content. |
| Healthy specificity | Fraction of healthy controls correctly treated as having no observed incident. |
| Wilson interval | A binomial proportion interval useful for showing how uncertain a small Top-1 count is; it does not make cases from one simulator independent. |
| Per-fault result | An evaluation result reported separately for each fault class so aggregate scores do not hide scenario-specific behavior. |
| Storage preflight | A free-space and projected-write check before installation, experiment runs, or dataset generation. |
| Storage footprint | Total project-attributable space: checkout, runtime, environment, dependencies, caches, temporary files, telemetry, datasets, and outputs. |
| Simulation | A local approximation of selected service behavior. It supports controlled experiments but does not reproduce all managed AWS behavior. |
