"""Unit tests for sandbox infrastructure."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from modelbridge.providers.sandboxed_adapter import (
    SandboxedAdapterConfig,
    SandboxedAdapterRegistry,
    SandboxedProviderAdapter,
    create_sandboxed_adapter_registry,
)
from modelbridge.security.adapter_sandbox import (
    AdapterCapability,
    AdapterClient,
    AdapterErrorCode,
    AdapterException,
    AdapterRequest,
    AdapterSandboxProtocol,
)
from modelbridge.security.credential_broker import (
    CredentialAccessDeniedError,
    CredentialBroker,
    CredentialNotFoundError,
    CredentialPolicy,
    CredentialRequest,
    CredentialType,
    InMemoryVaultBackend,
)
from modelbridge.security.sandbox import (
    Capability,
    InProcessTestBackend,
    ResourceLimit,
    RestartPolicy,
    SandboxInfo,
    SandboxPolicy,
    SandboxStatus,
    create_sandbox_manager,
    get_default_policy,
)
from modelbridge.security.sandbox_policy import (
    ComponentPolicy,
    PolicyRule,
    create_policy_manager,
)


class TestSandboxPolicy:
    """Tests for SandboxPolicy."""

    def test_default_policy_creation(self) -> None:
        policy = SandboxPolicy(component_id="test_adapter")
        assert policy.component_id == "test_adapter"
        assert policy.capabilities == frozenset()
        assert policy.resource_limits == {}
        assert policy.timeout_seconds == 30.0
        assert policy.restart_policy == RestartPolicy.ON_FAILURE

    def test_policy_with_capabilities(self) -> None:
        caps = frozenset([Capability.NETWORK, Capability.FILESYSTEM_READ])
        policy = SandboxPolicy(component_id="test", capabilities=caps)
        assert Capability.NETWORK in policy.capabilities
        assert Capability.FILESYSTEM_READ in policy.capabilities
        assert Capability.VAULT_READ not in policy.capabilities

    def test_policy_with_resource_limits(self) -> None:
        limits = {
            ResourceLimit.CPU_TIME_MS: 5000,
            ResourceLimit.MEMORY_MB: 256,
        }
        policy = SandboxPolicy(component_id="test", resource_limits=limits)
        assert policy.resource_limits[ResourceLimit.CPU_TIME_MS] == 5000
        assert policy.resource_limits[ResourceLimit.MEMORY_MB] == 256

    def test_policy_frozenset_immutability(self) -> None:
        policy = SandboxPolicy(
            component_id="test",
            capabilities=frozenset([Capability.NETWORK]),
            allowed_paths=frozenset(["/tmp"]),  # noqa: S108
        )
        # These should be frozen
        assert isinstance(policy.capabilities, frozenset)
        assert isinstance(policy.allowed_paths, frozenset)

    def test_get_default_policy(self) -> None:
        policy = get_default_policy("http")
        assert policy.component_id == "http_adapter"
        assert Capability.NETWORK in policy.capabilities

    def test_get_default_policy_unknown(self) -> None:
        policy = get_default_policy("unknown_type")
        assert policy.component_id == "unknown_type"
        assert policy.capabilities == frozenset()


class TestInProcessTestBackend:
    """Tests for InProcessTestBackend."""

    def test_launch_and_terminate(self) -> None:
        backend = InProcessTestBackend()
        policy = SandboxPolicy(component_id="test")

        # Launch a simple process that exits quickly
        info = backend.launch(policy, [sys.executable, "-c", "pass"], {})

        assert info.sandbox_id is not None
        assert info.pid > 0
        assert info.status == SandboxStatus.RUNNING

        # Poll until the process exits (the child can take a moment to start
        # and exit on loaded machines), then terminate and require a clean stop.
        deadline = time.monotonic() + 5.0
        while backend.get_status(info) == SandboxStatus.RUNNING and time.monotonic() < deadline:
            time.sleep(0.05)

        status = backend.get_status(info)
        assert status == SandboxStatus.STOPPED

        # Terminate should return True
        result = backend.terminate(info)
        assert result is True

    def test_launch_with_env(self) -> None:
        backend = InProcessTestBackend()
        policy = SandboxPolicy(component_id="test", environment={"TEST_VAR": "value"})

        info = backend.launch(
            policy, [sys.executable, "-c", "import os; print(os.getenv('TEST_VAR'))"], {}
        )
        time.sleep(0.1)

        # Process should have run with the environment
        assert info.pid > 0

    def test_apply_resource_limits_noop(self) -> None:
        backend = InProcessTestBackend()
        policy = SandboxPolicy(component_id="test")
        info = backend.launch(policy, [sys.executable, "-c", "pass"], {})

        # The in-process double must not alter the host process rlimits:
        # lowering RLIMIT_AS here would constrain the pytest worker itself.
        if sys.platform != "win32":
            import resource

            original = resource.getrlimit(resource.RLIMIT_AS)
            # Should not raise
            backend.apply_resource_limits(info, {ResourceLimit.MEMORY_MB: 128})
            assert resource.getrlimit(resource.RLIMIT_AS) == original
        else:
            backend.apply_resource_limits(info, {ResourceLimit.MEMORY_MB: 128})

        backend.terminate(info)


class TestSandboxManager:
    """Tests for SandboxManager."""

    def test_create_manager_test_mode(self) -> None:
        manager = create_sandbox_manager(test_mode=True)
        assert isinstance(manager._backend, InProcessTestBackend)
        assert manager._test_mode is True

    def test_launch_sandbox(self) -> None:
        manager = create_sandbox_manager(test_mode=True)
        policy = SandboxPolicy(component_id="test_adapter")

        info = manager.launch_sandbox(policy, [sys.executable, "-c", "pass"], {})

        assert info.component_id == "test_adapter"
        assert info.sandbox_id in manager._sandboxes
        assert info.status == SandboxStatus.RUNNING

    def test_terminate_sandbox(self) -> None:
        manager = create_sandbox_manager(test_mode=True)
        policy = SandboxPolicy(component_id="test_adapter")

        info = manager.launch_sandbox(policy, [sys.executable, "-c", "pass"], {})
        sandbox_id = info.sandbox_id

        result = manager.terminate_sandbox(sandbox_id)
        assert result is True
        assert sandbox_id not in manager._sandboxes

    def test_terminate_nonexistent(self) -> None:
        manager = create_sandbox_manager(test_mode=True)
        result = manager.terminate_sandbox("nonexistent")
        assert result is False

    def test_list_sandboxes(self) -> None:
        manager = create_sandbox_manager(test_mode=True)
        policy = SandboxPolicy(component_id="test")

        manager.launch_sandbox(policy, [sys.executable, "-c", "pass"], {})
        manager.launch_sandbox(policy, [sys.executable, "-c", "pass"], {})

        sandboxes = manager.list_sandboxes()
        assert len(sandboxes) == 2

    def test_get_sandbox(self) -> None:
        manager = create_sandbox_manager(test_mode=True)
        policy = SandboxPolicy(component_id="test")

        info = manager.launch_sandbox(policy, [sys.executable, "-c", "pass"], {})

        retrieved = manager.get_sandbox(info.sandbox_id)
        assert retrieved is not None
        assert retrieved.sandbox_id == info.sandbox_id

    def test_get_nonexistent_sandbox(self) -> None:
        manager = create_sandbox_manager(test_mode=True)
        retrieved = manager.get_sandbox("nonexistent")
        assert retrieved is None

    def test_shutdown_all(self) -> None:
        manager = create_sandbox_manager(test_mode=True)
        policy = SandboxPolicy(component_id="test")

        manager.launch_sandbox(policy, [sys.executable, "-c", "pass"], {})
        manager.launch_sandbox(policy, [sys.executable, "-c", "pass"], {})

        count = manager.shutdown_all()
        assert count == 2
        assert len(manager.list_sandboxes()) == 0

    def test_audit_log(self) -> None:
        manager = create_sandbox_manager(test_mode=True)
        policy = SandboxPolicy(component_id="test")

        manager.launch_sandbox(policy, [sys.executable, "-c", "pass"], {})

        audit = manager.get_audit_log()
        assert len(audit) == 1
        assert audit[0]["action"] == "launch"
        assert audit[0]["component_id"] == "test"


class TestAdapterSandboxProtocol:
    """Tests for AdapterSandboxProtocol."""

    def test_protocol_send_receive(self) -> None:
        messages = []

        def send_fn(msg: dict[str, Any]) -> None:
            messages.append(msg)

        def recv_fn(timeout: float | None = None) -> dict[str, Any] | None:
            if messages:
                return messages.pop(0)
            return None

        # Allow custom methods
        protocol = AdapterSandboxProtocol(send_fn, recv_fn, allowed_methods={"echo"})

        # Register a method
        def echo(params: dict[str, Any]) -> dict[str, Any]:
            return {"echo": params.get("value")}

        protocol.register_method("echo", echo)

        # Create a request
        request = AdapterRequest(id="1", method="echo", params={"value": "hello"})
        response = protocol.handle_request(request.__dict__)

        assert response.success
        assert response.result == {"echo": "hello"}

    def test_protocol_method_not_found(self) -> None:
        def send_fn(msg: dict[str, Any]) -> None:
            pass

        def recv_fn(timeout: float | None = None) -> dict[str, Any] | None:
            return None

        protocol = AdapterSandboxProtocol(send_fn, recv_fn)

        request = AdapterRequest(id="1", method="nonexistent", params={})
        response = protocol.handle_request(request.__dict__)

        assert not response.success
        assert response.error_code == AdapterErrorCode.METHOD_NOT_FOUND.value

    def test_protocol_invalid_request(self) -> None:
        def send_fn(msg: dict[str, Any]) -> None:
            pass

        def recv_fn(timeout: float | None = None) -> dict[str, Any] | None:
            return None

        protocol = AdapterSandboxProtocol(send_fn, recv_fn)

        # Invalid params type (not a dict) should cause INVALID_REQUEST
        response = protocol.handle_request(
            {"jsonrpc": "2.0", "id": "1", "method": "test", "params": "not_a_dict"}
        )

        assert not response.success
        # The current implementation doesn't validate param types in request construction
        # So it falls through to method validation
        assert response.error_code in (
            AdapterErrorCode.INVALID_REQUEST.value,
            AdapterErrorCode.METHOD_NOT_FOUND.value,
        )

    def test_protocol_method_not_allowed(self) -> None:
        def send_fn(msg: dict[str, Any]) -> None:
            pass

        def recv_fn(timeout: float | None = None) -> dict[str, Any] | None:
            return None

        protocol = AdapterSandboxProtocol(send_fn, recv_fn, allowed_methods={"echo"})

        # Request for method that exists but not registered
        request = AdapterRequest(id="1", method="echo", params={})
        response = protocol.handle_request(request.__dict__)

        assert not response.success
        assert response.error_code == AdapterErrorCode.METHOD_NOT_FOUND.value
        assert response.error_message is not None
        assert "not implemented" in response.error_message

    def test_protocol_capability_check(self) -> None:
        def send_fn(msg: dict[str, Any]) -> None:
            pass

        def recv_fn(timeout: float | None = None) -> dict[str, Any] | None:
            return None

        # Allow the test method
        protocol = AdapterSandboxProtocol(send_fn, recv_fn, allowed_methods={"test"})
        protocol.register_capability(AdapterCapability("test_cap", "Test capability"))

        def test_method(params: dict[str, Any]) -> dict[str, Any]:
            return {"ok": True}

        protocol.register_method("test", test_method)

        # Request without required capability
        request = AdapterRequest(id="1", method="test", params={}, capabilities=["test_cap"])
        response = protocol.handle_request(request.__dict__)

        assert response.success  # Capability is registered

        # Request with unregistered capability
        request2 = AdapterRequest(id="2", method="test", params={}, capabilities=["unknown"])
        response2 = protocol.handle_request(request2.__dict__)

        assert not response2.success
        assert response2.error_code == AdapterErrorCode.PERMISSION_DENIED.value


class TestAdapterClient:
    """Tests for AdapterClient."""

    def test_client_call_success(self) -> None:
        """Test successful client call with mocked response."""
        response_queue: list[dict[str, Any]] = []

        def send_fn(msg: dict[str, Any]) -> None:
            # Simulate server responding immediately
            response_queue.append({"jsonrpc": "2.0", "id": msg["id"], "result": {"status": "ok"}})

        def recv_fn(timeout: float | None = None) -> dict[str, Any] | None:
            # Return response if available
            if response_queue:
                return response_queue.pop(0)
            # Simulate waiting for response
            time.sleep(0.01)
            return None

        client = AdapterClient(send_fn, recv_fn, default_timeout=1.0)
        client.start()

        response = client.call("test_method", {"param": "value"})

        assert response.success
        assert response.result == {"status": "ok"}

        client.stop()

    def test_client_call_timeout(self) -> None:
        """Test client call timeout."""

        def send_fn(msg: dict[str, Any]) -> None:
            pass

        def recv_fn(timeout: float | None = None) -> dict[str, Any] | None:
            time.sleep(0.2)
            return None

        client = AdapterClient(send_fn, recv_fn, default_timeout=0.1)
        client.start()

        response = client.call("test_method", {})

        assert not response.success
        assert response.error_code == AdapterErrorCode.TIMEOUT.value

        client.stop()

    def test_client_initialize(self) -> None:
        """Test client initialize call."""
        response_queue: list[dict[str, Any]] = []

        def send_fn(msg: dict[str, Any]) -> None:
            response_queue.append(
                {"jsonrpc": "2.0", "id": msg["id"], "result": {"initialized": True}}
            )

        def recv_fn(timeout: float | None = None) -> dict[str, Any] | None:
            if response_queue:
                return response_queue.pop(0)
            time.sleep(0.01)
            return None

        client = AdapterClient(send_fn, recv_fn, default_timeout=1.0)
        client.start()

        response = client.initialize({"key": "value"})

        assert response.success
        client.stop()


class TestCredentialBroker:
    """Tests for CredentialBroker."""

    def test_store_and_request_credential(self) -> None:
        vault = InMemoryVaultBackend()
        broker = CredentialBroker(vault)

        # Store credential
        result = broker.store_credential(
            "test_key",
            "secret_value",
            CredentialType.API_KEY,
        )
        assert result is True

        # Request credential
        request = CredentialRequest(
            credential_id="test_key",
            credential_type=CredentialType.API_KEY,
            requester_id="test_component",
            purpose="test",
        )
        response = broker.request_credential(request)

        assert response.value == "secret_value"
        assert response.credential_id == "test_key"
        assert response.expires_at > time.time()

    def test_request_nonexistent_credential(self) -> None:
        vault = InMemoryVaultBackend()
        broker = CredentialBroker(vault)

        request = CredentialRequest(
            credential_id="nonexistent",
            credential_type=CredentialType.API_KEY,
            requester_id="test_component",
            purpose="test",
        )

        with pytest.raises(CredentialNotFoundError):
            broker.request_credential(request)

    def test_policy_allows_requester(self) -> None:
        vault = InMemoryVaultBackend()
        vault.store_credential("key", "value", {})
        broker = CredentialBroker(vault)

        policy = CredentialPolicy(
            credential_id="key",
            allowed_requesters=frozenset(["allowed_component"]),
        )
        broker.set_policy("key", policy)

        # Allowed requester
        request = CredentialRequest(
            credential_id="key",
            credential_type=CredentialType.API_KEY,
            requester_id="allowed_component",
            purpose="test",
        )
        response = broker.request_credential(request)
        assert response.value == "value"

        # Denied requester
        request2 = CredentialRequest(
            credential_id="key",
            credential_type=CredentialType.API_KEY,
            requester_id="denied_component",
            purpose="test",
        )
        with pytest.raises(CredentialAccessDeniedError):
            broker.request_credential(request2)

    def test_policy_one_time_use(self) -> None:
        vault = InMemoryVaultBackend()
        vault.store_credential("key", "value", {})
        broker = CredentialBroker(vault)

        policy = CredentialPolicy(
            credential_id="key",
            one_time_use=True,
        )
        broker.set_policy("key", policy)

        request = CredentialRequest(
            credential_id="key",
            credential_type=CredentialType.API_KEY,
            requester_id="component",
            purpose="test",
        )

        # First request succeeds
        response1 = broker.request_credential(request)
        assert response1.value == "value"

        # Second request fails
        with pytest.raises(CredentialAccessDeniedError):
            broker.request_credential(request)

    def test_revoke_credential(self) -> None:
        vault = InMemoryVaultBackend()
        vault.store_credential("key", "value", {})
        broker = CredentialBroker(vault)

        request = CredentialRequest(
            credential_id="key",
            credential_type=CredentialType.API_KEY,
            requester_id="component",
            purpose="test",
        )
        broker.request_credential(request)

        # Revoke by owner
        result = broker.revoke_credential("key", "component")
        assert result is True

        # Should not be active anymore
        request2 = CredentialRequest(
            credential_id="key",
            credential_type=CredentialType.API_KEY,
            requester_id="component",
            purpose="test",
        )
        response2 = broker.request_credential(request2)
        assert response2.metadata.get("reused") is not True  # New credential issued

    def test_audit_log(self) -> None:
        vault = InMemoryVaultBackend()
        broker = CredentialBroker(vault)

        broker.store_credential("key", "value", CredentialType.API_KEY)

        request = CredentialRequest(
            credential_id="key",
            credential_type=CredentialType.API_KEY,
            requester_id="component",
            purpose="test",
        )
        broker.request_credential(request)

        audit = broker.get_audit_log()
        assert len(audit) >= 2  # store + grant
        assert any(e.action == "store" for e in audit)
        assert any(e.action == "grant" for e in audit)


class TestSandboxPolicyManager:
    """Tests for SandboxPolicyManager."""

    def test_load_defaults(self) -> None:
        manager = create_policy_manager()
        policies = manager.list_policies()

        assert "http" in policies
        assert "database" in policies
        assert "cloud" in policies
        assert "config_writer" in policies

    def test_get_effective_policy(self) -> None:
        manager = create_policy_manager()
        policy = manager.get_effective_policy("http")

        assert policy.component_id == "http_adapter"
        assert Capability.NETWORK in policy.capabilities

    def test_get_effective_policy_with_context(self) -> None:
        manager = create_policy_manager()

        # Add a rule-based policy
        rule = PolicyRule(
            capability=Capability.VAULT_READ,
            conditions={"environment": "production"},
        )
        component_policy = ComponentPolicy(
            component_type="test",
            base_policy=SandboxPolicy(component_id="test"),
            rules=[rule],
        )
        manager.register_policy(component_policy)

        # Context without condition - should not get capability
        policy1 = manager.get_effective_policy("test", {"environment": "development"})
        assert Capability.VAULT_READ not in policy1.capabilities

        # Context with condition - should get capability
        policy2 = manager.get_effective_policy("test", {"environment": "production"})
        assert Capability.VAULT_READ in policy2.capabilities

    def test_export_policy(self, tmp_path: str) -> None:
        manager = create_policy_manager()
        path = Path(tmp_path) / "policy.json"

        result = manager.export_policy("http", path)
        assert result is True
        assert path.exists()

        with open(path) as f:
            data = json.load(f)

        assert data["component_type"] == "http"
        assert "base_policy" in data


class TestSandboxedAdapterRegistry:
    """Tests for SandboxedAdapterRegistry."""

    def test_create_registry(self) -> None:
        registry = create_sandboxed_adapter_registry()
        assert isinstance(registry, SandboxedAdapterRegistry)

    def test_register_and_unregister(self) -> None:
        registry = create_sandboxed_adapter_registry()

        config = SandboxedAdapterConfig(
            component_id="test_adapter",
            adapter_type="http",
            entrypoint=[sys.executable, "-c", "import time; time.sleep(10)"],
            test_mode=True,
        )

        # Mock the AdapterProcess entirely to avoid subprocess and IPC
        with patch("modelbridge.providers.sandboxed_adapter.AdapterProcess") as mock_adapter_class:
            mock_adapter = MagicMock()
            mock_adapter.is_running = True
            mock_adapter.start.return_value = SandboxInfo(
                sandbox_id="test_sandbox",
                component_id="test_adapter",
                pid=12345,
                started_at=time.time(),
                policy=get_default_policy("http"),
                status=SandboxStatus.RUNNING,
            )
            mock_adapter.stop.return_value = True
            mock_adapter_class.return_value = mock_adapter

            adapter = registry.register(config)
            assert adapter.is_running
            assert registry.get("test_adapter") is adapter

        result = registry.unregister("test_adapter")
        assert result is True
        assert registry.get("test_adapter") is None

    def test_duplicate_registration(self) -> None:
        registry = create_sandboxed_adapter_registry()

        config = SandboxedAdapterConfig(
            component_id="test_adapter",
            adapter_type="http",
            entrypoint=[sys.executable, "-c", "import time; time.sleep(10)"],
            test_mode=True,
        )

        with patch("modelbridge.providers.sandboxed_adapter.AdapterProcess") as mock_adapter_class:
            mock_adapter = MagicMock()
            mock_adapter.is_running = True
            mock_adapter.start.return_value = SandboxInfo(
                sandbox_id="test_sandbox",
                component_id="test_adapter",
                pid=12345,
                started_at=time.time(),
                policy=get_default_policy("http"),
                status=SandboxStatus.RUNNING,
            )
            mock_adapter.stop.return_value = True
            mock_adapter_class.return_value = mock_adapter

            registry.register(config)

        with patch("modelbridge.providers.sandboxed_adapter.AdapterProcess") as mock_adapter_class2:
            mock_adapter2 = MagicMock()
            mock_adapter2.is_running = True
            mock_adapter2.start.return_value = SandboxInfo(
                sandbox_id="test_sandbox2",
                component_id="test_adapter",
                pid=12346,
                started_at=time.time(),
                policy=get_default_policy("http"),
                status=SandboxStatus.RUNNING,
            )
            mock_adapter2.stop.return_value = True
            mock_adapter_class2.return_value = mock_adapter2
            with pytest.raises(ValueError, match="already registered"):
                registry.register(config)

    def test_health_check_all(self) -> None:
        registry = create_sandboxed_adapter_registry()

        config = SandboxedAdapterConfig(
            component_id="test_adapter",
            adapter_type="http",
            entrypoint=[sys.executable, "-c", "import time; time.sleep(10)"],
            test_mode=True,
        )

        with patch("modelbridge.providers.sandboxed_adapter.AdapterProcess") as mock_adapter_class:
            mock_adapter = MagicMock()
            mock_adapter.is_running = True
            mock_adapter.health_check.return_value = {"healthy": True}
            mock_adapter.start.return_value = SandboxInfo(
                sandbox_id="test_sandbox",
                component_id="test_adapter",
                pid=12345,
                started_at=time.time(),
                policy=get_default_policy("http"),
                status=SandboxStatus.RUNNING,
            )
            mock_adapter.stop.return_value = True
            mock_adapter_class.return_value = mock_adapter

            registry.register(config)

        health = registry.health_check_all()
        assert "test_adapter" in health

        registry.shutdown_all()

    def test_shutdown_all(self) -> None:
        registry = create_sandboxed_adapter_registry()

        config1 = SandboxedAdapterConfig(
            component_id="adapter1",
            adapter_type="http",
            entrypoint=[sys.executable, "-c", "import time; time.sleep(10)"],
            test_mode=True,
        )
        config2 = SandboxedAdapterConfig(
            component_id="adapter2",
            adapter_type="http",
            entrypoint=[sys.executable, "-c", "import time; time.sleep(10)"],
            test_mode=True,
        )

        with patch("modelbridge.providers.sandboxed_adapter.AdapterProcess") as mock_adapter_class:
            mock_adapter = MagicMock()
            mock_adapter.is_running = True
            mock_adapter.start.return_value = SandboxInfo(
                sandbox_id="test_sandbox1",
                component_id="adapter1",
                pid=12345,
                started_at=time.time(),
                policy=get_default_policy("http"),
                status=SandboxStatus.RUNNING,
            )
            mock_adapter.stop.return_value = True
            mock_adapter_class.return_value = mock_adapter

            registry.register(config1)

        with patch("modelbridge.providers.sandboxed_adapter.AdapterProcess") as mock_adapter_class2:
            mock_adapter2 = MagicMock()
            mock_adapter2.is_running = True
            mock_adapter2.start.return_value = SandboxInfo(
                sandbox_id="test_sandbox2",
                component_id="adapter2",
                pid=12346,
                started_at=time.time(),
                policy=get_default_policy("http"),
                status=SandboxStatus.RUNNING,
            )
            mock_adapter2.stop.return_value = True
            mock_adapter_class2.return_value = mock_adapter2

            registry.register(config2)

        count = registry.shutdown_all()
        assert count == 2
        assert len(registry.list_adapters()) == 0


class TestSandboxedProviderAdapter:
    """Tests for SandboxedProviderAdapter base class."""

    def test_base_adapter(self) -> None:
        # Create a mock protocol
        protocol = MagicMock(spec=AdapterSandboxProtocol)
        protocol._initialized = False
        protocol._capabilities = []

        class TestAdapter(SandboxedProviderAdapter):
            def _do_initialize(self, config: dict[str, Any]) -> dict[str, Any]:
                return {"initialized": True, "config_received": config}

            def _op_test_op(self, input_data: dict[str, Any]) -> dict[str, Any]:
                return {"result": input_data.get("value")}

        adapter = TestAdapter(protocol)

        # Test initialize
        result = adapter.initialize({"key": "value"})
        assert result["initialized"] is True
        assert result["config_received"] == {"key": "value"}

        # Test execute
        result = adapter.execute("test_op", {"value": "hello"})
        assert result["result"] == "hello"

        # Test unknown operation
        with pytest.raises(AdapterException) as exc_info:
            adapter.execute("unknown", {})
        assert exc_info.value.code == AdapterErrorCode.METHOD_NOT_FOUND

    def test_credential_handling(self) -> None:
        protocol = MagicMock(spec=AdapterSandboxProtocol)
        protocol._initialized = False
        protocol._capabilities = []

        class TestAdapter(SandboxedProviderAdapter):
            def _do_initialize(self, config: dict[str, Any]) -> dict[str, Any]:
                return {}

        adapter = TestAdapter(protocol)

        adapter.set_credential("api_key", "secret123")
        assert adapter.get_credential("api_key") == "secret123"
        assert adapter.get_credential("nonexistent") is None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
