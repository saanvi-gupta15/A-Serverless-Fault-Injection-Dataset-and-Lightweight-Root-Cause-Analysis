# Dataset Schema — Planned (Block 3)

**Status:** Not implemented. No generated dataset or final schema is claimed.

The approved product requires compact, versioned JSONL/CSV cases containing a case/experiment ID, seed, workload and fault configuration, request/trace/message/component references, relevant spans/logs/metrics, and injector-established ground truth. Ground truth must be stored separately from the feature input supplied to the RCA ranker. The evaluator may join predictions with labels only after predictions are sealed.

Before Block 3, finalize required fields, types, validation rules, retention limits, and label isolation. The ranker must never see the hidden fault target or an equivalent label field. Exports must be bounded by the approved storage policy and reproducible from recorded configuration and seed.
