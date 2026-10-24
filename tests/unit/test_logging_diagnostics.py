"""Unit tests for logging diagnostics export (Phase 13)."""

from __future__ import annotations

from pathlib import Path

from modelbridge.logging.audit import AuditExtension
from modelbridge.logging.diagnostics import DiagnosticsExport, DiagnosticsExporter


class TestDiagnosticsExport:
    def test_to_dict(self) -> None:
        export = DiagnosticsExport(
            timestamp="2026-01-01T00:00:00Z",
            system_info={"platform": "Windows"},
            adapter_info=[],
            registry_stats={"providers": 2},
            audit_summary={"total_records": 5},
            rotation_stats={"enabled": True},
        )
        d = export.to_dict()
        assert d["timestamp"] == "2026-01-01T00:00:00Z"
        assert d["system_info"]["platform"] == "Windows"
        assert d["adapter_info"] == []
        assert d["registry_stats"]["providers"] == 2
        assert d["audit_summary"]["total_records"] == 5
        assert d["rotation_stats"]["enabled"] is True

    def test_to_json(self) -> None:
        export = DiagnosticsExport(
            timestamp="2026-01-01T00:00:00Z",
            system_info={},
            adapter_info=[],
            registry_stats={},
            audit_summary={},
            rotation_stats={},
        )
        import json

        data = json.loads(export.to_json())
        assert data["timestamp"] == "2026-01-01T00:00:00Z"


class TestDiagnosticsExporter:
    def test_export_creates_valid_structure(self, tmp_path: Path) -> None:
        ext = AuditExtension(log_path=str(tmp_path / "audit.jsonl"))
        exporter = DiagnosticsExporter(ext, log_dir=tmp_path)
        export = exporter.export()
        assert export.timestamp  # non-empty timestamp
        assert "platform" in export.system_info
        assert "python_version" in export.system_info
        assert isinstance(export.adapter_info, list)
        assert isinstance(export.registry_stats, dict)
        assert isinstance(export.audit_summary, dict)
        assert isinstance(export.rotation_stats, dict)

    def test_export_to_file(self, tmp_path: Path) -> None:
        ext = AuditExtension(log_path=str(tmp_path / "audit.jsonl"))
        exporter = DiagnosticsExporter(ext, log_dir=tmp_path)
        output = tmp_path / "diagnostics.json"
        result_path = exporter.export_to_file(output)
        assert result_path == output
        assert output.exists()
        import json

        data = json.loads(output.read_text(encoding="utf-8"))
        assert "timestamp" in data
        assert "system_info" in data

    def test_audit_summary_counts_event_types(self, tmp_path: Path) -> None:
        ext = AuditExtension(log_path=str(tmp_path / "audit.jsonl"))
        ext.log_routing_decision(
            provider_id="ollama",
            model_id="model-1",
            action="select",
            outcome="success",
        )
        ext.log_routing_decision(
            provider_id="ollama",
            model_id="model-2",
            action="select",
            outcome="failure",
        )
        ext.log_profile_switch(
            provider_id="ollama",
            model_id="model-1",
            platform_id="opencode",
            outcome="success",
        )
        exporter = DiagnosticsExporter(ext, log_dir=tmp_path)
        export = exporter.export()
        summary = export.audit_summary
        assert summary["total_records"] == 3
        assert summary["event_types"]["routing"] == 2
        assert summary["event_types"]["switch"] == 1
        assert summary["outcomes"]["success"] == 2
        assert summary["outcomes"]["failure"] == 1

    def test_no_log_dir_returns_disabled_rotation_stats(self, tmp_path: Path) -> None:
        ext = AuditExtension(log_path=str(tmp_path / "audit.jsonl"))
        exporter = DiagnosticsExporter(ext, log_dir=None)
        export = exporter.export()
        assert export.rotation_stats["enabled"] is False
