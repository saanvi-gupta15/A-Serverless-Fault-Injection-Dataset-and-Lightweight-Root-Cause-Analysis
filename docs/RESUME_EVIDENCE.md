# Evidence for the fixed resume description

The student's resume wording is fixed. This page records what each sentence means in the **local simulation** and how to demonstrate it. It does not claim AWS deployment or production diagnostic accuracy.

| Resume claim | Concrete evidence | Boundary to explain in an interview |
|---|---|---|
| Local order pipeline modeled on API Gateway, Lambda, SQS, EventBridge and DynamoDB | FastAPI request interface; Python worker; SQLite work queue, outbox, router and persistence; `tests/test_block1_flow.py` covers transaction rollback, acknowledgement, duplicate delivery and recovery | These are local analogues, not AWS services. |
| Throttling, timeouts, cold-start delays, IAM denials and poison messages | `serverless_rca/faults.py` implements all five; the project additionally includes downstream 5xx. Throttling checks queue depth against a configured admission capacity; cold delays belong to logical worker slots; denial evaluates a local principal/action/resource rule; `tests/test_fault_injection.py` checks behavior and recovery | The default throttle capacity is zero to make a small demonstration deterministic; use `--throttle-capacity 1` with multiple orders to show pressure-based rejection. Logical slots do not reproduce Lambda scaling. The rule evaluator is not AWS IAM. |
| Structured JSON logging, distributed request correlation IDs and latency metrics across asynchronous hops | `serverless_rca/telemetry.py` emits experiment, request, trace, span, message, event and order IDs. The worker and router propagate those IDs; queue wait, processing duration and cold delay are measured separately. `tests/test_portfolio_experiment.py` checks trace continuity and graph handoffs | “Distributed” describes correlation across separately executed local pipeline stages; there is no remote AWS service or OpenTelemetry backend. |
| Labelled fault-injection telemetry datasets | `serverless_rca/dataset.py` writes versioned label-free feature JSONL/CSV and a separate injector-ground-truth JSONL with fault type, target, configuration and new-run injection intervals; dataset tests check separation and validation | Older retained cases cannot reconstruct exact injection intervals. Raw logs and database contain injector context and must not be passed to the ranker. |
| Interpretable trace causal-graph RCA ranking algorithm | `serverless_rca/graph.py` builds observed span/message/event nodes and sync/async edges backed by parent-span, message or event IDs; `serverless_rca/rca.py` scores a fixed component set with visible terms and explanations | “Causal graph” here means an execution/handoff graph with evidence for ordering. It does not prove that a component caused a failure. The graph-score ablation tied the full ranker in the earlier benchmark. |
| Diagnostic accuracy through repeatable Pytest experiments | `tests/test_portfolio_experiment.py` runs two predetermined seeds, one healthy control and each of six faults per seed, two orders per case. It exports cases, seals predictions, scores them after label loading and independently recomputes Top-1 from predictions and labels. The observed run was **12/12 Top-1 fault cases** with **2/2 healthy abstentions**. The broader CLI study and per-fault baseline comparison are in `EVALUATION_RESULTS.md` | These are small synthetic cases with explicit failure-stage observations. The Pytest assertion guards against a large regression; the printed score is measured at runtime, not hard-coded as an expected perfect result. It cannot establish accuracy on production or independent systems. |

## Reproduce the Pytest accuracy evidence in PowerShell

From the approved D: checkout with the existing `.venv`:

```powershell
$env:TEMP = (Resolve-Path .tmp).Path
$env:TMP = $env:TEMP
$env:PYTHONDONTWRITEBYTECODE = '1'
& .\.venv\Scripts\python.exe -m pytest -q -s -p no:cacheprovider tests\test_portfolio_experiment.py
```

The test uses Pytest's isolated temporary folder on D:, leaves existing experiment outputs untouched, and adds no dependency. Seeds reproduce inputs and retry jitter; generated IDs and wall-clock timings vary. Inspect the test and `EVALUATION_RESULTS.md` before quoting any number.
