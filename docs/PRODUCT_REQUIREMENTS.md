# Product Requirements Document

**Project:** A Serverless Fault-Injection Dataset and Lightweight Root-Cause Analysis
**Status:** Approved baseline; Block 1 implementation underway
**Version:** 0.4
**Date:** 2026-12-04
**Product owner:** Student project author

> This document defines the product and its acceptance criteria. It does not approve an implementation architecture. Local services described here are behavioral simulations of AWS concepts, not AWS implementations.

## 1. Product Overview

### 1.1 Summary

The project is a zero-cost, local-first research and learning system for generating reproducible failure experiments in a serverless-style application. It injects six controlled fault classes into an order-processing workflow, captures correlated traces, metrics, and structured logs, labels generated cases with injector-established ground truth, constructs execution-causality graphs, and ranks likely root-cause components using an interpretable lightweight method. It compares that method with selected, documented adaptations of relevant RCA baselines.

### 1.2 Vision and purpose

Make failure behavior in event-driven serverless systems easier to study on a student laptop. A user should be able to reproduce a small experiment, inspect its telemetry, see how a root-cause ranking was derived, and understand where the simulation differs from managed cloud services.

### 1.3 Category and background

Academic research-engineering project, educational fault-injection harness, compact labeled telemetry dataset, and explainable RCA prototype. The project combines the original API Gateway → Lambda → SQS/EventBridge → DynamoDB concept with a local workload generator and an evaluation pipeline.

## 2. Problem Statement

Failures in distributed applications may be reported far from their origin. A timeout can be a symptom of queue delay; a downstream error can trigger retries and duplicate work; and asynchronous execution splits a request across processes and time. These effects make diagnosis difficult, while production traces may be inaccessible, expensive, sensitive, or difficult to reproduce.

The project addresses the lack of a small, transparent teaching and evaluation environment that produces controlled serverless-style failures with known labels and linked telemetry. It is useful for studying whether execution relationships and asynchronous-hop timing can help rank responsible components. The generated cases are synthetic and cannot establish that a method works equally well in production.

## 3. Motivation and Objectives

### 3.1 Objectives

- Build a local, reproducible simulation of the conceptual serverless pipeline.
- Retain all six required fault scenarios.
- Capture and correlate traces, logs, and metrics with experiment and request identifiers.
- Produce compact, schema-validated datasets with explicit ground truth.
- Build causal execution graphs that represent asynchronous handoffs.
- Implement and explain a lightweight component-ranking RCA method.
- Evaluate it against selected, fairly adapted baselines on the same cases and information.
- Teach the student the concepts, design choices, implementation, execution, verification, integration, real-world context, and learning checkpoints throughout development.
- Keep preferred aggregate project storage at or below 2 GiB, stop setup preflight at 2.5 GiB, and enforce a 3 GiB absolute ceiling across every project-attributable file and cache; expenditure remains at ₹0.

### 3.2 Learning outcomes

The student should be able to explain serverless and event-driven systems, queue semantics, retries and poison-message handling, fault injection, correlation and distributed tracing, telemetry schemas, asynchronous causality, graph traversal, RCA evaluation, experimental controls, and the simulation's limitations.

## 4. Target Users and Use Cases

### 4.1 Users

- **Student author:** builds, studies, debugs, and presents the system.
- **Academic reviewer or instructor:** inspects reproducibility, requirements, evidence, and limitations.
- **Interview reviewer:** evaluates systems reasoning, engineering quality, and the student's ability to explain trade-offs.
- **Future contributor:** adds fault models, baselines, or presentation interfaces.

### 4.2 Primary workflows

1. Select a scenario, seed, bounded workload, and output limits.
2. Run a healthy control or one injected fault at a time.
3. Inspect correlated telemetry and the ground-truth label.
4. Generate and validate a dataset case.
5. Construct its asynchronous causal graph and run RCA.
6. Compare rankings with ground truth and selected baselines.
7. Export compact results and charts for an academic report or demonstration.

The first usable interface is a command-line workflow. A dashboard and simultaneous-fault experiments are future extensions supported by modular product boundaries.

## 5. Product Scope

### 5.1 In scope

- Local order-processing simulation corresponding conceptually to API Gateway, Lambda, SQS, EventBridge, and DynamoDB.
- Normal processing, bounded load generation, six faults, correlated telemetry, labels, dataset export, graph construction, explainable RCA, selected baseline evaluation, charts, reproducibility controls, documentation, and teaching checkpoints.
- Configurable workload, concurrency, experiment count, retention, dataset size, and output limits.
- Safe, explicit cleanup commands that preview affected generated paths and never remove source, user files, or finalized results implicitly.

### 5.2 Out of scope for the initial release

- Required AWS accounts, AWS deployment, paid infrastructure, or paid APIs.
- Claiming that local components are actual AWS services or that synthetic evaluation proves production performance.
- LLM-based RCA, pretrained models, large external datasets, Docker requirement, or a heavyweight monitoring stack.
- Simultaneous faults and dashboard in the first release; both remain extension goals.

### 5.3 Four development blocks

1. **Application and workload foundation:** normal order request, worker, local queue/event flow, persistence abstraction, correlation, and bounded load generator.
2. **Fault injection and observability:** six configurable faults and linked traces, logs, metrics, and asynchronous-hop metadata.
3. **Dataset and RCA:** normalization, labels, validation, compact exports, causal graphs, interpretable ranking, and explanations.
4. **Evaluation and final product:** adapted baselines, metrics, experiments, charts, end-to-end demonstration, and final documentation.

Each block requires discussion and approval before implementation, then teaching, implementation, verification, demonstration, documentation, and milestone review. Product approval precedes architecture design; architecture approval precedes code.

## 6. Functional Requirements

Each requirement is accepted only when its stated evidence can be demonstrated in a small local run.

| ID | Requirement | Acceptance criteria |
|---|---|---|
| FR-001 | Simulate the conceptual API Gateway → Lambda → SQS/EventBridge → DynamoDB order flow. | A healthy order can be submitted, processed, and retrieved through documented local interfaces; component boundaries and simulation limits are documented. |
| FR-002 | Correlate work across synchronous requests and asynchronous hops. | A generated case has stable experiment, request, message, and trace correlation identifiers sufficient to connect its records. |
| FR-003 | Generate bounded workloads. | User-configurable request count and concurrency are validated; defaults are small and respect storage/output caps. |
| FR-004 | Inject throttling. | Configurable capacity rejection is reproducible from a seed; throttled requests and affected components appear in telemetry and ground truth. |
| FR-005 | Inject timeouts. | A selected operation exceeds a configured deadline or simulates timeout behavior; timeout symptom and originating component are labeled. |
| FR-006 | Inject cold-start storms. | Configurable worker initialization delay is applied to a bounded group of cold workers; warm/cold state and delay are observable and labeled. |
| FR-007 | Inject downstream 5xx errors. | A selected downstream operation returns a simulated 5xx and records retries/outcome according to the approved policy. |
| FR-008 | Inject IAM permission denials. | A simulated authorization policy denies a named action; denial is logged and labeled without claiming AWS IAM integration. |
| FR-009 | Inject poison messages. | A malformed or repeatedly failing message follows configured retry and dead-letter behavior, with bounded attempts and observable outcome. |
| FR-010 | Collect traces, metrics, and structured logs. | Records contain timestamps, component identity, correlation fields, and scenario context; a validator reports missing or malformed required fields. |
| FR-011 | Preserve injector ground truth. | Each case records fault type, target component/operation, injection interval, seed, and configuration separately from RCA input. |
| FR-012 | Normalize and export datasets. | Bounded JSONL/CSV exports conform to versioned schemas, validate successfully, and can be regenerated from recorded configuration and seed. |
| FR-013 | Construct causal execution graphs. | Nodes and edges represent observed operations and explicit sync/async handoffs; graph references retain trace/message identifiers and timing. |
| FR-014 | Rank root-cause components with explanations. | RCA emits a ranked component list, score or evidence fields, and a human-readable explanation; it does not consume hidden ground-truth labels. |
| FR-015 | Evaluate RCA. | The pipeline reports predeclared ranking and classification metrics against ground truth and selected baselines using equivalent case inputs. |
| FR-016 | Visualize results. | Small generated charts show experiment/evaluation summaries and are reproducible from retained result files. |
| FR-017 | Reproduce and clean experiments safely. | A recorded config and seed can regenerate a case within documented timing limits; cleanup previews its bounded generated targets and requires explicit execution. |
| FR-018 | Keep extension points modular. | Fault definitions, telemetry schema, RCA rankers, evaluation methods, and presentation interface have documented boundaries that can accommodate simultaneous-fault and dashboard work without redesigning the core data model. |
| FR-019 | Enforce storage preflight and bounded operations. | Available disk space and projected storage are checked before software installation, experiment runs, and dataset generation. Projections include final installed/output size plus temporary download and extraction space and package-manager caches. Operations that would exceed configured or absolute limits are rejected before writing; files remain within the approved project location and are never silently redirected to another drive. |
| FR-020 | Control dependencies and Python setup. | Before installing Python or dependencies, the student receives a comparison of suitable options, approximate footprint, purpose, essential/optional status, and file locations, then explicitly approves the selected installation. Duplicate Python installations and environments are avoided. |

## 7. Non-Functional Requirements

| ID | Requirement | Acceptance criteria |
|---|---|---|
| NFR-001 | Zero cost. | Required workflows use local/free software and require no paid service, cloud deployment, paid API, or credit card. |
| NFR-002 | Storage ceiling. | Preferred total footprint is at most 2 GiB; setup preflight stops at 2.5 GiB; 3 GiB is the absolute ceiling for checkout, Python runtime, one environment, packages, caches, temporary files, logs, traces, datasets, and outputs combined. These are boundaries, not targets to fill. |
| NFR-003 | Resource efficiency. | Defaults use small batches and bounded concurrency; memory and disk use are measured during representative runs and documented. |
| NFR-011 | Storage preflight and location control. | Check available space and projected storage before every install, experiment, and dataset generation. Include temporary downloads, extraction working space, package-manager caches, and final output in the projection. Reject an operation safely before writing if its projection exceeds configured limits, available space, the 2.5 GiB setup preflight stop, or the 3 GiB absolute cap. Never silently move data outside the approved D: project location. |
| NFR-004 | Windows portability. | Setup and execution instructions target Windows 11 and avoid mandatory containers or Unix-only tools. |
| NFR-005 | Reproducibility. | Seeds, scenario configuration, schema/software version, and experiment parameters are recorded; nondeterministic timing limits are explained. |
| NFR-006 | Modularity and maintainability. | Components have clear interfaces, typed data structures where useful, configuration separated from logic, and focused documentation. |
| NFR-007 | Testability. | Each fault, schema, graph relation, and ranking behavior has a deterministic verification path with small fixtures. |
| NFR-008 | Data integrity and privacy. | Generated records are synthetic; no credentials or personal data are needed; source control excludes environments and bulky outputs. |
| NFR-009 | Safety of cleanup. | No cleanup runs automatically; preview and explicit target selection are provided; source and finalized outputs are protected. |
| NFR-010 | Explainability. | RCA evidence and ranking logic can be inspected without a model download or opaque external service. |

## 8. Fault Scenario Specifications

| Fault | Simulated problem and expected behavior | Symptoms and telemetry | Ground truth and success evidence |
|---|---|---|---|
| Throttling | Worker/service capacity limit rejects or delays excess work. | Rejection/throttle count, queue depth/age, retries, latency, affected component. | Injector target and interval are recorded; repeatable seeded run creates the configured throttle symptom. |
| Timeout | Operation exceeds its deadline or waits beyond a configured threshold. | Start/end/deadline timestamps, timeout outcome, upstream wait, retries. | Timed-out operation is labeled; bounded run shows expected timeout and downstream/upstream effects. |
| Cold-start storm | Multiple workers incur simulated initialization delay. | Cold/warm marker, initialization duration, concurrent startup count, latency. | Selected workers and interval are recorded; delay pattern is visible and repeatable within timing tolerance. |
| Downstream 5xx | A downstream dependency returns a simulated server error. | Status/outcome, retry attempts, dependency span, error log, request result. | Dependency/operation is labeled; configured failure rate/count and retry behavior are observed. |
| IAM denial | Local policy check rejects a simulated action. | Principal/action/resource identifiers (synthetic), denied outcome, error event. | Denied action and component are labeled; no real IAM credentials or AWS call are involved. |
| Poison message | Invalid or permanently failing message cannot be processed successfully. | Attempt count, validation/handler error, queue state, dead-letter transition. | Message and failure class are labeled; retries stop at configured bound and message reaches documented terminal state. |

Faults run singly in the initial release, with healthy controls. The data model must allow future multi-fault labels and overlapping intervals.

## 9. Dataset Requirements

Dataset purpose is to support reproducible experiments and evaluate RCA on known synthetic cases. Sources are generated application events, spans, metrics, logs, scenario configuration, and injector records.

Each case must include a case/experiment ID, seed, schema version, start/end times, workload parameters, scenario and target, ground-truth interval, and references joining request, trace, message, and component records. Trace records include span/operation identity, parent or causal reference, component, start/end or duration, status, and async-hop type. Logs include timestamp, level, component, event, correlation identifiers, and compact structured attributes. Metrics include timestamp/window, metric name, component, value, unit, and labels.

Labels distinguish injected fault class, responsible component/operation, affected components, and observed symptoms. Ground truth is stored outside the RCA feature view to prevent leakage. Export begins with JSONL and CSV; any schema or format change is versioned. Validation checks required fields, identifier joins, timestamp order, label consistency, bounds, and valid serialization. Raw data is bounded and regeneratable; only a small representative sample and summaries should be retained in source control.

## 10. RCA Requirements

The RCA task is initially: given telemetry from a case and a symptom window, rank the responsible component(s) for a single injected fault and explain the ranking. Inputs include spans, asynchronous relationships, timing, relevant logs/metrics, and symptom window. Hidden injector labels are excluded.

The graph represents observed execution and explicit asynchronous handoffs. Timing analysis accounts for queue wait and worker execution separately where telemetry supports it. Ranking must be deterministic for fixed inputs, expose evidence per candidate, identify missing/ambiguous evidence, and allow future rankers through an interface. It must not claim graph correlation alone proves causality.

Evaluation reports component-ranking performance (including top-k accuracy and reciprocal rank), fault identification/classification or detection measures where applicable, and per-fault results for all six scenarios. Metric definitions, tie handling, candidate set, leakage controls, and aggregation across cases must be documented before results are interpreted. Multi-fault attribution is future work.

## 11. Benchmarking Requirements

Research-style evaluation will adapt relevant, feasible RCAEval baselines after review of original papers, official materials, and implementation requirements. Baselines will be selected for methodological relevance and local resource feasibility; adaptations must be named and justified. No baseline will be represented as an exact reproduction unless its protocol and data requirements are met.

Compare methods on the same generated cases, candidate components, symptom windows, and available telemetry. Keep ground truth hidden from rankers. Report component-ranking performance, fault identification/classification where applicable, per-fault results, case counts, seeds, workload/fault configuration, runtime/resource observations when practical, uncertainty, and limitations. Define metrics and aggregation before interpreting results. Do not promise improved accuracy or research novelty before experiments. First investigate lightweight baseline methods and adaptations; do not install the complete RCAEval environment by default. Large RCAEval datasets or heavyweight dependencies are not required.

## 12. User Experience and Demonstration

The CLI guides a user to choose a healthy or fault scenario, configure a small workload and seed, run it, inspect telemetry, generate/validate a dataset case, run RCA, and create evaluation summaries/charts. Defaults are conservative. Before an operation that may exceed a configured output limit, the system rejects it with an explanation and suggested smaller parameters. Documentation provides commands and expected outputs after the implementation environment is approved and available.

The demonstration should show one healthy control and at least one case for each of the six fault types, then dataset validation, graph inspection, RCA explanation, and a compact evaluation report. A dashboard can later consume the same experiment and result interfaces.

## 13. Success and Acceptance Criteria

The initial product is accepted when:

1. A normal order traverses all conceptual stages locally and correlation can be followed end to end.
2. All six faults can be selected, bounded, labeled, and demonstrated with expected telemetry.
3. A small dataset exports and passes schema/correlation validation.
4. Async causal graphs preserve message and timing relationships.
5. RCA produces an interpretable ranking without label leakage.
6. Selected adapted baselines and evaluation metrics run on the same cases and produce actual recorded results.
7. A documented end-to-end demonstration is repeatable from configuration and seeds within stated timing tolerance.
8. Tests and limitations distinguish implemented, simulated, tested, and planned behavior.
9. No paid infrastructure is necessary; the preferred total footprint stays at or below 2 GiB and the measured aggregate never exceeds the 3 GiB absolute cap. Setup preflight stops at 2.5 GiB.
10. Storage preflight includes temporary downloads, extraction space, and package-manager caches; it rejects over-budget installs, experiments, and dataset generation before writing and keeps project files within the approved D: location. Python/dependency shortlist and disk estimates were reviewed and approved before installation.
11. The student can explain the central concepts and decisions through documented teaching notes and checkpoints.
12. User reviews and approves the Product Document before architecture work; architecture is reviewed and approved before code; each development block receives its own discussion and milestone review.

## 14. Risks and Constraints

- 8 GB RAM and limited storage constrain concurrency, dependencies, retention, and baseline selection.
- CPython 3.14.10 x64 and one `.venv` are installed at the approved D: paths. Avoid duplicate runtimes/environments.
- Local implementations approximate AWS contracts and omit managed-service scaling, isolation, networking, and operational behavior.
- Simulated timing is sensitive to Windows scheduling and host load.
- RCAEval setup or datasets may exceed budget; adaptations can reduce comparability and must be disclosed.
- Synthetic workloads may create unrealistically clean labels or narrow failure distributions.
- Architecture must define bounded retry count, retry delays, duplicate-message/idempotency behavior, poison-message handling, dead-letter handling, and recovery for transient and permanent failures.
- Git push access is unverified; a credential-helper launch error occurred during discovery. Resolve through normal local GitHub authentication before a future push; never request secrets in chat.
- Exact project deadline remains pending.

## 15. Assumptions and Dependencies

- Target is a college academic project and interview portfolio with research-oriented evaluation where feasible.
- Order processing is an acceptable domain as long as it supports the original conceptual architecture and all six faults.
- Initial experiments use healthy controls and one injected fault at a time; simultaneous faults are a future extension.
- CLI and generated charts are acceptable initial interaction modes; a dashboard is a future extension.
- The approved project location and eventual single environment are `D:\Serverless-Fault-Injection-RCA\serverless-rca`, subject to a fresh free-space check before setup. Do not write project-attributable files to another drive without explicit approval.
- Preferred aggregate footprint is at most 2 GiB; setup preflight stop is 2.5 GiB and absolute maximum is 3 GiB across all project-attributable storage. Configurable limits and preflight checks prevent over-budget writes.
- The student will review and approve the Product Document before technical architecture design.
- Before installs, provide a dependency shortlist with purpose, approximate footprint/location, and essential/optional status. Investigate lightweight RCA baseline adaptations first; do not install full RCAEval by default. No installation is approved by this document.

## 16. Future Scope

- Simultaneous and interacting faults with multi-label ground truth.
- Dashboard over the same experiment/result interfaces as the CLI.
- Online RCA and streaming telemetry.
- Cost-aware trace sampling concepts, evaluated in simulation.
- Additional rankers or carefully scoped LLM-based RCA agents only after the interpretable core is complete.
- Optional comparison against external datasets if storage, license, and reproducibility constraints permit.
- Optional AWS deployment as a separately approved extension; never required for completion.

## 17. Glossary

See [`GLOSSARY.md`](GLOSSARY.md) for terms including asynchronous hop, cold start, causal graph, ground truth, poison message, root-cause analysis, span, trace, and throttle.

## Review Decisions

Review status: this Version 0.2 draft incorporates the user's final clarifications and is awaiting explicit approval before architecture work.

Decisions still open:

- Exact deadline and any academic rubric; the deadline may remain pending.
- Whether to emphasize particular evaluation measures beyond component ranking, applicable fault identification/classification, and per-fault reporting.
- During architecture review, compare alternatives and trade-offs for bounded retry counts/delays, duplicate-message handling, poison-message/dead-letter behavior, and recovery semantics before requesting approval.

Confirmed decisions: project location is `D:\Serverless-Fault-Injection-RCA\serverless-rca`; preferred total footprint is at most 2 GiB, setup preflight stops at 2.5 GiB, and the absolute maximum is 3 GiB. Storage projections include temporary downloads, extraction space, package-manager caches, and final files. Block 1 uses CPython 3.14.10 x64, FastAPI 0.140.0, Starlette 1.10.0, minimal Uvicorn, SQLite, Pytest and Ruff in the single approved environment.





## 18. Support Engineer Intern alignment and learning track

The project is intended to support a second-year BTech CS student's Amazon Support Engineer Intern application. It should demonstrate practical troubleshooting and systems reasoning through the existing project scope: trace a symptom to API, worker, queue, event route, or persistence; inspect structured logs/metrics/spans; query SQL state; explain retries and access-denied outcomes; verify recovery; and write concise evidence-based incident summaries. Do not add features solely for keyword matching.

### AWS-to-local map

| AWS concept/service | Required local analogue | Explicit boundary |
|---|---|---|
| API Gateway | FastAPI request interface | Not managed gateway auth, quotas, or scaling. |
| Lambda | Python handlers/workers | Not Lambda lifecycle or autoscaling. |
| SQS | SQLite-backed work queue | Models leases/ack/retry/DLQ; not distributed SQS guarantees. |
| EventBridge | SQLite outbox and local event router | Models committed event routing; not AWS event matching/delivery. |
| DynamoDB | SQLite persistence adapter | Models selected keyed state; not DynamoDB consistency/partitioning. |
| IAM | Named-action local policy simulation | Models authorization denial; not AWS IAM evaluation. |
| CloudWatch | Structured JSON logs and custom local metrics | Models investigation; not CloudWatch service/alarms. |
| X-Ray | Correlated local trace/span records | Models trace context; not X-Ray integration. |
| EC2 | Separate eligible learning lab/material | Learning-only; no project EC2 instance. |

AWS learning is a separate track using eligible Skill Builder Premium labs when available, or official learning materials and local examples. No AWS resources without eligibility and cost review and explicit user approval. Unix/Linux command-line skills should be taught through an already available shell or lab; WSL/Linux installation is optional and needs separate footprint review and approval. Cover navigation/search, permissions, processes, environment variables, networking, and shell basics.

## 19. Approved local DLQ replay requirement

After an exhausted DLQ message is inspected and its underlying issue addressed, an operator may initiate exactly one manual replay attempt for that message. Replay is explicit, bounded, and audited; it is never automatic. Preserve message_id, event_id, original automatic attempt counters, complete attempt history, and deduplication keys. The audit record includes operator action/identifier, timestamp, reason, replay request/ID, and outcome. If prior work or subscriber effect completed, skip it without duplicating effects. If the manual replay fails, mark the record inspect-only and reject further replay. This is a local simulation policy, not an AWS guarantee.
