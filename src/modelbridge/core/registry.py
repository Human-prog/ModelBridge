"""Adapter registries.

Registries map stable adapter identifiers (``"ollama"``, ``"opencode"``) to
adapter instances and enforce registration invariants:

* identifiers are unique, and duplicates fail loudly;
* registration type-checks the adapter against its protocol so wiring mistakes
  surface at startup instead of at first use;
* lookups fail with :class:`UnknownAdapterError` listing what *is* registered.

The factory functions at the bottom are the single wiring seam between the core
and concrete adapters.  Phase 2 registers the Ollama provider adapter and the
OpenCode platform adapter here; later phases add their adapters at the same
place, so no other core code changes when adapters arrive.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from typing import Generic, TypeVar

from modelbridge.contracts.provider_v1 import EndpointConfig
from modelbridge.core.errors import ContractError, DuplicateAdapterError, UnknownAdapterError
from modelbridge.platforms.apple.adapter import ApplePlatformAdapter
from modelbridge.platforms.base import PlatformAdapter
from modelbridge.platforms.cursor.adapter import CursorAdapter
from modelbridge.platforms.openclaw.adapter import OpenClawAdapter
from modelbridge.platforms.opencode.adapter import OpenCodeAdapter
from modelbridge.providers.base import ProviderAdapter
from modelbridge.providers.github.adapter import GitHubProviderAdapter
from modelbridge.providers.ollama.adapter import OllamaProviderAdapter
from modelbridge.providers.openai_compatible.adapter import OpenAICompatibleProviderAdapter

AdapterT = TypeVar("AdapterT")


class AdapterRegistry(Generic[AdapterT]):
    """Ordered, identifier-keyed collection of adapter instances."""

    def __init__(
        self,
        kind: str,
        key_of: Callable[[AdapterT], str],
        required_protocol: type[object],
    ) -> None:
        self._kind = kind
        self._key_of = key_of
        self._required_protocol = required_protocol
        self._adapters: dict[str, AdapterT] = {}

    @property
    def kind(self) -> str:
        """Human-readable adapter kind (``"provider"`` or ``"platform"``)."""
        return self._kind

    def register(self, adapter: AdapterT) -> None:
        """Register *adapter*, rejecting duplicates and structural mismatches."""
        if not isinstance(adapter, self._required_protocol):
            raise ContractError(
                f"object of type {type(adapter).__name__!r} does not implement the "
                f"{self._kind} adapter protocol"
            )
        key = self._key_of(adapter)  # type: ignore[arg-type]
        if not key or not key.strip():
            raise ContractError(f"{self._kind} adapter identifier must not be blank")
        if key in self._adapters:
            raise DuplicateAdapterError(self._kind, key)
        self._adapters[key] = adapter  # type: ignore[assignment]

    def get(self, key: str) -> AdapterT:
        """Return the adapter registered under *key*.

        Raises:
            UnknownAdapterError: if no adapter is registered under *key*.
        """
        try:
            return self._adapters[key]
        except KeyError:
            raise UnknownAdapterError(self._kind, key, self.keys()) from None

    def try_get(self, key: str) -> AdapterT | None:
        """Return the adapter registered under *key*, or ``None``."""
        return self._adapters.get(key)

    def keys(self) -> tuple[str, ...]:
        """Registered identifiers in registration order."""
        return tuple(self._adapters)

    def __contains__(self, key: object) -> bool:
        return key in self._adapters

    def __iter__(self) -> Iterator[AdapterT]:
        return iter(self._adapters.values())

    def __len__(self) -> int:
        return len(self._adapters)


class ProviderRegistry(AdapterRegistry[ProviderAdapter]):
    """Registry of provider adapters keyed by ``provider_id``."""

    def __init__(self) -> None:
        super().__init__("provider", lambda adapter: adapter.provider_id, ProviderAdapter)


class PlatformRegistry(AdapterRegistry[PlatformAdapter]):
    """Registry of platform adapters keyed by ``platform_id``."""

    def __init__(self) -> None:
        super().__init__("platform", lambda adapter: adapter.platform_id, PlatformAdapter)


def _endpoint_from_environment(variable: str) -> EndpointConfig | None:
    """Read an optional provider base URL from the environment.

    Empty or absent values keep the adapter's documented default.  The
    variable is validated by ``EndpointConfig`` so a malformed URL fails at
    startup with a schema error instead of at the first request.
    """
    raw = os.environ.get(variable, "").strip()
    if not raw:
        return None
    return EndpointConfig(base_url=raw)


def create_provider_registry(
    *, endpoint_override: EndpointConfig | None = None
) -> ProviderRegistry:
    """Build the provider registry used by the application.

    ``endpoint_override`` replaces the default endpoint of adapters that
    support a single endpoint (the CLI's ``--endpoint`` option).  When no
    override is given, ``MODELBRIDGE_OLLAMA_URL`` and
    ``MODELBRIDGE_OPENAI_COMPATIBLE_URL`` provide the same function for the
    long-running API/dashboard (for example in Docker).
    """
    registry = ProviderRegistry()
    registry.register(
        OllamaProviderAdapter(
            endpoint=endpoint_override or _endpoint_from_environment("MODELBRIDGE_OLLAMA_URL")
        )
    )
    registry.register(
        OpenAICompatibleProviderAdapter(
            endpoint=endpoint_override
            or _endpoint_from_environment("MODELBRIDGE_OPENAI_COMPATIBLE_URL")
        )
    )
    registry.register(GitHubProviderAdapter())
    return registry


def create_platform_registry() -> PlatformRegistry:
    """Build the platform registry used by the application."""
    registry = PlatformRegistry()
    registry.register(OpenCodeAdapter())
    registry.register(OpenClawAdapter())
    registry.register(CursorAdapter())
    registry.register(ApplePlatformAdapter())
    return registry
