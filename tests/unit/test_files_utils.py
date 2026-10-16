"""Unit tests for filesystem primitives (``modelbridge.utils.files``)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from modelbridge.utils.files import (
    atomic_write_bytes,
    sha256_hex,
    snapshot_file,
)

_ABC_SHA256 = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
_EMPTY_SHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


class TestSha256:
    def test_known_vector(self) -> None:
        assert sha256_hex(b"abc") == _ABC_SHA256

    def test_empty_input(self) -> None:
        assert sha256_hex(b"") == _EMPTY_SHA256


class TestSnapshot:
    def test_missing_file(self, tmp_path: Path) -> None:
        snapshot = snapshot_file(tmp_path / "missing.json")
        assert snapshot.existed is False
        assert snapshot.data is None
        assert snapshot.sha256 is None
        assert snapshot.size_bytes is None

    def test_existing_file(self, tmp_path: Path) -> None:
        path = tmp_path / "config.json"
        path.write_bytes(b'{"a": 1}\n')
        snapshot = snapshot_file(path)
        assert snapshot.existed is True
        assert snapshot.data == b'{"a": 1}\n'
        assert snapshot.sha256 == sha256_hex(b'{"a": 1}\n')
        assert snapshot.size_bytes == 9

    def test_unchanged_since(self, tmp_path: Path) -> None:
        path = tmp_path / "config.json"
        path.write_text("{}", encoding="utf-8")
        first = snapshot_file(path)
        assert first.unchanged_since(snapshot_file(path))
        path.write_text('{"b": 2}', encoding="utf-8")
        assert not first.unchanged_since(snapshot_file(path))

    def test_missing_files_compare_unchanged(self, tmp_path: Path) -> None:
        first = snapshot_file(tmp_path / "missing.json")
        assert first.unchanged_since(snapshot_file(tmp_path / "missing.json"))

    def test_directory_snapshot_raises(self, tmp_path: Path) -> None:
        directory = tmp_path / "dir"
        directory.mkdir()
        with pytest.raises((IsADirectoryError, PermissionError)):
            snapshot_file(directory)


class TestAtomicWrite:
    def test_creates_file(self, tmp_path: Path) -> None:
        path = tmp_path / "opencode.jsonc"
        atomic_write_bytes(path, b"hello")
        assert path.read_bytes() == b"hello"

    def test_replaces_existing_content(self, tmp_path: Path) -> None:
        path = tmp_path / "config.json"
        path.write_bytes(b"old")
        atomic_write_bytes(path, b"new")
        assert path.read_bytes() == b"new"

    def test_creates_missing_parent_directories(self, tmp_path: Path) -> None:
        path = tmp_path / "a" / "b" / "config.json"
        atomic_write_bytes(path, b"{}\n")
        assert path.read_bytes() == b"{}\n"

    def test_no_temporary_files_left_behind(self, tmp_path: Path) -> None:
        path = tmp_path / "config.json"
        atomic_write_bytes(path, b"data")
        assert [entry.name for entry in tmp_path.iterdir()] == ["config.json"]

    def test_failure_leaves_original_untouched(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = tmp_path / "config.json"
        path.write_bytes(b"original")

        def boom(_src: object, _dst: object) -> None:
            raise OSError("replace failed")

        monkeypatch.setattr(os, "replace", boom)
        with pytest.raises(OSError, match="replace failed"):
            atomic_write_bytes(path, b"new")
        assert path.read_bytes() == b"original"
        assert [entry.name for entry in tmp_path.iterdir()] == ["config.json"]

    @pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits only")
    def test_preserves_permission_bits(self, tmp_path: Path) -> None:
        path = tmp_path / "config.json"
        path.write_bytes(b"old")
        path.chmod(0o640)
        atomic_write_bytes(path, b"new")
        assert (path.stat().st_mode & 0o777) == 0o640
