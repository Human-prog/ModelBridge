"""Integration tests for mTLS server functionality."""

from __future__ import annotations

import contextlib
import ssl
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import requests
from cryptography import x509
from requests.adapters import HTTPAdapter

from modelbridge.api.server import LocalAPIServer
from modelbridge.security.tls import (
    CertificateAuthority,
    MTLSConfig,
    TLSCertificateStore,
    create_certificate_authority,
    create_client_credentials,
    create_server_credentials,
)


class MTLSHTTPAdapter(HTTPAdapter):
    """HTTP adapter that uses a client certificate for mTLS."""

    def __init__(self, cert_file: Path, key_file: Path, ca_file: Path, **kwargs: Any) -> None:
        self.cert_file = cert_file
        self.key_file = key_file
        self.ca_file = ca_file
        super().__init__(**kwargs)

    def init_poolmanager(
        self, connections: int, maxsize: int, block: bool = False, **pool_kwargs: Any
    ) -> None:

        # Create a custom SSL context
        ssl_context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
        ssl_context.load_cert_chain(certfile=str(self.cert_file), keyfile=str(self.key_file))
        ssl_context.load_verify_locations(cafile=str(self.ca_file))
        ssl_context.check_hostname = False  # We're connecting to localhost
        ssl_context.verify_mode = ssl.CERT_REQUIRED

        super().init_poolmanager(
            connections,
            maxsize,
            block=block,
            ssl_context=ssl_context,
            **pool_kwargs,
        )


def wait_for_server(
    url: str,
    ca_file: Path,
    cert_file: Path | None = None,
    key_file: Path | None = None,
    timeout: float = 10.0,
) -> bool:
    """Wait for server to become responsive with mTLS verification."""
    start = time.time()
    while time.time() - start < timeout:
        with contextlib.suppress(Exception):
            if cert_file and key_file:
                response = requests.get(
                    url, timeout=1.0, verify=str(ca_file), cert=(str(cert_file), str(key_file))
                )
            else:
                response = requests.get(url, timeout=1.0, verify=str(ca_file))
            if response.status_code < 500:
                return True
        time.sleep(0.1)
    return False


class TestMTLSServer:
    """Integration tests for mTLS-enabled LocalAPIServer."""

    @pytest.fixture
    def tls_store(self) -> Iterator[TLSCertificateStore]:
        """Create a temporary TLS certificate store."""
        with tempfile.TemporaryDirectory() as tmpdir:
            yield TLSCertificateStore(Path(tmpdir))

    @pytest.fixture
    def ca(self, tls_store: TLSCertificateStore) -> CertificateAuthority:
        """Create a certificate authority."""
        return create_certificate_authority(tls_store)

    @pytest.fixture
    def server_creds(
        self, ca: CertificateAuthority, tls_store: TLSCertificateStore
    ) -> tuple[Path, Path, Path]:
        """Create server credentials and return paths."""
        _creds = create_server_credentials(ca, tls_store, "localhost")
        ca_cert_path = tls_store.ca_dir / "ca.pem"
        server_cert_path = tls_store.server_dir / "server.pem"
        server_key_path = tls_store.server_dir / "server-key.pem"

        return ca_cert_path, server_cert_path, server_key_path

    @pytest.fixture
    def client_creds(
        self, ca: CertificateAuthority, tls_store: TLSCertificateStore
    ) -> tuple[Path, Path]:
        """Create client credentials and return paths."""
        _creds = create_client_credentials(ca, tls_store, "test-client")

        client_cert_path = tls_store.client_dir / "test-client.pem"
        client_key_path = tls_store.client_dir / "test-client-key.pem"

        return client_cert_path, client_key_path

    @pytest.fixture
    def mtls_config(self, server_creds: tuple[Path, Path, Path]) -> MTLSConfig:
        """Create mTLS configuration with generated credentials."""
        ca_cert, server_cert, server_key = server_creds
        return MTLSConfig(
            enabled=True,
            require_client_cert=True,
            ca_cert_path=ca_cert,
            server_cert_path=server_cert,
            server_key_path=server_key,
            auto_generate=False,
        )

    def test_mtls_server_starts(self, mtls_config: MTLSConfig) -> None:
        """Test that mTLS server starts and reports correct status."""
        server = LocalAPIServer(
            host="127.0.0.1",
            port=0,  # Let OS assign
            mtls_config=mtls_config,
            production_mode=False,
        )

        try:
            server.start()
            time.sleep(0.5)  # Give server time to bind

            assert server.is_running is True
            assert server.port > 0

            status = server.get_status()
            assert status["mtls_enabled"] is True
            assert status["mtls_require_client_cert"] is True
            assert status["auth_mode"] == "mtls"
        finally:
            server.stop()
            time.sleep(0.2)

    def test_mtls_client_auth_success(
        self, mtls_config: MTLSConfig, client_creds: tuple[Path, Path]
    ) -> None:
        """Test successful client certificate authentication."""
        client_cert, client_key = client_creds
        server = LocalAPIServer(
            host="127.0.0.1",
            port=0,
            mtls_config=mtls_config,
            production_mode=False,
        )

        try:
            server.start()
            time.sleep(0.5)
            port = server.port
            base_url = f"https://localhost:{port}"

            # Create session with client cert
            assert mtls_config.ca_cert_path is not None
            session = requests.Session()
            adapter = MTLSHTTPAdapter(
                cert_file=client_cert,
                key_file=client_key,
                ca_file=mtls_config.ca_cert_path,
            )
            session.mount("https://", adapter)

            # Wait for server
            ca_cert = mtls_config.ca_cert_path
            assert ca_cert is not None
            assert wait_for_server(
                base_url + "/health",
                ca_cert,
                cert_file=client_cert,
                key_file=client_key,
                timeout=5.0,
            )

            # Make authenticated request
            response = session.get(f"{base_url}/health")
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "ok"

            # Check status endpoint
            response = session.get(f"{base_url}/api/status")
            assert response.status_code == 200
            data = response.json()
            assert data["mtls_enabled"] is True
        finally:
            server.stop()
            time.sleep(0.2)

    def test_mtls_without_client_cert_fails(self, mtls_config: MTLSConfig) -> None:
        """Test that requests without client cert are rejected."""
        server = LocalAPIServer(
            host="127.0.0.1",
            port=0,
            mtls_config=mtls_config,
            production_mode=False,
        )

        try:
            server.start()
            time.sleep(0.5)
            port = server.port
            base_url = f"https://localhost:{port}"

            # Create session WITHOUT client cert (just CA verification)
            session = requests.Session()
            ssl_context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
            ssl_context.load_verify_locations(cafile=str(mtls_config.ca_cert_path))
            ssl_context.check_hostname = False

            adapter = HTTPAdapter()
            adapter.init_poolmanager(1, 1, ssl_context=ssl_context)
            session.mount("https://", adapter)

            # Request should fail with 401 or SSL error
            try:
                response = session.get(f"{base_url}/health", timeout=2.0)
                # If we get a response, it should be unauthorized
                assert response.status_code in (401, 403)
            except (requests.exceptions.SSLError, requests.exceptions.ConnectionError):
                # SSL handshake failure is also acceptable
                pass
        finally:
            server.stop()
            time.sleep(0.2)

    def test_mtls_rejects_unknown_ca(
        self, mtls_config: MTLSConfig, tls_store: TLSCertificateStore
    ) -> None:
        """Test that client certs from unknown CA are rejected."""
        # Create a separate CA and client cert
        with tempfile.TemporaryDirectory() as tmpdir:
            other_store = TLSCertificateStore(Path(tmpdir))
            other_ca = create_certificate_authority(other_store)
            _other_client_creds = create_client_credentials(other_ca, other_store, "other-client")

            other_client_cert = other_store.client_dir / "other-client.pem"
            other_client_key = other_store.client_dir / "other-client-key.pem"

            server = LocalAPIServer(
                host="127.0.0.1",
                port=0,
                mtls_config=mtls_config,
                production_mode=False,
            )

            try:
                server.start()
                time.sleep(0.5)
                port = server.port
                base_url = f"https://localhost:{port}"

                assert mtls_config.ca_cert_path is not None
                # Try with client cert from different CA
                session = requests.Session()
                adapter = MTLSHTTPAdapter(
                    cert_file=other_client_cert,
                    key_file=other_client_key,
                    ca_file=mtls_config.ca_cert_path,  # Still use server's CA
                )
                session.mount("https://", adapter)

                try:
                    response = session.get(f"{base_url}/health", timeout=2.0)
                    # Should be rejected
                    assert response.status_code in (401, 403)
                except (requests.exceptions.SSLError, requests.exceptions.ConnectionError):
                    # SSL handshake failure is also acceptable
                    pass
            finally:
                server.stop()
                time.sleep(0.2)

    def test_mtls_optional_client_cert(
        self, tls_store: TLSCertificateStore, ca: CertificateAuthority
    ) -> None:
        """Test mTLS with optional client certificates."""
        _creds = create_server_credentials(ca, tls_store, "localhost")
        ca_cert = tls_store.ca_dir / "ca.pem"
        server_cert = tls_store.server_dir / "server.pem"
        server_key = tls_store.server_dir / "server-key.pem"

        mtls_config = MTLSConfig(
            enabled=True,
            require_client_cert=False,  # Optional
            ca_cert_path=ca_cert,
            server_cert_path=server_cert,
            server_key_path=server_key,
            auto_generate=False,
        )

        server = LocalAPIServer(
            host="127.0.0.1",
            port=0,
            mtls_config=mtls_config,
            production_mode=False,
        )

        try:
            server.start()
            time.sleep(0.5)
            port = server.port
            base_url = f"https://localhost:{port}"

            # Without client cert - should work
            session = requests.Session()
            ssl_context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
            ssl_context.load_verify_locations(cafile=str(ca_cert))
            ssl_context.check_hostname = False
            ssl_context.verify_mode = ssl.CERT_NONE

            adapter = HTTPAdapter()
            adapter.init_poolmanager(1, 1, ssl_context=ssl_context)
            session.mount("https://", adapter)

            response = session.get(f"{base_url}/health", timeout=2.0)
            assert response.status_code == 200
        finally:
            server.stop()
            time.sleep(0.2)

    def test_mtls_principal_source(
        self, mtls_config: MTLSConfig, client_creds: tuple[Path, Path]
    ) -> None:
        """Test that mTLS authenticated requests have correct principal source."""
        client_cert, client_key = client_creds
        server = LocalAPIServer(
            host="127.0.0.1",
            port=0,
            mtls_config=mtls_config,
            production_mode=False,
        )

        try:
            server.start()
            time.sleep(2.0)
            port = server.port
            base_url = f"https://localhost:{port}"

            assert mtls_config.ca_cert_path is not None
            session = requests.Session()
            adapter = MTLSHTTPAdapter(
                cert_file=client_cert,
                key_file=client_key,
                ca_file=mtls_config.ca_cert_path,
            )
            session.mount("https://", adapter)

            ca_cert = mtls_config.ca_cert_path
            assert ca_cert is not None
            assert wait_for_server(
                base_url + "/health",
                ca_cert,
                cert_file=client_cert,
                key_file=client_key,
                timeout=10.0,
            )

            # Request an endpoint that returns principal info
            response = session.get(f"{base_url}/api/status")
            assert response.status_code == 200
            data = response.json()
            assert data["auth_mode"] == "mtls"
        finally:
            server.stop()
            time.sleep(0.2)


class TestMTLSAutoGenerate:
    """Tests for automatic certificate generation."""

    def test_auto_generate_creates_certs(self) -> None:
        """Test that auto_generate creates all necessary certificates."""
        with tempfile.TemporaryDirectory() as tmpdir:
            store_path = Path(tmpdir) / "tls"
            mtls_config = MTLSConfig(
                enabled=True,
                auto_generate=True,
                cert_store_path=store_path,
                host="localhost",
            )

            server = LocalAPIServer(
                host="127.0.0.1",
                port=0,
                mtls_config=mtls_config,
                production_mode=False,
            )

            try:
                server.start()
                time.sleep(1.0)  # Give time for cert generation

                # Check that certificates were generated
                assert (store_path / "ca" / "ca.pem").exists()
                assert (store_path / "server" / "server.pem").exists()
                assert (store_path / "server" / "server-key.pem").exists()
            finally:
                server.stop()
                time.sleep(0.2)

    def test_auto_generate_reuses_existing(self) -> None:
        """Test that auto_generate reuses existing certificates."""
        with tempfile.TemporaryDirectory() as tmpdir:
            store_path = Path(tmpdir) / "tls"
            mtls_config = MTLSConfig(
                enabled=True,
                auto_generate=True,
                cert_store_path=store_path,
                host="localhost",
            )

            server = LocalAPIServer(
                host="127.0.0.1",
                port=0,
                mtls_config=mtls_config,
                production_mode=False,
            )

            try:
                server.start()
                time.sleep(1.0)

                # Get serial numbers
                ca_cert_path = store_path / "ca" / "ca.pem"
                ca_pem = ca_cert_path.read_bytes()
                ca_cert = x509.load_pem_x509_certificate(ca_pem)
                serial1 = ca_cert.serial_number

                server.stop()
                time.sleep(0.2)

                # Restart with same config
                server2 = LocalAPIServer(
                    host="127.0.0.1",
                    port=0,
                    mtls_config=mtls_config,
                    production_mode=False,
                )
                server2.start()
                time.sleep(0.5)

                # Should have same CA serial
                ca_pem2 = ca_cert_path.read_bytes()
                ca_cert2 = x509.load_pem_x509_certificate(ca_pem2)
                serial2 = ca_cert2.serial_number

                assert serial1 == serial2
            finally:
                with contextlib.suppress(Exception):
                    server2.stop()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
