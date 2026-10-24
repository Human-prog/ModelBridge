"""Connection profile contract, schema version 1.

A connection profile is the user-facing statement "use model X from provider Y
in platform Z".  Profiles are safe to serialize, share and commit: they never
contain credential values, only credential *references* that are resolved
through secure storage at the moment an approved operation needs them.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from modelbridge.contracts.provider_v1 import EndpointConfig, ModelCapability
from modelbridge.security.redaction import contains_likely_secret
from modelbridge.security.securecore import (
    CredentialNotFoundError,
    CredentialStore,
    VaultUnavailableError,
    get_securecore,
)

SCHEMA_VERSION: Literal[1] = 1

_MAX_CREDENTIAL_REF_LENGTH = 128


def _utcnow() -> datetime:
    return datetime.now(UTC)


class _ContractModel(BaseModel):
    """Shared base for serialized data: immutable and strict about extra fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class ConnectionProfile(_ContractModel):
    """A named, replayable provider/model/platform connection.

    ``credential_ref`` is an opaque identifier resolved by SecureCore (Phase 8);
    values that look like raw secrets are rejected at validation time.
    ``required_capabilities`` lists capabilities the user demands from the
    model; the compatibility engine treats unsupported ones as blocking and
    unknown ones as untested.
    """

    profile_id: str = Field(default_factory=lambda: uuid.uuid4().hex, min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    provider_id: str = Field(min_length=1, max_length=128)
    model_id: str = Field(min_length=1, max_length=256)
    platform_id: str = Field(min_length=1, max_length=128)
    endpoint: EndpointConfig | None = None
    """Non-secret endpoint override for this connection; ``None`` means the
    provider adapter's own endpoint applies."""
    credential_ref: str | None = Field(default=None, max_length=_MAX_CREDENTIAL_REF_LENGTH)
    required_capabilities: frozenset[ModelCapability] = frozenset()
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)
    schema_version: Literal[1] = SCHEMA_VERSION

    @field_validator("name", "provider_id", "model_id", "platform_id")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value

    @field_validator("credential_ref")
    @classmethod
    def _credential_ref_must_be_reference(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.strip():
            raise ValueError("credential_ref must not be blank when set")
        if contains_likely_secret(value):
            raise ValueError(
                "credential_ref looks like a raw secret; store the secret in secure "
                "storage and use an opaque reference instead"
            )
        return value

    @model_validator(mode="after")
    def _updated_not_before_created(self) -> ConnectionProfile:
        if self.updated_at < self.created_at:
            raise ValueError("updated_at must not be earlier than created_at")
        return self


def resolve_credential(profile: ConnectionProfile) -> str | None:
    """Resolve the credential referenced by *profile.credential_ref*.

    Returns the clear-text secret if a credential_ref is present and the
    SecureCore vault can provide it.  Returns ``None`` when *profile.credential_ref*
    is ``None`` (no credential required, e.g. loopback endpoints).

    Raises:
        ``CredentialNotFoundError``: when the reference is stored but not found.
        ``VaultUnavailableError``: when no OS-native vault is available.
    """
    if profile.credential_ref is None:
        return None
    vault: CredentialStore = get_securecore()
    if not vault.vault_available:
        raise VaultUnavailableError(
            "no OS-native credential vault available; "
            "store the secret in secure storage and use an opaque reference"
        )
    try:
        return vault.get_credential(profile.credential_ref)
    except CredentialNotFoundError as exc:
        # Re-raise with context
        raise CredentialNotFoundError(
            f"credential reference {profile.credential_ref!r} not found in vault"
        ) from exc


class ProfileStoreDocument(_ContractModel):
    """Serialized format of the connection-profile store (``profiles.json``).

    The store is a single versioned JSON document (see
    ``docs/decisions/0004-connection-profile-storage.md``): user-visible,
    diffable, trivially backable-up and free of any runtime dependency.  It
    never contains credential values - saveable profiles carry references only.
    """

    profiles: tuple[ConnectionProfile, ...] = ()
    schema_version: Literal[1] = SCHEMA_VERSION

    @model_validator(mode="after")
    def _names_are_unique(self) -> ProfileStoreDocument:
        seen: set[str] = set()
        for profile in self.profiles:
            if profile.name in seen:
                raise ValueError(f"duplicate profile name {profile.name!r} in the store document")
            seen.add(profile.name)
        return self
