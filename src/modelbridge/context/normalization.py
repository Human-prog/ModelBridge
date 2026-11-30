"""Context normalization.

Phase 5, Stage 2: convert supported source formats into the canonical
representation.  Preserves source information and provenance.
"""

from __future__ import annotations

import logging

from modelbridge.contracts.context_v1 import ContextPackage

logger = logging.getLogger(__name__)


class ContextNormalizer:
    """Normalizes incoming context into the canonical ContextPackage form."""

    def normalize(self, package: ContextPackage) -> ContextPackage:
        """Return a normalized copy of the package.

        Currently a pass-through that ensures content keys are sorted and
        source_type is a valid ContextSource.  Extended per source adapter.
        """
        # Ensure content is a dict (already validated at ingestion)
        if not isinstance(package.content, dict):
            raise ValueError("content must be a dict")
        # Canonicalize: sort content keys for deterministic checksums
        normalized_content = dict(sorted(package.content.items()))
        return ContextPackage(
            package_id=package.package_id,
            version=package.version,
            source=package.source,
            source_type=package.source_type,
            source_platform=package.source_platform,
            source_model=package.source_model,
            source_agent=package.source_agent,
            destination_agent=package.destination_agent,
            destination_platform=package.destination_platform,
            destination_model=package.destination_model,
            task_id=package.task_id,
            content=normalized_content,
            credential_refs=set(package.credential_refs),
            redacted=package.redacted,
            parent_id=package.parent_id,
            transform_type=package.transform_type,
            created_at=package.created_at,
        )
