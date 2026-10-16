"""Typed error hierarchy shared by ModelBridge components.

Unexpected internal failures raise subclasses of :class:`ModelBridgeError`.
Adapters return contract result objects for expected, well-defined outcomes
(for example a failed health check or an unsupported platform) and reserve
exceptions for genuinely exceptional conditions.  The transaction engine
normalises escaping exceptions into redacted operation results.
"""

from __future__ import annotations


class ModelBridgeError(Exception):
    """Base class for all ModelBridge errors."""


class ContractError(ModelBridgeError):
    """A value violated a documented contract."""


class RegistryError(ModelBridgeError):
    """Base class for adapter registry failures."""


class DuplicateAdapterError(RegistryError):
    """An adapter with the same identifier is already registered."""

    def __init__(self, kind: str, key: str) -> None:
        self.kind = kind
        self.key = key
        super().__init__(f"{kind} adapter {key!r} is already registered")


class UnknownAdapterError(RegistryError):
    """No adapter is registered under the requested identifier."""

    def __init__(self, kind: str, key: str, available: tuple[str, ...]) -> None:
        self.kind = kind
        self.key = key
        self.available = available
        known = ", ".join(available) if available else "(none)"
        super().__init__(f"unknown {kind} adapter {key!r}; registered: {known}")


class UnknownModelError(ModelBridgeError):
    """The provider does not know the requested model identifier."""

    def __init__(self, provider_id: str, model_id: str) -> None:
        self.provider_id = provider_id
        self.model_id = model_id
        super().__init__(f"provider {provider_id!r} does not offer model {model_id!r}")


class ConfigurationApplyError(ModelBridgeError):
    """A platform adapter failed while applying an approved configuration plan.

    Raised only for unexpected failures; expected problems (missing write
    permission, concurrent modification detected before any write) are returned
    as failed operation results instead.
    """

    def __init__(self, platform_id: str, message: str) -> None:
        self.platform_id = platform_id
        super().__init__(f"platform {platform_id!r}: {message}")
