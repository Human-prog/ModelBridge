"""ModelBridge persistence and state recovery.

Phase 14: durable state and crash recovery.

Deliverables:
  - storage format decision (ADR; current: JSON files) and state layout
  - crash-safe writes (atomic replace + fsync)
  - corruption detection
  - versioned migrations
  - a doctor verification command
  - encrypted profile storage and sync (Phase MB-3)

Acceptance criteria:
  - Kill-during-write tests leave state readable (no partial files)
  - Corruption is detected and reported with a rebuild/recovery path;
    silent resets never happen
  - Migrations are versioned, tested and documented
  - State directories (config/data/cache) are documented in DATA_FLOW.md
  - Profiles are encrypted with AEGISFORGE-X and persist across restarts
  - Profile sync supports last-write-wins conflict resolution
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC
from pathlib import Path
from typing import Any

from modelbridge.core.errors import ModelBridgeError
from modelbridge.persistence.profile_store import (
    ProfileNotFoundError,
    ProfileSync,
    ProfileSyncError,
    create_profile_sync,
)
from modelbridge.security.aegisforge_adapter import (
    ModelBridgeCrypto,
)

__all__ = [
    "ModelBridgeError",
    "ProfileNotFoundError",
    "ProfileSync",
    "create_profile_sync",
]


class StorageError(Exception):
    """Base exception for storage-related errors."""


class CorruptionError(StorageError):
    """Raised when corrupted data is detected."""


@dataclass
class MigrationRecord:
    """A versioned migration record.

    Attributes:
        version: The migration version number.
        description: Human-readable description of the migration.
        applied_at: Timestamp when the migration was applied.
    """

    version: int
    description: str
    applied_at: str


@dataclass
class StateDocument:
    """A state document with version and integrity metadata.

    Attributes:
        version: The schema version of the document.
        data: The document data.
        checksum: SHA-256 checksum of the serialized data.
    """

    version: int
    data: dict[str, Any]
    checksum: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "data": self.data,
            "checksum": self.checksum,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> StateDocument:
        return cls(
            version=d["version"],
            data=d["data"],
            checksum=d["checksum"],
        )


def compute_checksum(data: dict[str, Any]) -> str:
    """Compute SHA-256 checksum of serialized data."""
    serialized = json.dumps(data, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def atomic_write(path: Path, data: bytes) -> None:
    """Write data to a file atomically using atomic replace + fsync.

    The data is written to a temporary file in the same directory, fsynced,
    then atomically moved to the target path. This ensures that if the
    process is killed during the write, the original file remains intact.

    Args:
        path: The target file path.
        data: The data to write.

    Raises:
        StorageError: If the write fails.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    # Write to a temporary file in the same directory
    fd, tmp_path = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        os.write(fd, data)
        os.fsync(fd)
        os.close(fd)

        # Atomic replace
        os.replace(tmp_path, str(path))

        # fsync the directory to ensure the rename is durable
        try:
            dir_fd = os.open(str(path.parent), os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            # Directory fsync may not be supported on all platforms; not critical
            pass
    except Exception:
        # Clean up temp file on failure
        with contextlib.suppress(OSError):
            os.unlink(tmp_path)
        raise StorageError(f"Failed to write {path}") from None


def atomic_write_json(path: Path, obj: Any) -> None:
    """Write a JSON object to a file atomically.

    Args:
        path: The target file path.
        obj: The object to serialize and write.

    Raises:
        StorageError: If the write fails.
    """
    serialized = json.dumps(obj, indent=2, default=str, sort_keys=True)
    atomic_write(path, serialized.encode("utf-8"))


def read_json(path: Path) -> Any:
    """Read and parse a JSON file.

    Args:
        path: The file path to read.

    Returns:
        The parsed JSON object.

    Raises:
        StorageError: If the file cannot be read or parsed.
        CorruptionError: If the file is corrupted.
    """
    path = Path(path)
    if not path.exists():
        raise StorageError(f"File not found: {path}")

    try:
        with open(path, encoding="utf-8") as f:
            content = f.read()
        return json.loads(content)
    except json.JSONDecodeError as e:
        raise CorruptionError(f"Corrupted JSON in {path}: {e}") from e


def read_state_document(path: Path) -> StateDocument:
    """Read a state document with corruption detection.

    Args:
        path: The state document file path.

    Returns:
        The parsed StateDocument.

    Raises:
        StorageError: If the file cannot be read.
        CorruptionError: If the file is corrupted or checksum mismatch.
    """
    data = read_json(path)
    doc = StateDocument.from_dict(data)

    # Verify checksum
    expected_checksum = compute_checksum(doc.data)
    if doc.checksum != expected_checksum:
        raise CorruptionError(
            f"Checksum mismatch in {path}: expected {expected_checksum}, got {doc.checksum}"
        )

    return doc


def write_state_document(path: Path, doc: StateDocument) -> None:
    """Write a state document atomically with checksum.

    Args:
        path: The state document file path.
        doc: The StateDocument to write.

    Raises:
        StorageError: If the write fails.
    """
    doc.checksum = compute_checksum(doc.data)
    atomic_write_json(path, doc.to_dict())


@dataclass
class Migration:
    """A versioned migration.

    Attributes:
        version: The migration version number.
        description: Human-readable description.
        migrate: Function that takes a StateDocument and returns a migrated one.
    """

    version: int
    description: str
    migrate: Callable[[StateDocument], StateDocument]


class MigrationManager:
    """Manages versioned migrations for state documents.

    Tracks which migrations have been applied and ensures they are applied
    in order. Migrations are versioned, tested, and documented.
    """

    def __init__(self, migrations_dir: Path):
        self.migrations_dir = Path(migrations_dir)
        self.migrations_dir.mkdir(parents=True, exist_ok=True)
        self._migrations: list[Migration] = []
        self._applied: list[MigrationRecord] = []

    def register(self, migration: Migration) -> None:
        """Register a migration."""
        self._migrations.append(migration)
        self._migrations.sort(key=lambda m: m.version)

    def load_applied(self, state_path: Path) -> None:
        """Load applied migrations from the state document's metadata."""
        if not state_path.exists():
            return
        try:
            data = read_json(state_path)
            applied = data.get("_migrations", [])
            self._applied = [
                MigrationRecord(
                    version=r["version"],
                    description=r["description"],
                    applied_at=r["applied_at"],
                )
                for r in applied
            ]
        except (StorageError, KeyError, TypeError):
            self._applied = []

    def applied_versions(self) -> list[int]:
        """Return sorted list of applied migration versions."""
        return sorted(r.version for r in self._applied)

    def pending(self) -> list[Migration]:
        """Return migrations that have not yet been applied."""
        applied_set = set(self.applied_versions())
        return [m for m in self._migrations if m.version not in applied_set]

    def apply(self, doc: StateDocument, state_path: Path) -> StateDocument:
        """Apply all pending migrations to a state document.

        Args:
            doc: The state document to migrate.
            state_path: Path to the state document file (for recording).

        Returns:
            The migrated state document.
        """
        from datetime import datetime

        pending_migrations = self.pending()
        for migration in pending_migrations:
            doc = migration.migrate(doc)
            doc.version = migration.version
            self._applied.append(
                MigrationRecord(
                    version=migration.version,
                    description=migration.description,
                    applied_at=datetime.now(UTC).isoformat(),
                )
            )

        # Record migrations in the document
        doc.data["_migrations"] = [
            {
                "version": r.version,
                "description": r.description,
                "applied_at": r.applied_at,
            }
            for r in self._applied
        ]

        write_state_document(state_path, doc)
        return doc


class PersistenceStore:
    """High-level persistence store for ModelBridge state.

    Provides crash-safe writes, corruption detection, and versioned migrations
    for ModelBridge state files (profiles, models, registry, etc.).
    """

    def __init__(self, state_dir: Path, schema_version: int = 1):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.schema_version = schema_version
        self.migration_manager = MigrationManager(self.state_dir / "migrations")

    def _path_for(self, name: str) -> Path:
        return self.state_dir / f"{name}.json"

    def save(self, name: str, data: dict[str, Any]) -> None:
        """Save state data atomically with corruption detection.

        Args:
            name: The state name (used as filename).
            data: The data to save.

        Raises:
            StorageError: If the write fails.
        """
        doc = StateDocument(
            version=self.schema_version,
            data=data,
            checksum="",  # Will be computed by write_state_document
        )
        write_state_document(self._path_for(name), doc)

    def load(self, name: str) -> StateDocument:
        """Load state data with corruption detection.

        Args:
            name: The state name (used as filename).

        Returns:
            The parsed StateDocument.

        Raises:
            StorageError: If the file cannot be read.
            CorruptionError: If the file is corrupted.
        """
        return read_state_document(self._path_for(name))

    def exists(self, name: str) -> bool:
        """Check if a state file exists."""
        return self._path_for(name).exists()

    def remove(self, name: str) -> None:
        """Remove a state file."""
        path = self._path_for(name)
        if path.exists():
            path.unlink()

    def list_state(self) -> list[str]:
        """List all state files in the directory."""
        return sorted(f.stem for f in self.state_dir.iterdir() if f.suffix == ".json")

    def apply_migrations(self, name: str) -> StateDocument:
        """Apply pending migrations to a state document.

        Args:
            name: The state name (used as filename).

        Returns:
            The migrated state document.
        """
        path = self._path_for(name)
        self.migration_manager.load_applied(path)
        doc = self.load(name)
        return self.migration_manager.apply(doc, path)

    def verify_integrity(self) -> dict[str, Any]:
        """Verify integrity of all state files.

        Returns:
            A dict with verification results for each state file.
        """
        results: dict[str, Any] = {
            "total": 0,
            "valid": 0,
            "corrupted": 0,
            "missing": 0,
            "details": {},
        }

        for name in self.list_state():
            results["total"] += 1
            try:
                doc = self.load(name)
                results["valid"] += 1
                results["details"][name] = {
                    "status": "valid",
                    "version": doc.version,
                    "checksum_valid": True,
                }
            except CorruptionError as e:
                results["corrupted"] += 1
                results["details"][name] = {
                    "status": "corrupted",
                    "error": str(e),
                    "checksum_valid": False,
                }
            except StorageError as e:
                results["missing"] += 1
                results["details"][name] = {
                    "status": "missing",
                    "error": str(e),
                }

        return results


def doctor_check(state_dir: Path) -> dict[str, Any]:
    """Run a doctor verification command on the state directory.

    Args:
        state_dir: The state directory to check.

    Returns:
        A dict with verification results.
    """
    state_dir = Path(state_dir)
    dir_exists = state_dir.exists()
    store = PersistenceStore(state_dir)
    integrity = store.verify_integrity()

    return {
        "state_dir": str(state_dir),
        "state_dir_exists": dir_exists,
        "state_files": store.list_state(),
        "integrity": integrity,
        "overall_status": (
            "healthy" if integrity["corrupted"] == 0 and integrity["missing"] == 0 else "unhealthy"
        ),
    }
