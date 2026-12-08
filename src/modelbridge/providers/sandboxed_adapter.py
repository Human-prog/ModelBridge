"""Sandboxed provider adapter - wraps provider adapters in sandboxed processes."""

from __future__ import annotations

import abc
import logging
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from modelbridge.security.adapter_sandbox import (
    AdapterClient,
    AdapterErrorCode,
    AdapterException,
    AdapterSandboxProtocol,
    SandboxedAdapterBase,
    create_stdio_transport,
)
from modelbridge.security.credential_broker import CredentialBrokerClient, CredentialType
from modelbridge.security.sandbox import (
    SandboxInfo,
    SandboxManager,
    SandboxPolicy,
    create_sandbox_manager,
    get_default_policy,
)
from modelbridge.security.sandbox_policy import SandboxPolicyManager

logger = logging.getLogger(__name__)


@dataclass
class SandboxedAdapterConfig:
    """Configuration for a sandboxed adapter."""

    component_id: str
    adapter_type: str
    entrypoint: list[str]  # Command to run the adapter
    config: dict[str, Any] = field(default_factory=dict)  # Adapter configuration
    policy: SandboxPolicy | None = None
    working_directory: str | None = None
    environment: dict[str, str] = field(default_factory=dict)
    credentials: dict[str, CredentialType] = field(default_factory=dict)  # credential_id -> type
    broker_send: Any = None  # IPC send function for credential broker
    broker_recv: Any = None  # IPC recv function for credential broker
    test_mode: bool = False


class AdapterProcess:
    """Manages a sandboxed adapter process lifecycle."""

    def __init__(self, config: SandboxedAdapterConfig) -> None:
        self._config = config
        self._manager: SandboxManager | None = None
        self._sandbox_info: SandboxInfo | None = None
        self._client: AdapterClient | None = None
        self._credential_client: CredentialBrokerClient | None = None
        self._process: subprocess.Popen[bytes] | None = None
        self._lock = threading.RLock()
        self._running = False
        self._stdout_thread: threading.Thread | None = None
        self._stderr_thread: threading.Thread | None = None

    @property
    def config(self) -> SandboxedAdapterConfig:
        return self._config

    @property
    def sandbox_id(self) -> str | None:
        return self._sandbox_info.sandbox_id if self._sandbox_info else None

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self) -> SandboxInfo:
        """Start the sandboxed adapter process."""
        with self._lock:
            if self._running:
                raise RuntimeError("Adapter already running")

            # Create sandbox manager
            self._manager = create_sandbox_manager(test_mode=self._config.test_mode)

            # Get or create policy
            policy = self._config.policy or get_default_policy(self._config.adapter_type)
            # Override component_id
            policy = SandboxPolicy(
                component_id=self._config.component_id,
                capabilities=policy.capabilities,
                resource_limits=policy.resource_limits,
                allowed_paths=policy.allowed_paths,
                allowed_network=policy.allowed_network,
                environment={**policy.environment, **self._config.environment},
                working_directory=self._config.working_directory or policy.working_directory,
                timeout_seconds=policy.timeout_seconds,
                restart_policy=policy.restart_policy,
            )

            # Prepare environment
            env = {**os.environ, **policy.environment, **self._config.environment}

            # Launch sandbox
            self._sandbox_info = self._manager.launch_sandbox(
                policy=policy,
                entrypoint=self._config.entrypoint,
                env=env,
            )

            # Set up IPC transport based on backend
            if self._config.test_mode:
                # For test mode, use stdio
                # We need to track the process - let's use a different approach
                self._process = subprocess.Popen(  # noqa: S603
                    self._config.entrypoint,
                    env=env,
                    cwd=policy.working_directory or os.getcwd(),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    stdin=subprocess.PIPE,
                )
                send_fn, recv_fn = create_stdio_transport(self._process)
            else:
                # For production, use named pipe (Windows only)
                if sys.platform == "win32" and self._sandbox_info.pipe_name:
                    from .sandbox import NamedPipeIPC

                    ipc = NamedPipeIPC(self._sandbox_info.pipe_name, policy.timeout_seconds)
                    ipc.connect(as_server=True)
                    send_fn = ipc.send
                    recv_fn = ipc.receive
                else:
                    raise RuntimeError("No IPC channel available")

            # Create adapter client
            self._client = AdapterClient(send_fn, recv_fn, default_timeout=policy.timeout_seconds)
            self._client.start()

            # Create credential broker client if configured
            if self._config.broker_send and self._config.broker_recv:
                self._credential_client = CredentialBrokerClient(
                    self._config.broker_send,
                    self._config.broker_recv,
                    self._config.component_id,
                )

            # Initialize adapter
            init_response = self._client.initialize(self._config.config)
            if not init_response.success:
                self.stop()
                raise RuntimeError(f"Adapter initialization failed: {init_response.error_message}")

            # Request credentials if needed
            if self._credential_client and self._config.credentials:
                for cred_id, cred_type in self._config.credentials.items():
                    try:
                        self._credential_client.request(
                            credential_id=cred_id,
                            credential_type=cred_type,
                            purpose=f"adapter_{self._config.component_id}",
                        )
                        # Store credential for use in operations
                        logger.info(
                            "Credential %s acquired for %s", cred_id, self._config.component_id
                        )
                    except Exception as e:
                        logger.warning("Failed to acquire credential %s: %s", cred_id, e)

            self._running = True
            return self._sandbox_info

    def stop(self, force: bool = False) -> bool:
        """Stop the sandboxed adapter process."""
        with self._lock:
            if not self._running and not self._sandbox_info:
                return True

            success = True

            # Shutdown adapter gracefully
            if self._client and not force:
                try:
                    self._client.shutdown()
                except Exception as e:
                    logger.warning("Graceful shutdown failed: %s", e)

            # Stop client
            if self._client:
                self._client.stop()
                self._client = None

            # Stop credential client
            if self._credential_client:
                self._credential_client = None

            # Terminate sandbox
            if self._manager and self._sandbox_info:
                success = self._manager.terminate_sandbox(self._sandbox_info.sandbox_id, force)
                self._sandbox_info = None

            # Terminate process if test mode
            if self._process:
                if force:
                    self._process.kill()
                else:
                    self._process.terminate()
                try:
                    self._process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._process.kill()
                    self._process.wait()
                self._process = None

            if self._manager:
                self._manager.shutdown_all(force)
                self._manager = None

            self._running = False
            return success

    def execute(self, operation: str, input_data: dict[str, Any]) -> dict[str, Any]:
        """Execute an operation on the sandboxed adapter."""
        if not self._client:
            raise RuntimeError("Adapter not started")

        response = self._client.execute(operation, input_data)
        if not response.success:
            raise AdapterException(
                AdapterErrorCode(response.error_code or AdapterErrorCode.INTERNAL_ERROR.value),
                response.error_message or "Unknown error",
                response.result,
            )
        return cast(dict[str, Any], response.result)

    def health_check(self) -> dict[str, Any]:
        """Check adapter health."""
        if not self._client:
            return {"healthy": False, "reason": "Not started"}

        response = self._client.health_check()
        if not response.success:
            return {"healthy": False, "error": response.error_message}
        return cast(dict[str, Any], response.result)

    def get_capabilities(self) -> list[dict[str, Any]]:
        """Get adapter capabilities."""
        if not self._client:
            return []

        response = self._client.get_capabilities()
        if not response.success:
            return []
        return cast(list[dict[str, Any]], response.result or [])

    def validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        """Validate adapter configuration."""
        if not self._client:
            return {"valid": False, "reason": "Not started"}

        response = self._client.validate_config(config)
        if not response.success:
            return {"valid": False, "error": response.error_message}
        return cast(dict[str, Any], response.result)


class SandboxedAdapterRegistry:
    """Registry for managing multiple sandboxed adapters."""

    def __init__(self, policy_manager: SandboxPolicyManager | None = None) -> None:
        self._policy_manager = policy_manager or SandboxPolicyManager()
        self._adapters: dict[str, AdapterProcess] = {}
        self._lock = threading.RLock()

    def register(self, config: SandboxedAdapterConfig) -> AdapterProcess:
        """Register and start a sandboxed adapter."""
        with self._lock:
            if config.component_id in self._adapters:
                raise ValueError(f"Adapter {config.component_id} already registered")

            # Apply policy from manager if not specified
            if config.policy is None:
                effective_policy = self._policy_manager.get_effective_policy(config.adapter_type)
                config = SandboxedAdapterConfig(
                    component_id=config.component_id,
                    adapter_type=config.adapter_type,
                    entrypoint=config.entrypoint,
                    policy=effective_policy,
                    working_directory=config.working_directory,
                    environment=config.environment,
                    credentials=config.credentials,
                    broker_send=config.broker_send,
                    broker_recv=config.broker_recv,
                    test_mode=config.test_mode,
                )

            adapter = AdapterProcess(config)
            adapter.start()
            self._adapters[config.component_id] = adapter
            return adapter

    def unregister(self, component_id: str, force: bool = False) -> bool:
        """Unregister and stop a sandboxed adapter."""
        with self._lock:
            adapter = self._adapters.get(component_id)
            if not adapter:
                return False

            success = adapter.stop(force)
            if success:
                self._adapters.pop(component_id, None)
            return success

    def get(self, component_id: str) -> AdapterProcess | None:
        """Get an adapter by component ID."""
        with self._lock:
            return self._adapters.get(component_id)

    def execute(
        self, component_id: str, operation: str, input_data: dict[str, Any]
    ) -> dict[str, Any]:
        """Execute an operation on a registered adapter."""
        adapter = self.get(component_id)
        if not adapter:
            raise ValueError(f"Adapter {component_id} not found")
        return adapter.execute(operation, input_data)

    def health_check_all(self) -> dict[str, dict[str, Any]]:
        """Check health of all adapters."""
        with self._lock:
            return {cid: adapter.health_check() for cid, adapter in self._adapters.items()}

    def shutdown_all(self, force: bool = False) -> int:
        """Shutdown all adapters. Returns count stopped."""
        with self._lock:
            count = 0
            for cid in list(self._adapters.keys()):
                if self.unregister(cid, force):
                    count += 1
            return count

    def list_adapters(self) -> list[str]:
        """List all registered adapter IDs."""
        with self._lock:
            return list(self._adapters.keys())


# Base class for implementing sandboxed adapters (runs inside sandbox)
class SandboxedProviderAdapter(SandboxedAdapterBase):
    """Base class for provider adapters running in sandbox."""

    def __init__(self, protocol: AdapterSandboxProtocol) -> None:
        super().__init__(protocol)
        self._credentials: dict[str, str] = {}

    def initialize(self, config: dict[str, Any]) -> dict[str, Any]:
        """Initialize adapter with configuration."""
        self._config = config
        return self._do_initialize(config)

    @abc.abstractmethod
    def _do_initialize(self, config: dict[str, Any]) -> dict[str, Any]:
        """Subclass implementation of initialization."""
        pass

    def execute(self, operation: str, input_data: dict[str, Any]) -> dict[str, Any]:
        """Execute an operation."""
        handler = getattr(self, f"_op_{operation}", None)
        if not handler:
            raise AdapterException(
                AdapterErrorCode.METHOD_NOT_FOUND, f"Operation not supported: {operation}"
            )
        return cast(dict[str, Any], handler(input_data))

    def health_check(self) -> dict[str, Any]:
        """Health check."""
        return {"healthy": True, "timestamp": time.time()}

    def shutdown(self) -> dict[str, Any]:
        """Graceful shutdown."""
        return {"shutdown": True}

    def validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        """Validate configuration."""
        return {"valid": True}

    def set_credential(self, credential_id: str, value: str) -> None:
        """Set a credential (called by broker client)."""
        self._credentials[credential_id] = value

    def get_credential(self, credential_id: str) -> str | None:
        """Get a credential."""
        return self._credentials.get(credential_id)


def run_sandboxed_adapter(adapter_class: type[SandboxedProviderAdapter]) -> None:
    """Entry point for running a sandboxed adapter as a standalone process."""

    # Create stdio transport
    # Note: This is a simplified version - real implementation would handle the protocol properly
    logger.info("Starting sandboxed adapter: %s", adapter_class.__name__)

    # The adapter process reads requests from stdin and writes responses to stdout
    # This is a placeholder for the actual implementation
    logger.info("Sandboxed adapter %s exited", adapter_class.__name__)


def create_sandboxed_adapter_registry(
    policy_dir: Path | str | None = None,
) -> SandboxedAdapterRegistry:
    """Factory function to create a SandboxedAdapterRegistry."""
    policy_manager = SandboxPolicyManager(policy_dir) if policy_dir else SandboxPolicyManager()
    return SandboxedAdapterRegistry(policy_manager)
