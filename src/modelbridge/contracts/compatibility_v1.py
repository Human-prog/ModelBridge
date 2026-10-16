"""Compatibility contract, schema version 1.

The compatibility engine evaluates whether a provider, a model and a
destination platform can be connected.  Its result distinguishes six states;
in particular ``UNKNOWN_UNTESTED`` is never collapsed into ``UNSUPPORTED``.
The evaluation itself lives in :mod:`modelbridge.core.compatibility`; this
module defines the vocabulary and the recorded outcome.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION: Literal[1] = 1


class _ContractModel(BaseModel):
    """Shared base for serialized data: immutable and strict about extra fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class CompatibilityStatus(StrEnum):
    """Overall assessment of a provider/model/platform combination.

    Severity order, most severe first: ``MISCONFIGURED``, ``UNSUPPORTED``,
    ``TEMPORARILY_UNAVAILABLE``, ``UNKNOWN_UNTESTED``,
    ``COMPATIBLE_WITH_LIMITATIONS``, ``VERIFIED_COMPATIBLE``.  The overall
    status is the most severe effect produced by the evaluation findings.
    """

    VERIFIED_COMPATIBLE = "verified_compatible"
    COMPATIBLE_WITH_LIMITATIONS = "compatible_with_limitations"
    UNSUPPORTED = "unsupported"
    UNKNOWN_UNTESTED = "unknown_untested"
    TEMPORARILY_UNAVAILABLE = "temporarily_unavailable"
    MISCONFIGURED = "misconfigured"


class CompatibilityFinding(_ContractModel):
    """One observation about a combination, with the status it implies.

    ``code`` is a stable machine-readable identifier (for example
    ``platform.provider_type_unsupported``); ``message`` is human-readable and
    must already be redacted.
    """

    code: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=2048)
    effect: CompatibilityStatus
    schema_version: Literal[1] = SCHEMA_VERSION


class CompatibilityAssessment(_ContractModel):
    """Recorded result of one compatibility evaluation."""

    status: CompatibilityStatus
    provider_id: str = Field(min_length=1, max_length=128)
    model_id: str = Field(min_length=1, max_length=256)
    platform_id: str = Field(min_length=1, max_length=128)
    profile_id: str | None = Field(default=None, max_length=64)
    findings: tuple[CompatibilityFinding, ...] = ()
    limitations: tuple[str, ...] = ()
    """Short human-readable statements of what the combination cannot do."""
    assessed_at: datetime
    schema_version: Literal[1] = SCHEMA_VERSION
