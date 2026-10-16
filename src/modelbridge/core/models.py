"""Durable model discovery registry (Phase 4).

The registry is the durable memory of what has been discovered from providers
(contract: ``contracts/model_v1.py``).  It exists so later phases (routing,
selection, the local API) can answer "what models do I have, from where, and
how fresh is that knowledge" without re-contacting every provider, and so a
provider outage degrades gracefully instead of losing knowledge.

Semantics:

* **Refresh is incremental.**  A refresh re-discovers from the given adapters
  and merges by ``(provider_id, model_id)``: new models are added, changed
  facts (detected through the record fingerprint) update the record, unchanged
  facts only advance ``last_seen_at``.  Running it twice in a row produces no
  spurious adds or updates.
* **Absences stay unknown.**  The registry stores exactly the capability
  states the provider reported; it never infers supported/unsupported from
  absence.
* **Nothing is deleted by a refresh.**  A model that is no longer listed, or a
  provider that cannot be reached, is marked ``stale`` with the reason and
  kept; only an explicit user action could ever remove entries.
* **Corruption is surfaced.**  A broken registry raises
  :class:`ModelRegistryError` naming the file; the documented rebuild path is
  to move the file away and run ``modelbridge models refresh`` again.

Writes are atomic (temporary file + ``os.replace``), like the profile store.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from modelbridge.contracts.model_v1 import ModelRecord, ModelRegistryDocument
from modelbridge.contracts.provider_v1 import HealthStatus, ModelDescriptor
from modelbridge.core.errors import ModelBridgeError, ModelRegistryError, UnknownModelError
from modelbridge.providers.base import ProviderAdapter
from modelbridge.security.redaction import redact_exception, redact_text
from modelbridge.utils.files import atomic_write_bytes, sha256_hex

_REBUILD_HINT = "to rebuild, move the file away and run 'modelbridge models refresh'"


@dataclass(frozen=True, slots=True)
class ProviderRefreshResult:
    """What one provider contributed to a refresh."""

    provider_id: str
    ok: bool
    added: tuple[ModelRecord, ...]
    updated: tuple[ModelRecord, ...]
    unchanged: int
    marked_stale: tuple[ModelRecord, ...]
    error: str | None
    """Redacted failure detail when ``ok`` is False, else ``None``."""


@dataclass(frozen=True, slots=True)
class RefreshReport:
    """Outcome of a registry refresh across one or more providers."""

    refreshed_at: datetime
    results: tuple[ProviderRefreshResult, ...]

    @property
    def succeeded(self) -> tuple[ProviderRefreshResult, ...]:
        return tuple(result for result in self.results if result.ok)

    @property
    def failed(self) -> tuple[ProviderRefreshResult, ...]:
        return tuple(result for result in self.results if not result.ok)

    def totals(self) -> tuple[int, int, int, int]:
        """Return ``(added, updated, unchanged, newly_stale)`` across providers."""
        return (
            sum(len(result.added) for result in self.results),
            sum(len(result.updated) for result in self.results),
            sum(result.unchanged for result in self.results),
            sum(len(result.marked_stale) for result in self.results),
        )


def _fingerprint(descriptor: ModelDescriptor) -> str:
    """Return a stable SHA-256 over the discovered facts of *descriptor*."""
    payload = {
        "display_name": descriptor.display_name,
        "size_bytes": descriptor.size_bytes,
        "digest": descriptor.digest,
        "modified_at": descriptor.modified_at.isoformat() if descriptor.modified_at else None,
        "capabilities": sorted(
            (capability.value, state.value)
            for capability, state in descriptor.capabilities.capabilities.items()
        ),
        "attributes": sorted(descriptor.attributes.items()),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return sha256_hex(canonical.encode("utf-8"))


def _fact_updates(descriptor: ModelDescriptor, *, source: str, fingerprint: str) -> dict[str, Any]:
    return {
        "display_name": descriptor.display_name,
        "size_bytes": descriptor.size_bytes,
        "digest": descriptor.digest,
        "modified_at": descriptor.modified_at,
        "capabilities": descriptor.capabilities,
        "attributes": descriptor.attributes,
        "source": source,
        "fingerprint": fingerprint,
    }


def _sort_key(record: ModelRecord) -> tuple[str, str, str, str]:
    return (
        record.provider_id.casefold(),
        record.provider_id,
        record.model_id.casefold(),
        record.model_id,
    )


class ModelRegistry:
    """Read/write access to the durable model discovery registry."""

    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def path(self) -> Path:
        """Location of the registry file (created by the first refresh)."""
        return self._path

    def load(self) -> list[ModelRecord]:
        """Return every recorded model, ordered by provider and model id.

        Raises:
            ModelRegistryError: when the file exists but cannot be read or does
                not validate as a registry document; a broken registry is
                never treated as empty and never rewritten implicitly.
        """
        try:
            text = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            if self._path.parent.is_file():
                raise ModelRegistryError(
                    f"{self._path}: cannot be read (a file exists where its directory should be)"
                ) from None
            return []
        except OSError as exc:
            raise ModelRegistryError(f"{self._path}: cannot be read ({exc})") from exc
        except UnicodeDecodeError as exc:
            raise ModelRegistryError(f"{self._path}: is not valid UTF-8") from exc
        try:
            document = ModelRegistryDocument.model_validate_json(text)
        except ValidationError as exc:
            errors = exc.errors()
            first = errors[0]["msg"] if errors else "validation failed"
            raise ModelRegistryError(
                f"{self._path}: not a valid model registry ({exc.error_count()} validation "
                f"error(s); first: {first}); {_REBUILD_HINT}"
            ) from exc
        return sorted(document.models, key=_sort_key)

    def save(self, records: Sequence[ModelRecord]) -> None:
        """Atomically write *records* as the registry document.

        Raises:
            ModelRegistryError: for duplicate entries or write failures.
        """
        ordered = sorted(records, key=_sort_key)
        try:
            document = ModelRegistryDocument(models=tuple(ordered))
        except ValidationError as exc:
            raise ModelRegistryError(
                f"refusing to save an invalid model registry: {redact_exception(exc)}"
            ) from exc
        payload = (document.model_dump_json(indent=2) + "\n").encode("utf-8")
        try:
            atomic_write_bytes(self._path, payload)
        except OSError as exc:
            raise ModelRegistryError(f"{self._path}: cannot be written ({exc})") from exc

    def find(self, provider_id: str, model_id: str) -> ModelRecord:
        """Return the recorded model exactly matching the identifiers.

        Raises:
            UnknownModelError: when the registry has no such entry.
            ModelRegistryError: when the registry cannot be read.
        """
        for record in self.load():
            if record.provider_id == provider_id and record.model_id == model_id:
                return record
        raise UnknownModelError(provider_id, model_id)

    def refresh(
        self,
        adapters: Sequence[ProviderAdapter],
        *,
        now: datetime | None = None,
    ) -> RefreshReport:
        """Re-discover from *adapters* and merge the results into the registry.

        The registry is read once and written once.  For every adapter:

        * a reachable provider with a working listing adds/updates/confirms
          its models;
        * a provider that cannot be reached (or whose listing fails) has its
          recorded models marked stale with the redacted reason - facts are
          untouched and nothing is deleted;
        * models the provider no longer lists are marked stale ("not listed").

        Returns:
            A report with per-provider counts and the redacted failure detail
            for providers that could not be refreshed.

        Raises:
            ModelRegistryError: when the registry cannot be read or written.
        """
        refreshed_at = now or datetime.now(UTC)
        records = {(record.provider_id, record.model_id): record for record in self.load()}
        results: list[ProviderRefreshResult] = []
        dirty = False

        for adapter in adapters:
            provider_id = adapter.provider_id
            existing = {key: record for key, record in records.items() if key[0] == provider_id}
            try:
                health = adapter.health_check()
            except ModelBridgeError as exc:
                detail = redact_exception(exc)
                result = self._mark_provider_stale(
                    records,
                    provider_id=provider_id,
                    detail=f"health check failed: {detail}",
                    refreshed_at=refreshed_at,
                )
                results.append(result)
                dirty = dirty or bool(result.marked_stale)
                continue
            if health.status is not HealthStatus.REACHABLE:
                detail = redact_text(
                    f"{health.status.value}: {health.message}"
                    if health.message
                    else health.status.value
                )
                result = self._mark_provider_stale(
                    records,
                    provider_id=provider_id,
                    detail=f"not reachable ({detail})",
                    refreshed_at=refreshed_at,
                )
                results.append(result)
                dirty = dirty or bool(result.marked_stale)
                continue
            try:
                descriptors = adapter.list_models()
            except ModelBridgeError as exc:
                detail = redact_exception(exc)
                result = self._mark_provider_stale(
                    records,
                    provider_id=provider_id,
                    detail=f"model listing failed: {detail}",
                    refreshed_at=refreshed_at,
                )
                results.append(result)
                dirty = dirty or bool(result.marked_stale)
                continue

            source = _source_of(adapter)
            added: list[ModelRecord] = []
            updated: list[ModelRecord] = []
            unchanged = 0
            seen: set[tuple[str, str]] = set()
            for descriptor in descriptors:
                key = (provider_id, descriptor.model_id)
                seen.add(key)
                fingerprint = _fingerprint(descriptor)
                previous = records.get(key)
                if previous is None:
                    record = ModelRecord(
                        model_id=descriptor.model_id,
                        provider_id=provider_id,
                        **_fact_updates(descriptor, source=source, fingerprint=fingerprint),
                        first_seen_at=refreshed_at,
                        last_seen_at=refreshed_at,
                        stale=False,
                        stale_reason=None,
                    )
                    added.append(record)
                elif previous.fingerprint != fingerprint:
                    record = previous.model_copy(
                        update={
                            **_fact_updates(descriptor, source=source, fingerprint=fingerprint),
                            "last_seen_at": refreshed_at,
                            "stale": False,
                            "stale_reason": None,
                        }
                    )
                    updated.append(record)
                else:
                    record = previous.model_copy(
                        update={
                            "last_seen_at": refreshed_at,
                            "stale": False,
                            "stale_reason": None,
                        }
                    )
                    unchanged += 1
                records[key] = record

            marked_stale: list[ModelRecord] = []
            for key, record in existing.items():
                if key in seen or record.stale:
                    continue
                stale_record = record.model_copy(
                    update={
                        "stale": True,
                        "stale_reason": redact_text(
                            f"not listed by provider {provider_id!r} during the refresh "
                            f"at {refreshed_at.isoformat()}"
                        )[:512],
                    }
                )
                records[key] = stale_record
                marked_stale.append(stale_record)

            results.append(
                ProviderRefreshResult(
                    provider_id=provider_id,
                    ok=True,
                    added=tuple(added),
                    updated=tuple(updated),
                    unchanged=unchanged,
                    marked_stale=tuple(marked_stale),
                    error=None,
                )
            )
            dirty = dirty or bool(added or updated or marked_stale) or unchanged > 0

        if dirty:
            self.save(sorted(records.values(), key=_sort_key))
        return RefreshReport(refreshed_at=refreshed_at, results=tuple(results))

    @staticmethod
    def _mark_provider_stale(
        records: dict[tuple[str, str], ModelRecord],
        *,
        provider_id: str,
        detail: str,
        refreshed_at: datetime,
    ) -> ProviderRefreshResult:
        marked: list[ModelRecord] = []
        for key, record in records.items():
            if key[0] != provider_id or record.stale:
                continue
            stale_record = record.model_copy(
                update={
                    "stale": True,
                    "stale_reason": redact_text(
                        f"provider {provider_id!r} could not be refreshed at "
                        f"{refreshed_at.isoformat()} ({detail})"
                    )[:512],
                }
            )
            records[key] = stale_record
            marked.append(stale_record)
        return ProviderRefreshResult(
            provider_id=provider_id,
            ok=False,
            added=(),
            updated=(),
            unchanged=0,
            marked_stale=tuple(marked),
            error=redact_text(detail)[:2048],
        )


def _source_of(adapter: ProviderAdapter) -> str:
    """Describe where an adapter's facts come from (provider + endpoint)."""
    try:
        descriptor = adapter.discover()
    except ModelBridgeError:
        return adapter.provider_id
    return f"{adapter.provider_id} @ {descriptor.endpoint.base_url}"
