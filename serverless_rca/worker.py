"""Local worker, bounded retry behavior, and manual DLQ replay."""

import hashlib
import json
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from .db import connect, transaction
from .experiments import increment_metric
from .faults import FaultConfig, FaultInjector, SimulatedFailure
from .service import utc_now
from .settings import DATABASE_PATH
from .storage import preflight_run
from .telemetry import elapsed_ms, log_hop, start_timer

WORK_LEASE_SECONDS = 30
MAX_AUTOMATIC_ATTEMPTS = 3


def _injection_timestamp() -> str:
    """Use finer resolution than general logs for short local injections."""
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _time_after(milliseconds: int) -> str:
    return (datetime.now(UTC) + timedelta(milliseconds=milliseconds)).isoformat(
        timespec="milliseconds"
    )


def retry_delay_ms(seed: int, message_id: str, failed_attempt: int) -> int:
    """Stable, reproducible 100/200 ms backoff plus 0–50 ms seeded jitter."""
    base = 100 if failed_attempt == 1 else 200
    digest = hashlib.sha256(f"{seed}:{message_id}:{failed_attempt}".encode()).digest()
    jitter = int.from_bytes(digest[:4], "big") % 51
    return min(250, base + jitter)


def _age_ms(earlier: str, later: str) -> float:
    return max(
        0.0,
        (datetime.fromisoformat(later) - datetime.fromisoformat(earlier)).total_seconds() * 1000,
    )


def claim_work(
    experiment_id: str | None = None,
    message_id: str | None = None,
) -> dict[str, object] | None:
    """Lease the next due command; expiry consumes the original attempt budget."""
    preflight_run(database_growth=20 * 1024, output_growth=0)
    connection = connect(DATABASE_PATH)
    now = utc_now()
    try:
        with transaction(connection):
            expired = connection.execute(
                "SELECT message_id, attempt_count, experiment_id, replay_state FROM work_messages "
                "WHERE status='IN_FLIGHT' AND lease_until < ?",
                (now,),
            ).fetchall()
            for row in expired:
                if row["replay_state"] == "IN_FLIGHT":
                    connection.execute(
                        "UPDATE work_messages SET status='QUARANTINED', "
                        "replay_state='INSPECT_ONLY', "
                        "lease_until=NULL WHERE message_id=?",
                        (row["message_id"],),
                    )
                    connection.execute(
                        "UPDATE replay_audit SET outcome='FAILED_INSPECT_ONLY', completed_at=? "
                        "WHERE message_id=? AND outcome='PENDING'",
                        (now, row["message_id"]),
                    )
                    connection.execute(
                        "UPDATE work_attempts SET outcome='FAILED_INSPECT_ONLY', "
                        "failure_category='lease_expired', completed_at=? "
                        "WHERE message_id=? AND attempt_kind='MANUAL_REPLAY' AND outcome='STARTED'",
                        (now, row["message_id"]),
                    )
                    continue
                connection.execute(
                    "UPDATE work_attempts SET outcome='LEASE_EXPIRED', "
                    "failure_category='worker_crash', completed_at=? "
                    "WHERE message_id=? AND attempt_kind='AUTOMATIC' AND outcome='STARTED'",
                    (now, row["message_id"]),
                )
                next_state = "DLQ" if row["attempt_count"] >= MAX_AUTOMATIC_ATTEMPTS else "READY"
                connection.execute(
                    "UPDATE work_messages SET status=?, lease_until=NULL WHERE message_id=?",
                    (next_state, row["message_id"]),
                )

            row = connection.execute(
                "SELECT work_messages.message_id, work_messages.order_id, "
                "work_messages.attempt_count, work_messages.created_at, "
                "work_messages.payload_json, work_messages.experiment_id, "
                "work_messages.replay_count, work_messages.replay_state, orders.request_id, "
                "orders.trace_id, orders.request_span_id, orders.fault_scenario, "
                "orders.fault_target, work_messages.sequence_number "
                "FROM work_messages JOIN orders USING(order_id) "
                "WHERE work_messages.status='READY' "
                "AND (work_messages.available_at IS NULL OR work_messages.available_at <= ?) "
                "AND (? IS NULL OR work_messages.experiment_id=?) "
                "AND (? IS NULL OR work_messages.message_id=?) "
                "AND (work_messages.replay_state='PENDING' OR "
                "(work_messages.replay_state='NONE' AND work_messages.attempt_count < 3)) "
                "ORDER BY work_messages.created_at, work_messages.message_id LIMIT 1",
                (now, experiment_id, experiment_id, message_id, message_id),
            ).fetchone()
            if row is None:
                return None
            manual = row["replay_state"] == "PENDING"
            attempt_kind = "MANUAL_REPLAY" if manual else "AUTOMATIC"
            attempt_number = 1 if manual else int(row["attempt_count"]) + 1
            automatic_count = int(row["attempt_count"]) if manual else attempt_number
            connection.execute(
                "UPDATE work_messages SET status='IN_FLIGHT', attempt_count=?, replay_state=?, "
                "lease_until=?, available_at=NULL WHERE message_id=?",
                (
                    automatic_count,
                    "IN_FLIGHT" if manual else row["replay_state"],
                    _time_after(WORK_LEASE_SECONDS * 1000),
                    row["message_id"],
                ),
            )
            connection.execute(
                "INSERT INTO work_attempts"
                "(message_id, attempt_kind, attempt_number, started_at, outcome, fault_scenario) "
                "VALUES (?, ?, ?, ?, 'STARTED', ?)",
                (row["message_id"], attempt_kind, attempt_number, now, row["fault_scenario"]),
            )
            queue_wait = _age_ms(row["created_at"], now)
            increment_metric(
                connection,
                experiment_id=row["experiment_id"],
                component="work-queue",
                name="queue_wait_ms_sum",
                value=queue_wait,
                unit="ms",
            )
            increment_metric(
                connection,
                experiment_id=row["experiment_id"],
                component="work-queue",
                name="queue_wait_ms_max",
                value=queue_wait,
                unit="ms",
                aggregation="max",
            )
            increment_metric(
                connection,
                experiment_id=row["experiment_id"],
                component="work-queue",
                name="attempt_count",
                value=1,
                unit="attempts",
            )
            queue_depth = connection.execute(
                "SELECT count(*) FROM work_messages WHERE status IN ('READY','IN_FLIGHT') "
                "AND (? IS NULL OR experiment_id=?)",
                (row["experiment_id"], row["experiment_id"]),
            ).fetchone()[0]
            increment_metric(
                connection,
                experiment_id=row["experiment_id"],
                component="work-queue",
                name="queue_depth_max",
                value=float(queue_depth),
                unit="messages",
                aggregation="max",
            )
            return {
                "message_id": row["message_id"],
                "order_id": row["order_id"],
                "request_id": row["request_id"],
                "trace_id": row["trace_id"],
                "request_span_id": row["request_span_id"],
                "experiment_id": row["experiment_id"],
                "fault_scenario": row["fault_scenario"],
                "fault_target": row["fault_target"],
                "sequence_number": row["sequence_number"],
                "payload_json": row["payload_json"],
                "attempt_count": automatic_count,
                "attempt_kind": attempt_kind,
                "attempt_number": attempt_number,
                "queue_wait_ms": queue_wait,
                "queue_depth": queue_depth,
            }
    finally:
        connection.close()


def _finish_failure(
    message: dict[str, object],
    failure: SimulatedFailure,
    *,
    seed: int,
    detail: str | None = None,
    duration_ms: float | None = None,
    injection_started_at: str | None = None,
    injection_completed_at: str | None = None,
) -> dict[str, object]:
    now = utc_now()
    kind = str(message["attempt_kind"])
    attempt = int(message["attempt_number"])
    manual = kind == "MANUAL_REPLAY"
    retry_ms = None
    if (
        not manual
        and not failure.permanent
        and int(message["attempt_count"]) < MAX_AUTOMATIC_ATTEMPTS
    ):
        retry_key = (
            str(message["sequence_number"])
            if message["sequence_number"] is not None
            else str(message["message_id"])
        )
        retry_ms = retry_delay_ms(seed, retry_key, int(message["attempt_count"]))
        status = "READY"
        replay_state = "NONE"
        outcome = "RETRY_SCHEDULED"
    elif not manual and failure.permanent:
        status, replay_state, outcome = "QUARANTINED", "NONE", "QUARANTINED"
    elif not manual:
        status, replay_state, outcome = "DLQ", "NONE", "DLQ"
    else:
        status, replay_state, outcome = "QUARANTINED", "INSPECT_ONLY", "FAILED_INSPECT_ONLY"

    connection = connect(DATABASE_PATH)
    try:
        with transaction(connection):
            connection.execute(
                "UPDATE work_messages SET status=?, replay_state=?, lease_until=NULL, "
                "available_at=? "
                "WHERE message_id=?",
                (
                    status,
                    replay_state,
                    _time_after(retry_ms) if retry_ms is not None else None,
                    message["message_id"],
                ),
            )
            connection.execute(
                "UPDATE work_attempts SET completed_at=?, outcome=?, failure_category=?, "
                "fault_scenario=?, retry_delay_ms=?, detail_json=?, "
                "injection_started_at=?, injection_completed_at=? WHERE message_id=? "
                "AND attempt_kind=? AND attempt_number=?",
                (
                    now,
                    outcome,
                    failure.category,
                    message["fault_scenario"],
                    retry_ms,
                    json.dumps(
                        {"message": str(failure), "detail": detail, **failure.context},
                        separators=(",", ":"),
                    ),
                    injection_started_at,
                    injection_completed_at,
                    message["message_id"],
                    kind,
                    attempt,
                ),
            )
            if manual:
                connection.execute(
                    "UPDATE replay_audit SET outcome='FAILED_INSPECT_ONLY', completed_at=? "
                    "WHERE message_id=? AND outcome='PENDING'",
                    (now, message["message_id"]),
                )
            increment_metric(
                connection,
                experiment_id=message["experiment_id"],
                component=failure.source_component,
                name=f"{failure.category}_count",
                value=1,
                unit="events",
            )
            if duration_ms is not None:
                increment_metric(
                    connection,
                    experiment_id=message["experiment_id"],
                    component="order-worker",
                    name="processing_ms_sum",
                    value=duration_ms,
                    unit="ms",
                )
            if failure.observed_delay_ms is not None:
                increment_metric(
                    connection,
                    experiment_id=message["experiment_id"],
                    component="worker-initialization",
                    name="cold_start_count",
                    value=1,
                    unit="starts",
                )
                increment_metric(
                    connection,
                    experiment_id=message["experiment_id"],
                    component="worker-initialization",
                    name="initialization_delay_ms_sum",
                    value=float(failure.observed_delay_ms),
                    unit="ms",
                )
            if retry_ms is not None:
                increment_metric(
                    connection,
                    experiment_id=message["experiment_id"],
                    component="work-queue",
                    name="retry_count",
                    value=1,
                    unit="retries",
                )
    finally:
        connection.close()
    log_hop(
        component=failure.source_component,
        operation="process-order",
        outcome=outcome.lower(),
        request_id=str(message["request_id"]),
        trace_id=str(message["trace_id"]),
        message_id=str(message["message_id"]),
        order_id=str(message["order_id"]),
        parent_span_id=str(message["request_span_id"]),
        duration_ms=duration_ms,
        queue_wait_ms=float(message["queue_wait_ms"]),
        experiment_id=message["experiment_id"],
        mode="fault-injected" if message["fault_scenario"] else "healthy",
        fault_scenario=message["fault_scenario"],
        fault_target=message["fault_target"],
        detail=f"{failure.category}: {failure}; retry_delay_ms={retry_ms}",
    )
    return {
        **message,
        "status": outcome,
        "failure_category": failure.category,
        "retry_delay_ms": retry_ms,
    }


def process_one(
    *,
    fault_injector: FaultInjector | None = None,
    seed: int = 17,
    crash_before_ack: bool = False,
    experiment_id: str | None = None,
    message_id: str | None = None,
) -> dict[str, object] | None:
    """Process one leased command; fault failures follow approved local policy."""
    message = claim_work(experiment_id=experiment_id, message_id=message_id)
    if message is None:
        return None
    injector = fault_injector or FaultInjector(FaultConfig())
    started = start_timer()
    connection = connect(DATABASE_PATH)
    try:
        processed = connection.execute(
            "SELECT 1 FROM processed_work WHERE message_id=?", (message["message_id"],)
        ).fetchone()
    finally:
        connection.close()

    observation: dict[str, object] = {"worker_state": "warm", "initialization_ms": 0}
    injection_started_at: str | None = None
    injection_completed_at: str | None = None
    if not processed:
        injection_start = _injection_timestamp()
        try:
            observation = injector.before_order_effect(message)
            if observation.get("injected"):
                injection_started_at, injection_completed_at = (
                    injection_start, _injection_timestamp()
                )
        except SimulatedFailure as failure:
            return _finish_failure(
                message,
                failure,
                seed=seed,
                duration_ms=elapsed_ms(started),
                injection_started_at=injection_start,
                injection_completed_at=_injection_timestamp(),
            )
        except Exception as exc:
            return _finish_failure(
                message,
                SimulatedFailure("permanent_error", str(exc), permanent=True),
                seed=seed,
                duration_ms=elapsed_ms(started),
            )

    now = utc_now()
    worker_span_id = f"sp-{uuid4().hex[:16]}"
    connection = connect(DATABASE_PATH)
    try:
        with transaction(connection):
            if not processed:
                connection.execute(
                    "UPDATE orders SET status='PROCESSED', processed_at=? WHERE order_id=?",
                    (now, message["order_id"]),
                )
                stable_event_suffix = hashlib.sha256(
                    str(message["message_id"]).encode()
                ).hexdigest()[:32]
                event_id = f"evt-{stable_event_suffix}"
                connection.execute(
                    "INSERT INTO outbox_events"
                    "(event_id, order_id, event_type, payload_json, status, created_at, "
                    "experiment_id) "
                    "VALUES (?, ?, 'OrderProcessed', ?, 'PENDING', ?, ?)",
                    (
                        event_id,
                        message["order_id"],
                        json.dumps(
                            {
                                "order_id": message["order_id"],
                                "request_id": message["request_id"],
                                "trace_id": message["trace_id"],
                                "message_id": message["message_id"],
                                "worker_span_id": worker_span_id,
                                "experiment_id": message["experiment_id"],
                                "fault_scenario": message["fault_scenario"],
                                "fault_target": message["fault_target"],
                            },
                            separators=(",", ":"),
                        ),
                        now,
                        message["experiment_id"],
                    ),
                )
                connection.execute(
                    "INSERT INTO processed_work(message_id, processed_at) VALUES (?, ?)",
                    (message["message_id"], now),
                )
        if crash_before_ack:
            raise RuntimeError("simulated worker crash before acknowledgement")
    finally:
        connection.close()

    connection = connect(DATABASE_PATH)
    try:
        with transaction(connection):
            connection.execute(
                "UPDATE work_messages SET status='ACKNOWLEDGED', replay_state=?, "
                "lease_until=NULL, acknowledged_at=? WHERE message_id=?",
                (
                    "SUCCEEDED" if message["attempt_kind"] == "MANUAL_REPLAY" else "NONE",
                    now,
                    message["message_id"],
                ),
            )
            connection.execute(
                "UPDATE work_attempts SET completed_at=?, outcome=?, "
                "injection_started_at=?, injection_completed_at=? WHERE message_id=? "
                "AND attempt_kind=? AND attempt_number=?",
                (
                    now,
                    "DUPLICATE_SKIPPED" if processed else "ACKNOWLEDGED",
                    injection_started_at,
                    injection_completed_at,
                    message["message_id"],
                    message["attempt_kind"],
                    message["attempt_number"],
                ),
            )
            if message["attempt_kind"] == "MANUAL_REPLAY":
                connection.execute(
                    "UPDATE replay_audit SET outcome='SUCCEEDED', completed_at=? "
                    "WHERE message_id=? AND outcome='PENDING'",
                    (now, message["message_id"]),
                )
            increment_metric(
                connection,
                experiment_id=message["experiment_id"],
                component="order-worker",
                name="processing_ms_sum",
                value=elapsed_ms(started),
                unit="ms",
            )
            if observation["worker_state"] == "cold":
                increment_metric(
                    connection,
                    experiment_id=message["experiment_id"],
                    component="worker-initialization",
                    name="cold_start_count",
                    value=1,
                    unit="starts",
                )
                increment_metric(
                    connection,
                    experiment_id=message["experiment_id"],
                    component="worker-initialization",
                    name="initialization_delay_ms_sum",
                    value=float(observation["initialization_ms"]),
                    unit="ms",
                )
    finally:
        connection.close()
    log_hop(
        component="order-worker",
        operation="process-order",
        outcome="duplicate-skipped" if processed else "success",
        request_id=str(message["request_id"]),
        trace_id=str(message["trace_id"]),
        parent_span_id=str(message["request_span_id"]),
        message_id=str(message["message_id"]),
        order_id=str(message["order_id"]),
        duration_ms=elapsed_ms(started),
        queue_wait_ms=float(message["queue_wait_ms"]),
        span_id=worker_span_id,
        experiment_id=message["experiment_id"],
        mode="fault-injected" if message["fault_scenario"] else "healthy",
        fault_scenario=message["fault_scenario"],
        fault_target=message["fault_target"],
        detail=json.dumps(observation, separators=(",", ":")),
    )
    return {**message, "status": "ACKNOWLEDGED"}


def next_retry_wait_seconds(experiment_id: str | None = None) -> float | None:
    connection = connect(DATABASE_PATH)
    try:
        row = connection.execute(
            "SELECT min(available_at) FROM work_messages WHERE status='READY' "
            "AND available_at IS NOT NULL AND (? IS NULL OR experiment_id=?)",
            (experiment_id, experiment_id),
        ).fetchone()
        if not row or not row[0]:
            return None
        return max(0.0, (datetime.fromisoformat(row[0]) - datetime.now(UTC)).total_seconds())
    finally:
        connection.close()


def drain_work(
    max_messages: int = 100,
    *,
    fault_injector: FaultInjector | None = None,
    seed: int = 17,
    experiment_id: str | None = None,
) -> dict[str, int]:
    """Drain due work, observing at most three automatic deliveries per message."""
    summary = {"attempts": 0, "acknowledged": 0, "retries": 0, "dlq": 0, "quarantined": 0}
    while summary["attempts"] < max_messages:
        result = process_one(
            fault_injector=fault_injector,
            seed=seed,
            experiment_id=experiment_id,
        )
        if result is None:
            wait = next_retry_wait_seconds(experiment_id=experiment_id)
            if wait is None:
                break
            time.sleep(min(wait, 0.25))
            continue
        summary["attempts"] += 1
        if result["status"] == "ACKNOWLEDGED":
            summary["acknowledged"] += 1
        elif result["status"] == "RETRY_SCHEDULED":
            summary["retries"] += 1
        elif result["status"] == "DLQ":
            summary["dlq"] += 1
        elif result["status"] in {"QUARANTINED", "FAILED_INSPECT_ONLY"}:
            summary["quarantined"] += 1
    return summary


def request_manual_replay(*, message_id: str, operator: str, reason: str) -> str:
    """Audit an explicit one-time replay request for an exhausted DLQ message."""
    if not operator.strip() or not reason.strip():
        raise ValueError("operator and reason are required for manual replay")
    now = utc_now()
    replay_id = f"replay-{uuid4().hex[:16]}"
    connection = connect(DATABASE_PATH)
    try:
        with transaction(connection):
            row = connection.execute(
                "SELECT status, replay_count FROM work_messages WHERE message_id=?",
                (message_id,),
            ).fetchone()
            if row is None or row["status"] != "DLQ" or row["replay_count"] >= 1:
                raise ValueError("message is not eligible for its one allowed manual replay")
            connection.execute(
                "INSERT INTO replay_audit"
                "(replay_id, message_id, operator, reason, requested_at, outcome) "
                "VALUES (?, ?, ?, ?, ?, 'PENDING')",
                (replay_id, message_id, operator.strip(), reason.strip(), now),
            )
            connection.execute(
                "UPDATE work_messages SET status='READY', replay_count=1, replay_state='PENDING', "
                "available_at=NULL WHERE message_id=?",
                (message_id,),
            )
    finally:
        connection.close()
    return replay_id
