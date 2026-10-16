"""Model discovery registry contract, schema version 1.

The registry is the durable memory of what was discovered from providers: one
:class:`ModelRecord` per ``(provider_id, model_id)`` pair, carrying the
provider-reported facts (verbatim identifiers, size, digest, capabilities,
provider-specific attributes) plus discovery bookkeeping (when the model was
first and last confirmed, where the facts came from, a fingerprint of the
facts, and whether the model is currently stale).

Design rules encoded by this contract:

* ``model_id`` is stored exactly as the provider reported it - never
  normalised, never rewritten.
* Capability knowledge is tri-state and absences stay :attr:`CapabilityState.
  UNKNOWN <modelbridge.contracts.provider_v1.CapabilityState.UNKNOWN>`; the
  registry records what was reported and never infers support either way.
* ``stale`` marks "not confirmed by the most recent refresh" (the provider was
  unreachable, or the model was no longer listed).  Stale entries are kept,
  never deleted automatically, and carry the reason.
* Records never contain credential values.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from modelbridge.contracts.provider_v1 import ModelCapabilities

SCHEMA_VERSION: Literal[1] = 1


class _ContractModel(BaseModel):
    """Shared base for serialized data: immutable and strict about extra fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class ModelRecord(_ContractModel):
    """A model as recorded in the durable discovery registry.

    ``fingerprint`` is a SHA-256 over the discovered facts, so a refresh can
    tell "unchanged" from "updated" without comparing every field.
    ``first_seen_at`` is preserved across refreshes; ``last_seen_at`` is the
    most recent refresh that confirmed the model.
    """

    model_id: str = Field(min_length=1, max_length=256)
    provider_id: str = Field(min_length=1, max_length=128)
    display_name: str | None = Field(default=None, max_length=256)
    size_bytes: int | None = Field(default=None, ge=0)
    digest: str | None = Field(default=None, max_length=256)
    modified_at: datetime | None = None
    capabilities: ModelCapabilities = Field(default_factory=ModelCapabilities)
    attributes: dict[str, str] = Field(default_factory=dict)
    """Provider-specific, non-secret, display-only metadata.  Never authority
    for behaviour."""
    source: str = Field(min_length=1, max_length=512)
    """Which discovery mechanism produced these facts, for example
    ``"ollama @ http://127.0.0.1:11434"``."""
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    first_seen_at: datetime
    last_seen_at: datetime
    stale: bool = False
    stale_reason: str | None = Field(default=None, max_length=512)
    schema_version: Literal[1] = SCHEMA_VERSION

    @field_validator("model_id", "provider_id", "source")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value

    @model_validator(mode="after")
    def _consistent_recency_and_staleness(self) -> ModelRecord:
        if self.last_seen_at < self.first_seen_at:
            raise ValueError("last_seen_at must not be earlier than first_seen_at")
        if not self.stale and self.stale_reason is not None:
            raise ValueError("stale_reason requires stale=True")
        return self


class ModelRegistryDocument(_ContractModel):
    """Serialized format of the discovery registry (``models.json``).

    A single versioned JSON document (see
    ``docs/decisions/0005-model-registry-storage.md``): user-visible,
    diffable and free of any runtime dependency.  Entries are keyed by
    ``(provider_id, model_id)`` and duplicates are rejected.
    """

    models: tuple[ModelRecord, ...] = ()
    schema_version: Literal[1] = SCHEMA_VERSION

    @model_validator(mode="after")
    def _entries_are_unique(self) -> ModelRegistryDocument:
        seen: set[tuple[str, str]] = set()
        for record in self.models:
            key = (record.provider_id, record.model_id)
            if key in seen:
                raise ValueError(
                    f"duplicate registry entry for provider {record.provider_id!r} "
                    f"model {record.model_id!r}"
                )
            seen.add(key)
        return self
