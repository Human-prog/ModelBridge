"""Shared CLI test harness: injected registries, paths and console.

Every CLI test file uses :func:`install_harness` so commands run against the
in-memory adapter doubles and temporary application paths - no real Ollama
server, OpenCode installation or user configuration is touched.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from rich.console import Console
from typer.testing import CliRunner

from modelbridge.config.paths import AppPaths
from modelbridge.contracts.provider_v1 import EndpointConfig
from modelbridge.core.registry import PlatformRegistry, ProviderRegistry
from tests.fixtures.fake_adapters import (
    MODEL_ID,
    PLATFORM_ID,
    PROVIDER_ID,
    FakePlatform,
    FakeProvider,
)

runner = CliRunner()

_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def plain(output: str) -> str:
    """Strip ANSI escapes and collapse whitespace for robust assertions."""
    return re.sub(r"\s+", " ", _ANSI.sub("", output))


@dataclass
class CliHarness:
    provider: FakeProvider
    platform: FakePlatform
    paths: AppPaths
    config_path: Path
    endpoint_overrides: list[EndpointConfig | None] = field(default_factory=list)


def install_harness(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    provider: FakeProvider | None = None,
    platform: FakePlatform | None = None,
) -> CliHarness:
    config_path = tmp_path / "fake.config.json"
    fake_provider = provider if provider is not None else FakeProvider()
    fake_platform = platform if platform is not None else FakePlatform(config_path)
    provider_registry = ProviderRegistry()
    provider_registry.register(fake_provider)
    platform_registry = PlatformRegistry()
    platform_registry.register(fake_platform)
    paths = AppPaths(
        config_dir=tmp_path / "appcfg",
        data_dir=tmp_path / "appdata",
        cache_dir=tmp_path / "appcache",
    )
    endpoint_overrides: list[EndpointConfig | None] = []

    def provider_factory(*, endpoint_override: EndpointConfig | None = None) -> ProviderRegistry:
        endpoint_overrides.append(endpoint_override)
        return provider_registry

    monkeypatch.setattr("modelbridge.cli.create_provider_registry", provider_factory)
    monkeypatch.setattr("modelbridge.cli.create_platform_registry", lambda: platform_registry)
    monkeypatch.setattr("modelbridge.cli.resolve_paths", lambda: paths)
    # A wide console prevents Rich from folding table cells in captured output.
    monkeypatch.setattr("modelbridge.cli.console", Console(width=200))
    return CliHarness(
        provider=fake_provider,
        platform=fake_platform,
        paths=paths,
        config_path=config_path,
        endpoint_overrides=endpoint_overrides,
    )


def switch_args(*extra: str) -> list[str]:
    return [
        "switch",
        "--provider",
        PROVIDER_ID,
        "--model",
        MODEL_ID,
        "--platform",
        PLATFORM_ID,
        *extra,
    ]
