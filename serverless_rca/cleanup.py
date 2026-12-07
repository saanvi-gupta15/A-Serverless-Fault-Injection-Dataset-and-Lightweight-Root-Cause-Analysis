"""Preview and explicitly remove one selected, regenerable output file."""

import hashlib
import re
from pathlib import Path

from .settings import OUTPUTS_DIR, PROJECT_ROOT

_GENERATED_FILE = re.compile(
    r"(?:exp-[0-9a-f]{16}\.(?:features\.jsonl|features\.csv|rca\.json)"
    r"|eval-[0-9a-f]{16}\.chart\.svg)\Z"
)


def preview_generated_file(filename: str, *, output_dir: Path = OUTPUTS_DIR) -> dict[str, object]:
    """Allow only one exact generated artifact inside the approved project."""
    if not _GENERATED_FILE.fullmatch(filename):
        raise ValueError("only one named feature, RCA or chart file can be selected")
    root = PROJECT_ROOT.resolve()
    directory = output_dir.resolve()
    if not directory.is_relative_to(root):
        raise ValueError("cleanup target directory is outside the approved project")
    target = output_dir / filename
    if target.is_symlink() or not target.is_file() or target.resolve().parent != directory:
        raise FileNotFoundError("selected generated file is unavailable or unsafe")
    digest = hashlib.sha256()
    with target.open("rb") as source:
        for block in iter(lambda: source.read(64 * 1024), b""):
            digest.update(block)
    return {
        "file": str(target.resolve()),
        "bytes": target.stat().st_size,
        "sha256": digest.hexdigest(),
    }


def remove_generated_file(
    filename: str, *, expected_sha256: str, output_dir: Path = OUTPUTS_DIR
) -> dict[str, object]:
    """Delete exactly the reviewed file only with its matching preview digest."""
    preview = preview_generated_file(filename, output_dir=output_dir)
    if expected_sha256 != preview["sha256"]:
        raise ValueError("file changed since preview or confirmation digest does not match")
    Path(preview["file"]).unlink()
    return preview
