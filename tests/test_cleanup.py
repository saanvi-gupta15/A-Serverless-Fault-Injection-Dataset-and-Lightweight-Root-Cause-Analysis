"""Selected-file cleanup must be previewed and confirmed exactly."""

from pathlib import Path

import pytest

from serverless_rca import cleanup


def test_cleanup_requires_exact_generated_name_and_preview_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(cleanup, "PROJECT_ROOT", tmp_path)
    output_dir = tmp_path / "outputs"
    output_dir.mkdir()
    name = "exp-1111111111111111.features.jsonl"
    target = output_dir / name
    target.write_text('{"case":"synthetic"}\n', encoding="utf-8")
    protected = output_dir / "orders.sqlite3"
    protected.write_bytes(b"not a real database")

    preview = cleanup.preview_generated_file(name, output_dir=output_dir)
    assert preview["bytes"] == target.stat().st_size
    assert target.exists()
    with pytest.raises(ValueError, match="only one named"):
        cleanup.preview_generated_file("orders.sqlite3", output_dir=output_dir)
    with pytest.raises(ValueError, match="digest"):
        cleanup.remove_generated_file(name, expected_sha256="0" * 64, output_dir=output_dir)
    assert target.exists() and protected.exists()

    removed = cleanup.remove_generated_file(
        name, expected_sha256=str(preview["sha256"]), output_dir=output_dir
    )
    assert removed == preview
    assert not target.exists() and protected.exists()


def test_cleanup_rejects_target_outside_approved_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(cleanup, "PROJECT_ROOT", tmp_path / "approved")
    with pytest.raises(ValueError, match="outside the approved project"):
        cleanup.preview_generated_file(
            "exp-1111111111111111.features.jsonl", output_dir=tmp_path / "elsewhere"
        )
