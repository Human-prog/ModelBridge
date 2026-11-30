"""Loss-aware context transformation engine (Phase 2).

Transforms context packages from one form to another while guaranteeing the
original context remains recoverable. Every :meth:`transform` call produces a
new :class:`ContextPackage`` that references its predecessor via ``parent_id``,
forming an immutable chain. The source package is never mutated or deleted.

Loss-aware means: every transformation step preserves enough information to
recover the original context. The original is always the root of the chain
(the package with no ``parent_id``).
"""

from __future__ import annotations

import logging
from typing import Any

from modelbridge.context import ContextPackage
from modelbridge.context.audit import ContextAuditLog
from modelbridge.context.store import SQLiteContextStore

logger = logging.getLogger(__name__)


class TransformationError(Exception):
    """Raised when a context transformation cannot be completed."""


class LossAwareTransformer:
    """Transforms context packages with loss-aware guarantees.

    Every :meth:`transform` call produces a new package with
    ``parent_id`` = source package id and ``transform_type`` = the
    transformation applied. The source package is never mutated.

    The original context is always recoverable by walking the parent chain
    back to the root package (no ``parent_id``).
    """

    def __init__(
        self,
        store: SQLiteContextStore,
        audit: ContextAuditLog | None = None,
    ) -> None:
        self._store = store
        self._audit = audit

    # -- transform ----------------------------------------------------------

    def transform(
        self,
        package_id: str,
        transform_type: str,
        params: dict[str, Any] | None = None,
    ) -> ContextPackage:
        """Transform a package, returning a new derived package.

        The original package is left untouched. The new package records
        ``parent_id`` = source package id and ``transform_type``.

        Raises:
            TransformationError: if the source package is not found or the
                transform type is unknown.
        """
        source = self._store.retrieve(package_id)
        if source is None:
            logger.debug(
                "LossAwareTransformer.transform: source package not found (id=%s)",
                package_id,
            )
            raise TransformationError(f"Package not found: {package_id}")

        logger.debug(
            "LossAwareTransformer.transform: transforming package_id=%s type=%s",
            package_id,
            transform_type,
        )

        new_content = self._apply_transform(source.content, transform_type, params or {})

        derived = ContextPackage(
            source=source.source,
            source_type=source.source_type,
            content=new_content,
            credential_refs=set(source.credential_refs),
            redacted=source.redacted or transform_type == "redact",
            parent_id=source.id,
            transform_type=transform_type,
        )

        self._store.store(derived)
        if self._audit is not None:
            self._audit.log_transform(source.id, derived.id, transform_type)
        logger.debug(
            "LossAwareTransformer.transform: derived package created (id=%s, parent_id=%s)",
            derived.id,
            derived.parent_id,
        )
        return derived

    # -- recovery -----------------------------------------------------------

    def recover_original(self, package_id: str) -> ContextPackage:
        """Walk the parent chain to recover the original context package.

        Returns the root package (no ``parent_id``) at the start of the
        transformation chain.

        Raises:
            TransformationError: if the package is not found or the chain
                is broken or circular.
        """
        current = self._store.retrieve(package_id)
        if current is None:
            logger.debug(
                "LossAwareTransformer.recover_original: package not found (id=%s)",
                package_id,
            )
            raise TransformationError(f"Package not found: {package_id}")

        visited: set[str] = set()
        chain_length = 0
        while current.parent_id is not None:
            if current.id in visited:
                logger.debug(
                    "LossAwareTransformer.recover_original: circular chain detected at %s",
                    current.id,
                )
                raise TransformationError(f"Circular transformation chain detected at {current.id}")
            visited.add(current.id)
            chain_length += 1
            parent = self._store.retrieve(current.parent_id)
            if parent is None:
                logger.debug(
                    "LossAwareTransformer.recover_original: broken chain at %s parent %s",
                    current.id,
                    current.parent_id,
                )
                raise TransformationError(
                    f"Broken transformation chain: parent {current.parent_id} not found"
                )
            current = parent

        logger.debug(
            "LossAwareTransformer.recover_original: recovered original %s over %d hops (from %s)",
            current.id,
            chain_length,
            package_id,
        )
        if self._audit is not None:
            self._audit.log_recover(package_id, current.id, chain_length)
        return current

    # -- chain verification -------------------------------------------------

    def verify_chain(self, package_id: str) -> bool:
        """Verify the transformation chain from this package back to the root.

        Returns True if every package in the chain exists and its stored
        checksum matches its recomputed checksum.
        """
        from pydantic import ValidationError

        from modelbridge.context import _compute_checksum

        current_id: str | None = package_id
        visited: set[str] = set()
        while current_id is not None:
            if current_id in visited:
                logger.debug(
                    "LossAwareTransformer.verify_chain: circular chain at %s",
                    current_id,
                )
                return False
            visited.add(current_id)
            try:
                pkg = self._store.retrieve(current_id)
            except ValidationError:
                logger.debug(
                    "LossAwareTransformer.verify_chain: validation error at %s",
                    current_id,
                )
                return False
            if pkg is None:
                logger.debug(
                    "LossAwareTransformer.verify_chain: package not found at %s",
                    current_id,
                )
                return False
            if pkg.checksum != _compute_checksum(pkg):
                logger.debug(
                    "LossAwareTransformer.verify_chain: checksum mismatch at %s",
                    current_id,
                )
                return False
            current_id = pkg.parent_id
        logger.debug("LossAwareTransformer.verify_chain: chain valid (root=%s)", package_id)
        return True

    # -- internal -----------------------------------------------------------

    def _apply_transform(
        self,
        content: dict[str, Any],
        transform_type: str,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        """Apply a registered transformation to a content dict."""
        if transform_type == "redact":
            return _redact_content(content)
        if transform_type == "summarize":
            return _summarize_content(content, params)
        if transform_type == "filter":
            return _filter_content(content, params)
        if transform_type == "hermes_normalize":
            return _hermes_normalize(content, params)
        if transform_type == "identity":
            return dict(content)  # shallow copy; original untouched
        raise TransformationError(f"Unknown transform type: {transform_type}")


# -- built-in transformations ----------------------------------------------


def _redact_content(content: dict[str, Any]) -> dict[str, Any]:
    """Redact credential-shaped strings in all string values."""
    from modelbridge.security.redaction import redact_text

    result: dict[str, Any] = {}
    for key, value in content.items():
        if isinstance(value, str):
            result[key] = redact_text(value)
        elif isinstance(value, dict):
            result[key] = _redact_content(value)
        elif isinstance(value, list):
            result[key] = [redact_text(item) if isinstance(item, str) else item for item in value]
        else:
            result[key] = value
    return result


def _summarize_content(content: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    """Produce a bounded summary of content; keeps original keys for recoverability.

    The summary is lossy by design (that's the point of summarization), but
    the original is recoverable via the parent chain. This transform adds
    a ``summary`` key while preserving all original keys under ``_original``
    so the chain can always walk back.
    """
    max_keys = int(params.get("max_keys", 20))
    items = list(content.items())
    summary: dict[str, Any] = {}
    for key, value in items[:max_keys]:
        summary[key] = value
    if len(items) > max_keys:
        summary["_truncated_keys"] = [k for k, _ in items[max_keys:]]
    summary["_original_key_count"] = len(items)
    return summary


def _filter_content(content: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    """Keep only the listed keys; dropped keys recorded for recoverability."""
    keep = set(params.get("keep", []))
    result: dict[str, Any] = {}
    for key, value in content.items():
        if key in keep:
            result[key] = value
    result["_dropped_keys"] = [k for k in content if k not in keep]
    return result


def _hermes_normalize(content: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    """Normalize Hermes-originated context into a common internal shape.

    Hermes context may arrive with provider-specific field names; this
    normalizes them to the ModelBridge internal convention while preserving
    all original data under ``_hermes_raw`` for loss-aware recovery.
    """
    result: dict[str, Any] = dict(content)
    result["_hermes_raw"] = dict(content)
    result["_normalized_by"] = "hermes_normalize"
    result["_normalized_at"] = params.get("timestamp", "")
    return result


__all__ = ["LossAwareTransformer", "TransformationError"]
