"""Deterministic, label-blind component ranking over observed local telemetry."""

import json
import math
from pathlib import Path

from .dataset import OBSERVED_COMPONENTS, load_feature, validate_case
from .graph import build_graph
from .settings import MAX_RUN_OUTPUT_BYTES, OUTPUTS_DIR
from .storage import preflight_run


def _metric(feature: dict, component: str, name: str) -> float:
    return sum(
        float(row["value"])
        for row in feature["metrics"]
        if row["component"] == component and row["metric_name"] == name
    )


def identify_fault(feature: dict[str, object]) -> str | None:
    """Classify explicit local symptoms; not a general production classifier."""
    validate_case(feature)
    categories = {a["failure_category"] for a in feature["attempts"] if a["failure_category"]}
    cold = _metric(feature, "worker-initialization", "initialization_delay_ms_sum") > 0
    if not categories:
        return "cold-start-storm" if cold else None
    if categories == {"timeout"} and cold:
        return "cold-start-storm"
    mapping = {
        "throttling": "throttling",
        "timeout": "timeout",
        "downstream_5xx": "downstream-5xx",
        "iam_denial": "iam-denial",
        "poison_message": "poison-message",
    }
    return mapping.get(next(iter(categories)), "ambiguous") if len(categories) == 1 else "ambiguous"


def rank_components(feature: dict[str, object], *, graph_support: bool = True) -> dict[str, object]:
    """Rank a fixed candidate set; injected labels never enter this function."""
    validate_case(feature)
    graph = build_graph(feature)
    attempts = feature["attempts"]
    failures = [a for a in attempts if a["failure_category"]]
    failed_logs = [
        row
        for row in feature["logs"]
        if row["outcome"] not in ("success", "duplicate-skipped", "duplicate_skipped")
    ]
    failed_message_ids = {row["message_id"] for row in failures}
    stage_failure_counts = {
        component: sum(
            row["component"] == component and row["message_id"] in failed_message_ids
            for row in failed_logs
        )
        for component in OBSERVED_COMPONENTS
    }
    matched_failures = min(len(failures), sum(stage_failure_counts.values()))
    fallback_failures = len(failures) - matched_failures
    init_delay = _metric(feature, "worker-initialization", "initialization_delay_ms_sum")
    init_count = _metric(feature, "worker-initialization", "cold_start_count")
    if not failures and init_delay <= 0 and not failed_logs:
        return {
            "schema_version": "rca-1",
            "case_id": feature["case_id"],
            "status": "no-observed-incident",
            "fault_identification": identify_fault(feature),
            "ranking": [],
            "graph": graph,
            "limitations": list(feature["evidence_gaps"]),
        }
    attempt_count = max(len(attempts), 1)
    scores: dict[str, dict[str, object]] = {}
    for component in sorted(OBSERVED_COMPONENTS):
        terms: dict[str, float] = {}
        evidence: list[str] = []
        observed_failures = stage_failure_counts[component]
        if component == "order-worker":
            observed_failures += fallback_failures
        if observed_failures:
            terms["failed_attempts"] = 4 * min(observed_failures, 3)
            categories = sorted({str(a["failure_category"]) for a in failures})
            evidence.append(
                f"{observed_failures} failed work attempt(s) associated with "
                f"this component; observed categories: {', '.join(categories)}"
            )
        component_log_errors = sum(row["component"] == component for row in failed_logs)
        if component_log_errors and not observed_failures:
            terms["failed_logs"] = 4 * min(component_log_errors, 3)
            evidence.append(f"{component_log_errors} failure log record(s)")
        if component == "worker-initialization" and init_delay > 0:
            terms["initialization_delay"] = min(8.0, init_delay / max(init_count, 1) / 25)
            evidence.append(f"{init_count:g} cold initialization(s), {init_delay:g} ms total delay")
        if component == "work-queue":
            queue_wait = _metric(feature, component, "queue_wait_ms_sum") / attempt_count
            if queue_wait > 100:
                # Queue age is often a propagated symptom when work is processed
                # sequentially; keep it below a direct initialization signal.
                terms["queue_wait"] = min(1.0, math.log1p(queue_wait / 100))
                evidence.append(f"mean observed queue wait {queue_wait:.1f} ms")
        if component == "order-worker":
            processing = _metric(feature, component, "processing_ms_sum") / attempt_count
            if processing > 100:
                terms["processing_delay"] = min(2.0, math.log1p(processing / 100))
                evidence.append(f"mean observed worker processing {processing:.1f} ms")
        failed_spans = {
            node["id"]
            for node in graph["nodes"]
            if node.get("kind") == "span"
            and node.get("component") == component
            and node.get("outcome") not in ("success", "duplicate-skipped", "duplicate_skipped")
        }
        supported_edges = sum(
            edge["source"] in failed_spans or edge["target"] in failed_spans
            for edge in graph["edges"]
        )
        if supported_edges and graph_support:
            terms["graph_support"] = min(0.5, 0.1 * supported_edges)
            evidence.append(
                f"{supported_edges} explicit handoff/parent edge(s) touch failure spans"
            )
        scores[component] = {
            "component": component,
            "score": round(sum(terms.values()), 4),
            "score_terms": terms,
            "evidence": evidence,
        }
    ranking = sorted(scores.values(), key=lambda row: (-row["score"], row["component"]))
    limitations = list(feature["evidence_gaps"])
    if len(ranking) > 1 and ranking[0]["score"] == ranking[1]["score"]:
        limitations.append("top score is tied; alphabetical order breaks the tie")
    if ranking[0]["score"] <= 0:
        limitations.append("no positive component evidence; ranking is inconclusive")
    return {
        "schema_version": "rca-1",
        "case_id": feature["case_id"],
        "status": "ranked",
        "fault_identification": identify_fault(feature),
        "ranking": ranking,
        "graph": graph,
        "limitations": limitations,
    }


def save_prediction(feature_path: Path, *, output_dir: Path = OUTPUTS_DIR) -> Path:
    feature = load_feature(feature_path)
    prediction = rank_components(feature)
    encoded = (json.dumps(prediction, sort_keys=True, separators=(",", ":")) + "\n").encode()
    if len(encoded) > MAX_RUN_OUTPUT_BYTES:
        raise ValueError("RCA output exceeds 25 MiB per-run cap")
    path = output_dir / f"{feature['case_id']}.rca.json"
    if path.exists():
        raise FileExistsError(
            "RCA prediction already exists; existing results are never overwritten"
        )
    preflight_run(database_growth=0, output_growth=len(encoded))
    output_dir.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as target:
        target.write(encoded)
    return path
