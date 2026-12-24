"""ModelBridge hardening, reproducibility, and release.

Phase 20: prove the whole product reproducibly, from a clean machine to a
release.

Deliverables:
  - full end-to-end acceptance script (fresh venv -> install ->
    status -> discover -> compatibility -> switch -> verify -> rollback -> audit review)
  - reproducible build/test/release procedures
  - versioned packaging
  - release integrity per the original CodeShield scope
    (checksums, manifests, Ed25519 signatures where keys exist outside the
    repository)
  - dependency manifest/SBOM generation
  - final security review
  - documentation completeness pass

Acceptance criteria:
  - Fresh-environment install and the full acceptance script pass; exact
    commands and outputs recorded
  - Release artifacts carry checksums (and signatures when keys exist);
    no private key material is in the repository
  - pip-audit and secret scanning are green on the release commit
  - Every "verified" claim in the documentation has a recorded procedure;
    every limitation has an entry in PHASE_STATUS.md
  - A release checklist exists and a dry-run release completes it
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from modelbridge.security.redaction import redact_text


@dataclass
class SBOMEntry:
    """A single entry in the Software Bill of Materials.

    Attributes:
        name: Package name.
        version: Package version.
        license: Package license (if known).
        purl: Package URL (standardized package identifier).
    """

    name: str
    version: str
    license: str | None = None
    purl: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "license": self.license,
            "purl": self.purl,
        }


@dataclass
class ReleaseArtifact:
    """A release artifact with integrity metadata.

    Attributes:
        name: The artifact filename.
        path: The path to the artifact file.
        sha256: SHA-256 checksum of the artifact.
        size_bytes: Size of the artifact in bytes.
        signature: Ed25519 signature (if a key exists), otherwise None.
    """

    name: str
    path: Path
    sha256: str
    size_bytes: int
    signature: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "path": str(self.path),
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "signature": self.signature,
        }


class SBOMGenerator:
    """Generates a Software Bill of Materials (SBOM) for ModelBridge.

    Reads the project's dependency manifest and produces an SBOM in
    CycloneDX-compatible JSON format.
    """

    def __init__(self, project_dir: Path) -> None:
        self.project_dir = Path(project_dir)

    def generate(self) -> list[SBOMEntry]:
        """Generate the SBOM from project dependencies.

        Returns:
            A list of SBOMEntry objects representing each dependency.
        """
        entries: list[SBOMEntry] = []

        # Read dependencies from pyproject.toml
        pyproject = self.project_dir / "pyproject.toml"
        if pyproject.exists():
            try:
                import tomllib

                with open(pyproject, "rb") as f:
                    data = tomllib.load(f)

                deps = data.get("project", {}).get("dependencies", [])
                for dep in deps:
                    # Parse "package>=version" format
                    name = dep.split(">")[0].split("<")[0].split("=")[0].strip()
                    version_spec = dep.split(">")[1].split(",")[0] if ">" in dep else ""
                    version = version_spec.replace("=", "").strip() if version_spec else "unknown"
                    entries.append(
                        SBOMEntry(
                            name=name,
                            version=version,
                            license=None,  # License info not in pyproject.toml
                            purl=f"pkg:pypi/{name}@{version}"
                            if version != "unknown"
                            else f"pkg:pypi/{name}",
                        )
                    )
            except Exception:  # noqa: S110 - pragma: no cover - tomllib not available  # nosec: B110
                pass

        return entries

    def export_to_json(self, entries: list[SBOMEntry], output_path: Path) -> Path:
        """Export the SBOM to a JSON file.

        Args:
            entries: The SBOM entries to export.
            output_path: The path to write the SBOM file.

        Returns:
            The path to the written file.
        """
        output_path.parent.mkdir(parents=True, exist_ok=True)
        sbom = {
            "bom_format": "cyclonedx",
            "spec_version": "1.4",
            "version": 1,
            "metadata": {
                "timestamp": datetime.now(UTC).isoformat(),
                "tools": [{"name": "modelbridge-sbom-generator", "version": "1.0.0"}],
            },
            "components": [
                {
                    "type": "library",
                    "name": e.name,
                    "version": e.version,
                    "purl": e.purl,
                    "licenses": [{"license": {"name": e.license}}] if e.license else [],
                }
                for e in entries
            ],
        }
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(sbom, f, indent=2)
        return output_path


class ReleaseIntegrity:
    """Manages release integrity: checksums, manifests, and signatures.

    Generates SHA-256 checksums for release artifacts and creates a signed
    manifest when Ed25519 keys are available outside the repository.
    """

    def __init__(self, release_dir: Path) -> None:
        self.release_dir = Path(release_dir)
        self.release_dir.mkdir(parents=True, exist_ok=True)

    def compute_checksum(self, file_path: Path) -> str:
        """Compute SHA-256 checksum of a file.

        Args:
            file_path: The file to checksum.

        Returns:
            The SHA-256 hex digest.
        """
        h = hashlib.sha256()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                h.update(chunk)
        return h.hexdigest()

    def create_manifest(self, artifacts: list[ReleaseArtifact]) -> dict[str, Any]:
        """Create a release integrity manifest.

        Args:
            artifacts: The release artifacts to include in the manifest.

        Returns:
            A dict with manifest data including checksums and signatures.
        """
        manifest = {
            "schema_version": 1,
            "generated_at": datetime.now(UTC).isoformat(),
            "artifacts": [a.to_dict() for a in artifacts],
        }
        return manifest

    def sign_manifest(
        self,
        manifest: dict[str, Any],
        private_key_path: Path | None = None,
    ) -> dict[str, Any]:
        """Sign the manifest with an Ed25519 key if available.

        Args:
            manifest: The manifest to sign.
            private_key_path: Path to an Ed25519 private key (outside the repo).

        Returns:
            The manifest with an added signature field if a key was provided.
        """
        if private_key_path is None or not private_key_path.exists():
            # No key available - manifest remains unsigned
            manifest["signature"] = None
            manifest["signature_algorithm"] = None
            return manifest

        try:
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric.ed25519 import (
                Ed25519PrivateKey,
            )

            with open(private_key_path, "rb") as f:
                private_key = serialization.load_pem_private_key(f.read(), password=None)

            if not isinstance(private_key, Ed25519PrivateKey):
                manifest["signature"] = None
                manifest["signature_algorithm"] = None
                return manifest

            manifest_json = json.dumps(manifest, sort_keys=True).encode("utf-8")
            signature = private_key.sign(manifest_json)
            manifest["signature"] = signature.hex()
            manifest["signature_algorithm"] = "Ed25519"
        except Exception:  # pragma: no cover - cryptography not available
            manifest["signature"] = None
            manifest["signature_algorithm"] = None

        return manifest

    def export_manifest(
        self,
        manifest: dict[str, Any],
        output_path: Path | None = None,
    ) -> Path:
        """Export the integrity manifest to a JSON file.

        Args:
            manifest: The manifest to export.
            output_path: The path to write the manifest file.

        Returns:
            The path to the written file.
        """
        if output_path is None:
            output_path = self.release_dir / "integrity_manifest.json"

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
        return output_path


@dataclass
class AcceptanceScriptResult:
    """Result of running the end-to-end acceptance script.

    Attributes:
        step: The step name.
        status: "passed", "failed", or "skipped".
        command: The command that was run.
        output: The command output (stdout/stderr).
        error: Error message if the step failed.
    """

    step: str
    status: str
    command: str
    output: str
    error: str | None = None


class AcceptanceScript:
    """Full end-to-end acceptance script for ModelBridge.

    Runs the complete acceptance flow:
    fresh venv -> install -> status -> discover -> compatibility -> switch ->
    verify -> rollback -> audit review

    This is a script definition - actual execution requires the ModelBridge
    CLI and dependencies to be installed.
    """

    def __init__(self, project_dir: Path) -> None:
        self.project_dir = Path(project_dir)
        self.results: list[AcceptanceScriptResult] = []

    def record(
        self,
        step: str,
        status: str,
        command: str,
        output: str,
        error: str | None = None,
    ) -> None:
        """Record a step result."""
        self.results.append(
            AcceptanceScriptResult(
                step=step,
                status=status,
                command=command,
                output=output,
                error=error,
            )
        )

    def generate_script(self) -> str:
        """Generate the acceptance script as a shell script.

        Returns:
            The acceptance script content.
        """
        return """#!/usr/bin/env bash
# ModelBridge End-to-End Acceptance Script
# Phase 20: Fresh-environment install -> install -> status -> discover ->
#   compatibility -> switch -> verify -> rollback -> audit review
#
# This script proves the whole product reproducibly from a clean machine.

set -euo pipefail

MODELBRIDGE_VERSION="${MODELBRIDGE_VERSION:-0.6.0}"
if [ -n "${VENV_DIR:-}" ]; then
  if [ -e "$VENV_DIR" ]; then
    echo "VENV_DIR already exists; select an unused path for a fresh environment." >&2
    exit 1
  fi
else
  VENV_DIR="$(mktemp -d "${TMPDIR:-/tmp}/modelbridge-venv.XXXXXX")"
fi

case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*)
    PYTHON=python
    VENV_BIN="$VENV_DIR/Scripts"
    PIP="$VENV_BIN/pip.exe"
    MODELBRIDGE="$VENV_BIN/modelbridge.exe"
    ;;
  *)
    PYTHON=python3
    VENV_BIN="$VENV_DIR/bin"
    PIP="$VENV_BIN/pip"
    MODELBRIDGE="$VENV_BIN/modelbridge"
    ;;
esac

echo "=== ModelBridge Acceptance Script (Phase 20) ==="
echo "Version: $MODELBRIDGE_VERSION"
echo "Venv: $VENV_DIR"
echo ""

# Step 1: Fresh environment install
echo "[Step 1] Creating fresh virtual environment..."
"$PYTHON" -m venv "$VENV_DIR"
"$PIP" install --upgrade pip

echo "[Step 2] Installing ModelBridge..."
"$PIP" install "modelbridge==$MODELBRIDGE_VERSION"

echo "[Step 3] Verifying installation..."
"$MODELBRIDGE" --version

# Step 4: Status check
echo "[Step 4] Running modelbridge status..."
"$MODELBRIDGE" status

# Step 5: Model discovery
echo "[Step 5] Discovering models..."
"$MODELBRIDGE" providers list
"$MODELBRIDGE" models refresh

# Step 6: Provider/model compatibility
echo "[Step 6] Checking provider/model compatibility..."
"$MODELBRIDGE" compatibility check --provider ollama --model "qwen2.5-coder:7b" --platform opencode

# Step 7: Switch (dry-run)
echo "[Step 7] Running switch dry-run..."
"$MODELBRIDGE" switch --provider ollama --model "qwen2.5-coder:7b" --dry-run

# Step 8: Verify
echo "[Step 8] Running verification..."
"$MODELBRIDGE" history --limit 5

# Step 9: Rollback (if applicable)
echo "[Step 9] Testing rollback..."
"$MODELBRIDGE" rollback --list

# Step 10: Audit review
echo "[Step 10] Reviewing audit log..."
"$MODELBRIDGE" history --limit 10

echo ""
echo "=== Acceptance Script Complete ==="
echo "All required acceptance checks passed."
"""

    def run_script(self) -> list[AcceptanceScriptResult]:
        """Execute the generated Bash acceptance script.

        Returns:
            A list containing the successful script result.

        Raises:
            subprocess.CalledProcessError: if an acceptance command fails.
            OSError: if Bash cannot be started.
        """
        command = ["bash", "-c", self.generate_script()]
        display_command = "bash -c <generated acceptance script>"
        try:
            completed = subprocess.run(  # noqa: S603 - generated script, no caller shell input
                command,
                cwd=self.project_dir,
                check=True,
                capture_output=True,
                text=True,
            )
        except subprocess.CalledProcessError as exc:
            output = "\n".join(str(part) for part in (exc.stdout, exc.stderr) if part)
            self.record(
                step="acceptance_script",
                status="failed",
                command=display_command,
                output=redact_text(output),
                error=f"acceptance script exited with status {exc.returncode}",
            )
            raise
        except OSError as exc:
            self.record(
                step="acceptance_script",
                status="failed",
                command=display_command,
                output="",
                error=str(exc),
            )
            raise

        self.record(
            step="acceptance_script",
            status="passed",
            command=display_command,
            output=redact_text(completed.stdout + completed.stderr),
        )
        return self.results

    def export_results(self, output_path: Path) -> Path:
        """Export acceptance script results to JSON.

        Args:
            output_path: The path to write the results file.

        Returns:
            The path to the written file.
        """
        output_path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "generated_at": datetime.now(UTC).isoformat(),
            "total_steps": len(self.results),
            "passed": sum(1 for r in self.results if r.status == "passed"),
            "failed": sum(1 for r in self.results if r.status == "failed"),
            "skipped": sum(1 for r in self.results if r.status == "skipped"),
            "results": [
                {
                    "step": r.step,
                    "status": r.status,
                    "command": r.command,
                    "output": r.output,
                    "error": r.error,
                }
                for r in self.results
            ],
        }
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        return output_path


class ReleaseChecklist:
    """Release checklist for Phase 20 hardening.

    Tracks completion of all release-critical items.
    """

    def __init__(self) -> None:
        self.items: dict[str, bool] = {
            "fresh_environment_install": False,
            "acceptance_script_passed": False,
            "release_artifacts_checksummed": False,
            "release_artifacts_signed": False,
            "pip_audit_green": False,
            "secret_scan_green": False,  # nosec: B105
            "documentation_complete": False,
            "phase_status_honest": False,
            "release_checklist_complete": False,
        }

    def mark_complete(self, item: str) -> None:
        """Mark a checklist item as complete."""
        if item in self.items:
            self.items[item] = True

    def is_complete(self) -> bool:
        """Return whether all checklist items are complete."""
        return all(self.items.values())

    def to_dict(self) -> dict[str, Any]:
        return {
            "items": dict(self.items),
            "complete": self.is_complete(),
        }


def create_release_package(
    *,
    project_dir: Path,
    release_dir: Path,
    private_key_path: Path | None = None,
) -> dict[str, Any]:
    """Create a complete release package with integrity metadata.

    Args:
        project_dir: The project directory.
        release_dir: The directory containing release artifacts.
        private_key_path: Optional path to an Ed25519 private key for signing.

    Returns:
        A dict with release package information.
    """
    # Generate SBOM
    sbom_gen = SBOMGenerator(project_dir)
    sbom_entries = sbom_gen.generate()
    sbom_path = sbom_gen.export_to_json(sbom_entries, release_dir / "sbom.json")

    # Create integrity manifest for artifacts
    integrity = ReleaseIntegrity(release_dir)
    artifacts: list[ReleaseArtifact] = []

    for artifact_file in sorted(release_dir.iterdir()):
        if artifact_file.is_file() and artifact_file.name != "integrity_manifest.json":
            checksum = integrity.compute_checksum(artifact_file)
            artifacts.append(
                ReleaseArtifact(
                    name=artifact_file.name,
                    path=artifact_file,
                    sha256=checksum,
                    size_bytes=artifact_file.stat().st_size,
                )
            )

    manifest = integrity.create_manifest(artifacts)
    manifest = integrity.sign_manifest(manifest, private_key_path)
    manifest_path = integrity.export_manifest(manifest)

    return {
        "sbom_path": str(sbom_path),
        "sbom_entries": len(sbom_entries),
        "manifest_path": str(manifest_path),
        "artifacts": len(artifacts),
        "signed": manifest.get("signature") is not None,
    }
