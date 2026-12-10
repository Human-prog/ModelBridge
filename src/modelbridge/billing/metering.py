"""Billing metering for self-hosted ModelBridge installs.

Tracks per-workspace API/resource usage so consulting/support offers can be
metered against actual consumption.  This is a metering hook only -- no
charging, no SaaS, no vendor-operated backend.  Free tier remains self-hosted
open source; paid is consulting/support for self-hosted installs.
"""

from __future__ import annotations

import base64
import hashlib
from datetime import UTC, datetime
from typing import Any

from modelbridge.persistence.storage import StorageEngine

_USAGE_COLLECTION = "usage"


class MeteringService:
    """Record and query per-workspace usage metering."""

    def __init__(self, storage: StorageEngine) -> None:
        self._storage = storage

    # -- write -----------------------------------------------------------

    def record_usage(
        self,
        workspace_id: str,
        metric: str,
        quantity: int = 1,
        principal_id: str | None = None,
    ) -> dict[str, Any]:
        """Record a usage event for a workspace.

        Args:
            workspace_id: Workspace the usage is attributed to.
            metric: Metered metric name (e.g. ``api_calls``, ``projects``).
            quantity: Amount consumed (default 1).
            principal_id: Authenticated principal responsible, if known.

        Returns:
            The stored usage record.
        """
        record_id = (
            base64.urlsafe_b64encode(
                hashlib.sha256(
                    f"modelbridge:usage:{workspace_id}:{metric}:{datetime.now(UTC).isoformat()}".encode()
                ).digest()
            )
            .decode()
            .rstrip("=")
        )

        record: dict[str, Any] = {
            "id": record_id,
            "workspace_id": workspace_id,
            "metric": metric,
            "quantity": int(quantity),
            "recorded_at": datetime.now(UTC).isoformat(),
        }
        if principal_id:
            record["principal_id"] = principal_id

        self._storage.write_record(_USAGE_COLLECTION, record_id, record)
        return record

    # -- read ------------------------------------------------------------

    def get_usage(
        self,
        workspace_id: str,
        metric: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return usage records for a workspace, optionally filtered by metric."""
        records = self._storage.list_records(_USAGE_COLLECTION)
        out = [r for r in records if r.get("workspace_id") == workspace_id]
        if metric is not None:
            out = [r for r in out if r.get("metric") == metric]
        out.sort(key=lambda r: r.get("recorded_at", ""))
        return out

    def get_total(self, workspace_id: str, metric: str) -> int:
        """Sum of ``quantity`` for a workspace/metric."""
        return sum(int(r.get("quantity", 0)) for r in self.get_usage(workspace_id, metric=metric))
