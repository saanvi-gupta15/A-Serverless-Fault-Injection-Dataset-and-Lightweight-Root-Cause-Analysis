import sqlite3

import pytest

from serverless_rca.db import connect, transaction
from serverless_rca.router import dispatch_one
from serverless_rca.service import get_order, submit_order
from serverless_rca.worker import process_one


def scalar(path, sql):
    connection = connect(path)
    try:
        return connection.execute(sql).fetchone()[0]
    finally:
        connection.close()


def test_intake_transaction_rolls_back_order_and_command(local_database):
    connection = connect(local_database)
    with pytest.raises(RuntimeError):
        with transaction(connection):
            connection.execute(
                "INSERT INTO orders"
                "(order_id, request_id, trace_id, request_span_id, status, created_at) "
                "VALUES ('o1','r1','t1','sp1','ACCEPTED','now')"
            )
            raise RuntimeError("force rollback")
    connection.close()
    assert scalar(local_database, "SELECT count(*) FROM orders") == 0
    assert scalar(local_database, "SELECT count(*) FROM work_messages") == 0


def test_worker_durably_acknowledges_after_effects(local_database):
    accepted = submit_order(sku="BOOK-1", quantity=2)
    result = process_one()
    assert result["status"] == "ACKNOWLEDGED"
    assert get_order(accepted["order_id"])["status"] == "PROCESSED"
    assert scalar(local_database, "SELECT count(*) FROM processed_work") == 1
    assert scalar(local_database, "SELECT status FROM work_messages") == "ACKNOWLEDGED"
    assert scalar(local_database, "SELECT count(*) FROM outbox_events") == 1


def test_duplicate_work_delivery_does_not_repeat_order_effect(local_database):
    accepted = submit_order(sku="BOOK-2", quantity=1)
    process_one()
    connection = connect(local_database)
    connection.execute(
        "UPDATE work_messages SET status='READY' WHERE order_id=?",
        (accepted["order_id"],),
    )
    connection.close()
    result = process_one()
    assert result["status"] == "ACKNOWLEDGED"
    assert scalar(local_database, "SELECT count(*) FROM processed_work") == 1
    assert scalar(local_database, "SELECT count(*) FROM outbox_events") == 1


def test_crash_after_effect_before_ack_recovers_without_duplicate_effect(local_database):
    accepted = submit_order(sku="BOOK-CRASH", quantity=1)
    with pytest.raises(RuntimeError, match="before acknowledgement"):
        process_one(crash_before_ack=True)

    assert get_order(accepted["order_id"])["status"] == "PROCESSED"
    assert scalar(local_database, "SELECT count(*) FROM processed_work") == 1
    assert scalar(local_database, "SELECT count(*) FROM outbox_events") == 1
    assert scalar(local_database, "SELECT status FROM work_messages") == "IN_FLIGHT"

    connection = connect(local_database)
    connection.execute("UPDATE work_messages SET lease_until='2000-01-01T00:00:00+00:00'")
    connection.close()
    result = process_one()
    assert result["status"] == "ACKNOWLEDGED"
    assert result["attempt_count"] == 2
    assert scalar(local_database, "SELECT count(*) FROM processed_work") == 1
    assert scalar(local_database, "SELECT count(*) FROM outbox_events") == 1


def test_outbox_recovers_after_subscriber_commit_and_deduplicates(local_database):
    submit_order(sku="BOOK-3", quantity=1)
    process_one()
    with pytest.raises(RuntimeError, match="router crash"):
        dispatch_one(crash_after_subscriber_commit=True)

    # Model lease expiry so recovery can immediately exercise redelivery.
    connection = connect(local_database)
    connection.execute("UPDATE outbox_events SET lease_until='2000-01-01T00:00:00+00:00'")
    connection.close()
    result = dispatch_one()
    assert result["status"] == "PUBLISHED"
    assert result["duplicate"] == "true"
    assert scalar(local_database, "SELECT count(*) FROM order_events") == 1
    assert scalar(local_database, "SELECT status FROM outbox_events") == "PUBLISHED"


def test_duplicate_subscriber_event_key_is_unique(local_database):
    submit_order(sku="BOOK-4", quantity=1)
    process_one()
    dispatch_one()
    with pytest.raises(sqlite3.IntegrityError):
        connection = connect(local_database)
        try:
            connection.execute(
                "INSERT INTO subscriber_inbox VALUES ('order-history', "
                "(SELECT event_id FROM outbox_events LIMIT 1), 'later')"
            )
        finally:
            connection.close()
