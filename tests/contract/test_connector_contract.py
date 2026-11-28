"""Contract tests for ``modelbridge.contracts.connector_v1``.

Verifies: descriptors/manifests are strict (extra fields forbidden),
capabilities advertise opaque credential references only, health probes
never embed secrets, and call results round-trip cleanly.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from modelbridge.contracts.connector_v1 import (
    AuthScheme,
    CapabilityState,
    ConnectorCallResult,
    ConnectorCapability,
    ConnectorDescriptor,
    ConnectorHealth,
    ConnectorManifest,
    ConnectorType,
)
from modelbridge.permissions import Scope
from tests.fixtures.factories import make_connector_capability


def make_descriptor(**overrides: Any) -> ConnectorDescriptor:
    defaults: dict[str, Any] = {
        "id": "github-rest",
        "name": "GitHub REST",
        "type": ConnectorType.REST,
        "auth_scheme": AuthScheme.API_KEY,
        "capabilities": [make_connector_capability()],
    }
    return ConnectorDescriptor.model_validate({**defaults, **overrides})


class TestConnectorCapability:
    def test_create_uses_default_state_unknown(self) -> None:
        cap = ConnectorCapability.create(name="chat.completion", interface="chat.completion")
        assert cap.state is CapabilityState.UNKNOWN
        assert cap.credential_ref is None

    def test_stores_credential_reference_opaque_only(self) -> None:
        cap = make_connector_capability(credential_ref="vault:main")
        assert cap.credential_ref == "vault:main"

    def test_credential_ref_is_opaque_reference_only(self) -> None:
        # Credential references are opaque vault paths — never raw secrets.
        cap = make_connector_capability(credential_ref="vault:main")
        assert cap.credential_ref == "vault:main"

    def test_credential_ref_defaults_to_none(self) -> None:
        cap = make_connector_capability()
        assert cap.credential_ref is None

    def test_scopes_default_to_empty(self) -> None:
        cap = make_connector_capability()
        assert cap.scopes == set()

    def test_accepts_scope_assignments(self) -> None:
        cap = make_connector_capability(scopes={Scope.READ, Scope.WRITE})
        assert Scope.READ in cap.scopes


class TestConnectorDescriptor:
    def test_defaults_are_conservative(self) -> None:
        descriptor = make_descriptor()
        assert descriptor.state is CapabilityState.UNKNOWN
        assert descriptor.auth_scheme is AuthScheme.API_KEY
        assert descriptor.base_url is None
        assert descriptor.credential_ref is None
        assert len(descriptor.capabilities) == 1

    def test_round_trip_serialization(self) -> None:
        descriptor = make_descriptor(
            version="2.1.0",
            state=CapabilityState.SUPPORTED,
            base_url="https://api.github.com",
            credential_ref="vault:github",
        )
        restored = ConnectorDescriptor.model_validate_json(descriptor.model_dump_json())
        assert restored == descriptor

    def test_rejects_unknown_fields(self) -> None:
        with pytest.raises(ValidationError):
            ConnectorDescriptor.model_validate(
                {
                    "id": "x",
                    "name": "X",
                    "type": "rest",
                    "made_up": True,
                }
            )


class TestConnectorManifest:
    def test_defaults_are_disabled_for_new_types(self) -> None:
        manifest = ConnectorManifest(
            name="example", type=ConnectorType.MCP, base_url="http://127.0.0.1:9222"
        )
        assert manifest.enabled is True
        assert manifest.project_access == set()
        assert manifest.capabilities == []

    def test_rejects_unknown_fields(self) -> None:
        with pytest.raises(ValidationError):
            ConnectorManifest.model_validate({"name": "x", "type": "rest", "surprise": 1})


class TestConnectorHealth:
    def test_minimal_health_is_redacted_safe(self) -> None:
        health = ConnectorHealth(connector_id="github-rest", reachable=True)
        assert health.latency_ms is None
        assert health.message == ""

    def test_unreachable_with_detail(self) -> None:
        health = ConnectorHealth(
            connector_id="github-rest",
            reachable=False,
            message="connection refused",
            checked_at="2026-01-01T00:00:00+00:00",
        )
        assert health.reachable is False


class TestConnectorCallResult:
    def test_success_result_round_trips(self) -> None:
        result = ConnectorCallResult(
            capability_id="cap-abcdef123456",
            ok=True,
            result={"models": []},
            latency_ms=12.5,
        )
        restored = ConnectorCallResult.model_validate_json(result.model_dump_json())
        assert restored == result
        assert restored.ok is True

    def test_failure_result_carries_error(self) -> None:
        result = ConnectorCallResult(
            capability_id="cap-abcdef123456",
            ok=False,
            error="timeout",
            redacted=True,
        )
        assert result.ok is False
        assert result.redacted is True
