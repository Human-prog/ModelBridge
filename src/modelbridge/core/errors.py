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


class ProviderError(ModelBridgeError):
    """Base class for provider communication failures.

    Raised for exceptional conditions only.  Expected, well-defined outcomes
    (an unreachable endpoint during a *health check*, a model that is not
    installed) are returned as contract data or raised as dedicated,
    documented errors such as :class:`UnknownModelError`.
    """

    def __init__(self, provider_id: str, detail: str) -> None:
        self.provider_id = provider_id
        self.detail = detail
        super().__init__(f"provider {provider_id!r}: {detail}")


class ProviderUnreachableError(ProviderError):
    """The provider endpoint could not be reached (connection/TLS failure)."""


class ProviderTimeoutError(ProviderError):
    """A request to the provider endpoint timed out."""


class ProviderResponseError(ProviderError):
    """The provider returned an unusable response.

    ``status_code`` is set when the failure is an HTTP error status, so
    callers can react to specific statuses (for example a ``404`` from
    ``/api/show`` meaning "model not installed").
    """

    def __init__(self, provider_id: str, detail: str, *, status_code: int | None = None) -> None:
        self.status_code = status_code
        super().__init__(provider_id, detail)


class RegistryError(ModelBridgeError):
    """Base class for adapter registry failures."""


class ConnectorError(ModelBridgeError):
    """Base class for connector/integration failures.

    Raised for exceptional conditions only (transport failure, protocol
    error, credential rejection).  Expected outcomes such as a failed
    health check are returned as contract data rather than raised.
    """


class ConnectorUnreachableError(ConnectorError):
    """The connector endpoint could not be reached."""


class ConnectorRetryableError(ConnectorError):
    """A connector failure that may succeed if retried (transient network, rate limit, timeout).

    Callers should treat this as retryable with backoff.
    """


class ConnectorPermanentError(ConnectorError):
    """A connector failure that will not succeed without changes (bad credentials, 404, misconfig).

    Retrying will not help; the caller must act on the error.
    """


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


class ProfileStoreError(ModelBridgeError):
    """The connection-profile store is unreadable, corrupt or cannot be written.

    A broken store is reported, never silently reset or overwritten (see the
    state-recovery policy in ``docs/ROADMAP.md``, Phase 14).
    """


class UnknownProfileError(ModelBridgeError):
    """No saved profile has the requested name."""

    def __init__(self, name: str, available: tuple[str, ...]) -> None:
        self.name = name
        self.available = available
        known = ", ".join(available) if available else "(none)"
        super().__init__(f"no saved profile named {name!r}; saved profiles: {known}")


class DuplicateProfileError(ModelBridgeError):
    """A profile with the same name is already saved."""

    def __init__(self, name: str) -> None:
        self.name = name
        super().__init__(f"a profile named {name!r} already exists; use --force to replace it")


class ModelRegistryError(ModelBridgeError):
    """The model discovery registry is unreadable, corrupt or cannot be written.

    A broken registry is reported, never silently reset or overwritten; the
    documented rebuild path is to move the file away and refresh from live
    providers (see ``docs/ROADMAP.md``, Phase 4).
    """


class VaultUnavailableError(ModelBridgeError):
    """The OS-native credential vault is unavailable or not configured."""


class CredentialNotFoundError(ModelBridgeError):
    """A credential reference was not found in the vault."""


class NotFoundError(ModelBridgeError):
    """A requested resource was not found."""
