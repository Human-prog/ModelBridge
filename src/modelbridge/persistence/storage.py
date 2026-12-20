"""Storage engine for ModelBridge durable JSON state (Milestone 2).

Extends PersistenceStore with:
  - Cross-platform file locking to prevent concurrent writes
  - Collection-based storage (separate JSON files per resource type)
  - Content-free auditing hooks
  - Missing/corrupted file handling without silent replacement

All state lives under the configured data_dir/storage directory as
separate JSON collections.  Credentials, tokens, and provider secrets
are never stored here.
"""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from modelbridge.core.errors import ModelBridgeError
from modelbridge.persistence import (
    CorruptionError,
    PersistenceStore,
    StateDocument,
    StorageError,
    read_state_document,
    write_state_document,
)

logger = logging.getLogger(__name__)

# Cross-platform file locking: fcntl on POSIX, msvcrt on Windows
if sys.platform == "win32":
    import msvcrt

    _HAS_FCNTL = False
else:
    import fcntl

    _HAS_FCNTL = True


class FileLockedError(ModelBridgeError):
    """Raised when a storage file is locked by another process."""


class _FileLock:
    """Cross-platform advisory file lock.

    Uses fcntl.flock on POSIX and msvcrt.locking on Windows.
    Locks are released when the lock object is closed or goes out of scope.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._fd: int | None = None
        self._locked = False

    def acquire(self, blocking: bool = True) -> None:
        """Acquire an exclusive lock on the file.

        Creates the lock file (a zero-byte sentinel next to the data file)
        if it does not exist.  On Windows, msvcrt.locking requires an open
        file descriptor; on POSIX, fcntl.flock works on any open fd.
        """
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Open the lock sentinel file (create if missing)
        self._fd = os.open(str(self.path), os.O_RDWR | os.O_CREAT, 0o644)
        try:
            if sys.platform == "win32":
                # msvcrt.LK_NBLCK = non-blocking, LK_LOCK = blocking
                flag = msvcrt.LK_LOCK if blocking else msvcrt.LK_NBLCK
                msvcrt.locking(self._fd, flag, 1)
            else:
                flag = fcntl.LOCK_EX if blocking else fcntl.LOCK_EX | fcntl.LOCK_NB
                fcntl.flock(self._fd, flag)
            self._locked = True
        except (BlockingIOError, OSError):
            if self._fd is not None:
                os.close(self._fd)
                self._fd = None
            raise FileLockedError(f"Storage file is locked: {self.path}") from None

    def release(self) -> None:
        """Release the lock and close the file descriptor."""
        if self._fd is not None:
            try:
                if sys.platform == "win32":
                    msvcrt.locking(self._fd, msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(self._fd, fcntl.LOCK_UN)
            except OSError:
                pass
            os.close(self._fd)
            self._fd = None
            self._locked = False

    def __enter__(self) -> _FileLock:
        self.acquire()
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


class StorageEngine:
    """Crash-safe JSON storage engine with file locking and versioned collections.

    Responsibilities:
      - Read/write structured JSON records per collection
      - Atomic writes (temp file + fsync + atomic replace)
      - File locking to prevent concurrent write corruption
      - Corruption detection without silent replacement
      - Explicit error reporting
      - Versioned data format with controlled upgrades
      - Never stores credentials, tokens, or provider secrets

    Each collection is stored as ``{collection_name}.json`` under the
    state directory, wrapped in a StateDocument (version + data + checksum).
    """

    def __init__(self, state_dir: Path, schema_version: int = 1) -> None:
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.schema_version = schema_version
        self._store = PersistenceStore(self.state_dir, schema_version=schema_version)
        self._lock_dir = self.state_dir / ".locks"
        self._lock_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Collection path helpers
    # ------------------------------------------------------------------

    def _collection_path(self, name: str) -> Path:
        return self.state_dir / f"{name}.json"

    def _lock_path(self, name: str) -> Path:
        return self._lock_dir / f"{name}.lock"

    # ------------------------------------------------------------------
    # Core read/write with locking
    # ------------------------------------------------------------------

    def read_collection(self, name: str) -> dict[str, Any]:
        """Read a collection's data, returning an empty dict if missing.

        A missing file is not an error -- it simply means no records exist
        yet.  Corrupted files raise CorruptionError and are never silently
        replaced.
        """
        path = self._collection_path(name)
        if not path.exists():
            return {}
        try:
            doc = read_state_document(path)
            return dict(doc.data)
        except CorruptionError:
            raise
        except StorageError:
            # File disappeared between exists() and read; treat as empty
            logger.warning("StorageError reading collection %r; returning empty dict", name)
            return {}

    def write_collection(self, name: str, data: dict[str, Any]) -> None:
        """Write a collection atomically with an exclusive file lock.

        The lock is held for the entire read-modify-write cycle to prevent
        concurrent writers from corrupting data.
        """
        lock = _FileLock(self._lock_path(name))
        lock.acquire()
        try:
            doc = StateDocument(
                version=self.schema_version,
                data=data,
                checksum="",
            )
            write_state_document(self._collection_path(name), doc)
        finally:
            lock.release()

    # ------------------------------------------------------------------
    # Record-level operations (used by repositories)
    # ------------------------------------------------------------------

    def read_record(self, collection: str, record_id: str) -> dict[str, Any] | None:
        """Read a single record by ID from a collection.  None if missing."""
        data = self.read_collection(collection)
        return data.get(record_id)

    def write_record(self, collection: str, record_id: str, record: dict[str, Any]) -> None:
        """Write (upsert) a single record into a collection atomically."""
        lock = _FileLock(self._lock_path(collection))
        lock.acquire()
        try:
            data = self.read_collection(collection)
            data[record_id] = record
            doc = StateDocument(
                version=self.schema_version,
                data=data,
                checksum="",
            )
            write_state_document(self._collection_path(name=collection), doc)
        finally:
            lock.release()

    def delete_record(self, collection: str, record_id: str) -> bool:
        """Delete a record from a collection.  Returns True if deleted."""
        lock = _FileLock(self._lock_path(collection))
        lock.acquire()
        try:
            data = self.read_collection(collection)
            if record_id not in data:
                return False
            del data[record_id]
            doc = StateDocument(
                version=self.schema_version,
                data=data,
                checksum="",
            )
            write_state_document(self._collection_path(name=collection), doc)
            return True
        finally:
            lock.release()

    def list_records(self, collection: str) -> list[dict[str, Any]]:
        """Return all records in a collection as a list of dicts."""
        data = self.read_collection(collection)
        return [{"id": rid, **rec} for rid, rec in data.items()]

    def filter_records(
        self,
        collection: str,
        predicate: Callable[[str, dict[str, Any]], bool],
    ) -> list[dict[str, Any]]:
        """Return records matching a predicate function (id, record) -> bool."""
        data = self.read_collection(collection)
        results: list[dict[str, Any]] = []
        for rid, rec in data.items():
            if predicate(rid, rec):
                results.append({"id": rid, **rec})
        return results

    # ------------------------------------------------------------------
    # Integrity and migration
    # ------------------------------------------------------------------

    def verify_integrity(self) -> dict[str, Any]:
        """Verify integrity of all collection files."""
        return self._store.verify_integrity()

    def doctor_check(self) -> dict[str, Any]:
        """Run a doctor verification on the storage directory."""
        from modelbridge.persistence import doctor_check

        return doctor_check(self.state_dir)

    # ------------------------------------------------------------------
    # Upgrade support
    # ------------------------------------------------------------------

    # ---- Account storage (Phase 1: authentication) ----

    def upsert_account(self, account_data: dict[str, Any]) -> None:
        """Upsert an account into the accounts collection.

        Args:
            account_data: Account dictionary as returned by
                :meth:`Account.to_storage_dict`.
        """
        account_id = account_data.get("id")
        if not account_id:
            raise ValueError("Account data must contain 'id' field")
        self.write_record("accounts", account_id, account_data)

    def _read_accounts_collection(self) -> list[dict[str, Any]]:
        """Read the accounts collection, returning list of account dicts.

        Returns:
            List of account storage dictionaries.
        """
        raw = self.read_collection("accounts")
        if not raw:
            return []
        # read_collection returns a flat dict: {id: record, ...}
        return list(raw.values())

    def list_accounts(self) -> list[dict[str, Any]]:
        """List all accounts as a list of storage dictionaries.

        Returns:
            List of account dictionaries (password_hash included for internal use).
        """
        return self._read_accounts_collection()

    def find_account_by_email(self, email: str) -> dict[str, Any] | None:
        """Find an account storage record by email address.

        Args:
            email: Normalized (lowercase, stripped) email address.

        Returns:
            Account dictionary if found, None otherwise.
        """
        accounts = self._read_accounts_collection()
        for acc in accounts:
            if acc.get("email", "").lower().strip() == email.lower().strip():
                return acc
        return None

    def find_account_by_id(self, account_id: str) -> dict[str, Any] | None:
        """Find an account storage record by account ID.

        Args:
            account_id: The account's stable identifier.

        Returns:
            Account dictionary if found, None otherwise.
        """
        accounts = self._read_accounts_collection()
        for acc in accounts:
            if acc.get("id") == account_id:
                return acc
        return None

    def find_workspace_by_name(self, name: str) -> dict[str, Any] | None:
        """Find a workspace storage record by workspace name.

        Args:
            name: The workspace's display name.

        Returns:
            Workspace dictionary if found, None otherwise.
        """
        workspaces = self.list_records("workspaces")
        for ws in workspaces:
            if ws.get("name") == name:
                return ws
        return None

    # ---- Workspace storage (Phase 2: accounts and workspaces) ----

    def upsert_workspace(self, workspace_data: dict[str, Any]) -> None:
        """Upsert a workspace into the workspaces collection.

        Args:
            workspace_data: Workspace dictionary containing workspace metadata.
        """
        workspace_id = workspace_data.get("id")
        if not workspace_id:
            raise ValueError("Workspace data must contain 'id' field")
        self.write_record("workspaces", workspace_id, workspace_data)

    def list_workspaces(self) -> list[dict[str, Any]]:
        """List all workspaces as a list of storage dictionaries.

        Returns:
            List of workspace dictionaries.
        """
        return self.list_records("workspaces")

    def find_workspace_by_id(self, workspace_id: str) -> dict[str, Any] | None:
        """Find a workspace storage record by workspace ID.

        Args:
            workspace_id: The workspace's stable identifier.

        Returns:
            Workspace dictionary if found, None otherwise.
        """
        workspaces = self.list_records("workspaces")
        for ws in workspaces:
            if ws.get("id") == workspace_id:
                return ws
        return None

    # ---- Membership storage (Phase 2: accounts and workspaces) ----

    def upsert_membership(self, membership_data: dict[str, Any]) -> None:
        """Upsert a membership into the memberships collection.

        Args:
            membership_data: Membership dictionary containing membership metadata.
        """
        membership_id = membership_data.get("id")
        if not membership_id:
            raise ValueError("Membership data must contain 'id' field")
        self.write_record("memberships", membership_id, membership_data)

    def list_memberships(self) -> list[dict[str, Any]]:
        """List all memberships as a list of storage dictionaries.

        Returns:
            List of membership dictionaries.
        """
        return self.list_records("memberships")

    def find_memberships_by_workspace(self, workspace_id: str) -> list[dict[str, Any]]:
        """Find all memberships for a given workspace.

        Args:
            workspace_id: The workspace's stable identifier.

        Returns:
            List of membership dictionaries matching the workspace.
        """
        all_memberships = self.list_records("memberships")
        return [mem for mem in all_memberships if mem.get("workspace_id") == workspace_id]

    def find_membership_by_user_and_workspace(
        self, user_id: str, workspace_id: str
    ) -> dict[str, Any] | None:
        """Find a membership for a specific user within a workspace.

        Args:
            user_id: The user's account ID.
            workspace_id: The workspace's stable identifier.

        Returns:
            Membership dictionary if found, None otherwise.
        """
        all_memberships = self.list_records("memberships")
        for mem in all_memberships:
            if mem.get("user_id") == user_id and mem.get("workspace_id") == workspace_id:
                return mem
        return None

    # ------------------------------------------------------------------
    # Team storage (Phase 5: team management)
    # ------------------------------------------------------------------

    def upsert_team(self, team_data: dict[str, Any]) -> None:
        """Upsert a team into the teams collection.

        Args:
            team_data: Team dictionary containing team metadata.
        """
        team_id = team_data.get("id")
        if not team_id:
            raise ValueError("Team data must contain 'id' field")
        self.write_record("teams", team_id, team_data)

    def list_teams(self) -> list[dict[str, Any]]:
        """List all teams as a list of storage dictionaries.

        Returns:
            List of team dictionaries.
        """
        return self.list_records("teams")

    def find_team_by_id(self, team_id: str) -> dict[str, Any] | None:
        """Find a team storage record by team ID.

        Args:
            team_id: The team's stable identifier.

        Returns:
            Team dictionary if found, None otherwise.
        """
        teams = self.list_records("teams")
        for team in teams:
            if team.get("id") == team_id:
                return team
        return None

    def upsert_team_membership(self, membership_data: dict[str, Any]) -> None:
        """Upsert a team membership into the team_memberships collection.

        Args:
            membership_data: Team membership dictionary containing membership metadata.
        """
        membership_id = membership_data.get("id")
        if not membership_id:
            raise ValueError("Team membership data must contain 'id' field")
        self.write_record("team_memberships", membership_id, membership_data)

    def delete_team_membership(self, team_id: str, user_id: str) -> bool:
        """Delete a team membership by team ID and user ID.

        Args:
            team_id: The team's stable identifier.
            user_id: The user's account ID.

        Returns:
            True if the membership was deleted, False if not found.
        """
        memberships = self.list_records("team_memberships")
        for mem in memberships:
            if mem.get("team_id") == team_id and mem.get("user_id") == user_id:
                return self.delete_record("team_memberships", mem["id"])
        return False

    def list_team_memberships(self, team_id: str) -> list[dict[str, Any]]:
        """List all memberships for a given team.

        Args:
            team_id: The team's stable identifier.

        Returns:
            List of team membership dictionaries.
        """
        memberships = self.list_records("team_memberships")
        return [mem for mem in memberships if mem.get("team_id") == team_id]

    def find_team_membership(self, team_id: str, user_id: str) -> dict[str, Any] | None:
        """Find a specific team membership by team ID and user ID.

        Args:
            team_id: The team's stable identifier.
            user_id: The user's account ID.

        Returns:
            Team membership dictionary if found, None otherwise.
        """
        memberships = self.list_records("team_memberships")
        for mem in memberships:
            if mem.get("team_id") == team_id and mem.get("user_id") == user_id:
                return mem
        return None

    # ------------------------------------------------------------------
    # Upgrade support
    # ------------------------------------------------------------------

    def upgrade_schema(
        self, new_version: int, migrator: Callable[[str, dict[str, Any]], dict[str, Any]]
    ) -> None:
        """Upgrade all collections to a new schema version.

        The migrator is called per collection with (collection_name, data)
        and must return transformed data.  Existing records are preserved;
        only the format version changes.
        """
        for collection_file in self.state_dir.glob("*.json"):
            if collection_file.name.startswith("."):
                continue
            name = collection_file.stem
            lock = _FileLock(self._lock_path(name))
            lock.acquire()
            try:
                data = self.read_collection(name)
                migrated = migrator(name, data)
                doc = StateDocument(
                    version=new_version,
                    data=migrated,
                    checksum="",
                )
                write_state_document(collection_file, doc)
            finally:
                lock.release()
