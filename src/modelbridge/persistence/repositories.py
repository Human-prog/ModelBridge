"""Repository layer for ModelBridge durable JSON state (Milestone 2).

Repositories own all storage access for a single resource type.  They
support Create, Retrieve by ID, List (with filtering), Update, Delete,
and Persist state changes.  Repositories contain no business logic and
no API response formatting — they are pure storage facades over the
StorageEngine.

Each repository is keyed by a stable identifier and stores records with
consistent timestamps (created_at / updated_at).
"""

from __future__ import annotations

import builtins
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from modelbridge.persistence.storage import StorageEngine
from modelbridge.persistence.tenant import TenantRepository


def _now_iso() -> str:
    """Return current UTC time as ISO-8601 with 'Z' suffix."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _make_id() -> str:
    """Generate a stable identifier (UUID4 hex)."""
    return uuid4().hex


class BaseRepository:
    """Base repository providing CRUD + filter operations on a collection.

    Subclasses define the collection name and optional default fields.
    """

    def __init__(self, engine: StorageEngine, collection: str) -> None:
        self._engine = engine
        self._collection = collection

    # -- Create ---------------------------------------------------------

    def create(self, fields: dict[str, Any] | None = None) -> dict[str, Any]:
        """Create a new record with a generated ID and timestamps.

        Returns the stored record including its `id`.
        """
        record_id = _make_id()
        now = _now_iso()
        record: dict[str, Any] = {
            "id": record_id,
            "created_at": now,
            "updated_at": now,
        }
        if fields:
            record.update(fields)
        self._engine.write_record(self._collection, record_id, record)
        return dict(record)

    # -- Retrieve -------------------------------------------------------

    def get(self, record_id: str) -> dict[str, Any] | None:
        """Retrieve a record by ID.  None if not found."""
        return self._engine.read_record(self._collection, record_id)

    # -- List -----------------------------------------------------------

    def list(self) -> builtins.list[dict[str, Any]]:
        """Return all records in the collection."""
        return self._engine.list_records(self._collection)

    def filter(
        self, predicate: Callable[[str, dict[str, Any]], bool]
    ) -> builtins.list[dict[str, Any]]:
        """Return records matching predicate (id, record) -> bool."""
        return self._engine.filter_records(self._collection, predicate)

    # -- Update ---------------------------------------------------------

    def update(self, record_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
        """Update fields on an existing record.  None if not found.

        The `id`, `created_at` fields are preserved; `updated_at` is
        refreshed automatically.
        """
        existing = self._engine.read_record(self._collection, record_id)
        if existing is None:
            return None
        existing.update(fields)
        existing["updated_at"] = _now_iso()
        # Preserve id and created_at even if caller passed them
        existing["id"] = record_id
        existing["created_at"] = existing.get("created_at", _now_iso())
        self._engine.write_record(self._collection, record_id, existing)
        return dict(existing)

    # -- Delete ---------------------------------------------------------

    def delete(self, record_id: str) -> bool:
        """Delete a record by ID.  Returns True if deleted."""
        return self._engine.delete_record(self._collection, record_id)

    # -- Persist --------------------------------------------------------

    def persist(self, record: dict[str, Any]) -> None:
        """Persist a full record (upsert) by its `id` field.

        The record must contain an `id` key.  `updated_at` is refreshed.
        """
        record_id = record["id"]
        record["updated_at"] = _now_iso()
        record["id"] = record_id
        existing = self._engine.read_record(self._collection, record_id)
        if existing is not None:
            record["created_at"] = existing.get("created_at", _now_iso())
        else:
            record.setdefault("created_at", _now_iso())
        self._engine.write_record(self._collection, record_id, record)


class ProjectRepository(BaseRepository):
    """Repository for Project records (collection: projects)."""

    def __init__(self, engine: StorageEngine) -> None:
        super().__init__(engine, "projects")

    def create_project(
        self, name: str, description: str = "", tenant_id: str | None = None
    ) -> dict[str, Any]:
        fields: dict[str, Any] = {"name": name, "description": description}
        if tenant_id:
            fields["tenant_id"] = tenant_id
        return self.create(fields)

    def get_project(self, project_id: str) -> dict[str, Any] | None:
        return self.get(project_id)

    def list_projects(self, tenant_id: str | None = None) -> list[dict[str, Any]]:
        if tenant_id:
            return self.filter(lambda _, r: r.get("tenant_id") == tenant_id)
        return self.list()

    def count_projects(self, tenant_id: str) -> int:
        return len(self.list_projects(tenant_id))


class AgentRepository(BaseRepository):
    """Repository for Agent records (collection: agents)."""

    def __init__(self, engine: StorageEngine) -> None:
        super().__init__(engine, "agents")

    def create_agent(
        self,
        name: str,
        agent_type: str,
        config: dict[str, Any] | None = None,
        project_id: str | None = None,
        owner_id: str | None = None,
    ) -> dict[str, Any]:
        fields: dict[str, Any] = {
            "name": name,
            "type": agent_type,
            "config": config or {},
            "status": "created",
        }
        if project_id:
            fields["project_id"] = project_id
        if owner_id:
            fields["owner_id"] = owner_id
        return self.create(fields)

    def get_agent(self, agent_id: str) -> dict[str, Any] | None:
        return self.get(agent_id)

    def list_agents(
        self, project_id: str | None = None, owner_id: str | None = None
    ) -> list[dict[str, Any]]:
        records = self.list()
        if project_id is not None:
            records = [r for r in records if r.get("project_id") == project_id]
        if owner_id is not None:
            records = [r for r in records if r.get("owner_id") == owner_id]
        return records

    def find_agent_by_owner_and_project(
        self, agent_id: str, owner_id: str, project_id: str | None
    ) -> dict[str, Any] | None:
        """Return the agent only if it is owned by ``owner_id`` and matches the project."""
        agent = self.get_agent(agent_id)
        if agent is None:
            return None
        if agent.get("owner_id") != owner_id:
            return None
        if project_id is not None and agent.get("project_id") != project_id:
            return None
        return agent


class WorkflowRepository(BaseRepository):
    """Repository for Workflow definition records (collection: workflows)."""

    def __init__(self, engine: StorageEngine) -> None:
        super().__init__(engine, "workflows")

    def create_workflow(
        self,
        name: str,
        steps: list[dict[str, Any]],
        project_id: str | None = None,
    ) -> dict[str, Any]:
        fields: dict[str, Any] = {
            "name": name,
            "steps": steps,
            "status": "draft",
        }
        if project_id:
            fields["project_id"] = project_id
        return self.create(fields)

    def get_workflow(self, workflow_id: str) -> dict[str, Any] | None:
        return self.get(workflow_id)

    def list_workflows(self, project_id: str | None = None) -> list[dict[str, Any]]:
        if project_id is None:
            return self.list()
        return self.filter(lambda _id, rec: rec.get("project_id") == project_id)


class ExecutionRepository(BaseRepository):
    """Repository for Workflow execution records (collection: executions)."""

    def __init__(self, engine: StorageEngine) -> None:
        super().__init__(engine, "executions")

    def create_execution(
        self,
        workflow_id: str,
        status: str = "queued",
        input_data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        fields: dict[str, Any] = {
            "workflow_id": workflow_id,
            "status": status,
            "input": input_data or {},
            "output": None,
            "error": None,
        }
        return self.create(fields)

    def get_execution(self, execution_id: str) -> dict[str, Any] | None:
        return self.get(execution_id)

    def list_executions(self, workflow_id: str | None = None) -> list[dict[str, Any]]:
        if workflow_id is None:
            return self.list()
        return self.filter(lambda _id, rec: rec.get("workflow_id") == workflow_id)

    def update_status(
        self,
        execution_id: str,
        status: str,
        output: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> dict[str, Any] | None:
        fields: dict[str, Any] = {"status": status}
        if output is not None:
            fields["output"] = output
        if error is not None:
            fields["error"] = error
        return self.update(execution_id, fields)


class AuditRepository(BaseRepository):
    """Repository for Audit log records (collection: audits).

    Audit records are append-only: once written they are never updated
    or deleted.  The repository exposes only create and list.
    """

    def __init__(self, engine: StorageEngine) -> None:
        super().__init__(engine, "audits")

    def log(
        self,
        action: str,
        actor: str | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        fields: dict[str, Any] = {
            "action": action,
            "actor": actor,
            "target_type": target_type,
            "target_id": target_id,
            "metadata": metadata or {},
        }
        return self.create(fields)

    def list_audits(
        self,
        action: str | None = None,
        target_type: str | None = None,
    ) -> list[dict[str, Any]]:
        if action is None and target_type is None:
            return self.list()
        return self.filter(
            lambda _id, rec: (
                (action is None or rec.get("action") == action)
                and (target_type is None or rec.get("target_type") == target_type)
            )
        )

    # Override update/delete to enforce append-only semantics
    def update(self, record_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
        raise NotImplementedError("Audit records are append-only; use log() instead.")

    def delete(self, record_id: str) -> bool:
        raise NotImplementedError("Audit records are append-only; deletion is not supported.")


class Repositories:
    """Container for all repositories sharing a single StorageEngine."""

    def __init__(self, engine: StorageEngine) -> None:
        self._engine = engine
        self.tenants = TenantRepository(engine)
        self.projects = ProjectRepository(engine)
        self.agents = AgentRepository(engine)
        self.workflows = WorkflowRepository(engine)
        self.executions = ExecutionRepository(engine)
        self.audits = AuditRepository(engine)

    @property
    def engine(self) -> StorageEngine:
        return self._engine

    def verify_integrity(self) -> dict[str, Any]:
        return self._engine.verify_integrity()

    def doctor_check(self) -> dict[str, Any]:
        return self._engine.doctor_check()
