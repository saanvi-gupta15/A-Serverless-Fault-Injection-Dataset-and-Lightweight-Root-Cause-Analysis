# Final Project Review — Local Simulation

**Status:** Blocks 1–4 implemented and pushed; finalization checks are recorded in `IMPLEMENTATION_LOG.md`. This is an academic demonstration on one Windows laptop, not an AWS deployment or a production RCA validation.

## Requirements and evidence

| Approved PRD area | Demonstrable evidence | Boundary |
|---|---|---|
| FR-001–003: healthy application, correlation and bounded workload | FastAPI order request, SQLite queue/worker/outbox/router, one-command workload, stable request/trace/message/event IDs; Block 1 and recovery tests | Local components model selected AWS ideas only. |
| FR-004–009: six controlled faults | One-at-a-time scenarios and per-fault tests; capacity-based local throttle, logical worker-slot delays, local principal/action/resource denial, permanent quarantine, three automatic attempts for transients, one audited manual replay | Simulated timing and policies are project rules, not AWS defaults. Logical slots are processed locally and do not reproduce Lambda scaling. |
| FR-010–012: telemetry and labelled dataset | JSON logs, metrics, trace-like records, versioned feature/label JSONL and CSV; new labels include per-attempt injection intervals; validator and old-file compatibility check | Raw logs/configuration contain hidden injector context. RCA must read the feature file only. Old labels have no injection interval. |
| FR-013–014: execution graph and RCA | Explicit message/event handoff edges, trace/timestamp-bearing span nodes, deterministic ten-component ranking and score explanations; tests remove handoffs to verify edges disappear | Observed execution links do not prove causation. |
| FR-015–016: evaluation and chart | Two documented 21-case synthetic studies, matched baselines, per-fault metrics, sealed prediction hash, small SVG/CSV/JSON samples | The score rule changed after the exploratory study; only the fresh-seed run checks that revision. No independent system holdout. |
| FR-017–020: reproducibility, cleanup, limits and environment | Seeds/configuration recorded, bounded CLI preflights, preview-only selected-file cleanup, one approved runtime and environment, reviewed dependency pins | Seeds do not reproduce OS scheduling or exact duration. Installer preflight is an operator procedure; there is no automatic installer. |

See `PRODUCT_REQUIREMENTS.md` for complete acceptance wording, `TESTING_STRATEGY.md` for test scope and `EVALUATION_RESULTS.md` for exact measured numbers.

`RESUME_EVIDENCE.md` maps the student's fixed resume text to commands, code and test evidence. A repeatable Pytest end-to-end cohort measured 12/12 Top-1 fault cases across two seeds and six scenarios, with 2/2 healthy abstentions. This small synthetic measurement is separate from the earlier CLI study and does not establish production accuracy.

## What the experiments support

The fresh-seed confirmation ranked the labelled component first in 18/18 fault cases and abstained on 3/3 healthy controls. The prior exploratory run was 15/18 Top-1; all misses involved cold-start queue-wait weighting. The later no-graph ablation tied the full method, so the data do **not** show that its graph term improves ranking. These results establish a reproducible synthetic demonstration, not a general accuracy estimate or a claim of research novelty.

## Handoff demonstration

1. Run `python -m serverless_rca workload --count 2 --concurrency 1 --seed 17` and a separate run with `--fault downstream-5xx` from the approved D: environment. Both operations preflight storage and create unique outputs.
2. Use the experiment IDs printed by the CLI to export each with `python -m serverless_rca dataset --experiment-id <id>`. Point `python -m serverless_rca rca --features <absolute-feature-jsonl-path>` at each feature file.
3. Read the prediction's cited attempts, stage, queue wait and handoff IDs. Then open the separate label for ground truth and explain why the healthy case abstains.
4. Open `docs/samples/block4_confirmation_report.json` and `docs/samples/block4_confirmation_chart.svg` to discuss the research-style comparison and its limits. Use the existing `scripts/run_block4_demo.ps1` only when a new bounded batch is desired.

The README gives PowerShell setup and command details. The learning notes explain how to investigate queue backlog versus worker delay, at-least-once delivery, label leakage and the ablation result.

## Honest remaining work

- Some PRD acceptance details extend beyond the fixed resume text: metric records are aggregated rather than carrying timestamp/window/label fields; cases do not yet record a software-version field or accept an explicit symptom window; representative peak RAM has not been documented. These should be completed before claiming exact PRD acceptance.
- The lightweight evaluation baselines follow a matched-case protocol but are not RCAEval method adaptations. A comparison against independent or noisier telemetry remains future research work.
- Simultaneous faults, dashboard, online RCA and optional OpenTelemetry are future extensions. A versioned multi-fault label shape would be needed; the existing queue, telemetry and graph boundaries remain usable.
- Robustness to missing/noisy logs, more workloads, an independent system and external RCA datasets has not been evaluated. The diagnostic error stage is explicit in this simulator, making some cases easy.
- The exporter writes three files separately. A crash between writes can leave a partial set; it will not overwrite those files automatically. Human inspection is required.
- New injection intervals use a local wall clock around the injector call. Old experiments did not capture that interval; timing precision does not imply calibrated timing accuracy.
- The required project uses no AWS resources. AWS Skill Builder labs and any actual AWS deployment remain separate, approval-gated learning work.

## Resume claim boundary

It is supported to say the project **models** an AWS-style order pipeline locally, injects six faults, captures correlated telemetry, builds an explainable RCA ranking, and evaluates it on small reproducible synthetic cases. Do not say it was deployed on AWS, that graph scoring improved accuracy, or that 18/18 represents production incident accuracy.
