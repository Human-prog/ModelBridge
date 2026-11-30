"""Context ingestion.

Phase 5, Stage 1: receive context from a source agent, validate the
incoming payload, identify the source adapter and representation.
"""

from __future__ import annotations

import logging
from typing import Any

from modelbridge.contracts.context_v1 import ContextPackage, ContextSource

logger = logging.getLogger(__name__)


class ContextIngestionError(Exception):
    """Raised when an incoming context payload cannot be ingested."""


class ContextIngester:
    """Validates and wraps incoming context payloads."""

    def ingest(
        self,
        *,
        source: str,
        source_type: str,
        content: dict[str, Any],
        source_platform: str = "",
        source_model: str = "",
        source_agent: str = "",
        credential_refs: set[str] | None = None,
    ) -> ContextPackage:
        """Validate and create a canonical ContextPackage from raw input."""
        if not source:
            raise ContextIngestionError("source is required")
        if not source_type:
            raise ContextIngestionError("source_type is required")
        if not isinstance(content, dict):
            raise ContextIngestionError("content must be a dict")

        try:
            src = ContextSource(source_type)
        except ValueError:
            src = ContextSource.MIXED  # unknown types default to mixed

        package = ContextPackage(
            source=source,
            source_type=src,
            content=content,
            source_platform=source_platform,
            source_model=source_model,
            source_agent=source_agent,
            credential_refs=credential_refs or set(),
        )
        logger.info("Context ingested: %s (source=%s)", package.package_id, source)
        return package
