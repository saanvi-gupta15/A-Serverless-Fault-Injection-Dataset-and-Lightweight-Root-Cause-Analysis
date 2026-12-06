"""Bounded healthy or single-fault reproducible workload runner."""

import json
import random
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from .experiments import complete_experiment, create_experiment
from .faults import FaultConfig, FaultInjector, FaultScenario
from .router import drain_outbox
from .service import count_orders, submit_order
from .settings import (
    DATABASE_PATH,
    MAX_CONCURRENT_REQUESTS,
    MAX_ORDERS_PER_RUN,
    MAX_RUN_OUTPUT_BYTES,
    OUTPUTS_DIR,
)
from .storage import preflight_run
from .worker import drain_work

# Conservative allowances include attempt-history and outbox rows per order.
ESTIMATED_DB_BYTES_PER_ORDER = 24 * 1024
ESTIMATED_OUTPUT_BYTES_PER_ORDER = 2048


def run_workload(
    *,
    count: int,
    concurrency: int,
    seed: int,
    fault: FaultConfig | None = None,
) -> Path:
    """Preflight, accept orders concurrently, process work, route events, record a summary."""
    if not 1 <= count <= MAX_ORDERS_PER_RUN:
        raise ValueError(f"count must be in 1..{MAX_ORDERS_PER_RUN}")
    if not 1 <= concurrency <= MAX_CONCURRENT_REQUESTS:
        raise ValueError(f"concurrency must be in 1..{MAX_CONCURRENT_REQUESTS}")
    if fault is not None:
        fault.validate()
        if fault.seed != seed:
            raise ValueError("fault seed must match the workload seed")
    estimated_db = count * ESTIMATED_DB_BYTES_PER_ORDER
    estimated_output = min(MAX_RUN_OUTPUT_BYTES, count * ESTIMATED_OUTPUT_BYTES_PER_ORDER)
    preflight_run(database_growth=estimated_db, output_growth=estimated_output)

    mode = "fault-injected" if fault and fault.scenario else "healthy"
    fault_name = fault.scenario.value if fault and fault.scenario else None
    target = fault.target if fault else None
    config = asdict(fault) if fault else {"scenario": None, "seed": seed}
    config["scenario"] = fault_name
    config.update({"count": count, "concurrency": concurrency, "seed": seed})
    experiment_id = create_experiment(
        seed=seed,
        mode=mode,
        fault_scenario=fault_name,
        fault_target=target,
        config=config,
    )

    rng = random.Random(seed)
    orders = [
        {"sku": f"SKU-{rng.randint(1000, 9999)}", "quantity": rng.randint(1, 5)}
        for _ in range(count)
    ]

    def submit(sequence_number: int, order: dict[str, object]) -> dict[str, str]:
        return submit_order(
            sku=str(order["sku"]),
            quantity=int(order["quantity"]),
            experiment_id=experiment_id,
            fault_scenario=fault_name,
            fault_target=target,
            poison_command=bool(fault_name == FaultScenario.POISON_MESSAGE.value),
            sequence_number=sequence_number,
        )

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        accepted = list(pool.map(lambda pair: submit(*pair), enumerate(orders)))
    work = drain_work(
        max_messages=count * 3,
        fault_injector=FaultInjector(fault) if fault else None,
        seed=seed,
        experiment_id=experiment_id,
    )
    routed = drain_outbox(max_events=count, experiment_id=experiment_id)
    outcome = (
        "COMPLETED_WITH_DLQ_OR_QUARANTINE" if work["dlq"] or work["quarantined"] else "COMPLETED"
    )
    recorded = complete_experiment(experiment_id, outcome)
    result = {
        "schema_version": "block2-experiment-1",
        "experiment_id": experiment_id,
        "seed": seed,
        "mode": mode,
        "fault_scenario": fault_name,
        "fault_target": target,
        "fault_config": config,
        "requested_orders": count,
        "accepted_orders": len(accepted),
        "work": work,
        "outbox_events_published": routed,
        "total_orders_in_database": count_orders(),
        "database": str(DATABASE_PATH),
        "metrics": recorded["metrics"],
        "completed_at": datetime.now(UTC).isoformat(timespec="milliseconds"),
        "orders": accepted,
    }
    encoded = (json.dumps(result, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
    if len(encoded) > estimated_output:
        raise RuntimeError(
            "run summary exceeded its conservative preflight estimate; no summary was written"
        )
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    result_path = OUTPUTS_DIR / f"{experiment_id}.json"
    with result_path.open("xb") as output:
        output.write(encoded)
    return result_path


def run_healthy_workload(*, count: int, concurrency: int, seed: int) -> Path:
    """Compatibility alias retained for earlier Block 1 scripts."""
    return run_workload(count=count, concurrency=concurrency, seed=seed)
