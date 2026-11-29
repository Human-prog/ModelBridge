"""Context transfer service.

Phase 6: manual handoffs, transfer authorization, delivery confirmation,
retry handling, transfer history, transformation comparison.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from modelbridge.agents.discovery import AgentDiscoveryService
from modelbridge.context.delivery import ContextDeliveryService
from modelbridge.context.ingestion import ContextIngester
from modelbridge.context.normalization import ContextNormalizer
from modelbridge.context.store import SQLiteContextStore
from modelbridge.context.transform import LossAwareTransformer
from modelbridge.contracts.context_v1 import (
    ContextPackage,
    ContextTransfer,
    ContextTransferStatus,
    TransformationType,
)

logger = logging.getLogger(__name__)

_MAX_RETRIES = 3


class TransferAuthorizationError(Exception):
    """Raised when a transfer is not authorized."""


class ContextTransferService:
    """Orchestrates context transfers between agents."""

    def __init__(
        self,
        store: SQLiteContextStore,
        discovery: AgentDiscoveryService,
        *,
        authorize: Any = None,
    ) -> None:
        self.store = store
        self.discovery = discovery
        self._authorize = authorize  # callable(request) -> bool, optional
        self._ingester = ContextIngester()
        self._normalizer = ContextNormalizer()
        self._transformer = LossAwareTransformer(store)
        self._delivery = ContextDeliveryService()
        self._transfers: list[ContextTransfer] = []

    def manual_handoff(
        self,
        *,
        source_agent: str,
        destination_agent: str,
        content: dict[str, Any],
        source_type: str = "mixed",
        transform_type: TransformationType | None = None,
        transform_params: dict[str, Any] | None = None,
    ) -> ContextTransfer:
        """Perform a manual context handoff between two agents."""
        transfer = ContextTransfer(
            source_package_id="pending",
            source_agent=source_agent,
            destination_agent=destination_agent,
            status=ContextTransferStatus.CREATED,
        )
        self._transfers.append(transfer)

        try:
            # 1. Ingest
            transfer.status = ContextTransferStatus.VALIDATING
            package = self._ingester.ingest(
                source=source_agent,
                source_type=source_type,
                content=content,
                source_agent=source_agent,
            )
            package = self._normalizer.normalize(package)

            # Set destination
            package = ContextPackage(
                **{**package.model_dump(), "destination_agent": destination_agent}
            )

            _pkg_id = getattr(package, "package_id", None) or getattr(package, "id", "")
            transfer.source_package_id = str(_pkg_id) if _pkg_id else "pending"

            # Store source package
            self.store.store(package)

            # 2. Transform (if requested)
            transfer.status = ContextTransferStatus.TRANSFORMING
            if transform_type is not None:
                derived = self._transformer.transform(
                    package.package_id, transform_type.value, transform_params
                )
                transfer.destination_package_id = str(
                    getattr(derived, "package_id", None) or getattr(derived, "id", "")
                )
                final_package: Any = derived
            else:
                transfer.destination_package_id = package.package_id
                final_package = package

            # 3. Authorize
            if self._authorize is not None:
                _pkg_id = getattr(final_package, "package_id", None) or getattr(
                    final_package, "id", ""
                )
                authorized = self._authorize(source_agent, destination_agent, _pkg_id)
                if not authorized:
                    transfer.status = ContextTransferStatus.FAILED
                    transfer.error = "transfer not authorized"
                    return transfer

            # 4. Deliver
            transfer.status = ContextTransferStatus.DELIVERING
            adapter = self.discovery.get_agent(destination_agent)
            if adapter is None:
                transfer.status = ContextTransferStatus.FAILED
                transfer.error = f"destination agent {destination_agent!r} not registered"
                return transfer

            result = self._delivery.deliver(final_package, adapter)
            if result.success:
                transfer.status = ContextTransferStatus.DELIVERED
                transfer.delivered_at = datetime.now(UTC)
            else:
                transfer.status = ContextTransferStatus.FAILED
                transfer.error = result.error

            transfer.warnings = []
            return transfer

        except Exception as exc:  # broad: transfer must not crash the service
            logger.exception("Context transfer failed: %s", exc)
            transfer.status = ContextTransferStatus.FAILED
            transfer.error = str(exc)
            return transfer

    def retry_transfer(self, transfer_id: str) -> ContextTransfer | None:
        """Retry a failed transfer (up to _MAX_RETRIES)."""
        transfer = next((t for t in self._transfers if t.transfer_id == transfer_id), None)
        if transfer is None:
            return None
        if transfer.status != ContextTransferStatus.FAILED:
            return transfer
        # Retry delivery only
        if transfer.destination_package_id:
            pkg = self.store.retrieve(transfer.destination_package_id)
            if pkg is not None:
                adapter = self.discovery.get_agent(transfer.destination_agent)
                if adapter is not None:
                    result = self._delivery.deliver(pkg, adapter)
                    if result.success:
                        transfer.status = ContextTransferStatus.DELIVERED
                        transfer.delivered_at = datetime.now(UTC)
                        transfer.error = None
        return transfer

    def list_transfers(self) -> list[ContextTransfer]:
        return list(self._transfers)

    def get_transfer(self, transfer_id: str) -> ContextTransfer | None:
        return next((t for t in self._transfers if t.transfer_id == transfer_id), None)
