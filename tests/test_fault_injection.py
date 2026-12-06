import json

import pytest

from serverless_rca.db import connect
from serverless_rca.experiments import create_experiment
from serverless_rca.faults import FaultConfig, FaultInjector, FaultScenario
from serverless_rca.router import drain_outbox
from serverless_rca.service import get_order, submit_order
from serverless_rca.worker import (
    drain_work,
    process_one,
    request_manual_replay,
    retry_delay_ms,
)
from serverless_rca.workload import run_workload


def value(path, sql, params=()):
    connection = connect(path)
    try:
        return connection.execute(sql, params).fetchone()[0]
    finally:
        connection.close()


def create_case(path, scenario, *, persistent=False, count=1, **fault_options):
    config = FaultConfig(
        scenario=scenario,
        seed=41,
        persistent=persistent,
        **fault_options,
    )
    experiment_id = create_experiment(
        seed=41,
        mode="fault-injected",
        fault_scenario=scenario.value,
        fault_target=config.target,
        config={"persistent": persistent},
    )
    accepted = [
        submit_order(
            sku=f"TEST-{index}",
            quantity=1,
            experiment_id=experiment_id,
            fault_scenario=scenario.value,
            fault_target=config.target,
            poison_command=scenario is FaultScenario.POISON_MESSAGE,
        )
        for index in range(count)
    ]
    return config, experiment_id, accepted


def test_retry_backoff_is_seeded_and_respects_approved_wait_caps():
    assert retry_delay_ms(41, "m-1", 1) == retry_delay_ms(41, "m-1", 1)
    assert 100 <= retry_delay_ms(41, "m-1", 1) <= 150
    assert 200 <= retry_delay_ms(41, "m-1", 2) <= 250


def test_healthy_and_injected_runs_are_explicitly_distinguishable(local_database):
    healthy_path = run_workload(count=1, concurrency=1, seed=9)
    fault_path = run_workload(
        count=1,
        concurrency=1,
        seed=9,
        fault=FaultConfig(scenario=FaultScenario.DOWNSTREAM_5XX, seed=9),
    )
    healthy = json.loads(healthy_path.read_text())
    injected = json.loads(fault_path.read_text())
    assert healthy["mode"] == "healthy" and healthy["fault_scenario"] is None
    assert injected["mode"] == "fault-injected"
    assert injected["fault_scenario"] == "downstream-5xx"
    assert healthy["experiment_id"] != injected["experiment_id"]


def test_throttling_is_transient_and_recovers(local_database):
    config, exp_id, orders = create_case(local_database, FaultScenario.THROTTLING)
    result = drain_work(
        3,
        fault_injector=FaultInjector(config),
        seed=41,
        experiment_id=exp_id,
    )
    assert result["acknowledged"] == 1 and result["retries"] == 1
    assert get_order(orders[0]["order_id"])["status"] == "PROCESSED"
    assert value(local_database, "SELECT count(*) FROM work_attempts") == 2
    assert value(
        local_database,
        "SELECT retry_delay_ms FROM work_attempts WHERE attempt_number=1",
    ) in range(100, 151)


def test_timeout_is_measured_separately_from_queue_wait_and_recovers(local_database):
    config, exp_id, orders = create_case(
        local_database,
        FaultScenario.TIMEOUT,
        downstream_delay_ms=20,
        deadline_ms=10,
    )
    result = drain_work(3, fault_injector=FaultInjector(config), seed=41, experiment_id=exp_id)
    assert result["acknowledged"] == 1 and result["retries"] == 1
    assert get_order(orders[0]["order_id"])["status"] == "PROCESSED"
    assert (
        value(
            local_database,
            "SELECT value FROM experiment_metrics WHERE metric_name='timeout_count'",
        )
        == 1
    )
    log_rows = [
        json.loads(line)
        for line in next(local_database.parent.glob("application.log")).read_text().splitlines()
    ]
    assert any(row["queue_wait_ms"] is not None for row in log_rows)


def test_cold_start_storm_records_latency_without_assuming_failure(local_database):
    config, exp_id, orders = create_case(
        local_database,
        FaultScenario.COLD_START_STORM,
        count=3,
        cold_start_workers=2,
        cold_start_delay_ms=10,
        deadline_ms=100,
    )
    result = drain_work(9, fault_injector=FaultInjector(config), seed=41, experiment_id=exp_id)
    assert result["acknowledged"] == 3 and result["retries"] == 0
    assert all(get_order(order["order_id"])["status"] == "PROCESSED" for order in orders)
    assert (
        value(
            local_database,
            "SELECT value FROM experiment_metrics WHERE metric_name='cold_start_count'",
        )
        == 2
    )


def test_cold_start_retries_only_when_delay_exceeds_deadline(local_database):
    config, exp_id, orders = create_case(
        local_database,
        FaultScenario.COLD_START_STORM,
        cold_start_workers=1,
        cold_start_delay_ms=20,
        deadline_ms=10,
    )
    result = drain_work(3, fault_injector=FaultInjector(config), seed=41, experiment_id=exp_id)
    assert result["acknowledged"] == 1 and result["retries"] == 1
    assert get_order(orders[0]["order_id"])["status"] == "PROCESSED"
    assert (
        value(
            local_database,
            "SELECT value FROM experiment_metrics WHERE metric_name='cold_start_count'",
        )
        == 1
    )
    assert (
        value(
            local_database,
            "SELECT value FROM experiment_metrics WHERE metric_name='timeout_count'",
        )
        == 1
    )


def test_downstream_5xx_retries_then_succeeds(local_database):
    config, exp_id, orders = create_case(local_database, FaultScenario.DOWNSTREAM_5XX)
    result = drain_work(3, fault_injector=FaultInjector(config), seed=41, experiment_id=exp_id)
    assert result["acknowledged"] == 1 and result["retries"] == 1
    assert get_order(orders[0]["order_id"])["status"] == "PROCESSED"
    assert (
        value(
            local_database,
            "SELECT value FROM experiment_metrics WHERE metric_name='downstream_5xx_count'",
        )
        == 1
    )


def test_iam_denial_is_permanent_and_quarantined(local_database):
    config, exp_id, orders = create_case(local_database, FaultScenario.IAM_DENIAL)
    result = drain_work(3, fault_injector=FaultInjector(config), seed=41, experiment_id=exp_id)
    assert result["quarantined"] == 1 and result["retries"] == 0
    assert get_order(orders[0]["order_id"])["status"] == "ACCEPTED"
    assert value(local_database, "SELECT status FROM work_messages") == "QUARANTINED"
    assert value(local_database, "SELECT count(*) FROM processed_work") == 0


def test_poison_message_is_quarantined_before_business_effect(local_database):
    config, exp_id, orders = create_case(local_database, FaultScenario.POISON_MESSAGE)
    result = drain_work(3, fault_injector=FaultInjector(config), seed=41, experiment_id=exp_id)
    assert result["quarantined"] == 1
    assert get_order(orders[0]["order_id"])["status"] == "ACCEPTED"
    assert value(local_database, "SELECT count(*) FROM processed_work") == 0
    assert (
        value(
            local_database,
            "SELECT failure_category FROM work_attempts",
        )
        == "poison_message"
    )


def test_persistent_transient_fault_enters_dlq_after_three_attempts(local_database):
    config, exp_id, orders = create_case(
        local_database, FaultScenario.DOWNSTREAM_5XX, persistent=True
    )
    result = drain_work(3, fault_injector=FaultInjector(config), seed=41, experiment_id=exp_id)
    assert result["attempts"] == 3 and result["dlq"] == 1
    assert value(local_database, "SELECT attempt_count FROM work_messages") == 3
    waits = [
        row[0]
        for row in connect(local_database).execute(
            "SELECT retry_delay_ms FROM work_attempts "
            "WHERE retry_delay_ms IS NOT NULL ORDER BY attempt_number"
        )
    ]
    assert len(waits) == 2 and 100 <= waits[0] <= 150 and 200 <= waits[1] <= 250


def test_manual_replay_succeeds_without_resetting_automatic_counter(local_database):
    config, exp_id, orders = create_case(
        local_database, FaultScenario.DOWNSTREAM_5XX, persistent=True
    )
    drain_work(3, fault_injector=FaultInjector(config), seed=41, experiment_id=exp_id)
    message_id = orders[0]["message_id"]
    replay_id = request_manual_replay(
        message_id=message_id,
        operator="student",
        reason="Inspected transient dependency issue and confirmed it is clear",
    )
    result = process_one(message_id=message_id)
    assert result["status"] == "ACKNOWLEDGED"
    assert value(local_database, "SELECT attempt_count FROM work_messages") == 3
    assert value(local_database, "SELECT replay_count FROM work_messages") == 1
    assert value(local_database, "SELECT replay_state FROM work_messages") == "SUCCEEDED"
    assert (
        value(local_database, "SELECT outcome FROM replay_audit WHERE replay_id=?", (replay_id,))
        == "SUCCEEDED"
    )
    assert (
        value(
            local_database, "SELECT count(*) FROM work_attempts WHERE attempt_kind='MANUAL_REPLAY'"
        )
        == 1
    )
    with pytest.raises(ValueError, match="not eligible"):
        request_manual_replay(message_id=message_id, operator="student", reason="second try")


def test_failed_manual_replay_becomes_inspect_only(local_database):
    config, exp_id, orders = create_case(local_database, FaultScenario.THROTTLING, persistent=True)
    drain_work(3, fault_injector=FaultInjector(config), seed=41, experiment_id=exp_id)
    message_id = orders[0]["message_id"]
    request_manual_replay(
        message_id=message_id, operator="student", reason="Retry after inspection"
    )
    result = process_one(
        message_id=message_id,
        fault_injector=FaultInjector(config),
        seed=41,
    )
    assert result["status"] == "FAILED_INSPECT_ONLY"
    assert value(local_database, "SELECT attempt_count FROM work_messages") == 3
    assert value(local_database, "SELECT replay_state FROM work_messages") == "INSPECT_ONLY"
    assert value(local_database, "SELECT outcome FROM replay_audit") == "FAILED_INSPECT_ONLY"
    with pytest.raises(ValueError, match="not eligible"):
        request_manual_replay(message_id=message_id, operator="student", reason="retry")


def test_replay_skips_already_completed_effect_after_ack_crash_exhaustion(local_database):
    accepted = submit_order(sku="CRASH-REPLAY", quantity=1)
    for _ in range(3):
        with pytest.raises(RuntimeError, match="before acknowledgement"):
            process_one(message_id=accepted["message_id"], crash_before_ack=True)
        connection = connect(local_database)
        connection.execute("UPDATE work_messages SET lease_until='2000-01-01T00:00:00+00:00'")
        connection.close()
    assert process_one(message_id=accepted["message_id"]) is None  # expires attempt 3 into DLQ
    assert value(local_database, "SELECT status FROM work_messages") == "DLQ"
    assert value(local_database, "SELECT count(*) FROM outbox_events") == 1
    request_manual_replay(
        message_id=accepted["message_id"],
        operator="student",
        reason="Verified original effect and repaired acknowledgement path",
    )
    result = process_one(message_id=accepted["message_id"])
    assert result["status"] == "ACKNOWLEDGED"
    assert value(local_database, "SELECT count(*) FROM outbox_events") == 1
    assert value(local_database, "SELECT count(*) FROM processed_work") == 1
    drain_outbox(experiment_id=None)
    assert value(local_database, "SELECT count(*) FROM order_events") == 1
