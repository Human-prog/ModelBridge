"""Plugin connector (Phase 4).

Connects ModelBridge to externally provided connector implementations loaded
dynamically from a Python module path or importlib entry point.  Type:
``ConnectorType.PLUGIN``.

The plugin module must expose a callable ``create_adapter`` returning an object
that structurally satisfies the :class:`ConnectorAdapter` protocol (discover,
health_check, list_capabilities, invoke, shutdown).  The plugin connector
delegates all calls to that loaded adapter.

The plugin connector never stores raw secrets: credentials are referenced by
``credential_ref`` and resolved by the caller.
"""

from __future__ import annotations

import importlib

from modelbridge.contracts.connector_v1 import (
    AuthScheme,
    ConnectorCallResult,
    ConnectorCapability,
    ConnectorDescriptor,
    ConnectorHealth,
    ConnectorType,
)
from modelbridge.core.errors import ConnectorError
from modelbridge.integration.connectors import ConnectorAdapter


class PluginConnectorError(ConnectorError):
    """Plugin connector-specific errors."""


class PluginConnectorUnreachableError(ConnectorError):
    """The plugin-backed endpoint could not be reached."""


class PluginConnector(ConnectorAdapter):
    """Connector adapter that delegates to a dynamically loaded plugin.

    The plugin is identified by a dotted module path (``package.module``) and
    an optional attribute name (default ``create_adapter``).  The referenced
    callable must return an object implementing the ConnectorAdapter protocol.
    """

    connector_type: ConnectorType = ConnectorType.PLUGIN

    def __init__(
        self,
        connector_id: str,
        module_path: str,
        *,
        create_attr: str = "create_adapter",
        credential_ref: str | None = None,
        auth_scheme: AuthScheme = AuthScheme.NONE,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = f"Plugin Connector ({connector_id})"
        self._module_path = module_path
        self._create_attr = create_attr
        self._credential_ref = credential_ref
        self._auth_scheme = auth_scheme
        self._adapter: ConnectorAdapter | None = None
        self._capabilities: list[ConnectorCapability] = []
        self._descriptor: ConnectorDescriptor | None = None

    # -- ConnectorAdapter --------------------------------------------------

    def discover(self) -> ConnectorDescriptor:
        """Load the plugin and return its identity card."""
        self._ensure_loaded()
        if self._adapter is None:
            raise PluginConnectorError("Plugin adapter not loaded")
        descriptor = self._adapter.discover()
        # Stamp our stable identifier onto the delegated descriptor so the
        # registry sees this plugin's id, not the plugin's own.
        descriptor.id = self.connector_id
        descriptor.name = self.display_name
        descriptor.type = self.connector_type
        descriptor.auth_scheme = self._auth_scheme
        descriptor.credential_ref = self._credential_ref
        self._capabilities = descriptor.capabilities
        self._descriptor = descriptor
        return self._descriptor

    def health_check(self) -> ConnectorHealth:
        """Delegate health check to the loaded plugin adapter."""
        self._ensure_loaded()
        if self._adapter is None:
            raise PluginConnectorError("Plugin adapter not loaded")
        health = self._adapter.health_check()
        health.connector_id = self.connector_id
        return health

    def list_capabilities(self) -> list[ConnectorCapability]:
        """Return capabilities advertised by the plugin adapter."""
        return list(self._capabilities)

    def invoke(
        self,
        capability_id: str,
        params: dict[str, object],
    ) -> ConnectorCallResult:
        """Delegate a capability invocation to the plugin adapter."""
        self._ensure_loaded()
        if self._adapter is None:
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=f"Plugin adapter not loaded: {self._module_path}",
            )
        return self._adapter.invoke(capability_id, params)

    def shutdown(self) -> None:
        """Release resources held by the plugin adapter."""
        if self._adapter is not None:
            self._adapter.shutdown()
        self._adapter = None
        self._capabilities = []
        self._descriptor = None

    # -- internal ----------------------------------------------------------

    def _ensure_loaded(self) -> None:
        if self._adapter is not None:
            return
        try:
            module = importlib.import_module(self._module_path)
        except ImportError as exc:
            raise PluginConnectorError(
                f"Plugin module not importable: {self._module_path} ({exc})"
            ) from exc
        factory = getattr(module, self._create_attr, None)
        if factory is None:
            raise PluginConnectorError(
                f"Plugin module {self._module_path} exposes no {self._create_attr!r}"
            )
        try:
            adapter = factory()
        except Exception as exc:
            raise PluginConnectorError(f"Plugin factory {self._create_attr} raised: {exc}") from exc
        self._adapter = adapter


__all__ = [
    "PluginConnector",
    "PluginConnectorError",
    "PluginConnectorUnreachableError",
]
