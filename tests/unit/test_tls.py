"""Tests for mTLS certificate management and authentication."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from modelbridge.security.tls import (
    CertificateAuthority,
    CertificateConfig,
    CACredentials,
    MTLSConfig,
    TLSCertificateStore,
    TLSCredentials,
    create_certificate_authority,
    create_client_credentials,
    create_server_credentials,
)


class TestCertificateConfig:
    """Tests for CertificateConfig dataclass."""

    def test_default_config(self) -> None:
        config = CertificateConfig(common_name="test")
        assert config.common_name == "test"
        assert config.organization == "ModelBridge"
        assert config.validity_days == 365
        assert config.algorithm == "rsa"
        assert config.key_size == 2048

    def test_custom_config(self) -> None:
        config = CertificateConfig(
            common_name="custom",
            organization="TestOrg",
            validity_days=90,
            algorithm="ec",
            ec_curve="secp384r1",
        )
        assert config.common_name == "custom"
        assert config.organization == "TestOrg"
        assert config.validity_days == 90
        assert config.algorithm == "ec"
        assert config.ec_curve == "secp384r1"


class TestCertificateAuthority:
    """Tests for CertificateAuthority class."""

    def test_generate_ca(self) -> None:
        config = CertificateConfig(common_name="Test CA", validity_days=3650)
        ca = CertificateAuthority(config=config)

        assert ca.certificate is not None
        assert ca.private_key is not None
        assert ca.certificate.subject == ca.certificate.issuer  # Self-signed
        assert ca.certificate.extensions.get_extension_for_class(
            x509.BasicConstraints
        ).value.ca is True

    def test_load_existing_ca(self) -> None:
        config = CertificateConfig(common_name="Test CA", validity_days=3650)
        ca1 = CertificateAuthority(config=config)

        # Create credentials from existing CA
        from cryptography.hazmat.primitives import serialization

        ca_creds = CACredentials(
            certificate=ca1.certificate,
            private_key=ca1.private_key,
            certificate_pem=ca1.certificate.public_bytes(serialization.Encoding.PEM),
            private_key_pem=ca1.private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            ),
        )

        ca2 = CertificateAuthority(ca_credentials=ca_creds)
        assert ca2.certificate.subject == ca1.certificate.subject
        assert ca2.certificate.serial_number == ca1.certificate.serial_number

    def test_issue_server_certificate(self) -> None:
        config = CertificateConfig(common_name="Test CA", validity_days=3650)
        ca = CertificateAuthority(config=config)

        server_config = CertificateConfig(common_name="localhost", validity_days=365)
        server_creds = ca.issue_server_certificate(
            server_config, san_dns=["localhost", "example.com"], san_ips=["127.0.0.1", "::1"]
        )

        assert server_creds.certificate is not None
        assert server_creds.private_key is not None
        assert server_creds.certificate.subject != server_creds.certificate.issuer
        assert server_creds.certificate.issuer == ca.certificate.subject

        # Check extensions
        ext = server_creds.certificate.extensions.get_extension_for_class(
            x509.ExtendedKeyUsage
        )
        assert x509.oid.ExtendedKeyUsageOID.SERVER_AUTH in ext.value

        # Check SANs
        san_ext = server_creds.certificate.extensions.get_extension_for_class(
            x509.SubjectAlternativeName
        )
        san_values = [str(name.value) for name in san_ext.value]
        assert "localhost" in san_values
        assert "example.com" in san_values
        assert "127.0.0.1" in san_values
        assert "::1" in san_values

    def test_issue_client_certificate(self) -> None:
        config = CertificateConfig(common_name="Test CA", validity_days=3650)
        ca = CertificateAuthority(config=config)

        client_config = CertificateConfig(common_name="Test Client", validity_days=365)
        client_creds = ca.issue_client_certificate(client_config, "client-001")

        assert client_creds.certificate is not None
        assert client_creds.private_key is not None
        assert client_creds.certificate.issuer == ca.certificate.subject

        # Check extensions
        ext = client_creds.certificate.extensions.get_extension_for_class(
            x509.ExtendedKeyUsage
        )
        assert x509.oid.ExtendedKeyUsageOID.CLIENT_AUTH in ext.value

        # Check subject CN includes client ID
        cn = None
        for attr in client_creds.certificate.subject:
            if attr.oid == x509.oid.NameOID.COMMON_NAME:
                cn = attr.value
                break
        assert cn is not None
        assert "client-001" in cn

    def test_verify_certificate_valid(self) -> None:
        config = CertificateConfig(common_name="Test CA", validity_days=3650)
        ca = CertificateAuthority(config=config)

        server_config = CertificateConfig(common_name="localhost", validity_days=365)
        server_creds = ca.issue_server_certificate(server_config)

        assert ca.verify_certificate(server_creds.certificate) is True

    def test_verify_certificate_invalid(self) -> None:
        config1 = CertificateConfig(common_name="Test CA 1", validity_days=3650)
        ca1 = CertificateAuthority(config=config1)

        config2 = CertificateConfig(common_name="Test CA 2", validity_days=3650)
        ca2 = CertificateAuthority(config=config2)

        server_config = CertificateConfig(common_name="localhost", validity_days=365)
        server_creds = ca2.issue_server_certificate(server_config)

        # Certificate issued by ca2 should not verify against ca1
        assert ca1.verify_certificate(server_creds.certificate) is False


class TestTLSCertificateStore:
    """Tests for TLSCertificateStore class."""

    def test_ca_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = TLSCertificateStore(Path(tmpdir))

            config = CertificateConfig(common_name="Test CA", validity_days=3650)
            ca = CertificateAuthority(config=config)

            from cryptography.hazmat.primitives import serialization

            ca_creds = CACredentials(
                certificate=ca.certificate,
                private_key=ca.private_key,
                certificate_pem=ca.certificate.public_bytes(serialization.Encoding.PEM),
                private_key_pem=ca.private_key.private_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PrivateFormat.PKCS8,
                    encryption_algorithm=serialization.NoEncryption(),
                ),
            )

            store.save_ca(ca_creds)
            loaded = store.load_ca()

            assert loaded is not None
            assert loaded.certificate.subject == ca_creds.certificate.subject
            assert loaded.certificate.serial_number == ca_creds.certificate.serial_number

    def test_server_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = TLSCertificateStore(Path(tmpdir))

            config = CertificateConfig(common_name="Test CA", validity_days=3650)
            ca = CertificateAuthority(config=config)

            server_config = CertificateConfig(common_name="localhost", validity_days=365)
            server_creds = ca.issue_server_certificate(server_config)

            store.save_server("test-server", server_creds)
            loaded = store.load_server("test-server")

            assert loaded is not None
            assert loaded.certificate.subject == server_creds.certificate.subject
            assert loaded.certificate.serial_number == server_creds.certificate.serial_number

    def test_client_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = TLSCertificateStore(Path(tmpdir))

            config = CertificateConfig(common_name="Test CA", validity_days=3650)
            ca = CertificateAuthority(config=config)

            client_config = CertificateConfig(common_name="Test Client", validity_days=365)
            client_creds = ca.issue_client_certificate(client_config, "client-001")

            store.save_client("client-001", client_creds)
            loaded = store.load_client("client-001")

            assert loaded is not None
            assert loaded.certificate.subject == client_creds.certificate.subject
            assert loaded.certificate.serial_number == client_creds.certificate.serial_number

    def test_list_clients(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = TLSCertificateStore(Path(tmpdir))

            config = CertificateConfig(common_name="Test CA", validity_days=3650)
            ca = CertificateAuthority(config=config)

            client_config = CertificateConfig(common_name="Test Client", validity_days=365)
            for i in range(3):
                creds = ca.issue_client_certificate(client_config, f"client-{i}")
                store.save_client(f"client-{i}", creds)

            clients = store.list_clients()
            assert len(clients) == 3
            assert "client-0" in clients
            assert "client-1" in clients
            assert "client-2" in clients

    def test_revoke_client(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = TLSCertificateStore(Path(tmpdir))

            config = CertificateConfig(common_name="Test CA", validity_days=3650)
            ca = CertificateAuthority(config=config)

            client_config = CertificateConfig(common_name="Test Client", validity_days=365)
            creds = ca.issue_client_certificate(client_config, "client-001")
            store.save_client("client-001", creds)

            assert store.load_client("client-001") is not None
            result = store.revoke_client("client-001")
            assert result is True
            assert store.load_client("client-001") is None

    def test_revoke_nonexistent(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = TLSCertificateStore(Path(tmpdir))
            result = store.revoke_client("nonexistent")
            assert result is False


class TestCreateFunctions:
    """Tests for create_* factory functions."""

    def test_create_certificate_authority_new(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = TLSCertificateStore(Path(tmpdir))
            ca = create_certificate_authority(store)

            assert ca.certificate is not None
            assert ca.private_key is not None

            # Second call should load existing
            ca2 = create_certificate_authority(store)
            assert ca2.certificate.serial_number == ca.certificate.serial_number

    def test_create_server_credentials_auto(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = TLSCertificateStore(Path(tmpdir))
            ca = create_certificate_authority(store)

            creds = create_server_credentials(ca, store, "localhost")

            assert creds.certificate is not None
            assert creds.private_key is not None

            # Second call should load existing
            creds2 = create_server_credentials(ca, store, "localhost")
            assert creds2.certificate.serial_number == creds.certificate.serial_number

    def test_create_client_credentials_auto(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = TLSCertificateStore(Path(tmpdir))
            ca = create_certificate_authority(store)

            creds = create_client_credentials(ca, store, "test-client")

            assert creds.certificate is not None
            assert creds.private_key is not None

            # Second call should load existing
            creds2 = create_client_credentials(ca, store, "test-client")
            assert creds2.certificate.serial_number == creds.certificate.serial_number


class TestMTLSConfig:
    """Tests for MTLSConfig class."""

    def test_default_config(self) -> None:
        config = MTLSConfig()
        assert config.enabled is False
        assert config.require_client_cert is True
        assert config.auto_generate is True
        assert config.host == "127.0.0.1"

    def test_enabled_config(self) -> None:
        config = MTLSConfig(
            enabled=True,
            require_client_cert=False,
            host="0.0.0.0",
        )
        assert config.enabled is True
        assert config.require_client_cert is False
        assert config.host == "0.0.0.0"

    def test_to_ssl_context_args_disabled(self) -> None:
        config = MTLSConfig(enabled=False)
        args = config.to_ssl_context_args()
        assert args == {}

    def test_to_ssl_context_args_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            ca_cert = tmpdir / "ca.pem"
            server_cert = tmpdir / "server.pem"
            server_key = tmpdir / "server-key.pem"

            # Create dummy files
            ca_cert.write_text("dummy")
            server_cert.write_text("dummy")
            server_key.write_text("dummy")

            config = MTLSConfig(
                enabled=True,
                ca_cert_path=ca_cert,
                server_cert_path=server_cert,
                server_key_path=server_key,
            )
            args = config.to_ssl_context_args()
            assert args["cafile"] == str(ca_cert)
            assert args["certfile"] == str(server_cert)
            assert args["keyfile"] == str(server_key)


# Import x509 for extension checks
from cryptography import x509