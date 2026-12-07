# Dataset Schema — Block 3

**Status:** Implemented locally as `case-1`. One completed experiment becomes one case. This is a compact synthetic dataset format, not an AWS telemetry export. Block 4 now evaluates multiple cases; see [measured local results](EVALUATION_RESULTS.md) for their scope and limits.

## Files and separation

`python -m serverless_rca dataset --experiment-id <id>` creates three new files under `outputs/` and refuses to overwrite existing files:

| File | Contents | May enter RCA? |
|---|---|---|
| `<id>.features.jsonl` | One versioned, label-free case with observations | Yes |
| `<id>.labels.jsonl` | Injector-established scenario/target, local component-level label, mode | No |
| `<id>.features.csv` | One label-free count summary for inspection | Yes, but the current ranker reads JSONL |

The label file is separate for an evaluator to join by `case_id` **after** predictions have been saved. Do not point the ranker at the label file. The CLI schema validator rejects it. The CSV is a compact index, not a second complete trace representation.

## Feature case `case-1`

| Field | Meaning |
|---|---|
| `case_id`, `experiment_id`, `seed`, `schema_version` | Case identity and reproducibility metadata |
| `workload` | Order count and concurrency; no injected scenario/configuration |
| `orders` | Order/request/trace/request-span IDs and observed status |
| `work_messages` | Message/order IDs, observed state and automatic attempt count |
| `outbox_events` | Event/order IDs, observed state and subscriber attempt count |
| `attempts` | Work attempt kind/number/outcome, observed failure category and retry delay |
| `logs` | Allowlisted log/span fields: timestamp, severity, component, operation, outcome, correlation IDs, duration and queue wait |
| `metrics` | Allowlisted observed component, metric name, value and unit |
| `handoffs` | Explicit producer span, message/event ID and order ID from persisted work/outbox evidence |
| `evidence_gaps` | Missing/filtered observation warnings |

`fault_scenario`, `fault_target`, `fault_config`, `mode` and `root_component` are forbidden recursively in features. Free-form log `detail` is also excluded because it may contain injector context. Only stable operational component names are allowed. Older Block 2 failure records that used the hidden target as their component are excluded and counted as evidence gaps. Current failure logging records the operational stage that raised an error, using a name distinct from the injector target. The original raw logs and experiment configuration still contain diagnostic/injector context, so **the ranker must receive the exported feature file only**, never raw database/log files or an unrestricted output directory.

The separate label uses the exact injector scenario and fine-grained target, plus a local operational-stage label. The current stage set distinguishes all six injected sites. Because the same synthetic code emits a diagnostic failure record at the stage where it raises, cases can be easier than real incidents where errors surface far from their cause. Block 4 must compare against an error-count baseline with identical access to these observations and report this limitation plainly.

## Bounds, validation and reproducibility

Each export is assembled and schema-validated in memory, measured, then passed through the existing D: free-space, project, database and outputs preflight before any output file is created. A single export may not exceed 25 MiB; the combined outputs cap remains 250 MiB and project cap 3 GiB. Files are opened exclusively, never overwritten, and no cleanup runs automatically. The same recorded experiment, database state and retained logs produce the same feature content except that later replay can change observed state. Seeds reproduce workload inputs and retry jitter, but IDs, scheduling, timestamps and wall-clock durations vary. Rotated-away logs produce an explicit evidence gap rather than invented spans.

The current writer creates three distinct files directly. A process crash between file writes can leave a partial export; rerun refuses overwrite and requires human inspection of those files. This is a known local durability limit. Future batch export can add a manifest/transactional staging scheme within the same storage caps.
