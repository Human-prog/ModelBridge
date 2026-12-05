"""M4.5 Health & Observability for integrations.

Orchestrates health checks across registered connectors, aggregates results
into a report, and records each probe in the redacted audit log so
connectivity history is observable without leaking credential material.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from modelbridge.contracts.connector_v1 import ConnectorHealth
from modelbridge.contracts.operation_v1 import (
    OperationOutcome,
    OperationPhase,
    OperationType,
)
from modelbridge.integration.connectors import ConnectorRegistry
from modelbridge.security.audit import AuditEvent, AuditLog


@dataclass
class HealthReport:
    """Aggregated health of all registered connectors.

    ``connectors`` maps connector id to its last probed :class:`ConnectorHealth`.
    ``overall`` is ``healthy`` when every probed connector is reachable,
    ``degraded`` when at least one is unreachable, and ``unknown`` when none
    have been probed yet.
    """

    checked_at: str
    connectors: dict[str, ConnectorHealth] = field(default_factory=dict)
    healthy: int = 0
    degraded: int = 0
    unknown: int = 0

    @property
    def overall(self) -> str:
        total_probed = self.healthy + self.degraded
        if total_probed == 0:
            return "unknown"
        if self.degraded:
            return "degraded"
        return "healthy"

    def summary(self) -> dict[str, Any]:
        return {
            "checked_at": self.checked_at,
            "overall": self.overall,
            "connectors": {
                cid: health.model_dump(mode="json")
                for cid, health in self.connectors.items()
            },
            "counts": {
                "healthy": self.healthy,
                "degraded": self.degraded,
                "unknown": self.unknown,
            },
        }


class HealthService:
    """Run health checks across connectors and record them in the audit log.

    Parameters
    ----------
    registry:
        Connector registry supplying the adapters to probe.
    audit_log:
        Optional audit log.  When provided, every health-check run appends a
        redacted :class:`AuditEvent`; when omitted, checks run without audit.
    app_version:
        Application version stamped on each audit event.
    """

    def __init__(
        self,
        registry: ConnectorRegistry,
        audit_log: AuditLog | None = None,
        app_version: str = "modelbridge-1.0.0",
    ) -> None:
        self._registry = registry
        self._audit_log = audit_log
        self._app_version = app_version

    def check_all(self) -> HealthReport:
        """Probe every registered connector and aggregate the results."""
        checked_at = datetime.now(UTC).isoformat()
        report = HealthReport(checked_at=checked_at)

        for adapter in self._registry.all():
            cid = adapter.connector_id
            health = self._registry.refresh_health(cid)
            if health is None:
                continue
            report.connectors[cid] = health
            if health.reachable:
                report.healthy += 1
            else:
                report.degraded += 1

        report.unknown = max(0, len(self._registry.all()) - len(report.connectors))
        self._record_audit(report)
        return report

    def check_one(self, connector_id: str) -> ConnectorHealth | None:
        """Refresh health for a single connector and record the result."""
        health = self._registry.refresh_health(connector_id)
        if health is not None:
            self._record_audit_one(connector_id, health)
        return health

    # -- audit ----------------------------------------------------------

    def _record_audit(self, report: HealthReport) -> None:
        if self._audit_log is None:
            return
        unreachable = [
            cid for cid, h in report.connectors.items() if not h.reachable
        ]
        message = (
            f"health check of {len(report.connectors)} connector(s); "
            f"{report.healthy} reachable, {report.degraded} unreachable"
        )
        diagnostics = tuple(
            f"{cid}: {h.message or 'no detail'}"
            for cid, h in report.connectors.items()
        )
        event = AuditEvent(
            operation_id=self._op_id("health-check-all"),
            operation_type=OperationType.HEALTH_CHECK,
            outcome=(
                OperationOutcome.SUCCESS
                if not unreachable
                else OperationOutcome.FAILURE
            ),
            phase_reached=OperationPhase.VERIFY,
            message=message,
            diagnostics=diagnostics,
            app_version=self._app_version,
        )
        self._audit_log.append(event)

    def _record_audit_one(
        self, connector_id: str, health: ConnectorHealth
    ) -> None:
        if self._audit_log is None:
            return
        outcome = (
            OperationOutcome.SUCCESS
            if health.reachable
            else OperationOutcome.FAILURE
        )
        diagnostics = (health.message,) if health.message else ()
        event = AuditEvent(
            operation_id=self._op_id(f"health-check-{connector_id}"),
            operation_type=OperationType.HEALTH_CHECK,
            outcome=outcome,
            phase_reached=OperationPhase.VERIFY,
            message=(
                f"health check of connector {connector_id!r}: "
                f"{'reachable' if health.reachable else 'unreachable'}"
            ),
            diagnostics=diagnostics,
            app_version=self._app_version,
        )
        self._audit_log.append(event)

    @staticmethod
    def _op_id(prefix: str) -> str:
        import uuid

        return f"{prefix}-{uuid.uuid4().hex[:8]}"


__all__ = ["HealthReport", "HealthService"]
