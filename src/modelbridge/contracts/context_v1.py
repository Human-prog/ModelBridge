"""Context package contract, schema version 1.

The *canonical context representation* is the provider- and agent-independent
schema that ModelBridge uses to carry working state between AI systems.  All
context that enters or leaves ModelBridge is normalized to this schema before
transformation or delivery.

Design rules encoded by this contract:

* Context is untrusted input: validated on creation, redacted at serialization
  boundaries, and never allowed to carry raw credential values (only opaque
  ``credential_ref`` references).
* Context is immutable once created: transformations produce new packages
  linked via ``parent_id``; the original is preserved as an immutable source.
* Integrity is verified via SHA-256 checksum over a canonical serialization.
* Missing or unverified information is explicitly marked, never silently
  dropped or assumed.

Versioning policy: every externally serialized contract declares
``schema_version``.  Incompatible changes require a new module
(``..._v2``) and an entry in ``docs/decisions``.  See
``contracts/README.md``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION: Literal[1] = 1


class _ContractModel(BaseModel):
    """Shared base for serialized data: immutable and strict about extra fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class ContextSource(StrEnum):
    """Kind of context payload."""

    TEXT = "text"
    FRAMES = "frames"
    MIXED = "mixed"
    HERMES_TRANSFER = "hermes_transfer"
    CONVERSATION = "conversation"
    TASK = "task"
    WORKFLOW = "workflow"


class TransformationType(StrEnum):
    """Known transformation operations."""

    REDACT = "redact"
    SUMMARIZE = "summarize"
    COMPRESS = "compress"
    STRUCTURAL = "structural"
    METADATA = "metadata"
    INSTRUCTION_SEPARATION = "instruction_separation"
    TOOL_HISTORY = "tool_history"
    ARTIFACT_REFERENCE = "artifact_reference"


class ContextPreservationStatus(StrEnum):
    """How a piece of information was handled during transformation."""

    PRESERVED = "preserved"
    SUMMARIZED = "summarized"
    CONVERTED = "converted"
    OMITTED = "omitted"
    UNAVAILABLE = "unavailable"
    UNVERIFIED = "unverified"


class ContextPackage(_ContractModel):
    """Canonical, immutable context package.

    This is the atom of context transfer between agents.  All content is
    treated as untrusted: validated on creation, redacted at serialization
    boundaries, and never allowed to carry raw credential values.
    """

    package_id: str = Field(
        default_factory=lambda: f"ctx-{uuid4().hex[:16]}",
        min_length=1,
        max_length=64,
        description="Stable package identifier.",
    )
    schema_version: Literal[1] = SCHEMA_VERSION
    version: int = Field(default=1, ge=1, description="Package schema version.")

    # --- provenance ---
    source: str = Field(min_length=1, max_length=256, description="Opaque source identifier.")
    source_type: ContextSource = Field(description="Kind of context.")
    source_platform: str = Field(
        default="", max_length=128, description="Source platform (opencode, openclaw, etc.)."
    )
    source_model: str = Field(
        default="", max_length=256, description="Source model identifier (verbatim)."
    )
    source_agent: str = Field(default="", max_length=128, description="Source agent identifier.")

    # --- destination ---
    destination_agent: str = Field(
        default="", max_length=128, description="Destination agent identifier."
    )
    destination_platform: str = Field(
        default="", max_length=128, description="Destination platform."
    )
    destination_model: str = Field(
        default="", max_length=256, description="Destination model identifier (verbatim)."
    )

    # --- task ---
    task_id: str = Field(default="", max_length=128, description="Associated task identifier.")

    # --- content ---
    content: dict[str, Any] = Field(description="Untrusted context data.")
    credential_refs: set[str] = Field(
        default_factory=set, description="Opaque credential references only."
    )
    redacted: bool = Field(
        default=False, description="Whether content has passed through redaction."
    )

    # --- chain ---
    parent_id: str | None = Field(
        default=None, max_length=64, description="Package this was derived from."
    )
    transform_type: TransformationType | None = Field(
        default=None, description="Transformation that produced this package."
    )

    # --- integrity ---
    checksum: str = Field(
        default="", description="SHA-256 integrity checksum (auto-computed if empty)."
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    # --- preservation report ---
    preservation_report: dict[str, ContextPreservationStatus] = Field(
        default_factory=dict,
        description="Per-field preservation status from the last transformation.",
    )


class ContextTransferStatus(StrEnum):
    """Status of a context transfer."""

    CREATED = "created"
    VALIDATING = "validating"
    TRANSFORMING = "transforming"
    AWAITING_APPROVAL = "awaiting_approval"
    DELIVERING = "delivering"
    DELIVERED = "delivered"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ContextTransfer(BaseModel):
    """A record of a context transfer between agents.

    Mutable (not frozen) because it tracks progress through transfer states.
    """

    model_config = ConfigDict(extra="forbid")

    transfer_id: str = Field(default_factory=lambda: f"tr-{uuid4().hex[:12]}")
    schema_version: Literal[1] = SCHEMA_VERSION
    source_package_id: str = Field(min_length=1, max_length=64)
    destination_package_id: str | None = Field(default=None, max_length=64)
    source_agent: str = Field(min_length=1, max_length=128)
    destination_agent: str = Field(min_length=1, max_length=128)
    status: ContextTransferStatus = Field(default=ContextTransferStatus.CREATED)
    transform_type: TransformationType | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    delivered_at: datetime | None = None
    error: str | None = Field(default=None, max_length=512)
    warnings: list[str] = Field(default_factory=list)


class TransformationRecord(_ContractModel):
    """Record of a single transformation applied to a context package."""

    record_id: str = Field(default_factory=lambda: f"trf-{uuid4().hex[:12]}")
    schema_version: Literal[1] = SCHEMA_VERSION
    source_package_id: str = Field(min_length=1, max_length=64)
    derived_package_id: str = Field(min_length=1, max_length=64)
    transform_type: TransformationType
    params: dict[str, Any] = Field(default_factory=dict)
    preservation_report: dict[str, ContextPreservationStatus] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


__all__ = [
    "SCHEMA_VERSION",
    "ContextPackage",
    "ContextPreservationStatus",
    "ContextSource",
    "ContextTransfer",
    "ContextTransferStatus",
    "TransformationRecord",
    "TransformationType",
]
