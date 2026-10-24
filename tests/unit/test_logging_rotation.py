"""Unit tests for logging rotation and retention (Phase 13)."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from modelbridge.logging.rotation import (
    RetentionPolicy,
    RotationManager,
    RotationResult,
    run_rotation,
)


class TestRetentionPolicy:
    def test_default_values(self) -> None:
        policy = RetentionPolicy()
        assert policy.max_size_bytes == 10 * 1024 * 1024  # 10 MB
        assert policy.max_files == 10
        assert policy.max_age_days == 30
        assert policy.compress_rotated is False

    def test_custom_values(self) -> None:
        policy = RetentionPolicy(
            max_size_bytes=1024,
            max_files=5,
            max_age_days=7,
            compress_rotated=True,
        )
        assert policy.max_size_bytes == 1024
        assert policy.max_files == 5
        assert policy.max_age_days == 7
        assert policy.compress_rotated is True


class TestRotationManager:
    def test_should_rotate_when_file_exceeds_size(self, tmp_path: Path) -> None:
        policy = RetentionPolicy(max_size_bytes=100)
        manager = RotationManager(tmp_path, policy)
        log_file = tmp_path / "app.log"
        log_file.write_text("x" * 200)
        assert manager.should_rotate(log_file) is True

    def test_should_not_rotate_when_file_under_size(self, tmp_path: Path) -> None:
        policy = RetentionPolicy(max_size_bytes=1000)
        manager = RotationManager(tmp_path, policy)
        log_file = tmp_path / "app.log"
        log_file.write_text("x" * 100)
        assert manager.should_rotate(log_file) is False

    def test_should_not_rotate_missing_file(self, tmp_path: Path) -> None:
        policy = RetentionPolicy(max_size_bytes=100)
        manager = RotationManager(tmp_path, policy)
        assert manager.should_rotate(tmp_path / "missing.log") is False

    def test_rotation_creates_rotated_file(self, tmp_path: Path) -> None:
        policy = RetentionPolicy(max_size_bytes=100)
        manager = RotationManager(tmp_path, policy)
        log_file = tmp_path / "app.log"
        log_file.write_text("x" * 200)
        result = manager.rotate(log_file)
        assert result is not None
        assert result.exists()
        assert result.name.startswith("app.")
        assert ".rotated" in result.name
        assert not log_file.exists()

    def test_rotation_no_op_when_under_size(self, tmp_path: Path) -> None:
        policy = RetentionPolicy(max_size_bytes=1000)
        manager = RotationManager(tmp_path, policy)
        log_file = tmp_path / "app.log"
        log_file.write_text("x" * 100)
        result = manager.rotate(log_file)
        assert result is None
        assert log_file.exists()

    def test_prune_removes_old_files(self, tmp_path: Path) -> None:
        policy = RetentionPolicy(max_size_bytes=1000, max_age_days=1)
        manager = RotationManager(tmp_path, policy)
        # Create an old rotated file
        old_file = tmp_path / "app.20200101T000000Z.rotated"
        old_file.write_text("old")
        # Set modification time to 2 days ago
        old_time = (datetime.now(UTC) - timedelta(days=2)).timestamp()
        os.utime(old_file, (old_time, old_time))
        # Create a recent rotated file
        new_file = tmp_path / "app.20260101T000000Z.rotated"
        new_file.write_text("new")
        pruned = manager.prune(tmp_path / "app.log")
        assert old_file in pruned
        assert not old_file.exists()
        assert new_file.exists()
        assert new_file not in pruned

    def test_prune_removes_excess_files(self, tmp_path: Path) -> None:
        policy = RetentionPolicy(max_size_bytes=1000, max_files=2)
        manager = RotationManager(tmp_path, policy)
        # Create 3 rotated files
        for i in range(3):
            f = tmp_path / f"app.2026010{i}T000000Z.rotated"
            f.write_text(f"file{i}")
        pruned = manager.prune(tmp_path / "app.log")
        assert len(pruned) == 1
        # The oldest should be pruned
        remaining = list(tmp_path.glob("app.*.rotated"))
        assert len(remaining) == 2

    def test_get_rotated_files(self, tmp_path: Path) -> None:
        policy = RetentionPolicy()
        manager = RotationManager(tmp_path, policy)
        # No rotated files yet
        assert manager.get_rotated_files(tmp_path / "app.log") == []
        # Create some rotated files
        for i in range(2):
            f = tmp_path / f"app.2026010{i}T000000Z.rotated"
            f.write_text(f"file{i}")
        rotated = manager.get_rotated_files(tmp_path / "app.log")
        assert len(rotated) == 2


class TestRotationResult:
    def test_to_dict(self, tmp_path: Path) -> None:
        result = RotationResult(
            rotated=True,
            rotated_path=tmp_path / "app.rotated",
            pruned_files=[tmp_path / "old.rotated"],
            total_files=5,
            total_size_bytes=1024,
        )
        d = result.to_dict()
        assert d["rotated"] is True
        assert d["rotated_path"] == str(tmp_path / "app.rotated")
        assert d["pruned_files"] == [str(tmp_path / "old.rotated")]
        assert d["total_files"] == 5
        assert d["total_size_bytes"] == 1024

    def test_to_dict_no_rotation(self) -> None:
        result = RotationResult(rotated=False)
        d = result.to_dict()
        assert d["rotated"] is False
        assert d["rotated_path"] is None
        assert d["pruned_files"] == []
        assert d["total_files"] == 0
        assert d["total_size_bytes"] == 0


class TestRunRotation:
    def test_run_rotation_no_files(self, tmp_path: Path) -> None:
        result = run_rotation(tmp_path)
        assert result.rotated is False
        assert result.rotated_path is None
        assert result.pruned_files == []
        assert result.total_files == 0
        assert result.total_size_bytes == 0

    def test_run_rotation_oversized_file(self, tmp_path: Path) -> None:
        policy = RetentionPolicy(max_size_bytes=100)
        log_file = tmp_path / "app.log"
        log_file.write_text("x" * 200)
        result = run_rotation(tmp_path, policy)
        assert result.rotated is True
        assert result.rotated_path is not None
        assert result.total_files == 1
        assert result.total_size_bytes == 200
        # Original file should be gone, rotated file should exist
        assert not log_file.exists()
        assert result.rotated_path.exists()

    def test_run_rotation_multiple_files(self, tmp_path: Path) -> None:
        policy = RetentionPolicy(max_size_bytes=100)
        # Create one oversized file and one normal file
        (tmp_path / "big.log").write_text("x" * 200)
        (tmp_path / "small.log").write_text("x" * 10)
        result = run_rotation(tmp_path, policy)
        assert result.rotated is True
        assert result.total_files == 2
        assert result.total_size_bytes == 210
        assert not (tmp_path / "big.log").exists()
        assert (tmp_path / "small.log").exists()
