"""Unit tests for the client integration registry (Phase 17)."""

from __future__ import annotations

import pytest

from modelbridge.integration import (
    ClientIntegration,
    IntegrationRegistry,
    IntegrationStatus,
    create_integration_registry,
    get_compatibility_matrix,
)


def _make_integration(
    client_id: str = "test-client",
    status: IntegrationStatus = IntegrationStatus.PENDING,
) -> ClientIntegration:
    return ClientIntegration(
        client_id=client_id,
        client_name=f"Test {client_id}",
        status=status,
        base_url="http://127.0.0.1:8765/v1",
        auth_required=False,
        documented_surface=True,
        verification_notes="unit test stub",
        limitations=["test limitation"],
    )


class TestRegistry:
    def test_register_and_get(self) -> None:
        registry = IntegrationRegistry()
        integration = _make_integration()
        registry.register(integration)
        found = registry.get("test-client")
        assert found is integration

    def test_get_unknown_returns_none(self) -> None:
        registry = IntegrationRegistry()
        assert registry.get("does-not-exist") is None

    def test_all_and_overwrite(self) -> None:
        registry = IntegrationRegistry()
        first = _make_integration("dup")
        second = _make_integration("dup", IntegrationStatus.VERIFIED)
        registry.register(first)
        assert len(registry.all()) == 1
        registry.register(second)
        assert len(registry.all()) == 1
        assert registry.get("dup") is second

    def test_to_dict_round_trip(self) -> None:
        registry = IntegrationRegistry()
        registry.register(_make_integration("round"))
        data = registry.to_dict()
        assert "round" in data
        entry = data["round"]
        assert entry["client_name"].startswith("Test")
        assert entry["status"] == "pending"
        assert entry["base_url"] == "http://127.0.0.1:8765/v1"
        assert entry["documented_surface"] is True
        assert entry["limitations"] == ["test limitation"]


class TestBuiltinRegistry:
    def test_builtin_clients_exist(self) -> None:
        registry = create_integration_registry()
        ids = {item.client_id for item in registry.all()}
        assert {"opencode", "cursor", "generic-openai-compatible"}.issubset(ids)

    def test_verified_integrations_use_documented_surface_only(self) -> None:
        registry = create_integration_registry()
        for item in registry.all():
            if item.status is IntegrationStatus.VERIFIED:
                assert item.documented_surface is True, item.client_id

    def test_cursor_is_pending_not_claimed(self) -> None:
        """Honesty rule: pending stays pending until verified for real."""
        registry = create_integration_registry()
        cursor = registry.get("cursor")
        assert cursor is not None
        assert cursor.status is IntegrationStatus.PENDING

    def test_generic_client_carries_local_api_base_url(self) -> None:
        registry = create_integration_registry()
        generic = registry.get("generic-openai-compatible")
        assert generic is not None
        assert generic.base_url == "http://127.0.0.1:8765/v1"


class TestCompatibilityMatrix:
    def test_matrix_shape_and_counts(self) -> None:
        matrix = get_compatibility_matrix()
        assert "generated_at" in matrix
        integrations = matrix["integrations"]
        summary = matrix["summary"]
        assert summary["total"] == len(integrations)
        verified = sum(1 for i in integrations.values() if i["status"] == "verified")
        pending = sum(1 for i in integrations.values() if i["status"] == "pending")
        unsupported = sum(1 for i in integrations.values() if i["status"] == "unsupported")
        assert summary["verified"] == verified
        assert summary["pending"] == pending
        assert summary["unsupported"] == unsupported

    def test_matrix_entries_are_serialized(self) -> None:
        matrix = get_compatibility_matrix()
        for client_id, entry in matrix["integrations"].items():
            assert client_id == entry["client_id"]
            assert set(entry) >= {
                "client_id",
                "client_name",
                "status",
                "auth_required",
                "documented_surface",
            }


class TestStatusEnum:
    def test_expected_statuses(self) -> None:
        values = {status.value for status in IntegrationStatus}
        assert values == {"verified", "pending", "unsupported", "unknown"}


@pytest.mark.parametrize("status", list(IntegrationStatus))
def test_serialization_covers_every_status(status: IntegrationStatus) -> None:
    integration = _make_integration(status=status)
    data = integration.to_dict()
    assert data["status"] == status.value
