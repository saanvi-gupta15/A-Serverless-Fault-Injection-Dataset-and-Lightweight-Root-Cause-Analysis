"""Small, explicit limits for local experiments and generated files."""

from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
DATABASE_PATH = OUTPUTS_DIR / "orders.sqlite3"
LOG_PATH = OUTPUTS_DIR / "application.log"

MIB = 1024 * 1024
GIB = 1024 * MIB
PREFERRED_PROJECT_BYTES = 2 * GIB
SETUP_PREFLIGHT_STOP_BYTES = int(2.5 * GIB)
ABSOLUTE_PROJECT_BYTES = 3 * GIB
MAX_ORDERS_PER_RUN = 100
MAX_CONCURRENT_REQUESTS = 5
MAX_RUN_OUTPUT_BYTES = 25 * MIB
MAX_DATABASE_BYTES = 100 * MIB
MAX_LOG_FILE_BYTES = 5 * MIB
MAX_ROTATED_LOG_FILES = 3
MAX_OUTPUTS_DIRECTORY_BYTES = 250 * MIB


@dataclass(frozen=True)
class WorkloadLimits:
    max_orders: int = MAX_ORDERS_PER_RUN
    max_concurrency: int = MAX_CONCURRENT_REQUESTS
    max_run_output_bytes: int = MAX_RUN_OUTPUT_BYTES
    max_database_bytes: int = MAX_DATABASE_BYTES
    max_outputs_directory_bytes: int = MAX_OUTPUTS_DIRECTORY_BYTES


def validate_workload_request(count: int, concurrency: int) -> None:
    """Reject invalid workload sizes before opening or modifying the database."""
    if not 1 <= count <= MAX_ORDERS_PER_RUN:
        raise ValueError(f"order count must be between 1 and {MAX_ORDERS_PER_RUN}")
    if not 1 <= concurrency <= MAX_CONCURRENT_REQUESTS:
        raise ValueError(f"concurrency must be between 1 and {MAX_CONCURRENT_REQUESTS}")
