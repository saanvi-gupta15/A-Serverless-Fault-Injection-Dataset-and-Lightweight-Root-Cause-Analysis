# A-Serverless-Fault-Injection-Dataset-and-Lightweight-Root-Cause-Analysis
Reproducible local fault-injection harness, labelled telemetry dataset and root-cause analysis for an order workflow that models selected API Gateway, Lambda, SQS, EventBridge and DynamoDB concepts.

> **Current state:** Blocks 1–4 implement the healthy order flow, six local fault scenarios, correlated observability, label-isolated cases, observed execution graphs, an explainable RCA ranker and a small reproducible evaluation. This project is a local simulation; it does not deploy to AWS or invoke AWS services. Results describe this simulator only.

## Run on Windows PowerShell

This checkout already has one approved CPython 3.14.10 runtime and one `.venv` on D:. Reuse them on this laptop; do not create a second environment. Run the commands below from this project folder. If PowerShell blocks activation, call `.\.venv\Scripts\python.exe` directly in place of `python` and `.\.venv\Scripts\ruff.exe` in place of `ruff`.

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
python -m serverless_rca rca --features 'D:\Serverless-Fault-Injection-RCA\serverless-rca\outputs\exp-<actual-id>.features.jsonl'
```

The dataset command creates separate `*.features.jsonl`, `*.labels.jsonl`, and label-free `*.features.csv` files. The RCA command reads **only** the feature JSONL and saves an explanation plus graph in `*.rca.json`. Both refuse to overwrite an existing file. The label file contains injector ground truth and is opened by the evaluator only after predictions are saved. See [dataset schema](docs/DATASET_SCHEMA.md), [RCA methodology](docs/RCA_METHODOLOGY.md) and [measured local results](docs/EVALUATION_RESULTS.md).

To repeat the bounded Block 4 demonstration with three unused seeds (21 cases, two orders each), run:

```powershell
& .\scripts\run_block4_demo.ps1 -Seeds 71,83,97
```

The script checks a batch storage allowance before running, then each workload, export and evaluation performs its own preflight. It prints case IDs and produces a sealed prediction JSONL, report JSON, CSV summary and SVG chart under `outputs/`. It adds no packages or AWS resources and never overwrites earlier results. The code supports at most three seeds per script invocation. The committed [representative report](docs/samples/block4_confirmation_report.json) and [chart](docs/samples/block4_confirmation_chart.svg) come from an actual fresh-seed local run; see the evaluation document for its exploratory predecessor and limitations.

To verify the resume's Pytest accuracy claim on a fresh, isolated **local simulation** cohort, run `python -m pytest -q -s -p no:cacheprovider tests/test_portfolio_experiment.py`. The test uses two fixed seeds, a healthy control and all six faults per seed; it prints actual Top-1 and checks the report against saved predictions and separate labels. The observed run was 12/12 Top-1 fault cases with 2/2 healthy abstentions. See [resume evidence](docs/RESUME_EVIDENCE.md) for the exact claim-to-evidence map and its limits.

The bounded workload accepts at most 100 orders and concurrency 5. Before writing, it checks D: free space, the 100 MiB SQLite cap, 25 MiB maximum per-run output, the 250 MiB combined outputs cap, and the 3 GiB aggregate project ceiling. Existing output files are never overwritten or deleted. Runtime files are written below `outputs/` on D:.

### Fresh clone on another Windows computer

The committed repository does not include the Python runtime, `.venv`, caches, database, logs or experiment outputs. Use one existing **CPython 3.14.10 x64** installation, or separately review and install it if absent. Before installing packages, check the chosen drive's free space and the projected runtime, environment, pip download/extraction and cache footprint. The current laptop's retained project footprint is about 195 MiB; allow at least 500 MiB peak setup headroom and keep the approved 2 GiB preferred, 2.5 GiB setup stop and 3 GiB absolute limits. A different computer needs its own measured preflight. `requirements.txt` pins the 20 approved direct and transitive packages; no OpenTelemetry or optional Uvicorn extras are required.

From a clone on an approved drive, set project-managed temporary and cache paths *inside that clone* before creating the single environment. The following is a template; review the resolved `$project` path and available space before running it. Windows itself may still make small managed writes on C:.

```powershell
$project = (Resolve-Path .).Path
$env:TEMP = Join-Path $project '.tmp'
$env:TMP = $env:TEMP
$env:PIP_CACHE_DIR = Join-Path $project '.cache\pip'
New-Item -ItemType Directory -Force -Path $env:TEMP, $env:PIP_CACHE_DIR | Out-Null
& '<existing-approved-python-3.14.10-path>' -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --no-cache-dir -r requirements.txt
& .\.venv\Scripts\python.exe -m pip check
& .\.venv\Scripts\python.exe -m pytest -p no:cacheprovider
```

The template creates the environment only for a **fresh clone**; do not run it in this prepared D: checkout. `.tmp` holds temporary downloads/extraction; `--no-cache-dir` avoids a second retained wheel cache. The project storage preflight covers experiments and exports after setup. Package installation needs its own manual peak-space check before starting.

Omitting `--fault` creates a healthy control. `--fault` accepts one scenario from `throttling`, `timeout`, `cold-start-storm`, `downstream-5xx`, `iam-denial`, or `poison-message`. Transient scenarios fail once per message and recover on retry by default; `--persistent` repeats transient faults to exercise the three-attempt DLQ path. IAM denial and malformed poison commands are permanent and quarantined. Cold starts add delay and only retry if the configured delay exceeds the deadline. Experiment summaries record mode, seed, scenario, target, retry outcomes and aggregate metrics. These components simulate selected local behaviors; none are AWS services.

Throttling compares local queue depth with `--throttle-capacity` (default 0 for a deterministic tiny demo). For example, `--count 2 --throttle-capacity 1 --fault throttling` creates pressure-based rejection. Cold-start delays attach to logical worker slots; those slots are not actual concurrent Lambda instances. IAM denial uses a small local allow-rule evaluator for principal, action and order resource; it is not AWS IAM.

An operator may request the one allowed manual replay for a transiently exhausted DLQ message after inspection/remediation:

```powershell
python -m serverless_rca replay --message-id '<message-id>' --operator 'student' --reason 'Inspected the transient dependency issue and confirmed recovery'
```

The command audits the operator, reason, request time and outcome. It does not reset the automatic attempt counter; a failed replay becomes inspect-only. It will not replay a quarantined permanent failure.

To expose the request API separately, run `python -m serverless_rca serve` and use `Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/orders -ContentType 'application/json' -Body '{"sku":"BOOK-1","quantity":2}'`. Then run `python -m serverless_rca worker-once` and `python -m serverless_rca route-once` in another PowerShell window. `GET /orders/{order_id}` reports accepted/processed state.

## Understand the healthy path

The FastAPI endpoint accepts and validates an order, then writes the order row and work command in one SQLite transaction. A worker leases the command, records its effect and an outbox event, and acknowledges only after those local effects are durable. The event router delivers an event to a local subscriber, which stores a deduplication key with its effect. JSON logs include request, trace, span, message, event and order identifiers. These components model selected AWS concepts and do not reproduce AWS service guarantees.

See [learning notes](docs/LEARNING_NOTES.md) for beginner-oriented concept explanations, the [implementation log](docs/IMPLEMENTATION_LOG.md) for measured verification, and the [final review](docs/FINAL_REVIEW.md) for the requirements evidence and limits. Generated logs, database files and run summaries are ignored by Git. Cleanup is manual and must be reviewed before deletion.

## Five-minute investigation and safe cleanup

Run a two-order healthy control, then a two-order `downstream-5xx` case with the same seed. Export each case and run RCA on each feature JSONL. The healthy case should abstain; the injected case should explain its ranked stage using observed logs, attempts, timing and graph handoffs. Compare the separate label **only after** reading the prediction, and inspect the corresponding experiment summary and [evaluation results](docs/EVALUATION_RESULTS.md). The local fault is a controlled simulation, so its diagnostic signal is cleaner than a production incident.

For storage review, `python -m serverless_rca cleanup --file 'exp-<actual-id>.features.csv'` previews **one** regenerable output file, its exact byte count and SHA-256 without deleting anything. The CLI accepts only selected feature, RCA or chart files under the approved outputs folder; it protects the database, logs, labels, predictions and evaluation reports. Actual deletion additionally needs `--execute --confirm-sha256 <preview-hash>` and the operator's explicit approval. No cleanup runs automatically, and no existing project output has been deleted for this handoff.
