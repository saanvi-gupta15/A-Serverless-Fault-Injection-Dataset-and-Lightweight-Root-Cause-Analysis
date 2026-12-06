"""Persistence helpers for bounded experiment identity and custom metrics."""

import json
from datetime import UTC, datetime
from uuid import uuid4

from .db import connect, transaction
from .settings import DATABASE_PATH


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def create_experiment(
    *,
    seed: int,
    mode: str,
    fault_scenario: str | None,
    fault_target: str | None,
    config: dict[str, object],
) -> str:
    experiment_id = f"exp-{uuid4().hex[:16]}"
    connection = connect(DATABASE_PATH)
    try:
        with transaction(connection):
            connection.execute(
                "INSERT INTO experiments"
                "(experiment_id, seed, mode, fault_scenario, fault_target, "
                "config_json, started_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    experiment_id,
                    seed,
                    mode,
                    fault_scenario,
                    fault_target,
                    json.dumps(config, sort_keys=True, separators=(",", ":")),
                    utc_now(),
                ),
            )
    finally:
        connection.close()
    return experiment_id


def increment_metric(
    connection,
    *,
    experiment_id: str | None,
    component: str,
    name: str,
    value: float,
    unit: str,
    aggregation: str = "sum",
) -> None:
    if experiment_id is None:
        return
    expression = (
        "max(experiment_metrics.value, excluded.value)"
        if aggregation == "max"
        else "experiment_metrics.value + excluded.value"
    )
    connection.execute(
        "INSERT INTO experiment_metrics(experiment_id, component, metric_name, value, unit) "
        "VALUES (?, ?, ?, ?, ?) ON CONFLICT(experiment_id, component, metric_name) "
        f"DO UPDATE SET value={expression}",
        (experiment_id, component, name, value, unit),
    )


def complete_experiment(experiment_id: str, outcome: str) -> dict[str, object]:
    connection = connect(DATABASE_PATH)
    try:
        with transaction(connection):
            connection.execute(
                "UPDATE experiments SET completed_at=?, outcome=? WHERE experiment_id=?",
                (utc_now(), outcome, experiment_id),
            )
        run = connection.execute(
            "SELECT * FROM experiments WHERE experiment_id=?", (experiment_id,)
        ).fetchone()
        metrics = connection.execute(
            "SELECT component, metric_name, value, unit FROM experiment_metrics "
            "WHERE experiment_id=? ORDER BY component, metric_name",
            (experiment_id,),
        ).fetchall()
        return {
            "experiment": dict(run),
            "metrics": [dict(row) for row in metrics],
        }
    finally:
        connection.close()


def add_metric(
    *,
    experiment_id: str | None,
    component: str,
    name: str,
    value: float,
    unit: str,
    aggregation: str = "sum",
) -> None:
    if experiment_id is None:
        return
    connection = connect(DATABASE_PATH)
    try:
        with transaction(connection):
            increment_metric(
                connection,
                experiment_id=experiment_id,
                component=component,
                name=name,
                value=value,
                unit=unit,
                aggregation=aggregation,
            )
    finally:
        connection.close()
