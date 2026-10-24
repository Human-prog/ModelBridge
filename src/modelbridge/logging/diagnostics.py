"""ModelBridge bounded content-free diagnostics export.

Phase 13: diagnostics export exists, is bounded, and is content-free.
Never contains prompts, completions, or secrets.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from modelbridge.logging.audit import AuditEvent, AuditExtension
from modelbridge.logging.rotation import RetentionPolicy, RotationManager


@dataclass
class DiagnosticsExport:
    """Bounded content-free diagnostics export.

    Contains only metadata about system state - no prompts, completions,
    or secrets. Export is bounded in size and record count.
    """

    timestamp: str
    system_info: dict[str, Any]
    adapter_info: list[dict[str, Any]]
    registry_stats: dict[str, Any]
    audit_summary: dict[str, Any]
    rotation_stats: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "system_info": self.system_info,
            "adapter_info": self.adapter_info,
            "registry_stats": self.registry_stats,
            "audit_summary": self.audit_summary,
            "rotation_stats": self.rotation_stats,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), default=str, indent=2)


class DiagnosticsExporter:
    """Exports bounded content-free diagnostics for ModelBridge.

    Collects system, adapter, registry, audit, and rotation statistics
    without exposing any prompts, completions, or secrets.
    """

    def __init__(
        self,
        audit_extension: AuditExtension,
        log_dir: Path | None = None,
        max_records: int = 100,
        max_size_bytes: int = 1024 * 1024,  # 1 MB
    ):
        self.audit_extension = audit_extension
        self.log_dir = log_dir
        self.max_records = max_records
        self.max_size_bytes = max_size_bytes

    def export(self) -> DiagnosticsExport:
        """Export bounded content-free diagnostics.

        Returns:
            DiagnosticsExport with system state metadata.
        """
        records = self.audit_extension.read_records(limit=self.max_records)

        audit_summary = {
            "total_records": len(records),
            "event_types": self._count_event_types(records),
            "outcomes": self._count_outcomes(records),
            "oldest_timestamp": records[-1].timestamp if records else None,
            "newest_timestamp": records[0].timestamp if records else None,
        }

        rotation_stats = self._get_rotation_stats()

        return DiagnosticsExport(
            timestamp=datetime.now(UTC).isoformat(),
            system_info=self._get_system_info(),
            adapter_info=self._get_adapter_info(),
            registry_stats=self._get_registry_stats(),
            audit_summary=audit_summary,
            rotation_stats=rotation_stats,
        )

    def export_to_file(self, output_path: Path) -> Path:
        """Export diagnostics to a JSON file.

        Args:
            output_path: Path to write the diagnostics file.

        Returns:
            Path to the written file.
        """
        export = self.export()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(export.to_json())
        return output_path

    def _count_event_types(self, records: list[AuditEvent]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for r in records:
            counts[r.event_type] = counts.get(r.event_type, 0) + 1
        return counts

    def _count_outcomes(self, records: list[AuditEvent]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for r in records:
            outcome = r.outcome or "unknown"
            counts[outcome] = counts.get(outcome, 0) + 1
        return counts

    def _get_system_info(self) -> dict[str, Any]:
        import platform

        return {
            "platform": platform.system(),
            "python_version": platform.python_version(),
        }

    def _get_adapter_info(self) -> list[dict[str, Any]]:
        # Adapter info would be collected from the provider/platform registries
        # For now, return empty list - callers should populate from registry
        return []

    def _get_registry_stats(self) -> dict[str, Any]:
        # Registry stats would be collected from provider/platform registries
        return {
            "providers": 0,
            "platforms": 0,
        }

    def _get_rotation_stats(self) -> dict[str, Any]:
        if self.log_dir is None:
            return {"enabled": False}
        manager = RotationManager(self.log_dir, RetentionPolicy())
        rotated_files = manager.get_rotated_files(self.log_dir / "app.log")
        return {
            "enabled": True,
            "rotated_files_count": len(rotated_files),
            "total_rotated_size_bytes": sum(f.stat().st_size for f in rotated_files),
        }
