"""Capability execution gateway.

Coordinates the Milestone 3 vertical slice:

    authenticated identity -> validated project/agent context ->
    permission authorization -> capability lookup -> handler invocation ->
    persistent audit -> structured result

The gateway reuses existing components and introduces no parallel systems:

- Permission decisions come from modelbridge.permissions.AuthorizationEngine.
- Capability metadata comes from modelbridge.capability.CapabilityCatalog.
- Project/agent context and execution/audit records come from
  modelbridge.persistence.services.Services.
- Audit records are written through services.audits.log (append-only).
- Structured results use modelbridge.contracts.operation_v1.OperationResult.

Actor identity is never trusted from the request body. The caller (API layer)
resolves the authenticated principal from its own authentication context and
passes it in. The gateway verifies the principal may act for the requested
agent/project before anything is executed.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from modelbridge.capability import (
    BuiltinCapability,
    CapabilityCatalog,
)
from modelbridge.capability import (
    catalog as default_catalog,
)
from modelbridge.contracts.connector_v1 import CapabilityState
from modelbridge.contracts.operation_v1 import (
    OperationOutcome,
    OperationPhase,
    OperationResult,
    OperationType,
)
from modelbridge.integrations.registry import IntegrationRegistry
from modelbridge.permissions import (
    AuthorizationEngine,
    AuthorizationRequest,
    Permission,
    Scope,
)
from modelbridge.business import (
    is_agent_permitted_for_business,
    is_agent_permitted_for_project,
    current_business_id,
    current_project_id,
)
from modelbridge.persistence.services import NotFoundError, Services
from modelbridge.security.redaction import (
    contains_likely_secret,
    redact_exception,
    redact_text,
)


class CapabilityExecutionService:
    """Backend-enforced capability execution path.

    Validates input, validates project/agent context, authorizes through the
    existing AuthorizationEngine, looks up the capability in the existing
    catalog, invokes a registered handler, audits through the existing
    AuditService.log, and returns a structured OperationResult.
    """

    def __init__(
        self,
        services: Services,
        engine: AuthorizationEngine,
        catalog: CapabilityCatalog | None = None,
        integration_registry: IntegrationRegistry | None = None,
    ) -> None:
        self._services = services
        self._engine = engine
        self._catalog = catalog or default_catalog
        self._integration_registry = integration_registry
        # Execution handler registry: capability name -> callable handler.
        # This is an execution concern, not a capability catalog. The catalog
        # remains the single source of truth for capability metadata.
        self._handlers: dict[str, Callable[[dict[str, Any]], Any]] = {}

    # -- registration -------------------------------------------------------

    def register_handler(self, name: str, handler: Callable[[dict[str, Any]], Any]) -> None:
        """Register a callable handler for a capability name.

        The capability must already exist in the catalog; this only wires the
        executable implementation. Handlers must be deterministic, local-only,
        and must not perform arbitrary shell, Python, filesystem, or network
        access.
        """
        if not name or not name.strip():
            raise ValueError("handler name must not be blank")
        if not callable(handler):
            raise ValueError("handler must be callable")
        self._handlers[name.strip()] = handler

    # -- public entry point -------------------------------------------------

    def execute_capability(
        self,
        capability_name: str,
        input_data: dict[str, Any] | None = None,
        actor: str | None = None,
        project_id: str | None = None,
        agent_id: str | None = None,
    ) -> OperationResult:
        """Execute a registered capability end-to-end.

        Returns an :class:`OperationResult` for every outcome, including
        denials and invalid input -- expected failure modes never raise.
        Unexpected handler errors are captured as FAILURE results.
        """
        started_at = datetime.now(UTC)
        request_id = uuid4().hex

        if input_data is None:
            input_data = {}

        # Identity enforcement: the actor is trusted context supplied by the
        # caller (API authentication layer), never by the request body.
        if not actor or not actor.strip():
            return self._build_refused(
                request_id,
                started_at,
                actor,
                project_id,
                agent_id,
                capability_name,
                "authenticated actor is required",
                error_category="invalid_identity",
            )

        # 1. Project / agent context validation.
        context_error = self._validate_context(project_id, agent_id)
        if context_error is not None:
            return self._build_refused(
                request_id,
                started_at,
                actor,
                project_id,
                agent_id,
                capability_name,
                context_error,
                error_category="invalid_context",
            )

        # 2. Permission authorization (fail closed).
        auth_request = AuthorizationRequest(
            action="capability.execute",
            scopes={Scope.EXECUTE},
            caller=actor.strip(),
        )
        decision = self._engine.check_authorization(auth_request)
        if decision == Permission.DENY:
            self._record_approval(auth_request)
            return self._build_refused(
                request_id,
                started_at,
                actor,
                project_id,
                agent_id,
                capability_name,
                "capability execution is denied by authorization policy",
                error_category="permission_denied",
                outcome=OperationOutcome.REFUSED,
                user_action_required=False,
            )
        if decision == Permission.ASK:
            self._record_approval(auth_request)
            return self._build_refused(
                request_id,
                started_at,
                actor,
                project_id,
                agent_id,
                capability_name,
                "capability execution requires explicit approval",
                error_category="approval_required",
                outcome=OperationOutcome.REFUSED,
                user_action_required=True,
            )
        # ALLOW -> record the approval and proceed.
        self._record_approval(auth_request)

        # 3. Capability resolution through the existing catalog.
        capability = self._find_capability(capability_name)
        if capability is None:
            return self._build_refused(
                request_id,
                started_at,
                actor,
                project_id,
                agent_id,
                capability_name,
                f"capability {capability_name!r} is not registered",
                error_category="unknown_capability",
                outcome=OperationOutcome.REFUSED,
            )
        if capability.state != CapabilityState.SUPPORTED:
            return self._build_refused(
                request_id,
                started_at,
                actor,
                project_id,
                agent_id,
                capability_name,
                f"capability {capability_name!r} is not executable (state={capability.state.value})",
                error_category="capability_not_executable",
                outcome=OperationOutcome.REFUSED,
            )

        # 3b. Disabled integration guard: a capability provided by a disabled
        # integration must not execute.
        if self._integration_registry is not None:
            for desc in self._integration_registry.list_all():
                if capability_name in desc.capabilities and not desc.enabled:
                    return self._build_refused(
                        request_id,
                        started_at,
                        actor,
                        project_id,
                        agent_id,
                        capability_name,
                        f"integration {desc.integration_id!r} is disabled",
                        error_category="integration_disabled",
                        outcome=OperationOutcome.REFUSED,
                    )

        # 4. Input validation against the capability's declared schema.
        validation_errors = self._validate_input(capability, input_data)
        if validation_errors:
            return self._build_refused(
                request_id,
                started_at,
                actor,
                project_id,
                agent_id,
                capability_name,
                "invalid input: " + "; ".join(validation_errors),
                error_category="invalid_input",
                outcome=OperationOutcome.REFUSED,
            )

        # 5. Handler invocation.
        handler = self._handlers.get(capability_name)
        if handler is None:
            return self._build_refused(
                request_id,
                started_at,
                actor,
                project_id,
                agent_id,
                capability_name,
                f"capability {capability_name!r} has no executable handler",
                error_category="no_handler",
                outcome=OperationOutcome.REFUSED,
            )

        execution_outcome = OperationOutcome.SUCCESS
        message = ""
        diagnostics: list[str] = []
        error_category = ""
        output: Any = None
        try:
            output = handler(input_data)
            message = f"capability {capability_name} executed successfully"
        except Exception as exc:  # capture handler failure as a structured result
            execution_outcome = OperationOutcome.FAILURE
            message = f"capability {capability_name} execution failed"
            diagnostics = [redact_exception(exc)]
            error_category = "handler_error"

        finished_at = datetime.now(UTC)

        # 6. Audit logging (append-only, secrets redacted).
        self._audit(
            request_id=request_id,
            actor=actor,
            project_id=project_id,
            agent_id=agent_id,
            capability=capability_name,
            auth_outcome="allowed",
            execution_outcome=execution_outcome.value,
            error_category=error_category,
            output=output,
        )

        # 7. Structured result.
        result_message = message or f"capability {capability_name} executed"
        if diagnostics:
            result_message += f" ({'; '.join(diagnostics)})"
        return OperationResult(
            operation_type=OperationType.CAPABILITY_EXECUTE,
            outcome=execution_outcome,
            phase_reached=OperationPhase.COMPLETE,
            message=result_message[:4096],
            diagnostics=tuple(diagnostics),
            started_at=started_at,
            finished_at=finished_at,
            user_action_required=False,
        )

    # -- internal helpers ---------------------------------------------------

    def _validate_context(self, project_id: str | None, agent_id: str | None) -> str | None:
        """Validate project/agent context and association.

        Returns an error message or None when the context is valid.
        """
        if project_id is not None:
            try:
                self._services.projects.get_project(project_id)
            except NotFoundError:
                return f"project {project_id!r} not found"
        if agent_id is not None:

            # -- External AI Agent Context Switching (mandatory addition) --
            # Default deny: if agent has no permitted businesses/projects, they have no access
            if current_business_id is not None:
                if not is_agent_permitted_for_business(agent_id, current_business_id):
                    return (
                        f"agent {agent_id!r} is not permitted for business "
                        f"{current_business_id!r} (default deny: no business access)"
                    )
            if current_project_id is not None:
                if not is_agent_permitted_for_project(agent_id, current_project_id):
                    return (
                        f"agent {agent_id!r} is not permitted for project "
                        f"{current_project_id!r} (default deny: no project access)"
                    )

            try:
                agent = self._services.agents.get_agent(agent_id)
            except NotFoundError:
                return f"agent {agent_id!r} not found"
            if project_id is not None and agent.get("project_id") != project_id:
                return f"agent {agent_id!r} does not belong to project {project_id!r}"
        return None

    def _find_capability(self, name: str) -> BuiltinCapability | None:
        """Look up a capability by name in the catalog."""
        for capability in self._catalog.all_builtins():
            if capability.name == name:
                return capability
        return None

    def _validate_input(
        self, capability: BuiltinCapability, input_data: dict[str, Any]
    ) -> list[str]:
        """Validate input against the capability's declared input_schema."""
        schema = capability.input_schema or {}
        errors: list[str] = []
        required = schema.get("required", [])
        if isinstance(required, list):
            for key in required:
                if key not in input_data:
                    errors.append(f"missing required field: {key}")
        properties = schema.get("properties", {})
        if isinstance(properties, dict):
            for key, spec in properties.items():
                if key in input_data:
                    expected = spec.get("type") if isinstance(spec, dict) else None
                    value = input_data[key]
                    if expected == "string" and not isinstance(value, str):
                        errors.append(f"field {key!r} must be a string")
                    elif expected == "integer" and (
                        not isinstance(value, int) or isinstance(value, bool)
                    ):
                        errors.append(f"field {key!r} must be an integer")
                    elif expected == "boolean" and not isinstance(value, bool):
                        errors.append(f"field {key!r} must be a boolean")
        return errors

    def _record_approval(self, request: AuthorizationRequest) -> None:
        """Record the authorization decision in the engine's approval store.

        ``authorize`` raises PermissionError for ASK/DENY; the record has
        already been appended by then, so we swallow the expected exception.
        """
        with contextlib.suppress(PermissionError):
            self._engine.authorize(request)

    def _audit(
        self,
        *,
        request_id: str,
        actor: str | None,
        project_id: str | None,
        agent_id: str | None,
        capability: str,
        auth_outcome: str,
        execution_outcome: str,
        error_category: str,
        output: Any,
    ) -> None:
        """Write an append-only audit record with redacted metadata."""
        metadata: dict[str, str] = {
            "request_id": request_id,
            "actor": actor or "unauthenticated",
            "project_id": project_id or "",
            "agent_id": agent_id or "",
            "capability": capability,
            "operation": "capability.execute",
            "authorization_outcome": auth_outcome,
            "execution_outcome": execution_outcome,
        }
        if error_category:
            metadata["error_category"] = error_category
        # Sanitize every value so no credentials leak into the audit log.
        sanitized = {k: _redact_value(v) for k, v in metadata.items()}
        self._services.audits.log(
            action="capability.execute",
            actor=_redact_value(actor or "unauthenticated"),
            target_type="capability",
            target_id=capability,
            metadata=sanitized,
        )

    def _build_refused(
        self,
        request_id: str,
        started_at: datetime,
        actor: str | None,
        project_id: str | None,
        agent_id: str | None,
        capability: str,
        message: str,
        *,
        error_category: str,
        outcome: OperationOutcome = OperationOutcome.REFUSED,
        user_action_required: bool = False,
    ) -> OperationResult:
        """Build a refused OperationResult and audit the attempt."""
        self._audit(
            request_id=request_id,
            actor=actor,
            project_id=project_id,
            agent_id=agent_id,
            capability=capability,
            auth_outcome="refused_before_auth",
            execution_outcome=outcome.value,
            error_category=error_category,
            output=None,
        )
        finished_at = datetime.now(UTC)
        return OperationResult(
            operation_type=OperationType.CAPABILITY_EXECUTE,
            outcome=outcome,
            phase_reached=OperationPhase.INSPECT,
            message=message[:4096],
            diagnostics=(message[:2048],),
            started_at=started_at,
            finished_at=finished_at,
            user_action_required=user_action_required,
        )


def _redact_value(value: Any) -> str:
    """Return a credential-safe string representation of a value."""
    text = "" if value is None else str(value)
    if contains_likely_secret(text):
        return "[REDACTED]"
    return redact_text(text)
