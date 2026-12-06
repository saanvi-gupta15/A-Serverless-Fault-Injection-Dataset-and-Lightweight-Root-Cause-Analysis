"""Storage preflight helpers. They reject unsafe runs and never clean data."""

import shutil
from pathlib import Path

from .settings import (
    ABSOLUTE_PROJECT_BYTES,
    MAX_DATABASE_BYTES,
    MAX_LOG_FILE_BYTES,
    MAX_OUTPUTS_DIRECTORY_BYTES,
    MAX_ROTATED_LOG_FILES,
    MAX_RUN_OUTPUT_BYTES,
    OUTPUTS_DIR,
    PROJECT_ROOT,
)


class StorageLimitError(RuntimeError):
    """Raised when a requested operation could exceed its configured budget."""


def directory_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def ensure_project_budget(additional_bytes: int = 0) -> None:
    """Preflight the aggregate project footprint on its approved drive."""
    current = directory_bytes(PROJECT_ROOT)
    projected = current + max(additional_bytes, 0)
    if projected > ABSOLUTE_PROJECT_BYTES:
        raise StorageLimitError(
            f"project budget rejected: current={current} projected={projected} "
            f"absolute={ABSOLUTE_PROJECT_BYTES} bytes"
        )


def preflight_run(*, database_growth: int, output_growth: int) -> None:
    """Check disk and bounded output/database limits before a workload starts."""
    drive = Path(PROJECT_ROOT.anchor)
    if not drive.exists():
        raise StorageLimitError(f"approved project drive is unavailable: {drive}")
    current_outputs = directory_bytes(OUTPUTS_DIR)
    db_size = 0
    database_path = OUTPUTS_DIR / "orders.sqlite3"
    journal_path = OUTPUTS_DIR / "orders.sqlite3-journal"
    if database_path.exists():
        db_size += database_path.stat().st_size
    if journal_path.exists():
        db_size += journal_path.stat().st_size
    if output_growth > MAX_RUN_OUTPUT_BYTES:
        raise StorageLimitError("projected run output exceeds 25 MiB limit")
    if db_size + database_growth > MAX_DATABASE_BYTES:
        raise StorageLimitError("projected SQLite database exceeds 100 MiB limit")
    log_reserve = MAX_LOG_FILE_BYTES * MAX_ROTATED_LOG_FILES
    # SQLite rollback journaling can temporarily approach the size of the DB.
    journal_reserve = db_size + database_growth
    if (
        current_outputs + output_growth + database_growth + journal_reserve + log_reserve
        > MAX_OUTPUTS_DIRECTORY_BYTES
    ):
        raise StorageLimitError("projected outputs directory exceeds 250 MiB limit")
    projected = output_growth + database_growth + journal_reserve + log_reserve
    ensure_project_budget(projected)
    free_bytes = shutil.disk_usage(drive).free
    if free_bytes < projected + 100 * 1024 * 1024:
        raise StorageLimitError("insufficient D: free space for projected run and 100 MiB reserve")
