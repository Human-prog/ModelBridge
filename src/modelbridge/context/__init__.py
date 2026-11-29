"""Context package: immutable container for untrusted context input.

Phase 1 of the ModelBridge/Hermes reconciliation. A context package wraps
untrusted context data (text, frames, mixed inputs) with source attribution,
credential-reference-only policy, and integrity checksums. All content is
treated as untrusted: validated on creation, redacted at serialization
boundaries, and never allowed to carry raw credential values.

The context package is the atom of context transfer between Hermes and
ModelBridge. Hermes remains an independent runtime; ModelBridge never
imports Hermes. Context flows through the shared versioned contract layer
only.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from modelbridge.security.redaction import contains_likely_secret, redact_text

logger = logging.getLogger(__name__)


class ContextPackage(BaseModel):
    """Immutable container for untrusted context input.

    Treats all content as untrusted: validated on creation, redacted at
    serialization boundaries, and never allowed to carry raw credential
    values (only opaque ``credential_ref`` references).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(
        default_factory=lambda: f"ctx-{uuid4().hex[:16]}",
        description="Stable package identifier.",
        min_length=1,
        max_length=64,
    )
    version: int = Field(default=1, ge=1, description="Schema version.")
    source: str = Field(
        description="Opaque source identifier (provider ID, Hermes transfer ID, etc.).",
        min_length=1,
        max_length=256,
    )
    source_type: str = Field(
        description="Kind of context: text, frames, mixed, hermes_transfer.",
        min_length=1,
        max_length=64,
    )
    content: dict[str, Any] = Field(
        description="Untrusted context data; validated on creation, redacted on output.",
    )
    credential_refs: set[str] = Field(
        default_factory=set,
        description="Opaque credential references only; never raw secret values.",
    )
    redacted: bool = Field(
        default=False,
        description="Whether content has passed through redaction.",
    )
    parent_id: str | None = Field(
        default=None,
        description="For transformed packages: the package this was derived from.",
        max_length=64,
    )
    transform_type: str | None = Field(
        default=None,
        description="If derived, the transformation that produced this package.",
        max_length=64,
    )
    checksum: str = Field(
        default="",
        description="SHA-256 integrity checksum of the serialized content. Auto-computed if not supplied.",
    )
    created_at: str = Field(
        default_factory=lambda: datetime.now(UTC).isoformat(),
        description="Creation timestamp (UTC ISO-8601).",
    )

    @model_validator(mode="after")
    def _no_raw_secrets(self) -> ContextPackage:
        """Reject any raw credential material in content or credential_refs."""
        blob = str(self.content)
        for ref in self.credential_refs:
            blob += "\n" + ref
        if contains_likely_secret(blob):
            logger.debug(
                "ContextPackage rejected: raw secret material detected (id=%s, source=%s)",
                self.id,
                self.source,
            )
            raise ValueError(
                "ContextPackage content or credential_refs contain raw credential "
                "material. Use opaque credential_ref references only (D-9)."
            )
        return self

    @model_validator(mode="after")
    def _compute_or_validate_checksum(self) -> ContextPackage:
        """Auto-compute the checksum if empty; validate format if supplied."""
        expected = _compute_checksum(self)
        if not self.checksum:
            logger.debug(
                "ContextPackage checksum auto-computed (id=%s, checksum=%s)",
                self.id,
                expected,
            )
            object.__setattr__(self, "checksum", expected)
        elif self.checksum != expected:
            logger.debug(
                "ContextPackage checksum mismatch rejected (id=%s, expected=%s, got=%s)",
                self.id,
                expected,
                self.checksum,
            )
            raise ValueError(f"checksum mismatch: expected {expected}, got {self.checksum}")
        return self

    def redacted_copy(self) -> ContextPackage:
        """Return a copy with content redacted; does not mutate self."""
        if self.redacted:
            logger.debug(
                "ContextPackage.redacted_copy: already redacted, returning self (id=%s)",
                self.id,
            )
            return self
        logger.debug(
            "ContextPackage.redacted_copy: redacting content (id=%s)",
            self.id,
        )
        redacted_content = _redact_dict_values(self.content)
        return ContextPackage(
            id=self.id,
            version=self.version,
            source=self.source,
            source_type=self.source_type,
            content=redacted_content,
            credential_refs=set(self.credential_refs),
            redacted=True,
            parent_id=self.parent_id,
            transform_type=self.transform_type,
            created_at=self.created_at,
        )

    def model_dump_redacted(self) -> dict[str, Any]:
        """Serialize with content redacted; safe for logs, audit, API output."""
        pkg = self.redacted_copy()
        data = pkg.model_dump(mode="json")
        data["credential_refs"] = sorted(data["credential_refs"])
        return data


def _redact_dict_values(data: dict[str, Any]) -> dict[str, Any]:
    """Redact credential-shaped strings in all string values of a dict."""
    result: dict[str, Any] = {}
    for key, value in data.items():
        if isinstance(value, str):
            result[key] = redact_text(value)
        elif isinstance(value, dict):
            result[key] = _redact_dict_values(value)
        elif isinstance(value, list):
            result[key] = [redact_text(item) if isinstance(item, str) else item for item in value]
        else:
            result[key] = value
    return result


def _compute_checksum(package: Any) -> str:
    """Compute SHA-256 of a package's canonical serialization."""
    import hashlib
    import json

    _id = getattr(package, "package_id", None) or getattr(package, "id", "")
    canonical = {
        "id": _id,
        "version": package.version,
        "source": package.source,
        "source_type": package.source_type,
        "content": package.content,
        "credential_refs": sorted(package.credential_refs),
        "redacted": package.redacted,
        "parent_id": package.parent_id,
        "transform_type": package.transform_type,
        "created_at": package.created_at,
    }
    serialized = json.dumps(canonical, sort_keys=True, default=str, separators=(",", ":"))
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    logger.debug("ContextPackage checksum computed (id=%s, checksum=%s)", package.id, digest)
    return digest


__all__ = ["ContextPackage"]
