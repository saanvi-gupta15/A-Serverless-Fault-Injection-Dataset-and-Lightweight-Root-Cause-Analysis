"""Order intake service: validate and atomically persist order plus command."""

import json
from datetime import UTC, datetime
from uuid import uuid4

from .db import connect, transaction
from .settings import DATABASE_PATH
from .storage import preflight_run
from .telemetry import elapsed_ms, log_hop, start_timer


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def submit_order(
    *,
    sku: str,
    quantity: int,
    request_id: str | None = None,
    experiment_id: str | None = None,
    fault_scenario: str | None = None,
    fault_target: str | None = None,
    poison_command: bool = False,
    sequence_number: int | None = None,
) -> dict[str, str]:
    """Persist an accepted order and its work command in the same transaction."""
    if not sku or len(sku) > 80:
        raise ValueError("sku must contain between 1 and 80 characters")
    if not isinstance(quantity, int) or isinstance(quantity, bool) or not 1 <= quantity <= 99:
        raise ValueError("quantity must be an integer between 1 and 99")
    preflight_run(database_growth=12 * 1024, output_growth=0)
    request_id = request_id or f"req-{uuid4().hex}"
    started = start_timer()
    order_id = f"ord-{uuid4().hex}"
    message_id = f"msg-{uuid4().hex}"
    trace_id = f"tr-{uuid4().hex}"
    request_span_id = f"sp-{uuid4().hex[:16]}"
    created_at = utc_now()
    command = (
        {"type": "MalformedCommand", "order": order_id}
        if poison_command
        else {"type": "ProcessOrder", "order_id": order_id}
    )
    connection = connect(DATABASE_PATH)
    try:
        with transaction(connection):
            connection.execute(
                "INSERT INTO orders"
                "(order_id, request_id, trace_id, request_span_id, experiment_id, "
                "fault_scenario, fault_target, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'ACCEPTED', ?)",
                (
                    order_id,
                    request_id,
                    trace_id,
                    request_span_id,
                    experiment_id,
                    fault_scenario,
                    fault_target,
                    created_at,
                ),
            )
            connection.execute(
                "INSERT INTO work_messages"
                "(message_id, order_id, status, created_at, payload_json, experiment_id, "
                "sequence_number) VALUES (?, ?, 'READY', ?, ?, ?, ?)",
                (
                    message_id,
                    order_id,
                    created_at,
                    json.dumps(command),
                    experiment_id,
                    sequence_number,
                ),
            )
    finally:
        connection.close()
    log_hop(
        component="api-handler",
        operation="accept-order",
        outcome="success",
        request_id=request_id,
        trace_id=trace_id,
        order_id=order_id,
        duration_ms=elapsed_ms(started),
        span_id=request_span_id,
        experiment_id=experiment_id,
        mode="fault-injected" if fault_scenario else "healthy",
        fault_scenario=fault_scenario,
        fault_target=fault_target,
    )
    return {
        "order_id": order_id,
        "request_id": request_id,
        "trace_id": trace_id,
        "message_id": message_id,
        "status": "ACCEPTED",
    }


def get_order(order_id: str) -> dict[str, object] | None:
    connection = connect(DATABASE_PATH)
    try:
        row = connection.execute(
            "SELECT order_id, request_id, trace_id, status, created_at, processed_at "
            "FROM orders WHERE order_id = ?",
            (order_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        connection.close()


def count_orders() -> int:
    connection = connect(DATABASE_PATH)
    try:
        return int(connection.execute("SELECT count(*) FROM orders").fetchone()[0])
    finally:
        connection.close()
