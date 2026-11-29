"""SQLite-backed context store (Phase 1).

Content-addressed storage for :class:`ContextPackage` instances. Uses SQLite
in WAL mode for crash safety (D-4: SQLite default; no PostgreSQL/Redis in
Phases 1-2 per D-3). Packages are keyed by their stable id; a SHA-256
checksum column enables integrity verification on read.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from typing import Any

from modelbridge.context import ContextPackage, _compute_checksum

logger = logging.getLogger(__name__)


class DuplicateContextPackageError(ValueError):
    """Raised when a context package id already exists in the store."""


__all__ = ["DuplicateContextPackageError", "SQLiteContextStore", "_compute_checksum"]


class SQLiteContextStore:
    """Crash-safe SQLite store for context packages.

    Directories are created on first write. WAL mode is used so readers
    never block writers and a crash cannot corrupt the database.
    """

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._init_schema()
        logger.debug("SQLiteContextStore initialized (db_path=%s)", self.db_path)

    def _init_schema(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS context_packages (
                id           TEXT PRIMARY KEY,
                version      INTEGER NOT NULL,
                source       TEXT NOT NULL,
                source_type  TEXT NOT NULL,
                content      TEXT NOT NULL,          -- JSON
                credential_refs TEXT NOT NULL,        -- JSON array
                redacted     INTEGER NOT NULL DEFAULT 0,
                parent_id    TEXT,
                transform_type TEXT,
                checksum     TEXT NOT NULL,
                created_at   TEXT NOT NULL,
                stored_at    TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """
        )
        self._conn.execute("CREATE INDEX IF NOT EXISTS idx_ctx_source ON context_packages(source)")
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ctx_parent ON context_packages(parent_id)"
        )
        self._conn.commit()

    def store(self, package: Any, *, overwrite: bool = False) -> None:
        """Store a context package.

        By default an existing id is not replaced and
        :class:`DuplicateContextPackageError` is raised.  Pass ``overwrite=True``
        to replace an existing record (used for controlled chain repair).
        """
        data = package.model_dump(mode="json")
        # Support both in-flight (id) and contract (package_id) schemas.
        if "id" not in data and "package_id" in data:
            data["id"] = data["package_id"]
        if overwrite:
            self._conn.execute("DELETE FROM context_packages WHERE id = ?", (data["id"],))
        cursor = self._conn.execute(
            """
            INSERT INTO context_packages
            (id, version, source, source_type, content, credential_refs,
             redacted, parent_id, transform_type, checksum, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO NOTHING
            """,
            (
                data["id"],
                data["version"],
                data["source"],
                data["source_type"],
                json.dumps(data["content"], sort_keys=True, default=str),
                json.dumps(sorted(data["credential_refs"])),
                1 if data["redacted"] else 0,
                data["parent_id"],
                data["transform_type"],
                data["checksum"],
                data["created_at"],
            ),
        )
        if cursor.rowcount == 0:
            self._conn.rollback()
            raise DuplicateContextPackageError(f"context package id {data['id']!r} already exists")
        self._conn.commit()
        logger.debug(
            "SQLiteContextStore.store: stored package (id=%s, source=%s, redacted=%s)",
            data["id"],
            data["source"],
            data["redacted"],
        )

    def retrieve(self, package_id: str) -> ContextPackage | None:
        """Retrieve a context package by id. Returns None if not found."""
        row = self._conn.execute(
            "SELECT * FROM context_packages WHERE id = ?", (package_id,)
        ).fetchone()
        if row is None:
            logger.debug("SQLiteContextStore.retrieve: package not found (id=%s)", package_id)
            return None
        logger.debug("SQLiteContextStore.retrieve: found package (id=%s)", package_id)
        return self._row_to_package(row)

    def exists(self, package_id: str) -> bool:
        """Return True if a package with the given id exists."""
        row = self._conn.execute(
            "SELECT 1 FROM context_packages WHERE id = ?", (package_id,)
        ).fetchone()
        result = row is not None
        logger.debug("SQLiteContextStore.exists: package_id=%s exists=%s", package_id, result)
        return result

    def delete(self, package_id: str) -> bool:
        """Delete a package by id. Returns True if a row was removed."""
        cursor = self._conn.execute("DELETE FROM context_packages WHERE id = ?", (package_id,))
        self._conn.commit()
        removed = cursor.rowcount > 0
        logger.debug("SQLiteContextStore.delete: package_id=%s removed=%s", package_id, removed)
        return removed

    def list_by_source(self, source: str) -> list[ContextPackage]:
        """List all packages from a given source, newest first."""
        rows = self._conn.execute(
            "SELECT * FROM context_packages WHERE source = ? ORDER BY stored_at DESC",
            (source,),
        ).fetchall()
        packages = [self._row_to_package(row) for row in rows]
        logger.debug(
            "SQLiteContextStore.list_by_source: source=%s count=%d",
            source,
            len(packages),
        )
        return packages

    def count(self) -> int:
        """Return the total number of stored packages."""
        row = self._conn.execute("SELECT COUNT(*) FROM context_packages").fetchone()
        total = row[0] if row else 0
        logger.debug("SQLiteContextStore.count: total=%d", total)
        return total

    def verify_integrity(self, package_id: str) -> bool:
        """Verify the stored checksum matches the package content."""
        pkg = self.retrieve(package_id)
        if pkg is None:
            logger.debug(
                "SQLiteContextStore.verify_integrity: package not found (id=%s)",
                package_id,
            )
            return False
        valid = pkg.checksum == _compute_checksum(pkg)
        logger.debug(
            "SQLiteContextStore.verify_integrity: package_id=%s valid=%s",
            package_id,
            valid,
        )
        return valid

    def close(self) -> None:
        """Close the SQLite connection."""
        self._conn.close()
        logger.debug("SQLiteContextStore closed (db_path=%s)", self.db_path)

    def __enter__(self) -> SQLiteContextStore:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    # -- internal -----------------------------------------------------------

    def _row_to_package(self, row: tuple[Any, ...]) -> ContextPackage:
        (
            id_,
            version,
            source,
            source_type,
            content_json,
            creds_json,
            redacted,
            parent_id,
            transform_type,
            checksum,
            created_at,
            _stored_at,
        ) = row
        return ContextPackage(
            id=id_,
            version=version,
            source=source,
            source_type=source_type,
            content=json.loads(content_json),
            credential_refs=set(json.loads(creds_json)),
            redacted=bool(redacted),
            parent_id=parent_id,
            transform_type=transform_type,
            checksum=checksum,
            created_at=created_at,
        )


__all__ = ["SQLiteContextStore"]
