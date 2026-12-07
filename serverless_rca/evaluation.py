"""Bounded, label-isolated local RCA evaluation and dependency-free charts."""

import csv
import hashlib
import io
import json
import math
import os
import re
from datetime import datetime
from html import escape
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from .baselines import BASELINE_METHODS, rank_baseline
from .dataset import OBSERVED_COMPONENTS, SCHEMA_VERSION, load_feature
from .faults import FaultScenario
from .rca import identify_fault, rank_components
from .settings import MAX_RUN_OUTPUT_BYTES, MIB, OUTPUTS_DIR
from .storage import preflight_run

METHODS = ("proposed", "proposed-no-graph", *BASELINE_METHODS)
MAX_EVALUATION_CASES = 24
EVALUATION_RESERVE_BYTES = 2 * MIB
CASE_ID_PATTERN = re.compile(r"exp-[0-9a-f]{16}\Z")


def _wilson_95(successes: int, count: int) -> list[float] | None:
    if count == 0:
        return None
    z = 1.96
    p = successes / count
    denominator = 1 + z * z / count
    center = (p + z * z / (2 * count)) / denominator
    radius = z * math.sqrt(p * (1 - p) / count + z * z / (4 * count * count)) / denominator
    return [round(max(0.0, center - radius), 4), round(min(1.0, center + radius), 4)]


def _ranking_metrics(cases: list[tuple[dict, dict]], method: str) -> dict[str, object]:
    if not cases:
        return {"cases": 0, "top1": None, "top3": None, "mrr": None, "top1_wilson95": None}
    ranks = []
    for prediction, label in cases:
        ordered = prediction["rankings"][method]
        if len(ordered) != len(OBSERVED_COMPONENTS) or set(ordered) != OBSERVED_COMPONENTS:
            # The proposed ranker may abstain. An abstention receives no ranking credit.
            if method == "proposed" and not ordered:
                ranks.append(None)
                continue
            raise ValueError(f"invalid candidate ranking for {method}")
        ranks.append(ordered.index(label["root_component"]) + 1)
    top1_count = sum(rank == 1 for rank in ranks)
    return {
        "cases": len(cases),
        "top1": round(top1_count / len(cases), 4),
        "top3": round(sum(rank is not None and rank <= 3 for rank in ranks) / len(cases), 4),
        "mrr": round(sum(1 / rank for rank in ranks if rank is not None) / len(cases), 4),
        "top1_wilson95": _wilson_95(top1_count, len(cases)),
    }


def score_predictions(predictions: list[dict], labels: list[dict]) -> dict[str, object]:
    """Join only after predictions have been produced and persisted by caller."""
    label_by_id = {label["case_id"]: label for label in labels}
    prediction_ids = {prediction["case_id"] for prediction in predictions}
    if (
        len(label_by_id) != len(labels)
        or len(prediction_ids) != len(predictions)
        or len(predictions) != len(labels)
    ):
        raise ValueError("case/label count mismatch or duplicate label")
    paired = []
    for prediction in predictions:
        label = label_by_id.get(prediction["case_id"])
        if label is None or label["schema_version"] != SCHEMA_VERSION:
            raise ValueError("missing or incompatible ground truth")
        if label["fault_scenario"] is not None and label["fault_scenario"] not in {
            scenario.value for scenario in FaultScenario
        }:
            raise ValueError("unknown fault scenario in ground truth")
        if (label["fault_scenario"] is None) != (label["root_component"] is None):
            raise ValueError("healthy/fault ground truth mismatch")
        if (
            label["fault_scenario"] is not None
            and label["root_component"] not in OBSERVED_COMPONENTS
        ):
            raise ValueError("fault case has invalid root component")
        paired.append((prediction, label))
    faults = [pair for pair in paired if pair[1]["fault_scenario"] is not None]
    healthy = [pair for pair in paired if pair[1]["fault_scenario"] is None]
    if not faults or not healthy:
        raise ValueError("evaluation requires fault cases and healthy controls")
    overall = {method: _ranking_metrics(faults, method) for method in METHODS}
    per_fault = {}
    for scenario in FaultScenario:
        subset = [pair for pair in faults if pair[1]["fault_scenario"] == scenario.value]
        per_fault[scenario.value] = {
            "cases": len(subset),
            "methods": {method: _ranking_metrics(subset, method) for method in METHODS},
            "classification_accuracy": (
                round(
                    sum(p["fault_identification"] == scenario.value for p, _ in subset)
                    / len(subset),
                    4,
                )
                if subset
                else None
            ),
        }
    identification = {
        "fault_cases": len(faults),
        "healthy_cases": len(healthy),
        "fault_class_accuracy": round(
            sum(
                prediction["fault_identification"] == label["fault_scenario"]
                for prediction, label in faults
            )
            / len(faults),
            4,
        ),
        "fault_detection_sensitivity": round(
            sum(p["status"] == "ranked" for p, _ in faults) / len(faults), 4
        ),
        "healthy_specificity": round(
            sum(p["status"] == "no-observed-incident" for p, _ in healthy) / len(healthy), 4
        ),
    }
    return {
        "schema_version": "evaluation-1",
        "case_count": len(paired),
        "fault_case_count": len(faults),
        "healthy_case_count": len(healthy),
        "methods": overall,
        "per_fault": per_fault,
        "identification": identification,
    }


def _load_label(path: Path, case_id: str) -> dict:
    if path.stat().st_size > MIB:
        raise ValueError("label file exceeds 1 MiB")
    with path.open(encoding="utf-8") as source:
        lines = source.readlines()
    if len(lines) != 1:
        raise ValueError(f"label file must contain one record: {path}")
    label = json.loads(lines[0])
    if label.get("case_id") != case_id or label.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("label identity/schema mismatch")
    legacy_fields = {
        "schema_version",
        "case_id",
        "fault_scenario",
        "fault_target",
        "root_component",
        "mode",
    }
    extended_fields = legacy_fields | {
        "label_schema_version",
        "seed",
        "injector_config",
        "experiment_started_at",
        "experiment_completed_at",
        "injection_intervals",
        "injection_timing_available",
        "affected_components",
        "observed_symptoms",
    }
    if set(label) not in (legacy_fields, extended_fields):
        raise ValueError("invalid label fields")
    if set(label) == extended_fields and label["label_schema_version"] != "ground-truth-2":
        raise ValueError("unsupported ground-truth label version")
    if set(label) == extended_fields:
        if (
            not isinstance(label["seed"], int)
            or not isinstance(label["injector_config"], dict)
            or not isinstance(label["injection_intervals"], list)
            or not isinstance(label["injection_timing_available"], bool)
            or not isinstance(label["affected_components"], list)
            or not isinstance(label["observed_symptoms"], list)
        ):
            raise ValueError("invalid extended ground truth")
        try:
            started = datetime.fromisoformat(label["experiment_started_at"])
            completed = datetime.fromisoformat(label["experiment_completed_at"])
            if started > completed:
                raise ValueError("experiment timestamps out of order")
            for interval in label["injection_intervals"]:
                if set(interval) != {
                    "message_id",
                    "attempt_kind",
                    "attempt_number",
                    "started_at",
                    "completed_at",
                }:
                    raise ValueError("invalid injection interval fields")
                if datetime.fromisoformat(interval["started_at"]) > datetime.fromisoformat(
                    interval["completed_at"]
                ):
                    raise ValueError("injection interval out of order")
        except (TypeError, ValueError) as exc:
            raise ValueError("invalid ground-truth timing") from exc
    return label


def _csv_summary(report: dict) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(("fault", "method", "cases", "top1", "top3", "mrr"))
    for fault, results in (("ALL", {"methods": report["methods"]}), *report["per_fault"].items()):
        for method in METHODS:
            row = results["methods"][method]
            writer.writerow((fault, method, row["cases"], row["top1"], row["top3"], row["mrr"]))
    return buffer.getvalue().encode()


def _svg_chart(report: dict) -> bytes:
    """Small static bar chart of measured top-1 and top-3; no charting package."""
    width, height = 760, 70 + len(METHODS) * 64
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="white"/>',
        '<text x="20" y="30" font-size="18" font-family="sans-serif">'
        "RCA component ranking: Top-1 and Top-3</text>",
        f'<text x="20" y="50" font-size="12" font-family="sans-serif">'
        f"{report['fault_case_count']} synthetic fault cases; same candidates and features</text>",
    ]
    for index, method in enumerate(METHODS):
        y = 76 + index * 64
        result = report["methods"][method]
        parts.append(
            f'<text x="20" y="{y + 14}" font-size="13" '
            f'font-family="sans-serif">{escape(method)}</text>'
        )
        for offset, metric, color in ((0, "top1", "#2166ac"), (21, "top3", "#4daf4a")):
            value = result[metric] or 0
            parts.append(
                f'<rect x="190" y="{y + offset}" width="{int(440 * value)}" '
                f'height="16" fill="{color}"/>'
            )
            parts.append(
                f'<text x="{200 + int(440 * value)}" y="{y + offset + 13}" '
                f'font-size="11" font-family="sans-serif">{metric} {value:.2f}</text>'
            )
    parts.append("</svg>")
    return "\n".join(parts).encode()


def run_evaluation(
    case_ids: list[str], *, output_dir: Path = OUTPUTS_DIR
) -> tuple[Path, Path, Path, Path]:
    """Seal label-free predictions, then open labels and write measured reports."""
    if not 2 <= len(case_ids) <= MAX_EVALUATION_CASES or len(set(case_ids)) != len(case_ids):
        raise ValueError("evaluation needs 2–24 distinct case IDs")
    if any(not CASE_ID_PATTERN.fullmatch(case_id) for case_id in case_ids):
        raise ValueError("invalid case ID")
    preflight_run(database_growth=0, output_growth=EVALUATION_RESERVE_BYTES)
    for case_id in case_ids:
        if not (output_dir / f"{case_id}.features.jsonl").is_file():
            raise FileNotFoundError(f"missing feature case: {case_id}")
        if not (output_dir / f"{case_id}.labels.jsonl").is_file():
            raise FileNotFoundError(f"missing label case: {case_id}")
    started = perf_counter()
    predictions = []
    seeds = set()
    workloads = set()
    for case_id in case_ids:
        feature = load_feature(output_dir / f"{case_id}.features.jsonl")
        if feature["case_id"] != case_id:
            raise ValueError("feature case ID mismatch")
        seeds.add(feature["seed"])
        workloads.add((feature["workload"]["count"], feature["workload"]["concurrency"]))
        proposed = rank_components(feature)
        rankings = {"proposed": [row["component"] for row in proposed["ranking"]]}
        rankings["proposed-no-graph"] = [
            row["component"] for row in rank_components(feature, graph_support=False)["ranking"]
        ]
        rankings.update({method: rank_baseline(feature, method) for method in BASELINE_METHODS})
        predictions.append(
            {
                "schema_version": "prediction-1",
                "case_id": case_id,
                "rankings": rankings,
                "status": proposed["status"],
                "fault_identification": identify_fault(feature),
            }
        )
    run_id = f"eval-{uuid4().hex[:16]}"
    prediction_path = output_dir / f"{run_id}.predictions.jsonl"
    report_path = output_dir / f"{run_id}.report.json"
    csv_path = output_dir / f"{run_id}.summary.csv"
    chart_path = output_dir / f"{run_id}.chart.svg"
    prediction_bytes = b"".join(
        (json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode()
        for row in predictions
    )
    if len(prediction_bytes) > EVALUATION_RESERVE_BYTES:
        raise ValueError("prediction export exceeds 2 MiB evaluation reserve")
    output_dir.mkdir(parents=True, exist_ok=True)
    with prediction_path.open("xb") as destination:
        destination.write(prediction_bytes)
        destination.flush()
        os.fsync(destination.fileno())
    # The ground-truth files are first opened only after the predictions exist
    # durably at a unique path. The report records their prediction digest.
    labels = [_load_label(output_dir / f"{case_id}.labels.jsonl", case_id) for case_id in case_ids]
    report = score_predictions(predictions, labels)
    report.update(
        {
            "run_id": run_id,
            "case_ids": case_ids,
            "seeds": sorted(seeds),
            "workloads": [
                {"count": count, "concurrency": concurrency}
                for count, concurrency in sorted(workloads)
            ],
            "prediction_sha256": hashlib.sha256(prediction_bytes).hexdigest(),
            "evaluation_runtime_ms": round((perf_counter() - started) * 1000, 3),
            "limitations": [
                "Synthetic local faults and explicit error-stage logs may make diagnosis "
                "easier than production incidents.",
                "The score and classifier use fixed rules; no trained model or held-out "
                "system is evaluated.",
                "Wilson intervals describe small case counts only; cases share one "
                "simulator and are not independent systems.",
            ],
        }
    )
    report_bytes = (json.dumps(report, sort_keys=True, indent=2) + "\n").encode()
    csv_bytes = _csv_summary(report)
    chart_bytes = _svg_chart(report)
    remaining = len(report_bytes) + len(csv_bytes) + len(chart_bytes)
    if len(prediction_bytes) + remaining > min(EVALUATION_RESERVE_BYTES, MAX_RUN_OUTPUT_BYTES):
        raise ValueError(
            "evaluation output exceeds 2 MiB reserve; sealed predictions remain for inspection"
        )
    preflight_run(database_growth=0, output_growth=remaining)
    for path, payload in (
        (report_path, report_bytes),
        (csv_path, csv_bytes),
        (chart_path, chart_bytes),
    ):
        with path.open("xb") as destination:
            destination.write(payload)
    return prediction_path, report_path, csv_path, chart_path
