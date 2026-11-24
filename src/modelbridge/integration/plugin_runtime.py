"""Plugin runtime (Phase 3).

Loads external connector adapter modules at runtime and wraps them as
registered connectors.  Type: ``ConnectorType.PLUGIN``.

A plugin is a Python module (or package) that exposes one or more
:class:`ConnectorAdapter` subclasses.  The runtime imports the module,
instantiates each adapter, and registers them with a
:class:`ConnectorRegistry`.

Security:
  * Plugins run with the same privileges as ModelBridge itself.  Only load
    plugins from trusted sources.
  * Plugin credentials use ``credential_ref`` references; plugins must not
    store raw secrets.
"""

from __future__ import annotations

import importlib
import importlib.util
import os
from types import ModuleType
from typing import Any

from modelbridge.contracts.connector_v1 import (
    AuthScheme,
    CapabilityState,
    ConnectorCallResult,
    ConnectorCapability,
    ConnectorDescriptor,
    ConnectorHealth,
    ConnectorType,
)
from modelbridge.core.errors import ConnectorError
from modelbridge.integration.connectors import ConnectorAdapter, ConnectorRegistry


class PluginError(ConnectorError):
    """Base class for plugin loading or execution errors."""


class PluginLoadError(PluginError):
    """A plugin module could not be loaded or contained no adapters."""


class PluginAdapterError(PluginError):
    """A plugin adapter raised an unexpected error during load or invoke."""


class PluginRuntime:
    """Runtime that discovers and wraps external connector adapters.

    Plugins are Python modules that expose one or more ConnectorAdapter
    subclasses.  The runtime imports the module, instantiates each adapter,
    and registers them with a ConnectorRegistry.

    Example plugin module (``my_plugin.py``)::

        from modelbridge.integration.connectors import ConnectorAdapter
        from modelbridge.contracts.connector_v1 import ConnectorType, AuthScheme

        class MyPlugin(ConnectorAdapter):
            connector_id = "my-plugin"
            display_name = "My Plugin"
            connector_type = ConnectorType.PLUGIN

            def discover(self):
                ...

            def health_check(self):
                ...

            def list_capabilities(self):
                ...

            def invoke(self, capability_id, params):
                ...
    """

    def __init__(self, registry: ConnectorRegistry | None = None) -> None:
        self._registry = registry or ConnectorRegistry()
        self._loaded_modules: dict[str, ModuleType] = {}
        self._plugin_connectors: dict[str, ConnectorAdapter] = {}

    @property
    def registry(self) -> ConnectorRegistry:
        return self._registry

    def load_plugin(self, module_path: str, module_name: str | None = None) -> list[str]:
        """Load a plugin module from a filesystem path.

        Args:
            module_path: Path to the plugin module (.py file or package directory).
            module_name: Optional name to register the module under.  Defaults
                to a sanitized derivative of the file stem.

        Returns:
            List of connector IDs registered from this plugin.

        Raises:
            PluginLoadError: If the module cannot be imported or has no
                ConnectorAdapter implementations.
        """
        path = os.path.abspath(module_path)
        if module_name is None:
            stem = os.path.splitext(os.path.basename(path))[0]
            module_name = f"plugin_{stem}"

        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise PluginLoadError(f"Cannot load plugin from {module_path}: no module spec")

        module = importlib.util.module_from_spec(spec)
        sys_modules_key = module_name
        try:
            spec.loader.exec_module(module)
        except Exception as exc:
            raise PluginLoadError(
                f"Failed to execute plugin {module_path}: {exc}"
            ) from exc

        self._loaded_modules[sys_modules_key] = module
        registered = self._register_from_module(module)
        if not registered:
            raise PluginLoadError(
                f"No ConnectorAdapter implementations found in {module_path}"
            )
        return registered

    def load_plugin_module(self, module_name: str) -> list[str]:
        """Load a plugin by an importable module name already on sys.path."""
        try:
            module = importlib.import_module(module_name)
        except ImportError as exc:
            raise PluginLoadError(
                f"Cannot import plugin module {module_name}: {exc}"
            ) from exc

        self._loaded_modules[module_name] = module
        registered = self._register_from_module(module)
        if not registered:
            raise PluginLoadError(
                f"No ConnectorAdapter implementations found in {module_name}"
            )
        return registered

    _ADAPTER_MEMBERS = frozenset(
        {
            "connector_id",
            "display_name",
            "connector_type",
            "discover",
            "health_check",
            "list_capabilities",
            "invoke",
            "shutdown",
        }
    )

    def _register_from_module(self, module: ModuleType) -> list[str]:
        registered: list[str] = []
        for attr_name in dir(module):
            obj = getattr(module, attr_name)
            if (
                isinstance(obj, type)
                and obj is not ConnectorAdapter
                and all(hasattr(obj, attr) for attr in self._ADAPTER_MEMBERS)
            ):
                try:
                    adapter = obj()
                    self._registry.register(adapter)
                    self._plugin_connectors[adapter.connector_id] = adapter
                    registered.append(adapter.connector_id)
                except Exception as exc:  # noqa: BLE001
                    raise PluginAdapterError(
                        f"Failed to instantiate {obj.__name__}: {exc}"
                    ) from exc
        return registered

    def unload_plugin(self, connector_id: str) -> bool:
        """Unregister a plugin connector by ID.

        Returns True if a tracked connector was removed and shut down.
        Note: ConnectorRegistry has no unregister method, so the connector
        remains discoverable through the registry but is no longer tracked
        by this runtime.
        """
        adapter = self._plugin_connectors.pop(connector_id, None)
        if adapter is None:
            return False
        try:
            adapter.shutdown()
        except Exception:  # noqa: BLE001
            pass
        return True

    def list_plugins(self) -> list[str]:
        """Return names of loaded plugin modules."""
        return list(self._loaded_modules.keys())

    def shutdown_all(self) -> None:
        """Shut down all tracked plugin connectors."""
        for adapter in list(self._plugin_connectors.values()):
            try:
                adapter.shutdown()
            except Exception:  # noqa: BLE001
                pass
        self._plugin_connectors.clear()
