"""Small, documented diagnostic comparators on the same label-free cases."""

import random

from .dataset import OBSERVED_COMPONENTS, validate_case
from .graph import build_graph

BASELINE_METHODS = ("error-count", "latency-only", "graph-neighborhood", "seeded-random")
_NORMAL_OUTCOMES = {"success", "duplicate-skipped", "duplicate_skipped"}


def rank_baseline(feature: dict[str, object], method: str) -> list[str]:
    """Return every fixed candidate once, ordered by one simple signal."""
    validate_case(feature)
    if method not in BASELINE_METHODS:
        raise ValueError(f"unknown baseline: {method}")
    candidates = sorted(OBSERVED_COMPONENTS)
    if method == "seeded-random":
        random.Random(f"{feature['seed']}:{feature['case_id']}:baseline").shuffle(candidates)
        return candidates

    scores = dict.fromkeys(candidates, 0.0)
    failure_logs = [row for row in feature["logs"] if row["outcome"] not in _NORMAL_OUTCOMES]
    if method == "error-count":
        for row in failure_logs:
            scores[row["component"]] += 1
        # A lease expiry or rotated-away error log can leave only attempt history.
        missing = max(
            0, sum(bool(a["failure_category"]) for a in feature["attempts"]) - len(failure_logs)
        )
        scores["order-worker"] += missing
    elif method == "latency-only":
        duration_by_component: dict[str, list[float]] = {name: [] for name in candidates}
        for row in feature["logs"]:
            if isinstance(row["duration_ms"], (int, float)):
                duration_by_component[row["component"]].append(float(row["duration_ms"]))
            if row["component"] == "order-worker" and isinstance(
                row["queue_wait_ms"], (int, float)
            ):
                duration_by_component["work-queue"].append(float(row["queue_wait_ms"]))
        for component, values in duration_by_component.items():
            if values:
                scores[component] = sum(values) / len(values)
        init = [row for row in feature["metrics"] if row["component"] == "worker-initialization"]
        total = sum(
            float(row["value"])
            for row in init
            if row["metric_name"] == "initialization_delay_ms_sum"
        )
        count = sum(float(row["value"]) for row in init if row["metric_name"] == "cold_start_count")
        if total:
            scores["worker-initialization"] = total / max(count, 1)
    else:  # graph-neighborhood
        graph = build_graph(feature)
        failed_spans = {
            node["id"]: node["component"]
            for node in graph["nodes"]
            if node.get("kind") == "span" and node.get("outcome") not in _NORMAL_OUTCOMES
        }
        for edge in graph["edges"]:
            for node_id in (edge["source"], edge["target"]):
                if node_id in failed_spans:
                    scores[failed_spans[node_id]] += 1
    return sorted(candidates, key=lambda component: (-scores[component], component))
