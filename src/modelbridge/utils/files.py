"""Filesystem primitives for safe configuration transactions.

The transaction engine and platform adapters share these helpers so that
backup, apply and rollback all use the same, reviewable primitives:

* :func:`snapshot_file` captures a file's bytes and SHA-256 *before* anything
  is modified (including the fact that it did not exist);
* :func:`atomic_write_bytes` replaces a file through a temporary file in the
  same directory followed by ``os.replace``, so a reader never observes a
  half-written configuration (policy: "Atomicity");
* :func:`sha256_hex` is used for backup integrity checks and rollback
  verification;
* :func:`writable_or_creatable` observes (never grants) whether a target file
  or its nearest existing parent is writable, for honest reporting.

File permissions are preserved on a best-effort basis; on failure to copy the
mode the replacement still proceeds because refusing to write would be worse
than an unusual permission bit on a file the user can still edit.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import stat as stat_module
import tempfile
from dataclasses import dataclass
from pathlib import Path


def sha256_hex(data: bytes) -> str:
    """Return the lowercase hex SHA-256 digest of *data*."""
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True, slots=True)
class FileSnapshot:
    """State of one file at a point in time; missing files are captured too."""

    path: Path
    existed: bool
    data: bytes | None
    sha256: str | None
    size_bytes: int | None

    def unchanged_since(self, other: FileSnapshot) -> bool:
        """Return True when *other* describes the same existence and content."""
        return self.existed == other.existed and self.sha256 == other.sha256


def snapshot_file(path: Path) -> FileSnapshot:
    """Read *path* and record existence, bytes, size and SHA-256.

    Raises:
        OSError: if the path exists but cannot be read (including the case
            where it is a directory); callers treat this as "cannot proceed".
    """
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return FileSnapshot(path=path, existed=False, data=None, sha256=None, size_bytes=None)
    return FileSnapshot(
        path=path,
        existed=True,
        data=data,
        sha256=sha256_hex(data),
        size_bytes=len(data),
    )


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Atomically replace *path* with *data*.

    Parent directories are created if needed.  The write goes to a temporary
    file in the same directory; the temporary file is fsynced and then moved
    over the target with :func:`os.replace`.  On any failure the temporary
    file is removed and the original file is left untouched.

    Raises:
        OSError: if the temporary file cannot be created or the replacement
            fails.
    """
    parent = path.parent
    parent.mkdir(parents=True, exist_ok=True)
    handle_fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(handle_fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            existing_mode = stat_module.S_IMODE(path.stat().st_mode)
        except OSError:
            existing_mode = None
        if existing_mode is not None:
            with contextlib.suppress(OSError):
                os.chmod(temp_path, existing_mode)  # best effort; the replace is what matters
        os.replace(temp_path, path)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise


def writable_or_creatable(path: Path) -> bool:
    """Filesystem writability observation for *path* or its nearest existing parent."""
    current = path
    while True:
        if current.exists():
            return os.access(current, os.W_OK)
        parent = current.parent
        if parent == current:
            return False
        current = parent
