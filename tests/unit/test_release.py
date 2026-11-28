"""Unit tests for release integrity, SBOM, and acceptance tooling (Phase 20)."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

from modelbridge.release import (
    AcceptanceScript,
    ReleaseArtifact,
    ReleaseChecklist,
    ReleaseIntegrity,
    SBOMGenerator,
    create_release_package,
)


class TestSBOMGenerator:
    def test_parses_dependency_specs(self, tmp_path: Path) -> None:
        (tmp_path / "pyproject.toml").write_bytes(
            b'[project]\nname = "demo"\ndependencies = [\n  "pydantic>=2.0",\n  "httpx<1.0",\n]\n'
        )
        entries = SBOMGenerator(tmp_path).generate()
        by_name = {entry.name: entry for entry in entries}
        assert set(by_name) == {"pydantic", "httpx"}
        assert by_name["pydantic"].version == "2.0"
        assert by_name["pydantic"].purl == "pkg:pypi/pydantic@2.0"
        # No lower bound means the manifest pins nothing: recorded honestly.
        assert by_name["httpx"].version == "unknown"
        assert by_name["httpx"].purl == "pkg:pypi/httpx"

    def test_missing_pyproject_yields_empty(self, tmp_path: Path) -> None:
        assert SBOMGenerator(tmp_path).generate() == []

    def test_real_project_sbom_has_entries(self) -> None:
        project = Path(__file__).resolve().parents[2]
        entries = SBOMGenerator(project).generate()
        assert len(entries) > 0
        for entry in entries:
            assert entry.name
            if entry.purl is not None:
                assert entry.purl.startswith("pkg:pypi/")

    def test_export_to_json_round_trip(self, tmp_path: Path) -> None:
        (tmp_path / "pyproject.toml").write_bytes(b'[project]\ndependencies = ["pydantic>=2.0"]\n')
        generator = SBOMGenerator(tmp_path)
        entries = generator.generate()
        out = tmp_path / "dist" / "sbom.json"
        written = generator.export_to_json(entries, out)
        assert written == out
        data = json.loads(out.read_text(encoding="utf-8"))
        # The export is CycloneDX-compatible, not a bare list.
        assert data["bom_format"] == "cyclonedx"
        assert data["spec_version"] == "1.4"
        assert "metadata" in data
        serialized = json.dumps(data)
        assert "pydantic" in serialized


class TestReleaseIntegrity:
    def test_compute_checksum_matches_sha256(self, tmp_path: Path) -> None:
        artifact = tmp_path / "artifact.bin"
        payload = b"modelbridge release artifact"
        artifact.write_bytes(payload)
        digest = ReleaseIntegrity(tmp_path).compute_checksum(artifact)
        assert digest == hashlib.sha256(payload).hexdigest()

    def test_release_dir_created(self, tmp_path: Path) -> None:
        target = tmp_path / "new-dir"
        ReleaseIntegrity(target)
        assert target.is_dir()

    def test_manifest_shape(self, tmp_path: Path) -> None:
        artifact = tmp_path / "wheel.whl"
        artifact.write_bytes(b"whl-bytes")
        integrity = ReleaseIntegrity(tmp_path)
        artifact_obj = ReleaseArtifact(
            name=artifact.name,
            path=artifact,
            sha256=integrity.compute_checksum(artifact),
            size_bytes=artifact.stat().st_size,
        )
        manifest = integrity.create_manifest([artifact_obj])
        assert manifest["schema_version"] == 1
        assert "generated_at" in manifest
        assert manifest["artifacts"][0]["name"] == "wheel.whl"
        assert len(manifest["artifacts"][0]["sha256"]) == 64

    def test_sign_manifest_without_key_leaves_unsigned(self, tmp_path: Path) -> None:
        manifest = {"schema_version": 1}
        signed = ReleaseIntegrity(tmp_path).sign_manifest(manifest, None)
        assert signed["signature"] is None
        assert signed["signature_algorithm"] is None

    def test_sign_manifest_missing_key_is_unsigned(self, tmp_path: Path) -> None:
        manifest = {"schema_version": 1}
        signed = ReleaseIntegrity(tmp_path).sign_manifest(manifest, tmp_path / "missing.pem")
        assert signed["signature"] is None


class TestReleasePackage:
    def test_create_release_package(self, tmp_path: Path) -> None:
        project = tmp_path / "project"
        project.mkdir()
        (project / "pyproject.toml").write_bytes(b'[project]\ndependencies = ["pydantic>=2.0"]\n')
        release = tmp_path / "release"
        release.mkdir()
        (release / "modelbridge-0.6.0.tar.gz").write_bytes(b"tar-bytes")

        package = create_release_package(project_dir=project, release_dir=release)

        assert package["signed"] is False
        assert package["artifacts"] >= 2  # the artifact + the SBOM itself
        assert Path(package["sbom_path"]).exists()
        assert Path(package["manifest_path"]).exists()
        manifest = json.loads(Path(package["manifest_path"]).read_text(encoding="utf-8"))
        names = {a["name"] for a in manifest["artifacts"]}
        assert "modelbridge-0.6.0.tar.gz" in names
        for artifact in manifest["artifacts"]:
            assert len(artifact["sha256"]) == 64


class TestReleaseChecklist:
    def test_initial_state_is_incomplete(self) -> None:
        checklist = ReleaseChecklist()
        assert checklist.is_complete() is False

    def test_mark_complete_and_finish(self) -> None:
        checklist = ReleaseChecklist()
        item = "pip_audit_green"
        checklist.mark_complete(item)
        assert checklist.to_dict()["items"][item] is True
        assert checklist.is_complete() is False
        for key in list(checklist.items):
            checklist.mark_complete(key)
        assert checklist.is_complete() is True

    def test_unknown_item_is_ignored(self) -> None:
        checklist = ReleaseChecklist()
        checklist.mark_complete("not-a-real-item")  # must not raise or add
        assert "not-a-real-item" not in checklist.items

    def test_to_dict_shape(self) -> None:
        data = ReleaseChecklist().to_dict()
        assert "items" in data
        assert "complete" in data
        assert data["complete"] is False


class TestAcceptanceScript:
    def test_record_accumulates_results(self, tmp_path: Path) -> None:
        script = AcceptanceScript(tmp_path)
        script.record("install", "passed", "pip install -e .", "ok")
        script.record("status", "passed", "modelbridge status", "ok")
        assert len(script.results) == 2
        assert script.results[0].step == "install"
        assert script.results[1].status == "passed"
        assert script.results[1].error is None

    def test_generate_script_is_self_describing(self, tmp_path: Path) -> None:
        script = AcceptanceScript(tmp_path)
        content = script.generate_script()
        assert content.startswith("#!/usr/bin/env bash")
        assert "MODELBRIDGE_VERSION" in content
        # Fresh environment -> install -> verify -> compatibility -> rollback -> audit.
        assert "PYTHON=python3" in content
        assert '"$PYTHON" -m venv "$VENV_DIR"' in content
        assert 'VENV_BIN="$VENV_DIR/Scripts"' in content
        assert 'VENV_BIN="$VENV_DIR/bin"' in content
        assert "mktemp -d" in content
        assert "VENV_DIR already exists" in content
        assert "modelbridge status" in content
        assert "models refresh" in content
        assert "compatibility check --provider ollama" in content
        assert "rollback" in content
        assert "switch --provider ollama --model" in content
        assert "|| true" not in content

    def test_run_script_executes_and_records_success(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        completed = subprocess.CompletedProcess(
            args=["bash", "-c", ""], returncode=0, stdout="checks passed", stderr=""
        )
        run = Mock(return_value=completed)
        monkeypatch.setattr("modelbridge.release.subprocess.run", run)
        script = AcceptanceScript(tmp_path)

        results = script.run_script()

        run.assert_called_once_with(
            ["bash", "-c", script.generate_script()],
            cwd=tmp_path,
            check=True,
            capture_output=True,
            text=True,
        )
        assert results[0].status == "passed"
        assert results[0].output == "checks passed"

    def test_run_script_records_and_raises_command_failure(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        failure = subprocess.CalledProcessError(
            2, ["bash", "-c", ""], output="partial output", stderr="command failed"
        )
        run = Mock(side_effect=failure)
        monkeypatch.setattr("modelbridge.release.subprocess.run", run)
        script = AcceptanceScript(tmp_path)

        with pytest.raises(subprocess.CalledProcessError):
            script.run_script()

        assert script.results[0].status == "failed"
        assert "partial output" in script.results[0].output
        assert "command failed" in script.results[0].output
        assert script.results[0].error == "acceptance script exited with status 2"
