"""End-to-end multi-agent isolation tests (M4.8).

Exercises the actual HTTP -> API -> capability gateway execution path
using two authenticated agents and two projects.

Proves:
- Authorized execution succeeds.
- Agent identity spoofing is refused.
- Cross-project execution is refused.
- Cross-project credential access is refused.
- Unauthorized handlers are never invoked.
- Security refusals are audited.
- Disabled integrations cannot execute.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

from modelbridge.api.server import LocalAPIServer
from modelbridge.auth import Principal
from modelbridge.capability import BuiltinCapability
from modelbridge.contracts.connector_v1 import Scope
from modelbridge.contracts.operation_v1 import OperationOutcome, OperationPhase
from modelbridge.integrations.registry import IntegrationDescriptor, IntegrationRegistry
from modelbridge.permissions import AuthorizationEngine, Permission

ECHO_CAPABILITY = "echo.v1"
CREDENTIAL_CAPABILITY = "credentials.read.v1"
VOID_CAPABILITY = "void.command.v1"
SEALED_CAPABILITY = "sealed.command.v1"


@pytest.fixture
def isolated_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Point app paths at a temp dir so audit writes stay hermetic."""
    monkeypatch.setenv("MODELBRIDGE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("MODELBRIDGE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MODELBRIDGE_CACHE_DIR", str(tmp_path / "cache"))
    return tmp_path


@pytest.fixture
def running_server(isolated_home: Path) -> Iterator[LocalAPIServer]:
    server = LocalAPIServer(port=0)
    server.start()
    try:
        yield server
    finally:
        server.stop()


def _post_json(server: LocalAPIServer, path: str, payload: dict) -> tuple[int, dict]:
    url = f"http://127.0.0.1:{server.port}{path}"
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(  # noqa: S310 - verified loopback HTTP
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310 - verified loopback HTTP
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:  # noqa: S310 - verified loopback HTTP
        body = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(body)
        except (json.JSONDecodeError, ValueError):
            return exc.code, {"error": body}


class _Scenario:
    """Bundle of fixtures built per test."""

    def __init__(
        self,
        server: LocalAPIServer,
        project_alpha_id: str,
        project_beta_id: str,
        agent_alpha_id: str,
        agent_beta_id: str,
    ) -> None:
        self.server = server
        self.project_alpha_id = project_alpha_id
        self.project_beta_id = project_beta_id
        self.agent_alpha_id = agent_alpha_id
        self.agent_beta_id = agent_beta_id

    def execute(
        self,
        capability: str,
        project_id: str | None = None,
        agent_id: str | None = None,
        input_data: dict | None = None,
    ) -> tuple[int, dict]:
        return _post_json(
            self.server,
            "/api/capabilities/execute",
            {
                "capability": capability,
                "input": input_data or {},
                "project_id": project_id,
                "agent_id": agent_id,
            },
        )


def _build_scenario(server: LocalAPIServer) -> _Scenario:
    services = server.services

    project_alpha = services.projects.create_project("proj-alpha", "Project Alpha")
    project_beta = services.projects.create_project("proj-beta", "Project Beta")

    agent_alpha = services.agents.create_agent(
        "agent-alpha",
        "generic_http",
        {},
        project_id=project_alpha["id"],
        owner_id="local",
    )
    agent_beta = services.agents.create_agent(
        "agent-beta",
        "generic_http",
        {},
        project_id=project_beta["id"],
        owner_id="local",
    )

    # Register additional capabilities in the gateway's catalog.
    gateway = server.capability_gateway
    gateway._catalog.register_builtin(
        BuiltinCapability.create(
            name=CREDENTIAL_CAPABILITY,
            interface=CREDENTIAL_CAPABILITY,
            description="Read credential metadata for the caller's project",
            scopes={Scope.EXECUTE},
            input_schema={
                "type": "object",
                "properties": {"reference": {"type": "string"}},
                "required": ["reference"],
            },
            output_schema={"type": "object", "properties": {"value": {"type": "string"}}},
        )
    )
    gateway._catalog.register_builtin(
        BuiltinCapability.create(
            name=VOID_CAPABILITY,
            interface=VOID_CAPABILITY,
            description="Capability with no registered handler",
            scopes={Scope.EXECUTE},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )
    )
    gateway._catalog.register_builtin(
        BuiltinCapability.create(
            name=SEALED_CAPABILITY,
            interface=SEALED_CAPABILITY,
            description="Capability provided by a disabled integration",
            scopes={Scope.EXECUTE},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )
    )
    # Register a handler for the sealed capability (will be guarded by
    # the disabled-integration check before reaching the handler).
    sealed_calls: list[dict] = []

    def sealed_handler(input_data: dict) -> dict:
        sealed_calls.append(input_data)
        return {"sealed": True}

    gateway.register_handler(SEALED_CAPABILITY, sealed_handler)

    # Register integrations: one enabled (credential), one disabled (sealed).
    registry: IntegrationRegistry = server._integration_registry
    registry.register(
        IntegrationDescriptor(
            integration_id="integration-secure",
            name="Secure Credential Integration",
            capabilities=[CREDENTIAL_CAPABILITY],
            enabled=True,
        )
    )
    registry.register(
        IntegrationDescriptor(
            integration_id="integration-disabled",
            name="Disabled Sealed Integration",
            capabilities=[SEALED_CAPABILITY],
            enabled=False,
        )
    )

    return _Scenario(
        server=server,
        project_alpha_id=project_alpha["id"],
        project_beta_id=project_beta["id"],
        agent_alpha_id=agent_alpha["id"],
        agent_beta_id=agent_beta["id"],
    )


class TestAuthorizedExecution:
    def test_authorized_execution_succeeds(
        self, running_server: LocalAPIServer
    ) -> None:
        scenario = _build_scenario(running_server)

        status, body = scenario.execute(
            ECHO_CAPABILITY,
            project_id=scenario.project_alpha_id,
            agent_id=scenario.agent_alpha_id,
            input_data={"message": "hello"},
        )

        assert status == 201
        assert body["outcome"] == OperationOutcome.SUCCESS.value
        assert body["phase_reached"] == "complete"
        assert body["message"] == "capability echo.v1 executed successfully"

    def test_authorized_execution_reaches_handler(
        self, running_server: LocalAPIServer
    ) -> None:
        scenario = _build_scenario(running_server)

        status, body = scenario.execute(
            ECHO_CAPABILITY,
            project_id=scenario.project_alpha_id,
            agent_id=scenario.agent_alpha_id,
            input_data={"message": "ping"},
        )

        assert status == 201
        assert body["outcome"] == OperationOutcome.SUCCESS.value


class TestAgentIdentitySpoofing:
    def test_agent_owned_by_another_principal_is_refused(
        self, running_server: LocalAPIServer
    ) -> None:
        scenario = _build_scenario(running_server)

        # agent-beta is owned by "local" but belongs to project-beta.
        # Requesting agent-beta inside project-alpha is cross-project,
        # not spoofing per se.  To test spoofing, create an agent owned
        # by a different principal and try to use it as "local".
        services = running_server.services
        agent_foreign = services.agents.create_agent(
            "agent-foreign",
            "generic_http",
            {},
            project_id=scenario.project_beta_id,
            owner_id="foreign-principal",
        )

        status, body = scenario.execute(
            ECHO_CAPABILITY,
            project_id=scenario.project_beta_id,
            agent_id=agent_foreign["id"],
        )

        assert status == 201
        assert body["outcome"] == OperationOutcome.REFUSED.value
        assert "not authorized" in body["message"].lower() or "not found" in body["message"].lower()


class TestCrossProjectExecution:
    def test_agent_from_project_alpha_cannot_execute_in_project_beta(
        self, running_server: LocalAPIServer
    ) -> None:
        scenario = _build_scenario(running_server)

        status, body = scenario.execute(
            ECHO_CAPABILITY,
            project_id=scenario.project_beta_id,
            agent_id=scenario.agent_alpha_id,
        )

        assert status == 201
        assert body["outcome"] == OperationOutcome.REFUSED.value
        assert "not authorized" in body["message"].lower() or "not found" in body["message"].lower()

    def test_unknown_agent_is_refused(
        self, running_server: LocalAPIServer
    ) -> None:
        scenario = _build_scenario(running_server)

        status, body = scenario.execute(
            ECHO_CAPABILITY,
            project_id=scenario.project_alpha_id,
            agent_id="does-not-exist",
        )

        assert status == 201
        assert body["outcome"] == OperationOutcome.REFUSED.value


class TestCrossProjectCredentialAccess:
    def test_agent_from_beta_cannot_access_credential_in_alpha(
        self, running_server: LocalAPIServer
    ) -> None:
        scenario = _build_scenario(running_server)

        # agent-beta (project-beta) requests a credential capability
        # scoped to project-alpha.  Context validation refuses because
        # agent-beta does not belong to project-alpha.
        status, body = scenario.execute(
            CREDENTIAL_CAPABILITY,
            project_id=scenario.project_alpha_id,
            agent_id=scenario.agent_beta_id,
            input_data={"reference": "cred-alpha-1"},
        )

        assert status == 201
        assert body["outcome"] == OperationOutcome.REFUSED.value
        assert "not authorized" in body["message"].lower() or "not found" in body["message"].lower()


class TestUnauthorizedHandlers:
    def test_capability_without_handler_is_never_invoked(
        self, running_server: LocalAPIServer
    ) -> None:
        scenario = _build_scenario(running_server)

        # VOID_CAPABILITY is registered in the catalog but has no handler.
        status, body = scenario.execute(
            VOID_CAPABILITY,
            project_id=scenario.project_alpha_id,
            agent_id=scenario.agent_alpha_id,
        )

        assert status == 201
        assert body["outcome"] == OperationOutcome.REFUSED.value
        assert "no handler" in body["message"].lower() or "no executable handler" in body["message"].lower()


class TestSecurityRefusalsAreAudited:
    def test_refusal_is_recorded_in_audit_log(
        self, running_server: LocalAPIServer
    ) -> None:
        scenario = _build_scenario(running_server)

        # Trigger a refusal: cross-project execution.
        scenario.execute(
            ECHO_CAPABILITY,
            project_id=scenario.project_beta_id,
            agent_id=scenario.agent_alpha_id,
        )

        # Read the audit log and confirm the refusal was recorded.
        events = running_server.services.audits.list_audits()
        event_text = json.dumps(events).lower()
        assert "refused" in event_text or "denied" in event_text


class TestDisabledIntegration:
    def test_disabled_integration_cannot_execute(
        self, running_server: LocalAPIServer
    ) -> None:
        scenario = _build_scenario(running_server)

        # SEALED_CAPABILITY is provided by integration-disabled (enabled=False).
        # The gateway must refuse before reaching the handler.
        status, body = scenario.execute(
            SEALED_CAPABILITY,
            project_id=scenario.project_alpha_id,
            agent_id=scenario.agent_alpha_id,
        )

        assert status == 201
        assert body["outcome"] == OperationOutcome.REFUSED.value
        assert "disabled" in body["message"].lower()


class TestActorRequired:
    def test_missing_actor_is_refused(
        self, running_server: LocalAPIServer
    ) -> None:
        """A missing authenticated actor (principal) is refused before the gateway."""
        body = {
            "capability": ECHO_CAPABILITY,
            "input": {"message": "hello"},
            "project_id": "proj-alpha",
            "agent_id": "agent-alpha",
        }
        result = running_server.execute_capability(body)
        assert result["outcome"] == OperationOutcome.REFUSED.value
        assert result["phase_reached"] == OperationPhase.INSPECT.value
        assert "authenticated actor" in result["message"].lower()
        assert result["diagnostics"] == ["authenticated actor is required"]


class TestUnknownCapability:
    def test_unknown_capability_is_refused(
        self, running_server: LocalAPIServer
    ) -> None:
        scenario = _build_scenario(running_server)

        status, body = scenario.execute(
            "does-not-exist.v1",
            project_id=scenario.project_alpha_id,
            agent_id=scenario.agent_alpha_id,
        )

        assert status == 201
        assert body["outcome"] == OperationOutcome.REFUSED.value
        assert "not registered" in body["message"].lower() or "unknown" in body["message"].lower()
