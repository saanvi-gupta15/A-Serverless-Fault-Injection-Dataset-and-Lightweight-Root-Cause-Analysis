"""Small, label-isolated exports from completed local experiments.

Only allowlisted observations cross into feature files. The injector configuration
and target are read solely while constructing the separate ground-truth file.
"""

import csv
import io
import json
import math
import sqlite3
from datetime import datetime
from pathlib import Path

from .settings import DATABASE_PATH, LOG_PATH, MAX_RUN_OUTPUT_BYTES, OUTPUTS_DIR
from .storage import preflight_run

SCHEMA_VERSION = "case-1"
OBSERVED_COMPONENTS = frozenset(
    {
        "api-handler",
        "work-queue",
        "order-worker",
        "worker-initialization",
        "worker-admission",
        "downstream-call",
        "payment-dependency",
        "permission-policy",
        "command-validator",
        "event-router",
    }
)
LOG_FIELDS = (
    "timestamp",
    "level",
    "component",
    "operation",
    "outcome",
    "request_id",
    "trace_id",
    "span_id",
    "parent_span_id",
    "message_id",
    "event_id",
    "order_id",
    "duration_ms",
    "queue_wait_ms",
)
COMPONENT_FROM_TARGET = {
    "worker.admission": "worker-admission",
    "worker.downstream_call": "downstream-call",
    "worker.initialization": "worker-initialization",
    "simulated.payment_dependency": "payment-dependency",
    "worker.order:process": "permission-policy",
    "work_queue.command_validation": "command-validator",
}


def _read_logs(experiment_id: str, log_path: Path) -> tuple[list[dict[str, object]], int]:
    records = []
    excluded = 0
    # Rotation retains the newest file and at most two older files.
    for path in (Path(f"{log_path}.2"), Path(f"{log_path}.1"), log_path):
        if not path.is_file():
            continue
        with path.open(encoding="utf-8") as source:
            for line in source:
                try:
                    raw = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if raw.get("experiment_id") != experiment_id:
                    continue
                # Some earlier Block 2 records used the hidden target as their
                # component. Reject those rather than leak an injector label.
                if raw.get("component") not in OBSERVED_COMPONENTS:
                    excluded += 1
                    continue
                records.append({key: raw.get(key) for key in LOG_FIELDS})
    return records, excluded


def _rows(connection: sqlite3.Connection, sql: str, experiment_id: str) -> list[dict]:
    return [dict(row) for row in connection.execute(sql, (experiment_id,)).fetchall()]


def build_case(
    experiment_id: str, *, database_path: Path = DATABASE_PATH, log_path: Path = LOG_PATH
) -> tuple[dict[str, object], dict[str, object]]:
    """Return feature and label objects; never pass the label to the ranker."""
    if not database_path.is_file():
        raise FileNotFoundError(database_path)
    connection = sqlite3.connect(f"{database_path.as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        experiment = connection.execute(
            "SELECT experiment_id, seed, mode, fault_scenario, fault_target, "
            "config_json, started_at, completed_at, outcome "
            "FROM experiments WHERE experiment_id=?",
            (experiment_id,),
        ).fetchone()
        if experiment is None:
            raise ValueError(f"unknown experiment: {experiment_id}")
        if experiment["outcome"] == "RUNNING":
            raise ValueError("cannot export an unfinished experiment")
        config = json.loads(experiment["config_json"])
        orders = _rows(
            connection,
            "SELECT order_id, request_id, trace_id, request_span_id, status "
            "FROM orders WHERE experiment_id=? ORDER BY order_id",
            experiment_id,
        )
        work = _rows(
            connection,
            "SELECT message_id, order_id, status, attempt_count FROM work_messages "
            "WHERE experiment_id=? ORDER BY message_id",
            experiment_id,
        )
        events = _rows(
            connection,
            "SELECT event_id, order_id, status, subscriber_attempt, payload_json "
            "FROM outbox_events WHERE experiment_id=? ORDER BY event_id",
            experiment_id,
        )
        attempts = _rows(
            connection,
            "SELECT a.message_id, a.attempt_kind, a.attempt_number, a.outcome, "
            "a.failure_category, a.retry_delay_ms FROM work_attempts a "
            "JOIN work_messages w ON w.message_id=a.message_id "
            "WHERE w.experiment_id=? ORDER BY a.message_id, a.attempt_kind, a.attempt_number",
            experiment_id,
        )
        metrics = _rows(
            connection,
            "SELECT component, metric_name, value, unit FROM experiment_metrics "
            "WHERE experiment_id=? ORDER BY component, metric_name",
            experiment_id,
        )
        attempt_columns = {row[1] for row in connection.execute("PRAGMA table_info(work_attempts)")}
        intervals = (
            _rows(
                connection,
                "SELECT a.message_id, a.attempt_kind, a.attempt_number, "
                "a.injection_started_at AS started_at, "
                "a.injection_completed_at AS completed_at FROM work_attempts a "
                "JOIN work_messages w ON w.message_id=a.message_id "
                "WHERE w.experiment_id=? AND a.injection_started_at IS NOT NULL "
                "ORDER BY a.message_id, a.attempt_kind, a.attempt_number",
                experiment_id,
            )
            if {"injection_started_at", "injection_completed_at"} <= attempt_columns
            else []
        )
    finally:
        connection.close()
    if not orders:
        raise ValueError("experiment has no orders")
    observed_metrics = [m for m in metrics if m["component"] in OBSERVED_COMPONENTS]
    logs, excluded_logs = _read_logs(experiment_id, log_path)
    work_by_order = {item["order_id"]: item for item in work}
    handoffs = [
        {
            "kind": "work-message",
            "producer_span_id": order["request_span_id"],
            "message_id": work_by_order[order["order_id"]]["message_id"],
            "order_id": order["order_id"],
        }
        for order in orders
        if order["order_id"] in work_by_order
    ]
    for event in events:
        payload = json.loads(event.pop("payload_json"))
        handoffs.append(
            {
                "kind": "outbox-event",
                "producer_span_id": payload.get("worker_span_id"),
                "event_id": event["event_id"],
                "message_id": payload.get("message_id"),
                "order_id": event["order_id"],
            }
        )
    evidence_gaps = []
    if not logs:
        evidence_gaps.append("correlated log records unavailable; rotation may have expired them")
    if excluded_logs:
        evidence_gaps.append(
            f"{excluded_logs} legacy log record(s) used injector-derived "
            "component names and were excluded"
        )
    feature = {
        "schema_version": SCHEMA_VERSION,
        "case_id": experiment_id,
        "experiment_id": experiment_id,
        "seed": experiment["seed"],
        "workload": {"count": config.get("count"), "concurrency": config.get("concurrency")},
        "orders": orders,
        "work_messages": work,
        "outbox_events": events,
        "attempts": attempts,
        "logs": logs,
        "metrics": observed_metrics,
        "handoffs": handoffs,
        "evidence_gaps": evidence_gaps,
    }
    label = {
        "schema_version": SCHEMA_VERSION,
        "label_schema_version": "ground-truth-2",
        "case_id": experiment_id,
        "seed": experiment["seed"],
        "injector_config": config,
        "experiment_started_at": experiment["started_at"],
        "experiment_completed_at": experiment["completed_at"],
        "injection_intervals": intervals,
        "injection_timing_available": bool(intervals) or experiment["mode"] == "healthy",
        "fault_scenario": experiment["fault_scenario"],
        "fault_target": experiment["fault_target"],
        "root_component": COMPONENT_FROM_TARGET.get(experiment["fault_target"]),
        "affected_components": (
            [COMPONENT_FROM_TARGET[experiment["fault_target"]]]
            if experiment["fault_target"] in COMPONENT_FROM_TARGET
            else []
        ),
        "observed_symptoms": sorted(
            {str(row["failure_category"]) for row in attempts if row["failure_category"]}
            | (
                {"initialization_delay"}
                if any(
                    row["component"] == "worker-initialization"
                    and row["metric_name"] == "initialization_delay_ms_sum"
                    and row["value"] > 0
                    for row in observed_metrics
                )
                else set()
            )
        ),
        "mode": experiment["mode"],
    }
    validate_case(feature)
    return feature, label


def validate_case(feature: dict[str, object]) -> None:
    """Strict top-level and recursive forbidden-key checks before export/ranking."""
    expected = {
        "schema_version",
        "case_id",
        "experiment_id",
        "seed",
        "workload",
        "orders",
        "work_messages",
        "outbox_events",
        "attempts",
        "logs",
        "metrics",
        "handoffs",
        "evidence_gaps",
    }
    if set(feature) != expected or feature.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("invalid case schema")
    if not isinstance(feature["seed"], int) or not isinstance(feature["workload"], dict):
        raise ValueError("invalid case seed or workload")
    for key in (
        "orders",
        "work_messages",
        "outbox_events",
        "attempts",
        "logs",
        "metrics",
        "handoffs",
    ):
        if not isinstance(feature[key], list):
            raise ValueError(f"{key} must be a list")
    if not isinstance(feature["evidence_gaps"], list):
        raise ValueError("evidence_gaps must be a list")
    if any(not isinstance(gap, str) for gap in feature["evidence_gaps"]):
        raise ValueError("evidence gaps must be text")
    workload = feature["workload"]
    if set(workload) != {"count", "concurrency"} or not (
        isinstance(workload["count"], int)
        and 1 <= workload["count"] <= 100
        and isinstance(workload["concurrency"], int)
        and 1 <= workload["concurrency"] <= 5
    ):
        raise ValueError("invalid bounded workload configuration")

    def reject_hidden(value: object) -> None:
        if isinstance(value, dict):
            if {
                "fault_scenario",
                "fault_target",
                "fault_config",
                "mode",
                "root_component",
            } & value.keys():
                raise ValueError("hidden injector label in feature input")
            for child in value.values():
                reject_hidden(child)
        elif isinstance(value, list):
            for child in value:
                reject_hidden(child)

    reject_hidden(feature)
    for record in feature["logs"]:
        if (
            not isinstance(record, dict)
            or set(record) != set(LOG_FIELDS)
            or record["component"] not in OBSERVED_COMPONENTS
        ):
            raise ValueError("unapproved log field or component")
        try:
            datetime.fromisoformat(record["timestamp"])
        except (TypeError, ValueError) as exc:
            raise ValueError("invalid log timestamp") from exc
        for timing in ("duration_ms", "queue_wait_ms"):
            value = record[timing]
            if value is not None and (
                not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0
            ):
                raise ValueError("invalid log timing")
    for record in feature["metrics"]:
        if (
            not isinstance(record, dict)
            or set(record) != {"component", "metric_name", "value", "unit"}
            or record["component"] not in OBSERVED_COMPONENTS
            or not isinstance(record["value"], (int, float))
            or not math.isfinite(record["value"])
        ):
            raise ValueError("unapproved metric component")
    record_fields = {
        "orders": {"order_id", "request_id", "trace_id", "request_span_id", "status"},
        "work_messages": {"message_id", "order_id", "status", "attempt_count"},
        "outbox_events": {"event_id", "order_id", "status", "subscriber_attempt"},
        "attempts": {
            "message_id",
            "attempt_kind",
            "attempt_number",
            "outcome",
            "failure_category",
            "retry_delay_ms",
        },
    }
    for section, fields in record_fields.items():
        for record in feature[section]:
            if not isinstance(record, dict) or set(record) != fields:
                raise ValueError(f"invalid {section} record")
    for record in feature["orders"]:
        if any(
            not isinstance(record[key], str)
            for key in ("order_id", "request_id", "trace_id", "request_span_id", "status")
        ):
            raise ValueError("invalid order identifiers")
    for record in feature["work_messages"]:
        if not isinstance(record["attempt_count"], int) or record["attempt_count"] < 0:
            raise ValueError("invalid work attempt count")
    for record in feature["outbox_events"]:
        if not isinstance(record["subscriber_attempt"], int) or record["subscriber_attempt"] < 0:
            raise ValueError("invalid subscriber attempt count")
    for record in feature["attempts"]:
        if not isinstance(record["attempt_number"], int) or record["attempt_number"] < 1:
            raise ValueError("invalid attempt number")
    for handoff in feature["handoffs"]:
        if not isinstance(handoff, dict):
            raise ValueError("invalid handoff record")
        expected_fields = {
            "work-message": {"kind", "producer_span_id", "order_id", "message_id"},
            "outbox-event": {"kind", "producer_span_id", "order_id", "message_id", "event_id"},
        }
        if handoff.get("kind") not in expected_fields:
            raise ValueError("invalid handoff kind")
        if set(handoff) != expected_fields[handoff["kind"]]:
            raise ValueError("invalid handoff record")
    order_ids = {record["order_id"] for record in feature["orders"]}
    message_order = {
        record["message_id"]: record["order_id"] for record in feature["work_messages"]
    }
    event_order = {
        record["event_id"]: record["order_id"] for record in feature["outbox_events"]
    }
    message_ids = set(message_order)
    event_ids = set(event_order)
    if len(order_ids) != len(feature["orders"]) or len(message_ids) != len(
        feature["work_messages"]
    ):
        raise ValueError("duplicate order or work message ID")
    if len(event_ids) != len(feature["outbox_events"]):
        raise ValueError("duplicate outbox event ID")
    if any(record["order_id"] not in order_ids for record in feature["work_messages"]):
        raise ValueError("work message references unknown order")
    if any(record["order_id"] not in order_ids for record in feature["outbox_events"]):
        raise ValueError("outbox event references unknown order")
    if any(record["message_id"] not in message_ids for record in feature["attempts"]):
        raise ValueError("attempt references unknown message")
    for handoff in feature["handoffs"]:
        if message_order.get(handoff["message_id"]) != handoff["order_id"]:
            raise ValueError("handoff order/message association is inconsistent")
        if handoff["kind"] == "outbox-event" and (
            event_order.get(handoff["event_id"]) != handoff["order_id"]
        ):
            raise ValueError("handoff order/event association is inconsistent")


def export_case(
    experiment_id: str,
    *,
    database_path: Path = DATABASE_PATH,
    log_path: Path = LOG_PATH,
    output_dir: Path = OUTPUTS_DIR,
) -> tuple[Path, Path, Path]:
    """Export one compact JSONL feature, JSONL label, and label-free CSV summary."""
    feature, label = build_case(experiment_id, database_path=database_path, log_path=log_path)
    paths = (
        output_dir / f"{experiment_id}.features.jsonl",
        output_dir / f"{experiment_id}.labels.jsonl",
        output_dir / f"{experiment_id}.features.csv",
    )
    if any(path.exists() for path in paths):
        raise FileExistsError("case export already exists; existing data is never overwritten")
    csv_buffer = io.StringIO()
    writer = csv.DictWriter(
        csv_buffer,
        fieldnames=[
            "schema_version",
            "case_id",
            "seed",
            "order_count",
            "log_count",
            "attempt_count",
            "error_count",
        ],
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerow(
        {
            "schema_version": SCHEMA_VERSION,
            "case_id": experiment_id,
            "seed": feature["seed"],
            "order_count": len(feature["orders"]),
            "log_count": len(feature["logs"]),
            "attempt_count": len(feature["attempts"]),
            "error_count": sum(a["failure_category"] is not None for a in feature["attempts"]),
        }
    )
    payloads = (
        (json.dumps(feature, sort_keys=True, separators=(",", ":")) + "\n").encode(),
        (json.dumps(label, sort_keys=True, separators=(",", ":")) + "\n").encode(),
        csv_buffer.getvalue().encode(),
    )
    total = sum(map(len, payloads))
    if total > MAX_RUN_OUTPUT_BYTES:
        raise ValueError("case export exceeds 25 MiB per-run output cap")
    preflight_run(database_growth=0, output_growth=total)
    output_dir.mkdir(parents=True, exist_ok=True)
    for path, payload in zip(paths, payloads, strict=True):
        with path.open("xb") as destination:
            destination.write(payload)
    return paths


def load_feature(path: Path) -> dict[str, object]:
    if path.stat().st_size > MAX_RUN_OUTPUT_BYTES:
        raise ValueError("feature file exceeds 25 MiB limit")
    with path.open(encoding="utf-8") as source:
        lines = source.readlines()
    if len(lines) != 1:
        raise ValueError("expected exactly one JSONL case")
    feature = json.loads(lines[0])
    validate_case(feature)
    return feature
