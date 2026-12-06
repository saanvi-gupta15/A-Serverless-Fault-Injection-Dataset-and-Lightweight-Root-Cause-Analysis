from pathlib import Path

import pytest


@pytest.fixture
def local_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep every test database isolated in pytest's temporary directory."""
    path = tmp_path / "test.sqlite3"
    from serverless_rca import experiments, router, service, telemetry, worker, workload

    monkeypatch.setattr(service, "DATABASE_PATH", path)
    monkeypatch.setattr(worker, "DATABASE_PATH", path)
    monkeypatch.setattr(router, "DATABASE_PATH", path)
    monkeypatch.setattr(experiments, "DATABASE_PATH", path)
    monkeypatch.setattr(workload, "DATABASE_PATH", path)
    monkeypatch.setattr(workload, "OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(telemetry, "LOG_PATH", tmp_path / "application.log")
    return path
