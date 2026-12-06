"""Local outbox dispatcher and an idempotent order-event subscriber."""

import json
from datetime import UTC, datetime, timedelta

from .db import connect, transaction
from .experiments import increment_metric
from .service import utc_now
from .settings import DATABASE_PATH
from .storage import preflight_run
from .telemetry import elapsed_ms, log_hop, start_timer

SUBSCRIBER_ID = "order-history"
DISPATCH_LEASE_SECONDS = 30


def _future(seconds: int) -> str:
    return (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat(timespec="milliseconds")


def dispatch_one(
    *,
    crash_after_subscriber_commit: bool = False,
    experiment_id: str | None = None,
) -> dict[str, str] | None:
    """Deliver one outbox event, deduplicating subscriber effects by event key.

    Subscriber effect/inbox commit and router publication status are separate
    transactions. This intentionally exposes the publish-then-mark crash window:
    retry sees the inbox key and avoids repeating the subscriber effect.
    """
    preflight_run(database_growth=8 * 1024, output_growth=0)
    connection = connect(DATABASE_PATH)
    try:
        with transaction(connection):
            connection.execute(
                "UPDATE outbox_events SET status='DLQ', lease_until=NULL "
                "WHERE status='DISPATCHING' AND lease_until < ? AND subscriber_attempt >= 3",
                (utc_now(),),
            )
            row = connection.execute(
                "SELECT event_id, order_id, payload_json, experiment_id FROM outbox_events "
                "WHERE (status='PENDING' OR (status='DISPATCHING' AND lease_until < ?)) "
                "AND subscriber_attempt < 3 AND (? IS NULL OR experiment_id=?) "
                "ORDER BY created_at, event_id LIMIT 1",
                (utc_now(), experiment_id, experiment_id),
            ).fetchone()
            if row is None:
                return None
            connection.execute(
                "UPDATE outbox_events SET status='DISPATCHING', subscriber_attempt="
                "subscriber_attempt + 1, lease_until=? WHERE event_id=?",
                (_future(DISPATCH_LEASE_SECONDS), row["event_id"]),
            )
            event = {
                "event_id": row["event_id"],
                "order_id": row["order_id"],
                "experiment_id": row["experiment_id"],
            }
            event.update(json.loads(row["payload_json"]))
    finally:
        connection.close()

    # A local subscriber owns its idempotency marker and effect in one DB transaction.
    connection = connect(DATABASE_PATH)
    started = start_timer()
    duplicate = False
    try:
        with transaction(connection):
            seen = connection.execute(
                "SELECT 1 FROM subscriber_inbox WHERE subscriber_id=? AND event_id=?",
                (SUBSCRIBER_ID, event["event_id"]),
            ).fetchone()
            if seen:
                duplicate = True
            else:
                connection.execute(
                    "INSERT INTO subscriber_inbox(subscriber_id, event_id, received_at) "
                    "VALUES (?, ?, ?)",
                    (SUBSCRIBER_ID, event["event_id"], utc_now()),
                )
                connection.execute(
                    "INSERT INTO order_events(subscriber_id, event_id, order_id, applied_at) "
                    "VALUES (?, ?, ?, ?)",
                    (SUBSCRIBER_ID, event["event_id"], event["order_id"], utc_now()),
                )
    finally:
        connection.close()
    if crash_after_subscriber_commit:
        # Simulates the router stopping after a durable local subscriber effect,
        # before it records that the outbox item was published.
        raise RuntimeError("simulated router crash after subscriber commit")

    connection = connect(DATABASE_PATH)
    try:
        with transaction(connection):
            connection.execute(
                "UPDATE outbox_events SET status='PUBLISHED', lease_until=NULL, published_at=? "
                "WHERE event_id=?",
                (utc_now(), event["event_id"]),
            )
            increment_metric(
                connection,
                experiment_id=event.get("experiment_id"),
                component="event-router",
                name="published_event_count",
                value=1,
                unit="events",
            )
    finally:
        connection.close()
    log_hop(
        component="event-router",
        operation="deliver-order-event",
        outcome="duplicate_skipped" if duplicate else "success",
        request_id=event.get("request_id"),
        trace_id=event.get("trace_id"),
        parent_span_id=event.get("worker_span_id"),
        message_id=event.get("message_id"),
        event_id=str(event["event_id"]),
        order_id=str(event["order_id"]),
        duration_ms=elapsed_ms(started),
        experiment_id=event.get("experiment_id"),
        mode="fault-injected" if event.get("fault_scenario") else "healthy",
        fault_scenario=event.get("fault_scenario"),
        fault_target=event.get("fault_target"),
    )
    return {**event, "status": "PUBLISHED", "duplicate": str(duplicate).lower()}


def drain_outbox(max_events: int = 100, *, experiment_id: str | None = None) -> int:
    delivered = 0
    while delivered < max_events:
        event = dispatch_one(experiment_id=experiment_id)
        if event is None:
            break
        delivered += 1
    return delivered
