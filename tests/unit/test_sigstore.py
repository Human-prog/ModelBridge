"""Tests for Sigstore integration."""

from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from modelbridge.security.sigstore import (
    SigstoreClient,
    SigstoreSignResult,
    SigstoreVerifyResult,
    create_sigstore_release_workflow,
    verify_sigstore_bundle,
)


class TestSigstoreClient:
    """Tests for SigstoreClient."""

    def test_client_initialization(self) -> None:
        """Test client initialization with defaults."""
        client = SigstoreClient()
        assert client.cosign_path == Path("cosign")
        assert client.fulcio_url is None
        assert client.rekor_url is None
        assert client.oidc_issuer is None

    def test_client_initialization_with_params(self) -> None:
        """Test client initialization with custom parameters."""
        client = SigstoreClient(
            cosign_path="/custom/cosign",
            fulcio_url="https://fulcio.example.com",
            rekor_url="https://rekor.example.com",
            oidc_issuer="https://example.com",
        )
        assert client.cosign_path == Path("/custom/cosign")
        assert client.fulcio_url == "https://fulcio.example.com"
        assert client.rekor_url == "https://rekor.example.com"
        assert client.oidc_issuer == "https://example.com"

    def test_sign_artifact_not_found(self) -> None:
        """Test signing a non-existent artifact."""
        client = SigstoreClient()
        result = client.sign_artifact(Path("/nonexistent/file.txt"))
        assert result.success is False
        assert result.error is not None
        assert "not found" in result.error.lower()

    @patch("subprocess.run")
    def test_sign_artifact_success(self, mock_run: MagicMock) -> None:
        """Test successful artifact signing."""
        mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")

        client = SigstoreClient()
        with tempfile.TemporaryDirectory() as tmpdir:
            artifact = Path(tmpdir) / "test.txt"
            artifact.write_text("test content")

            # Create expected output files
            sig_path = Path(tmpdir) / "test.sig"
            cert_path = Path(tmpdir) / "test.pem"
            bundle_path = Path(tmpdir) / "test.bundle"
            sig_path.write_bytes(b"signature")
            cert_path.write_text("cert")
            bundle_path.write_text("{}")

            result = client.sign_artifact(artifact)

            assert result.success is True
            assert result.artifact_path == artifact

    @patch("subprocess.run")
    def test_sign_artifact_cosign_not_found(self, mock_run: MagicMock) -> None:
        """Test signing when cosign is not installed."""
        mock_run.side_effect = FileNotFoundError("cosign not found")

        client = SigstoreClient()
        with tempfile.TemporaryDirectory() as tmpdir:
            artifact = Path(tmpdir) / "test.txt"
            artifact.write_text("test content")

            result = client.sign_artifact(artifact)

            assert result.success is False
            assert result.error is not None
            assert "cosign not found" in result.error

    def test_verify_artifact_not_found(self) -> None:
        """Test verifying a non-existent artifact."""
        client = SigstoreClient()
        result = client.verify_artifact(Path("/nonexistent/file.txt"))
        assert result.verified is False
        assert result.error is not None
        assert "not found" in result.error.lower()

    def test_verify_artifact_missing_inputs(self) -> None:
        """Test verifying without bundle or cert+sig."""
        client = SigstoreClient()
        with tempfile.TemporaryDirectory() as tmpdir:
            artifact = Path(tmpdir) / "test.txt"
            artifact.write_text("test content")

            result = client.verify_artifact(artifact)
            assert result.verified is False
            assert result.error is not None
            assert "must provide either bundle" in result.error.lower()

    @patch("subprocess.run")
    def test_verify_artifact_with_bundle_success(self, mock_run: MagicMock) -> None:
        """Test successful verification with bundle."""
        mock_run.return_value = MagicMock(returncode=0, stdout="Verified OK", stderr="")

        client = SigstoreClient()
        with tempfile.TemporaryDirectory() as tmpdir:
            artifact = Path(tmpdir) / "test.txt"
            artifact.write_text("test content")
            bundle = Path(tmpdir) / "test.txt.bundle"
            bundle.write_text('{"rekorBundle": {"signedEntryTimestamp": "abc123"}}')

            result = client.verify_artifact(artifact, bundle_path=bundle)

            assert result.verified is True
            assert result.rekor_entry == "abc123"

    @patch("subprocess.run")
    def test_verify_artifact_with_cert_and_sig_success(self, mock_run: MagicMock) -> None:
        """Test successful verification with cert and signature."""
        mock_run.return_value = MagicMock(returncode=0, stdout="Verified OK", stderr="")

        client = SigstoreClient()
        with tempfile.TemporaryDirectory() as tmpdir:
            artifact = Path(tmpdir) / "test.txt"
            artifact.write_text("test content")
            cert = Path(tmpdir) / "test.txt.pem"
            cert.write_text("-----BEGIN CERTIFICATE-----\ntest\n-----END CERTIFICATE-----")
            sig = Path(tmpdir) / "test.txt.sig"
            sig.write_bytes(b"signature")

            result = client.verify_artifact(artifact, certificate_path=cert, signature_path=sig)

            assert result.verified is True


class TestCreateSigstoreReleaseWorkflow:
    """Tests for workflow generation."""

    def test_generate_workflow(self) -> None:
        """Test workflow file generation."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "workflow.yml"
            create_sigstore_release_workflow(
                project_name="test-project",
                artifact_patterns=["dist/*.whl", "dist/*.tar.gz"],
                output_path=output_path,
                python_versions=["3.11", "3.12"],
            )

            assert output_path.exists()
            content = output_path.read_text()

            assert "Release - Sigstore Signing" in content
            assert "id-token: write" in content
            assert "cosign-installer" in content
            assert "sign-blob" in content
            assert "verify-blob" in content
            assert "token.actions.githubusercontent.com" in content
            assert "3.11" in content
            assert "3.12" in content
            assert "dist/*.whl" not in content  # patterns not directly in workflow

    def test_generate_workflow_default_python_versions(self) -> None:
        """Test workflow generation with default Python versions."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "workflow.yml"
            create_sigstore_release_workflow(
                project_name="test-project",
                artifact_patterns=["dist/*"],
                output_path=output_path,
            )

            content = output_path.read_text()
            assert "3.11" in content
            assert "3.12" in content
            assert "3.13" in content


class TestVerifySigstoreBundle:
    """Tests for verify_sigstore_bundle convenience function."""

    @patch("modelbridge.security.sigstore.SigstoreClient.verify_artifact")
    def test_verify_sigstore_bundle_delegates(self, mock_verify: MagicMock) -> None:
        """Test that verify_sigstore_bundle delegates to SigstoreClient."""
        mock_verify.return_value = SigstoreVerifyResult(
            artifact_path=Path("test.txt"),
            verified=True,
        )

        result = verify_sigstore_bundle(
            bundle_path=Path("test.txt.bundle"),
            artifact_path=Path("test.txt"),
            expected_identity="test@example.com",
        )

        assert result is True
        mock_verify.assert_called_once_with(
            artifact_path=Path("test.txt"),
            bundle_path=Path("test.txt.bundle"),
            certificate_identity="test@example.com",
        )

    @patch("modelbridge.security.sigstore.SigstoreClient.verify_artifact")
    def test_verify_sigstore_bundle_false(self, mock_verify: MagicMock) -> None:
        """Test verify_sigstore_bundle returns False on failure."""
        mock_verify.return_value = SigstoreVerifyResult(
            artifact_path=Path("test.txt"),
            verified=False,
            error="Verification failed",
        )

        result = verify_sigstore_bundle(
            bundle_path=Path("test.txt.bundle"),
            artifact_path=Path("test.txt"),
        )

        assert result is False


class TestSigstoreSignResult:
    """Tests for SigstoreSignResult dataclass."""

    def test_sign_result_creation(self) -> None:
        """Test creating a sign result."""
        result = SigstoreSignResult(
            artifact_path=Path("test.txt"),
            signature_path=Path("test.txt.sig"),
            certificate_path=Path("test.txt.pem"),
            bundle_path=Path("test.txt.bundle"),
            rekor_entry="abc123",
            success=True,
        )
        assert result.success is True
        assert result.rekor_entry == "abc123"

    def test_sign_result_failure(self) -> None:
        """Test creating a failed sign result."""
        result = SigstoreSignResult(
            artifact_path=Path("test.txt"),
            signature_path=None,
            certificate_path=None,
            bundle_path=None,
            rekor_entry=None,
            success=False,
            error="Something went wrong",
        )
        assert result.success is False
        assert result.error == "Something went wrong"


class TestSigstoreVerifyResult:
    """Tests for SigstoreVerifyResult dataclass."""

    def test_verify_result_creation(self) -> None:
        """Test creating a verify result."""
        result = SigstoreVerifyResult(
            artifact_path=Path("test.txt"),
            verified=True,
            certificate_identity="test@example.com",
            certificate_oidc_issuer="https://example.com",
            rekor_entry="abc123",
        )
        assert result.verified is True
        assert result.certificate_identity == "test@example.com"
        assert result.certificate_oidc_issuer == "https://example.com"
        assert result.rekor_entry == "abc123"

    def test_verify_result_failure(self) -> None:
        """Test creating a failed verify result."""
        result = SigstoreVerifyResult(
            artifact_path=Path("test.txt"),
            verified=False,
            error="Verification failed",
        )
        assert result.verified is False
        assert result.error == "Verification failed"
