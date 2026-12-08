"""TLS/mTLS certificate management for ModelBridge local API server.

Provides certificate authority (CA) creation, server/client certificate generation,
and certificate validation for mutual TLS authentication.
"""

from __future__ import annotations

import datetime
import ipaddress
import logging
import os
import secrets
import shutil
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import NameOID

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class CertificateConfig:
    """Configuration for certificate generation."""

    common_name: str
    organization: str = "ModelBridge"
    organizational_unit: str = "Local API"
    country: str = "US"
    state: str = "CA"
    locality: str = "San Francisco"
    validity_days: int = 365
    key_size: int = 2048
    algorithm: str = "rsa"  # "rsa" or "ec"
    ec_curve: str = "secp256r1"  # for EC keys


@dataclass(frozen=True)
class TLSCredentials:
    """Container for TLS credentials (cert + private key)."""

    certificate: x509.Certificate
    private_key: Any  # rsa.RSAPrivateKey | ec.EllipticCurvePrivateKey
    certificate_pem: bytes
    private_key_pem: bytes

    def write_to_files(self, cert_path: Path, key_path: Path) -> None:
        """Write certificate and private key to PEM files."""
        cert_path.write_bytes(self.certificate_pem)
        key_path.write_bytes(self.private_key_pem)
        # Restrict key file permissions (Unix-like systems)
        try:
            key_path.chmod(0o600)
        except OSError:
            pass  # Windows doesn't support chmod the same way


@dataclass(frozen=True)
class CACredentials:
    """Container for CA credentials."""

    certificate: x509.Certificate
    private_key: Any
    certificate_pem: bytes
    private_key_pem: bytes

    def write_to_files(self, cert_path: Path, key_path: Path) -> None:
        """Write CA certificate and private key to PEM files."""
        cert_path.write_bytes(self.certificate_pem)
        key_path.write_bytes(self.private_key_pem)
        try:
            key_path.chmod(0o600)
        except OSError:
            pass


class CertificateAuthority:
    """Manages a Certificate Authority for issuing server and client certificates."""

    def __init__(
        self,
        ca_credentials: CACredentials | None = None,
        config: CertificateConfig | None = None,
    ) -> None:
        """Initialize CA with existing credentials or generate new ones."""
        if ca_credentials is not None:
            self._ca_cert = ca_credentials.certificate
            self._ca_key = ca_credentials.private_key
        elif config is not None:
            self._ca_cert, self._ca_key = self._generate_ca(config)
        else:
            # Default CA config
            default_config = CertificateConfig(
                common_name="ModelBridge Root CA",
                validity_days=3650,  # 10 years for CA
            )
            self._ca_cert, self._ca_key = self._generate_ca(default_config)

    def _generate_ca(self, config: CertificateConfig) -> tuple[x509.Certificate, Any]:
        """Generate a new CA certificate and private key."""
        # Generate private key
        if config.algorithm == "ec":
            private_key = ec.generate_private_key(ec.SECP256R1())
        else:
            private_key = rsa.generate_private_key(public_exponent=65537, key_size=config.key_size)

        # Build subject
        subject = x509.Name(
            [
                x509.NameAttribute(NameOID.COUNTRY_NAME, config.country),
                x509.NameAttribute(NameOID.STATE_OR_PROVINCE_NAME, config.state),
                x509.NameAttribute(NameOID.LOCALITY_NAME, config.locality),
                x509.NameAttribute(NameOID.ORGANIZATION_NAME, config.organization),
                x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, config.organizational_unit),
                x509.NameAttribute(NameOID.COMMON_NAME, config.common_name),
            ]
        )

        # Build certificate
        builder = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(subject)  # Self-signed
            .public_key(private_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(datetime.datetime.now(datetime.UTC))
            .not_valid_after(
                datetime.datetime.now(datetime.UTC) + datetime.timedelta(days=config.validity_days)
            )
            .add_extension(
                x509.BasicConstraints(ca=True, path_length=None), critical=True
            )
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=True,
                    crl_sign=True,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(private_key.public_key()),
                critical=False,
            )
        )

        certificate = builder.sign(private_key, hashes.SHA256())
        return certificate, private_key

    @property
    def certificate(self) -> x509.Certificate:
        return self._ca_cert

    @property
    def private_key(self) -> Any:
        return self._ca_key

    def issue_server_certificate(
        self,
        config: CertificateConfig,
        san_dns: list[str] | None = None,
        san_ips: list[str] | None = None,
    ) -> TLSCredentials:
        """Issue a server certificate signed by this CA."""
        if config.algorithm == "ec":
            private_key = ec.generate_private_key(ec.SECP256R1())
        else:
            private_key = rsa.generate_private_key(public_exponent=65537, key_size=config.key_size)

        subject = x509.Name(
            [
                x509.NameAttribute(NameOID.COUNTRY_NAME, config.country),
                x509.NameAttribute(NameOID.STATE_OR_PROVINCE_NAME, config.state),
                x509.NameAttribute(NameOID.LOCALITY_NAME, config.locality),
                x509.NameAttribute(NameOID.ORGANIZATION_NAME, config.organization),
                x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, config.organizational_unit),
                x509.NameAttribute(NameOID.COMMON_NAME, config.common_name),
            ]
        )

        builder = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(self._ca_cert.subject)
            .public_key(private_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(datetime.datetime.now(datetime.UTC))
            .not_valid_after(
                datetime.datetime.now(datetime.UTC) + datetime.timedelta(days=config.validity_days)
            )
            .add_extension(
                x509.BasicConstraints(ca=False, path_length=None), critical=True
            )
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    content_commitment=False,
                    key_encipherment=True,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=False,
                    crl_sign=False,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .add_extension(
                x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]),
                critical=True,
            )
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(private_key.public_key()),
                critical=False,
            )
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(self._ca_key.public_key()),
                critical=False,
            )
        )

        # Add Subject Alternative Names
        san_list: list[x509.DNSName | x509.IPAddress] = []
        if san_dns:
            san_list.extend(x509.DNSName(name) for name in san_dns)
        if san_ips:
            san_list.extend(x509.IPAddress(ipaddress.ip_address(ip)) for ip in san_ips)
        if san_list:
            builder = builder.add_extension(
                x509.SubjectAlternativeName(san_list), critical=False
            )

        certificate = builder.sign(self._ca_key, hashes.SHA256())

        cert_pem = certificate.public_bytes(serialization.Encoding.PEM)
        key_pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )

        return TLSCredentials(
            certificate=certificate,
            private_key=private_key,
            certificate_pem=cert_pem,
            private_key_pem=key_pem,
        )

    def issue_client_certificate(
        self,
        config: CertificateConfig,
        client_id: str,
    ) -> TLSCredentials:
        """Issue a client certificate signed by this CA."""
        if config.algorithm == "ec":
            private_key = ec.generate_private_key(ec.SECP256R1())
        else:
            private_key = rsa.generate_private_key(public_exponent=65537, key_size=config.key_size)

        subject = x509.Name(
            [
                x509.NameAttribute(NameOID.COUNTRY_NAME, config.country),
                x509.NameAttribute(NameOID.STATE_OR_PROVINCE_NAME, config.state),
                x509.NameAttribute(NameOID.LOCALITY_NAME, config.locality),
                x509.NameAttribute(NameOID.ORGANIZATION_NAME, config.organization),
                x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, config.organizational_unit),
                x509.NameAttribute(NameOID.COMMON_NAME, f"{config.common_name} - {client_id}"),
            ]
        )

        builder = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(self._ca_cert.subject)
            .public_key(private_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(datetime.datetime.now(datetime.UTC))
            .not_valid_after(
                datetime.datetime.now(datetime.UTC) + datetime.timedelta(days=config.validity_days)
            )
            .add_extension(
                x509.BasicConstraints(ca=False, path_length=None), critical=True
            )
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=True,
                    key_cert_sign=False,
                    crl_sign=False,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .add_extension(
                x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.CLIENT_AUTH]),
                critical=True,
            )
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(private_key.public_key()),
                critical=False,
            )
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(self._ca_key.public_key()),
                critical=False,
            )
        )

        certificate = builder.sign(self._ca_key, hashes.SHA256())

        cert_pem = certificate.public_bytes(serialization.Encoding.PEM)
        key_pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )

        return TLSCredentials(
            certificate=certificate,
            private_key=private_key,
            certificate_pem=cert_pem,
            private_key_pem=key_pem,
        )

    def verify_certificate(self, certificate: x509.Certificate) -> bool:
        """Verify a certificate was issued by this CA."""
        try:
            # Get the signature algorithm OID
            sig_alg_oid = certificate.signature_hash_algorithm
            if sig_alg_oid is None:
                return False
            # Use the appropriate padding based on key type
            from cryptography.hazmat.primitives.asymmetric import padding

            if isinstance(self._ca_key, rsa.RSAPrivateKey):
                self._ca_key.public_key().verify(
                    certificate.signature,
                    certificate.tbs_certificate_bytes,
                    padding.PKCS1v15(),
                    sig_alg_oid,
                )
            elif isinstance(self._ca_key, ec.EllipticCurvePrivateKey):
                self._ca_key.public_key().verify(
                    certificate.signature,
                    certificate.tbs_certificate_bytes,
                    ec.ECDSA(sig_alg_oid),
                )
            else:
                return False
            return True
        except Exception:
            return False

    def export_ca_bundle(self) -> bytes:
        """Export CA certificate as PEM bundle."""
        return self._ca_cert.public_bytes(serialization.Encoding.PEM)


class TLSCertificateStore:
    """Manages TLS certificates on disk with atomic operations."""

    def __init__(self, base_path: Path) -> None:
        self.base_path = base_path
        self.base_path.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

        # Subdirectories
        self.ca_dir = self.base_path / "ca"
        self.server_dir = self.base_path / "server"
        self.client_dir = self.base_path / "clients"
        self.ca_dir.mkdir(exist_ok=True)
        self.server_dir.mkdir(exist_ok=True)
        self.client_dir.mkdir(exist_ok=True)

    def ca_paths(self) -> tuple[Path, Path]:
        """Return (cert_path, key_path) for CA."""
        return self.ca_dir / "ca.pem", self.ca_dir / "ca-key.pem"

    def server_paths(self, name: str = "server") -> tuple[Path, Path]:
        """Return (cert_path, key_path) for server certificate."""
        return self.server_dir / f"{name}.pem", self.server_dir / f"{name}-key.pem"

    def client_paths(self, client_id: str) -> tuple[Path, Path]:
        """Return (cert_path, key_path) for client certificate."""
        safe_id = client_id.replace("/", "_").replace("\\", "_")
        return self.client_dir / f"{safe_id}.pem", self.client_dir / f"{safe_id}-key.pem"

    def save_ca(self, ca: CACredentials) -> None:
        """Save CA credentials atomically."""
        with self._lock:
            cert_path, key_path = self.ca_paths()
            ca.write_to_files(cert_path, key_path)

    def load_ca(self) -> CACredentials | None:
        """Load CA credentials if they exist."""
        cert_path, key_path = self.ca_paths()
        if not cert_path.exists() or not key_path.exists():
            return None
        cert_pem = cert_path.read_bytes()
        key_pem = key_path.read_bytes()
        cert = x509.load_pem_x509_certificate(cert_pem)
        key = serialization.load_pem_private_key(key_pem, password=None)
        return CACredentials(
            certificate=cert,
            private_key=key,
            certificate_pem=cert_pem,
            private_key_pem=key_pem,
        )

    def save_server(self, name: str, creds: TLSCredentials) -> None:
        """Save server credentials atomically."""
        with self._lock:
            cert_path, key_path = self.server_paths(name)
            creds.write_to_files(cert_path, key_path)

    def load_server(self, name: str = "server") -> TLSCredentials | None:
        """Load server credentials if they exist."""
        cert_path, key_path = self.server_paths(name)
        if not cert_path.exists() or not key_path.exists():
            return None
        cert_pem = cert_path.read_bytes()
        key_pem = key_path.read_bytes()
        cert = x509.load_pem_x509_certificate(cert_pem)
        key = serialization.load_pem_private_key(key_pem, password=None)
        return TLSCredentials(
            certificate=cert,
            private_key=key,
            certificate_pem=cert_pem,
            private_key_pem=key_pem,
        )

    def save_client(self, client_id: str, creds: TLSCredentials) -> None:
        """Save client credentials atomically."""
        with self._lock:
            cert_path, key_path = self.client_paths(client_id)
            creds.write_to_files(cert_path, key_path)

    def load_client(self, client_id: str) -> TLSCredentials | None:
        """Load client credentials if they exist."""
        cert_path, key_path = self.client_paths(client_id)
        if not cert_path.exists() or not key_path.exists():
            return None
        cert_pem = cert_path.read_bytes()
        key_pem = key_path.read_bytes()
        cert = x509.load_pem_x509_certificate(cert_pem)
        key = serialization.load_pem_private_key(key_pem, password=None)
        return TLSCredentials(
            certificate=cert,
            private_key=key,
            certificate_pem=cert_pem,
            private_key_pem=key_pem,
        )

    def list_clients(self) -> list[str]:
        """List all client IDs with certificates."""
        clients = []
        for cert_file in self.client_dir.glob("*.pem"):
            if not cert_file.name.endswith("-key.pem"):
                client_id = cert_file.stem
                clients.append(client_id)
        return clients

    def revoke_client(self, client_id: str) -> bool:
        """Revoke a client certificate by removing its files."""
        with self._lock:
            cert_path, key_path = self.client_paths(client_id)
            removed = False
            if cert_path.exists():
                cert_path.unlink()
                removed = True
            if key_path.exists():
                key_path.unlink()
                removed = True
            return removed


def create_certificate_authority(
    store: TLSCertificateStore,
    config: CertificateConfig | None = None,
) -> CertificateAuthority:
    """Create or load a Certificate Authority from the store."""
    existing = store.load_ca()
    if existing:
        return CertificateAuthority(ca_credentials=existing)

    if config is None:
        config = CertificateConfig(
            common_name="ModelBridge Root CA",
            validity_days=3650,
        )

    ca = CertificateAuthority(config=config)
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
    return ca


def create_server_credentials(
    ca: CertificateAuthority,
    store: TLSCertificateStore,
    host: str,
    config: CertificateConfig | None = None,
    name: str = "server",
) -> TLSCredentials:
    """Create or load server TLS credentials."""
    existing = store.load_server(name)
    if existing:
        return existing

    if config is None:
        config = CertificateConfig(
            common_name=host,
            validity_days=365,
        )

    # Determine SANs
    san_dns = ["localhost"]
    san_ips = ["127.0.0.1", "::1"]
    if host not in ("127.0.0.1", "localhost", "::1"):
        san_dns.append(host)
        try:
            san_ips.append(host)  # Might be an IP
        except ValueError:
            pass  # Not an IP

    creds = ca.issue_server_certificate(config, san_dns=san_dns, san_ips=san_ips)
    store.save_server(name, creds)
    return creds


def create_client_credentials(
    ca: CertificateAuthority,
    store: TLSCertificateStore,
    client_id: str,
    config: CertificateConfig | None = None,
) -> TLSCredentials:
    """Create or load client TLS credentials."""
    existing = store.load_client(client_id)
    if existing:
        return existing

    if config is None:
        config = CertificateConfig(
            common_name="ModelBridge Client",
            validity_days=365,
        )

    creds = ca.issue_client_certificate(config, client_id)
    store.save_client(client_id, creds)
    return creds


class MTLSConfig:
    """Configuration for mutual TLS server."""

    def __init__(
        self,
        *,
        enabled: bool = False,
        require_client_cert: bool = True,
        ca_cert_path: Path | None = None,
        server_cert_path: Path | None = None,
        server_key_path: Path | None = None,
        cert_store_path: Path | None = None,
        auto_generate: bool = True,
        host: str = "127.0.0.1",
    ) -> None:
        self.enabled = enabled
        self.require_client_cert = require_client_cert
        self.ca_cert_path = ca_cert_path
        self.server_cert_path = server_cert_path
        self.server_key_path = server_key_path
        self.cert_store_path = cert_store_path or Path.home() / ".modelbridge" / "tls"
        self.auto_generate = auto_generate
        self.host = host

    def to_ssl_context_args(self) -> dict[str, Any]:
        """Convert to arguments suitable for ssl.create_default_context()."""
        if not self.enabled:
            return {}

        args: dict[str, Any] = {}
        if self.ca_cert_path and self.ca_cert_path.exists():
            args["cafile"] = str(self.ca_cert_path)
        if self.server_cert_path and self.server_cert_path.exists():
            args["certfile"] = str(self.server_cert_path)
        if self.server_key_path and self.server_key_path.exists():
            args["keyfile"] = str(self.server_key_path)
        return args