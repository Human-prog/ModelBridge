"""Sigstore integration for tamper-evident compliance.

Provides keyless signing and verification of release artifacts using
Sigstore (cosign/fulcio/rekor). No long-lived private keys stored in the repo.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class SigstoreSignResult:
    """Result of a Sigstore signing operation."""

    artifact_path: Path
    signature_path: Path | None
    certificate_path: Path | None
    bundle_path: Path | None
    rekor_entry: str | None
    success: bool
    error: str | None = None


@dataclass
class SigstoreVerifyResult:
    """Result of a Sigstore verification operation."""

    artifact_path: Path
    verified: bool
    certificate_identity: str | None = None
    certificate_oidc_issuer: str | None = None
    rekor_entry: str | None = None
    error: str | None = None


class SigstoreClient:
    """Client for Sigstore keyless signing and verification.

    Uses `cosign` CLI for signing and verification. Requires cosign
    to be installed and available in PATH, or provides a Python fallback
    using sigstore-python when available.

    Supports:
    - Keyless signing via Fulcio (OIDC identity)
    - Transparency log entry via Rekor
    - Bundle format (signature + cert + rekor entry)
    """

    def __init__(
        self,
        cosign_path: str | Path = "cosign",
        fulcio_url: str | None = None,
        rekor_url: str | None = None,
        oidc_issuer: str | None = None,
    ) -> None:
        """Initialize the Sigstore client.

        Args:
            cosign_path: Path to cosign binary.
            fulcio_url: Optional Fulcio CA URL (defaults to public).
            rekor_url: Optional Rekor log URL (defaults to public).
            oidc_issuer: OIDC issuer for keyless auth (e.g., "https://token.actions.githubusercontent.com").
        """
        self.cosign_path = Path(cosign_path) if isinstance(cosign_path, str) else cosign_path
        self.fulcio_url = fulcio_url
        self.rekor_url = rekor_url
        self.oidc_issuer = oidc_issuer or os.environ.get("SIGSTORE_OIDC_ISSUER")

    def _cosign_env(self) -> dict[str, str]:
        """Build environment for cosign with optional overrides."""
        env = os.environ.copy()
        if self.fulcio_url:
            env["COSIGN_FULCIO_URL"] = self.fulcio_url
        if self.rekor_url:
            env["COSIGN_REKOR_URL"] = self.rekor_url
        if self.oidc_issuer:
            env["COSIGN_OIDC_ISSUER"] = self.oidc_issuer
        return env

    def _run_cosign(self, args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
        """Run cosign command."""
        cmd = [str(self.cosign_path), *args]
        return subprocess.run(  # noqa: S603
            cmd, capture_output=True, text=True, env=self._cosign_env(), check=check
        )

    def sign_artifact(
        self,
        artifact_path: Path,
        output_dir: Path | None = None,
        yes: bool = True,
    ) -> SigstoreSignResult:
        """Sign an artifact using Sigstore keyless signing.

        Args:
            artifact_path: Path to the artifact to sign.
            output_dir: Directory for output files (default: same as artifact).
            yes: Automatically confirm prompts (for CI).

        Returns:
            SigstoreSignResult with paths and status.
        """
        if not artifact_path.exists():
            return SigstoreSignResult(
                artifact_path=artifact_path,
                signature_path=None,
                certificate_path=None,
                bundle_path=None,
                rekor_entry=None,
                success=False,
                error=f"Artifact not found: {artifact_path}",
            )

        output_dir = output_dir or artifact_path.parent
        output_dir.mkdir(parents=True, exist_ok=True)

        # Generate output paths
        stem = artifact_path.stem
        sig_path = output_dir / f"{stem}.sig"
        cert_path = output_dir / f"{stem}.pem"
        bundle_path = output_dir / f"{stem}.bundle"

        try:
            # Build cosign sign-blob command
            cmd = ["sign-blob", "--yes" if yes else "--no"]
            if self.fulcio_url:
                cmd.extend(["--fulcio-url", self.fulcio_url])
            if self.rekor_url:
                cmd.extend(["--rekor-url", self.rekor_url])
            if self.oidc_issuer:
                cmd.extend(["--oidc-issuer", self.oidc_issuer])
            cmd.extend(
                [
                    "--output-signature",
                    str(sig_path),
                    "--output-certificate",
                    str(cert_path),
                    "--bundle",
                    str(bundle_path),
                    str(artifact_path),
                ]
            )

            result = self._run_cosign(cmd, check=False)

            if result.returncode != 0:
                return SigstoreSignResult(
                    artifact_path=artifact_path,
                    signature_path=sig_path if sig_path.exists() else None,
                    certificate_path=cert_path if cert_path.exists() else None,
                    bundle_path=bundle_path if bundle_path.exists() else None,
                    rekor_entry=None,
                    success=False,
                    error=result.stderr.strip() or result.stdout.strip(),
                )

            # Parse bundle for Rekor entry if available
            rekor_entry = None
            with contextlib.suppress(Exception):
                with open(bundle_path) as f:
                    bundle = json.load(f)
                rekor_entry = bundle.get("rekorBundle", {}).get("signedEntryTimestamp", "")
            return SigstoreSignResult(
                artifact_path=artifact_path,
                signature_path=sig_path if sig_path.exists() else None,
                certificate_path=cert_path if cert_path.exists() else None,
                bundle_path=bundle_path if bundle_path.exists() else None,
                rekor_entry=rekor_entry,
                success=True,
            )

        except FileNotFoundError:
            return SigstoreSignResult(
                artifact_path=artifact_path,
                signature_path=None,
                certificate_path=None,
                bundle_path=None,
                rekor_entry=None,
                success=False,
                error=f"cosign not found at {self.cosign_path}. Install cosign: https://docs.sigstore.dev/cosign/installation/",
            )
        except Exception as e:
            return SigstoreSignResult(
                artifact_path=artifact_path,
                signature_path=None,
                certificate_path=None,
                bundle_path=None,
                rekor_entry=None,
                success=False,
                error=str(e),
            )

    def verify_artifact(
        self,
        artifact_path: Path,
        certificate_path: Path | None = None,
        signature_path: Path | None = None,
        bundle_path: Path | None = None,
        certificate_identity: str | None = None,
        certificate_oidc_issuer: str | None = None,
    ) -> SigstoreVerifyResult:
        """Verify an artifact signature using Sigstore.

        Args:
            artifact_path: Path to the artifact to verify.
            certificate_path: Path to certificate (if not using bundle).
            signature_path: Path to signature (if not using bundle).
            bundle_path: Path to Sigstore bundle (preferred).
            certificate_identity: Expected certificate identity (e.g., GitHub Actions email).
            certificate_oidc_issuer: Expected OIDC issuer.

        Returns:
            SigstoreVerifyResult with verification status.
        """
        if not artifact_path.exists():
            return SigstoreVerifyResult(
                artifact_path=artifact_path,
                verified=False,
                error=f"Artifact not found: {artifact_path}",
            )

        try:
            if bundle_path and bundle_path.exists():
                cmd = ["verify-blob", "--bundle", str(bundle_path), str(artifact_path)]
            elif (
                certificate_path
                and certificate_path.exists()
                and signature_path
                and signature_path.exists()
            ):
                cmd = [
                    "verify-blob",
                    "--certificate",
                    str(certificate_path),
                    "--signature",
                    str(signature_path),
                    str(artifact_path),
                ]
            else:
                return SigstoreVerifyResult(
                    artifact_path=artifact_path,
                    verified=False,
                    error="Must provide either bundle or both certificate and signature",
                )

            if self.fulcio_url:
                cmd.extend(["--fulcio-url", self.fulcio_url])
            if self.rekor_url:
                cmd.extend(["--rekor-url", self.rekor_url])
            if certificate_identity:
                cmd.extend(["--certificate-identity", certificate_identity])
            if certificate_oidc_issuer:
                cmd.extend(["--certificate-oidc-issuer", certificate_oidc_issuer])

            result = self._run_cosign(cmd, check=False)

            verified = result.returncode == 0

            # Parse output for certificate identity and Rekor entry
            cert_identity = certificate_identity
            cert_oidc_issuer = certificate_oidc_issuer or self.oidc_issuer
            rekor_entry = None

            if verified and bundle_path and bundle_path.exists():
                with contextlib.suppress(Exception):
                    with open(bundle_path) as f:
                        bundle = json.load(f)
                    cert = bundle.get("certificate", "")
                    if cert:
                        # Could parse cert for identity/issuer
                        pass
                    rekor_entry = bundle.get("rekorBundle", {}).get("signedEntryTimestamp", "")

            return SigstoreVerifyResult(
                artifact_path=artifact_path,
                verified=verified,
                certificate_identity=cert_identity,
                certificate_oidc_issuer=cert_oidc_issuer,
                rekor_entry=rekor_entry,
                error=None if verified else result.stderr.strip() or result.stdout.strip(),
            )

        except FileNotFoundError:
            return SigstoreVerifyResult(
                artifact_path=artifact_path,
                verified=False,
                error=f"cosign not found at {self.cosign_path}",
            )
        except Exception as e:
            return SigstoreVerifyResult(
                artifact_path=artifact_path,
                verified=False,
                error=str(e),
            )

    def verify_artifact_python(
        self,
        artifact_path: Path,
        bundle_path: Path,
    ) -> SigstoreVerifyResult:
        """Verify using sigstore-python library (no cosign binary needed).

        Args:
            artifact_path: Path to the artifact.
            bundle_path: Path to Sigstore bundle.

        Returns:
            SigstoreVerifyResult with verification status.
        """
        try:
            from sigstore.bundle import Bundle
            from sigstore.verify import Verifier
            from sigstore.verify.policy import Identity

            if not artifact_path.exists():
                return SigstoreVerifyResult(
                    artifact_path=artifact_path,
                    verified=False,
                    error=f"Artifact not found: {artifact_path}",
                )

            with open(bundle_path, "rb") as f:
                bundle = Bundle.from_json(f.read())

            artifact_bytes = artifact_path.read_bytes()

            policy = Identity(
                identity=self.oidc_issuer or "",
                issuer="",
            )

            verifier = (
                Verifier.staging()
                if "staging" in (self.fulcio_url or "")
                else Verifier.production()
            )
            verifier.verify_artifact(artifact_bytes, bundle, policy)

            return SigstoreVerifyResult(
                artifact_path=artifact_path,
                verified=True,
                certificate_identity=self.oidc_issuer,
                rekor_entry=bundle.rekor_bundle.signed_entry_timestamp
                if bundle.rekor_bundle
                else None,
            )

        except ImportError:
            return SigstoreVerifyResult(
                artifact_path=artifact_path,
                verified=False,
                error="sigstore-python not installed. Install with: pip install sigstore",
            )
        except Exception as e:
            return SigstoreVerifyResult(
                artifact_path=artifact_path,
                verified=False,
                error=str(e),
            )


def create_sigstore_release_workflow(
    project_name: str,
    artifact_patterns: list[str],
    output_path: Path,
    python_versions: list[str] | None = None,
) -> Path:
    """Generate a GitHub Actions workflow for Sigstore signing.

    Args:
        project_name: Name of the project.
        artifact_patterns: Glob patterns for artifacts to sign (e.g., ["dist/*.whl", "dist/*.tar.gz"]).
        output_path: Path to write the workflow file.
        python_versions: Python versions to build for (default: ["3.11", "3.12", "3.13"]).

    Returns:
        Path to the written workflow file.
    """
    python_versions = python_versions or ["3.11", "3.12", "3.13"]

    workflow = f"""name: Release - Sigstore Signing

on:
  release:
    types: [published]

permissions:
  contents: read
  id-token: write  # Required for keyless Sigstore signing
  attestations: write

jobs:
  build-and-sign:
    name: Build and Sign (Python ${{{{ matrix.python-version }}}})
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        python-version: {python_versions}

    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      - uses: actions/setup-python@5fda3b95a4ea91299a34e894583c3862153e4b97 # v7.0.0
        with:
          python-version: ${{{{ matrix.python-version }}}}

      - name: Install build dependencies
        run: |
          python -m pip install --upgrade pip
          python -m pip install build

      - name: Build package
        run: python -m build --wheel --sdist

      - name: Upload build artifacts
        uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2
        with:
          name: dist-${{{{ matrix.python-version }}}}
          path: dist/
          if-no-files-found: error

  sign-artifacts:
    name: Sign Artifacts with Sigstore
    needs: build-and-sign
    runs-on: ubuntu-latest
    permissions:
      contents: read
      id-token: write
      attestations: write

    steps:
      - name: Download all build artifacts
        uses: actions/download-artifact@826e6e47f7c8380f4b01676d5e95f83e864c7a1e # v7.0.0
        with:
          path: dist/
          merge-multiple: true

      - name: Install cosign
        uses: sigstore/cosign-installer@main
        with:
          cosign-release: "latest"

      - name: Sign artifacts with Sigstore (keyless)
        env:
          COSIGN_YES: "true"
        run: |
          for artifact in dist/*; do
            if [[ -f "$artifact" ]]; then
              cosign sign-blob --yes \\
                --output-signature "$artifact.sig" \\
                --output-certificate "$artifact.pem" \\
                --bundle "$artifact.bundle" \\
                "$artifact"
            fi
          done

      - name: Upload signed artifacts
        uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2
        with:
          name: signed-artifacts
          path: dist/
          if-no-files-found: error

  verify-signatures:
    name: Verify Signatures
    needs: sign-artifacts
    runs-on: ubuntu-latest
    permissions:
      contents: read

    steps:
      - name: Download signed artifacts
        uses: actions/download-artifact@826e6e47f7c8380f4b01676d5e95f83e864c7a1e # v7.0.0
        with:
          name: signed-artifacts
          path: dist/

      - name: Install cosign
        uses: sigstore/cosign-installer@main

      - name: Verify all signatures
        run: |
          for bundle in dist/*.bundle; do
            if [[ -f "$bundle" ]]; then
              artifact="${{bundle%.bundle}}"
              cosign verify-blob --bundle "$bundle" "$artifact"
            fi
          done

      - name: Verify with policy (GitHub Actions identity)
        run: |
          for bundle in dist/*.bundle; do
            if [[ -f "$bundle" ]]; then
              artifact="${{bundle%.bundle}}"
              cosign verify-blob \\
                --bundle "$bundle" \\
                --certificate-identity-regexp ".*" \\
                --certificate-oidc-issuer "https://token.actions.githubusercontent.com" \\
                "$artifact"
            fi
          done

  create-release-attestations:
    name: Create Release Attestations
    needs: verify-signatures
    runs-on: ubuntu-latest
    permissions:
      contents: write
      id-token: write
      attestations: write

    steps:
      - name: Download signed artifacts
        uses: actions/download-artifact@826e6e47f7c8380f4b01676d5e95f83e864c7a1e # v7.0.0
        with:
          name: signed-artifacts
          path: dist/

      - name: Generate SLSA provenance
        uses: slsa-framework/slsa-github-generator/.github/workflows/generator_generic_slsa3.yml@v2.0.0
        with:
          base64-subjects: "${{{{ toJson(artifact_paths) }}}}"
        env:
          ARTIFACT_PATHS: ${{ toJson(glob('dist/*')) }}

      - name: Upload attestations to release
        uses: actions/upload-release-asset@main
        with:
          upload_url: ${{ github.event.release.upload_url }}
          asset_path: ./dist/
          asset_name: attestations
          asset_content_type: application/octet-stream
"""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(workflow, encoding="utf-8")
    return output_path


def verify_sigstore_bundle(
    bundle_path: Path, artifact_path: Path, expected_identity: str | None = None
) -> bool:
    """Convenience function to verify a Sigstore bundle.

    Args:
        bundle_path: Path to the .bundle file.
        artifact_path: Path to the artifact.
        expected_identity: Expected certificate identity (optional).

    Returns:
        True if verification succeeds.
    """
    client = SigstoreClient()
    result = client.verify_artifact(
        artifact_path=artifact_path,
        bundle_path=bundle_path,
        certificate_identity=expected_identity,
    )
    return result.verified
