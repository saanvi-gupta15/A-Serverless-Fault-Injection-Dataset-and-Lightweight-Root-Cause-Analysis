"""Bounded JSON logs with explicit correlation fields for each local hop."""

import json
import logging
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from time import perf_counter
from uuid import uuid4

from .settings import LOG_PATH, MAX_LOG_FILE_BYTES, MAX_ROTATED_LOG_FILES, OUTPUTS_DIR
from .storage import StorageLimitError, directory_bytes, ensure_project_budget

_logger: logging.Logger | None = None
_configured_path = None


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "component": getattr(record, "component", "application"),
            "operation": getattr(record, "operation", record.getMessage()),
            "outcome": getattr(record, "outcome", "unknown"),
            "experiment_id": getattr(record, "experiment_id", None),
            "mode": getattr(record, "mode", None),
            "fault_scenario": getattr(record, "fault_scenario", None),
            "fault_target": getattr(record, "fault_target", None),
            "request_id": getattr(record, "request_id", None),
            "trace_id": getattr(record, "trace_id", None),
            "span_id": getattr(record, "span_id", None),
            "parent_span_id": getattr(record, "parent_span_id", None),
            "message_id": getattr(record, "message_id", None),
            "event_id": getattr(record, "event_id", None),
            "order_id": getattr(record, "order_id", None),
            "duration_ms": getattr(record, "duration_ms", None),
            "queue_wait_ms": getattr(record, "queue_wait_ms", None),
            "detail": getattr(record, "detail", None),
        }
        return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def _get_logger() -> logging.Logger:
    global _logger, _configured_path
    if _logger is not None and _configured_path == LOG_PATH:
        return _logger
    # At maximum rotation, the bounded logs occupy 15 MiB. Ensure aggregate
    # project and outputs limits have room before creating the first log file.
    projected_log_set = MAX_LOG_FILE_BYTES * MAX_ROTATED_LOG_FILES
    if directory_bytes(OUTPUTS_DIR) + projected_log_set > 250 * 1024 * 1024:
        raise StorageLimitError("bounded application log rotation would exceed outputs limit")
    ensure_project_budget(projected_log_set)
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("serverless_rca")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    handler = RotatingFileHandler(
        LOG_PATH,
        maxBytes=MAX_LOG_FILE_BYTES,
        backupCount=MAX_ROTATED_LOG_FILES - 1,
        encoding="utf-8",
    )
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    _logger = logger
    _configured_path = LOG_PATH
    return logger


def log_hop(
    *,
    component: str,
    operation: str,
    outcome: str,
    request_id: str | None = None,
    trace_id: str | None = None,
    parent_span_id: str | None = None,
    message_id: str | None = None,
    event_id: str | None = None,
    order_id: str | None = None,
    duration_ms: float | None = None,
    queue_wait_ms: float | None = None,
    detail: str | None = None,
    span_id: str | None = None,
    experiment_id: str | None = None,
    mode: str | None = None,
    fault_scenario: str | None = None,
    fault_target: str | None = None,
) -> str:
    span_id = span_id or f"sp-{uuid4().hex[:16]}"
    _get_logger().info(
        operation,
        extra={
            "component": component,
            "operation": operation,
            "outcome": outcome,
            "experiment_id": experiment_id,
            "mode": mode,
            "fault_scenario": fault_scenario,
            "fault_target": fault_target,
            "request_id": request_id,
            "trace_id": trace_id,
            "span_id": span_id,
            "parent_span_id": parent_span_id,
            "message_id": message_id,
            "event_id": event_id,
            "order_id": order_id,
            "duration_ms": round(duration_ms, 3) if duration_ms is not None else None,
            "queue_wait_ms": round(queue_wait_ms, 3) if queue_wait_ms is not None else None,
            "detail": detail,
        },
    )
    return span_id


def start_timer() -> float:
    return perf_counter()


def elapsed_ms(started: float) -> float:
    return (perf_counter() - started) * 1000
