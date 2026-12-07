# A-Serverless-Fault-Injection-Dataset-and-Lightweight-Root-Cause-Analysis
Reproducible local fault-injection harness, labelled telemetry dataset and root-cause analysis for an order workflow that models selected API Gateway, Lambda, SQS, EventBridge and DynamoDB concepts.

> **Current state:** Blocks 1–4 implement the healthy order flow, six local fault scenarios, correlated observability, label-isolated cases, observed execution graphs, an explainable RCA ranker and a small reproducible evaluation. This project is a local simulation; it does not deploy to AWS or invoke AWS services. Results describe this simulator only.

## Run on Windows PowerShell

```powershell
Set-Location 'D:\Serverless-Fault-Injection-RCA\serverless-rca'
& .\.venv\Scripts\Activate.ps1
python -m serverless_rca init
python -m serverless_rca workload --count 10 --concurrency 2 --seed 17
python -m serverless_rca workload --count 5 --concurrency 2 --seed 17 --fault downstream-5xx
python -m pytest
ruff check .
```

To export and investigate one completed run, find its `experiment_id` in its `outputs/exp-*.json` summary, then run:

```powershell
python -m serverless_rca dataset --experiment-id 'exp-...'
python -m serverless_rca rca --features 'D:\Serverless-Fault-Injection-RCA\serverless-rca\outputs\exp-....features.jsonl'
```

The dataset command creates separate `*.features.jsonl`, `*.labels.jsonl`, and label-free `*.features.csv` files. The RCA command reads **only** the feature JSONL and saves an explanation plus graph in `*.rca.json`. Both refuse to overwrite an existing file. The label file contains injector ground truth and is opened by the evaluator only after predictions are saved. See [dataset schema](docs/DATASET_SCHEMA.md), [RCA methodology](docs/RCA_METHODOLOGY.md) and [measured local results](docs/EVALUATION_RESULTS.md).

To repeat the bounded Block 4 demonstration with three unused seeds (21 cases, two orders each), run:

```powershell
& .\scripts\run_block4_demo.ps1 -Seeds 71,83,97
```

The script checks a batch storage allowance before running, then each workload, export and evaluation performs its own preflight. It prints case IDs and produces a sealed prediction JSONL, report JSON, CSV summary and SVG chart under `outputs/`. It adds no packages or AWS resources and never overwrites earlier results. The code supports at most three seeds per script invocation. The committed [representative report](docs/samples/block4_confirmation_report.json) and [chart](docs/samples/block4_confirmation_chart.svg) come from an actual fresh-seed local run; see the evaluation document for its exploratory predecessor and limitations.

The bounded workload accepts at most 100 orders and concurrency 5. Before writing, it checks D: free space, the 100 MiB SQLite cap, 25 MiB maximum per-run output, the 250 MiB combined outputs cap, and the 3 GiB aggregate project ceiling. Existing output files are never overwritten or deleted. Runtime files are written below `outputs/` on D:.

Omitting `--fault` creates a healthy control. `--fault` accepts one scenario from `throttling`, `timeout`, `cold-start-storm`, `downstream-5xx`, `iam-denial`, or `poison-message`. Transient scenarios fail once per message and recover on retry by default; `--persistent` repeats transient faults to exercise the three-attempt DLQ path. IAM denial and malformed poison commands are permanent and quarantined. Cold starts add delay and only retry if the configured delay exceeds the deadline. Experiment summaries record mode, seed, scenario, target, retry outcomes and aggregate metrics. These components simulate selected local behaviors; none are AWS services.

An operator may request the one allowed manual replay for a transiently exhausted DLQ message after inspection/remediation:

```powershell
python -m serverless_rca replay --message-id '<message-id>' --operator 'student' --reason 'Inspected the transient dependency issue and confirmed recovery'
```

The command audits the operator, reason, request time and outcome. It does not reset the automatic attempt counter; a failed replay becomes inspect-only. It will not replay a quarantined permanent failure.

To expose the request API separately, run `python -m serverless_rca serve` and use `Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/orders -ContentType 'application/json' -Body '{"sku":"BOOK-1","quantity":2}'`. Then run `python -m serverless_rca worker-once` and `python -m serverless_rca route-once` in another PowerShell window. `GET /orders/{order_id}` reports accepted/processed state.

## Understand the healthy path

The FastAPI endpoint accepts and validates an order, then writes the order row and work command in one SQLite transaction. A worker leases the command, records its effect and an outbox event, and acknowledges only after those local effects are durable. The event router delivers an event to a local subscriber, which stores a deduplication key with its effect. JSON logs include request, trace, span, message, event and order identifiers. These components model selected AWS concepts and do not reproduce AWS service guarantees.

See [docs/LEARNING_NOTES.md](docs/LEARNING_NOTES.md) for beginner-oriented concept explanations and [docs/IMPLEMENTATION_LOG.md](docs/IMPLEMENTATION_LOG.md) for what is implemented and verified. Generated logs, database files and run summaries are ignored by Git. Cleanup is manual and must be reviewed before deletion.
