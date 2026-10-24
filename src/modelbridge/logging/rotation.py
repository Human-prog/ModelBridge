"""ModelBridge log rotation and retention policy.

Phase 13: rotation and retention policy (documented, tested). Ensures log files
do not grow unbounded and old records are pruned according to a configurable
retention window.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any


@dataclass
class RetentionPolicy:
    """Retention policy for log and audit files.

    Attributes:
        max_size_bytes: Maximum size of a single log file before rotation.
        max_files: Maximum number of rotated files to keep.
        max_age_days: Maximum age of a log file before pruning.
        compress_rotated: Whether to compress rotated files (future work).
    """

    max_size_bytes: int = 10 * 1024 * 1024  # 10 MB
    max_files: int = 10
    max_age_days: int = 30
    compress_rotated: bool = False


class RotationManager:
    """Manages log rotation and retention for ModelBridge log files.

    Enforces size-based rotation and age-based pruning. Records are rotated
    when they exceed the max size, and old rotated files are pruned based on
    the retention policy.
    """

    def __init__(self, log_dir: Path, policy: RetentionPolicy):
        self.log_dir = Path(log_dir)
        self.policy = policy
        self.log_dir.mkdir(parents=True, exist_ok=True)

    def should_rotate(self, log_path: Path) -> bool:
        """Check if a log file should be rotated based on size."""
        if not log_path.exists():
            return False
        return log_path.stat().st_size >= self.policy.max_size_bytes

    def rotate(self, log_path: Path) -> Path | None:
        """Rotate a log file if it exceeds the max size.

        Returns:
            Path to the rotated file, or None if no rotation occurred.
        """
        if not self.should_rotate(log_path):
            return None

        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        rotated_path = log_path.with_name(f"{log_path.stem}.{timestamp}{log_path.suffix}.rotated")
        log_path.rename(rotated_path)

        # Prune old files after rotation
        self.prune(log_path)

        return rotated_path

    def prune(self, log_path: Path) -> list[Path]:
        """Prune old rotated files based on retention policy.

        Args:
            log_path: The base log path to find rotated files for.

        Returns:
            List of pruned file paths.
        """
        pruned: list[Path] = []

        # Find all rotated files matching the base log name
        base_name = log_path.stem
        for file in self.log_dir.iterdir():
            if not file.name.startswith(base_name) or ".rotated" not in file.name:
                continue

            # Check age-based retention
            try:
                stat = file.stat()
                file_age = datetime.now(UTC) - datetime.fromtimestamp(stat.st_mtime, tz=UTC)
                if file_age > timedelta(days=self.policy.max_age_days):
                    file.unlink()
                    pruned.append(file)
            except OSError:
                continue

        # Check count-based retention
        rotated_files = sorted(
            [
                f
                for f in self.log_dir.iterdir()
                if f.name.startswith(base_name) and ".rotated" in f.name
            ],
            key=lambda f: f.stat().st_mtime,
            reverse=True,
        )

        if len(rotated_files) > self.policy.max_files:
            for f in rotated_files[self.policy.max_files :]:
                f.unlink()
                pruned.append(f)

        return pruned

    def get_rotated_files(self, log_path: Path) -> list[Path]:
        """Get all rotated files for a given log path."""
        base_name = log_path.stem
        return sorted(
            [
                f
                for f in self.log_dir.iterdir()
                if f.name.startswith(base_name) and ".rotated" in f.name
            ],
            key=lambda f: f.stat().st_mtime,
            reverse=True,
        )


@dataclass
class RotationResult:
    """Result of a rotation operation."""

    rotated: bool
    rotated_path: Path | None = None
    pruned_files: list[Path] = field(default_factory=list)
    total_files: int = 0
    total_size_bytes: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "rotated": self.rotated,
            "rotated_path": str(self.rotated_path) if self.rotated_path else None,
            "pruned_files": [str(f) for f in self.pruned_files],
            "total_files": self.total_files,
            "total_size_bytes": self.total_size_bytes,
        }


def run_rotation(log_dir: Path, policy: RetentionPolicy | None = None) -> RotationResult:
    """Run rotation across all log files in a directory.

    Args:
        log_dir: Directory containing log files.
        policy: Retention policy (uses defaults if not provided).

    Returns:
        RotationResult with rotation details.
    """
    if policy is None:
        policy = RetentionPolicy()

    manager = RotationManager(log_dir, policy)
    rotated = False
    rotated_path: Path | None = None
    pruned: list[Path] = []
    total_files = 0
    total_size = 0

    for file in sorted(log_dir.iterdir()):
        if not file.is_file():
            continue

        total_files += 1
        total_size += file.stat().st_size

        # Check for rotation
        if manager.should_rotate(file):
            result_path = manager.rotate(file)
            if result_path is not None:
                rotated = True
                rotated_path = result_path

    # Prune old rotated files
    pruned = manager.prune(log_dir / "app.log")

    return RotationResult(
        rotated=rotated,
        rotated_path=rotated_path,
        pruned_files=pruned,
        total_files=total_files,
        total_size_bytes=total_size,
    )
