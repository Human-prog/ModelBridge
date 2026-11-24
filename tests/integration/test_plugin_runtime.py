"""Tests for the PluginRuntime (Phase 3)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modelbridge.contracts.connector_v1 import ConnectorType
from modelbridge.integration.connectors import ConnectorRegistry
from modelbridge.integration.plugin_runtime import (
    PluginAdapterError,
    PluginLoadError,
    PluginRuntime,
)


class _DummyAdapter:
    """A minimal ConnectorAdapter implementation for plugin testing."""

    connector_id = "dummy-plugin"
    display_name = "Dummy Plugin"
    connector_type = ConnectorType.PLUGIN

    def discover(self):
        return {
            "id": self.connector_id,
            "name": self.display_name,
            "type": self.connector_type.value,
        }

    def health_check(self):
        return {
            "connector_id": self.connector_id,
            "reachable": True,
            "message": "dummy ok",
        }

    def list_capabilities(self):
        return []

    def invoke(self, capability_id, params):
        return {"capability_id": capability_id, "ok": False, "error": "not implemented"}

    def shutdown(self):
        pass


class TestPluginRuntime(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = ConnectorRegistry()
        self.runtime = PluginRuntime(registry=self.registry)

    def test_load_plugin_from_file(self) -> None:
        plugin_code = '''
from modelbridge.integration.connectors import ConnectorAdapter
from modelbridge.contracts.connector_v1 import ConnectorType


class MyPluginAdapter(ConnectorAdapter):
    connector_id = "my-plugin"
    display_name = "My Plugin"
    connector_type = ConnectorType.PLUGIN

    def discover(self):
        return {"id": "my-plugin", "name": "My Plugin", "type": "plugin"}

    def health_check(self):
        return {"connector_id": "my-plugin", "reachable": True, "message": "ok"}

    def list_capabilities(self):
        return []

    def invoke(self, capability_id, params):
        return {"capability_id": capability_id, "ok": False, "error": "noop"}

    def shutdown(self):
        pass
'''
        with tempfile.TemporaryDirectory() as tmpdir:
            plugin_path = Path(tmpdir) / "my_plugin.py"
            plugin_path.write_text(plugin_code)
            registered = self.runtime.load_plugin(str(plugin_path))

        self.assertIn("my-plugin", registered)
        self.assertIn("plugin_my_plugin", self.runtime.list_plugins())
        # The registry should now contain the plugin connector
        connector = self.registry.get("my-plugin")
        self.assertIsNotNone(connector)
        self.assertEqual(connector.connector_id, "my-plugin")

    def test_load_plugin_module_not_found(self) -> None:
        with self.assertRaises(PluginLoadError):
            self.runtime.load_plugin_module("nonexistent_plugin_module_xyz")

    def test_load_plugin_no_adapters(self) -> None:
        plugin_code = "x = 1\ny = 2\n"
        with tempfile.TemporaryDirectory() as tmpdir:
            plugin_path = Path(tmpdir) / "no_adapter.py"
            plugin_path.write_text(plugin_code)
            with self.assertRaises(PluginLoadError):
                self.runtime.load_plugin(str(plugin_path))

    def test_unload_plugin(self) -> None:
        plugin_code = '''
from modelbridge.integration.connectors import ConnectorAdapter
from modelbridge.contracts.connector_v1 import ConnectorType


class UnloadableAdapter(ConnectorAdapter):
    connector_id = "unloadable-plugin"
    display_name = "Unloadable Plugin"
    connector_type = ConnectorType.PLUGIN

    def discover(self):
        return {"id": "unloadable-plugin", "name": "Unloadable Plugin", "type": "plugin"}

    def health_check(self):
        return {"connector_id": "unloadable-plugin", "reachable": True, "message": "ok"}

    def list_capabilities(self):
        return []

    def invoke(self, capability_id, params):
        return {"capability_id": capability_id, "ok": False, "error": "noop"}

    def shutdown(self):
        pass
'''
        with tempfile.TemporaryDirectory() as tmpdir:
            plugin_path = Path(tmpdir) / "unloadable.py"
            plugin_path.write_text(plugin_code)
            self.runtime.load_plugin(str(plugin_path))

        self.assertTrue(self.runtime.unload_plugin("unloadable-plugin"))
        self.assertFalse(self.runtime.unload_plugin("unloadable-plugin"))  # already gone

    def test_list_plugins(self) -> None:
        self.assertEqual(self.runtime.list_plugins(), [])

    def test_shutdown_all(self) -> None:
        # Should not raise even with no plugins loaded
        self.runtime.shutdown_all()


class TestPluginAdapterInstantiationError(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = ConnectorRegistry()
        self.runtime = PluginRuntime(registry=self.registry)

    def test_bad_adapter_constructor_raises(self) -> None:
        plugin_code = '''
from modelbridge.integration.connectors import ConnectorAdapter
from modelbridge.contracts.connector_v1 import ConnectorType


class BadAdapter(ConnectorAdapter):
    connector_id = "bad-plugin"
    display_name = "Bad Plugin"
    connector_type = ConnectorType.PLUGIN

    def __init__(self):
        raise RuntimeError("boom")

    def discover(self):
        return {}

    def health_check(self):
        return {}

    def list_capabilities(self):
        return []

    def invoke(self, capability_id, params):
        return {}

    def shutdown(self):
        pass
'''
        with tempfile.TemporaryDirectory() as tmpdir:
            plugin_path = Path(tmpdir) / "bad_adapter.py"
            plugin_path.write_text(plugin_code)
            with self.assertRaises(PluginAdapterError):
                import tempfile as _tf  # noqa: F841
                self.runtime.load_plugin(str(plugin_path))


if __name__ == "__main__":
    unittest.main()
