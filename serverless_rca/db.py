"""SQLite schema and short transaction helpers for the local simulation."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    trace_id TEXT NOT NULL,
    request_span_id TEXT NOT NULL,
    experiment_id TEXT,
    fault_scenario TEXT,
    fault_target TEXT,
    status TEXT NOT NULL CHECK(status IN ('ACCEPTED', 'PROCESSED')),
    created_at TEXT NOT NULL,
    processed_at TEXT
);
CREATE TABLE IF NOT EXISTS work_messages (
    message_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(order_id),
    status TEXT NOT NULL CHECK(
        status IN ('READY', 'IN_FLIGHT', 'ACKNOWLEDGED', 'DLQ', 'QUARANTINED')
    ),
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK(attempt_count >= 0),
    created_at TEXT NOT NULL,
    lease_until TEXT,
    acknowledged_at TEXT,
    payload_json TEXT NOT NULL DEFAULT '{}',
    available_at TEXT,
    replay_count INTEGER NOT NULL DEFAULT 0 CHECK(replay_count BETWEEN 0 AND 1),
    replay_state TEXT NOT NULL DEFAULT 'NONE',
    experiment_id TEXT,
    sequence_number INTEGER
);
CREATE INDEX IF NOT EXISTS idx_work_ready ON work_messages(status, created_at);
CREATE TABLE IF NOT EXISTS processed_work (
    message_id TEXT PRIMARY KEY REFERENCES work_messages(message_id),
    processed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outbox_events (
    event_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(order_id),
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK(
        status IN ('PENDING', 'DISPATCHING', 'PUBLISHED', 'DLQ', 'QUARANTINED')
    ),
    subscriber_attempt INTEGER NOT NULL DEFAULT 0 CHECK(subscriber_attempt >= 0),
    experiment_id TEXT,
    created_at TEXT NOT NULL,
    lease_until TEXT,
    published_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_outbox_pending ON outbox_events(status, created_at);
CREATE TABLE IF NOT EXISTS subscriber_inbox (
    subscriber_id TEXT NOT NULL,
    event_id TEXT NOT NULL REFERENCES outbox_events(event_id),
    received_at TEXT NOT NULL,
    PRIMARY KEY(subscriber_id, event_id)
);
CREATE TABLE IF NOT EXISTS order_events (
    subscriber_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    order_id TEXT NOT NULL REFERENCES orders(order_id),
    applied_at TEXT NOT NULL,
    PRIMARY KEY(subscriber_id, event_id),
    FOREIGN KEY(subscriber_id, event_id)
        REFERENCES subscriber_inbox(subscriber_id, event_id)
);
CREATE TABLE IF NOT EXISTS experiments (
    experiment_id TEXT PRIMARY KEY,
    seed INTEGER NOT NULL,
    mode TEXT NOT NULL CHECK(mode IN ('healthy', 'fault-injected')),
    fault_scenario TEXT,
    fault_target TEXT,
    config_json TEXT NOT NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    outcome TEXT NOT NULL DEFAULT 'RUNNING'
);
CREATE TABLE IF NOT EXISTS work_attempts (
    message_id TEXT NOT NULL REFERENCES work_messages(message_id),
    attempt_kind TEXT NOT NULL CHECK(attempt_kind IN ('AUTOMATIC', 'MANUAL_REPLAY')),
    attempt_number INTEGER NOT NULL CHECK(attempt_number >= 1),
    started_at TEXT NOT NULL,
    completed_at TEXT,
    outcome TEXT NOT NULL,
    failure_category TEXT,
    fault_scenario TEXT,
    retry_delay_ms INTEGER,
    detail_json TEXT,
    injection_started_at TEXT,
    injection_completed_at TEXT,
    PRIMARY KEY(message_id, attempt_kind, attempt_number)
);
CREATE TABLE IF NOT EXISTS experiment_metrics (
    experiment_id TEXT NOT NULL REFERENCES experiments(experiment_id),
    component TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    value REAL NOT NULL,
    unit TEXT NOT NULL,
    PRIMARY KEY(experiment_id, component, metric_name)
);
CREATE TABLE IF NOT EXISTS replay_audit (
    replay_id TEXT PRIMARY KEY,
    message_id TEXT NOT NULL REFERENCES work_messages(message_id),
    operator TEXT NOT NULL,
    reason TEXT NOT NULL,
    requested_at TEXT NOT NULL,
    completed_at TEXT,
    outcome TEXT NOT NULL CHECK(outcome IN ('PENDING', 'SUCCEEDED', 'FAILED_INSPECT_ONLY'))
);
"""


def connect(path: Path) -> sqlite3.Connection:
    """Open a local DB using rollback journaling to keep disk use predictable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=2.0, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=DELETE")
    connection.execute("PRAGMA synchronous=FULL")
    connection.executescript(SCHEMA)
    # Additive schema migration preserves existing orders, work items and outputs.
    columns = {row[1] for row in connection.execute("PRAGMA table_info(orders)").fetchall()}
    for name, definition in (
        ("experiment_id", "TEXT"),
        ("fault_scenario", "TEXT"),
        ("fault_target", "TEXT"),
    ):
        if name not in columns:
            connection.execute(f"ALTER TABLE orders ADD COLUMN {name} {definition}")
    columns = {row[1] for row in connection.execute("PRAGMA table_info(work_messages)").fetchall()}
    for name, definition in (
        ("payload_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("available_at", "TEXT"),
        ("replay_count", "INTEGER NOT NULL DEFAULT 0"),
        ("replay_state", "TEXT NOT NULL DEFAULT 'NONE'"),
        ("experiment_id", "TEXT"),
        ("sequence_number", "INTEGER"),
    ):
        if name not in columns:
            connection.execute(f"ALTER TABLE work_messages ADD COLUMN {name} {definition}")
    connection.execute(
        "UPDATE work_messages SET payload_json=json_object"
        "('type', 'ProcessOrder', 'order_id', order_id) "
        "WHERE payload_json='{}'"
    )
    columns = {row[1] for row in connection.execute("PRAGMA table_info(outbox_events)").fetchall()}
    if "experiment_id" not in columns:
        connection.execute("ALTER TABLE outbox_events ADD COLUMN experiment_id TEXT")
    columns = {row[1] for row in connection.execute("PRAGMA table_info(work_attempts)")}
    for name in ("injection_started_at", "injection_completed_at"):
        if name not in columns:
            connection.execute(f"ALTER TABLE work_attempts ADD COLUMN {name} TEXT")
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_work_ready "
        "ON work_messages(status, available_at, created_at)"
    )
    return connection


@contextmanager
def transaction(connection: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield connection
    except BaseException:
        connection.rollback()
        raise
    else:
        connection.commit()
