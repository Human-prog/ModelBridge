"""Security support track: redaction controls shipping in Phase 1.

SecureCore (credential storage), CodeShield (release integrity) and KernelGuard
(system posture diagnostics) arrive in later phases; see ``docs/ROADMAP.md``.

AEGISFORGE-X envelope encryption (Phase MB-1) provides an additional
defense-in-depth layer: profile/config data is encrypted with AES-256-GCM
before being stored, so even if the OS vault is compromised the plaintext
remains protected.

Week 2 additions: Token rotation and request signing for reduced blast radius.
Week 3 additions: mTLS for mutual authentication eliminating single-factor remote auth.
Week 4 additions: Sigstore keyless signing for tamper-evident compliance.
"""

from __future__ import annotations

from modelbridge.security.adapter_sandbox import (
    AdapterCapability,
    AdapterClient,
    AdapterErrorCode,
    AdapterException,
    AdapterMethod,
    AdapterSandboxProtocol,
    SandboxedAdapterBase,
)
from modelbridge.security.aegisforge_adapter import (
    AegisForgeUnavailableError,
    ModelBridgeCrypto,
)
from modelbridge.security.credential_broker import (
    CredentialAccessDeniedError,
    CredentialBroker,
    CredentialBrokerClient,
    CredentialError,
    CredentialPolicy,
    CredentialRequest,
    CredentialResponse,
    CredentialType,
    InMemoryVaultBackend,
    VaultBackend,
    WindowsCredentialManagerBackend,
    create_credential_broker,
)
from modelbridge.security.sandbox import (
    Capability,
    ResourceLimit,
    RestartPolicy,
    SandboxError,
    SandboxInfo,
    SandboxLaunchError,
    SandboxManager,
    SandboxPolicy,
    SandboxStatus,
    create_sandbox_manager,
    get_default_policy,
)
from modelbridge.security.sandbox_policy import (
    ComponentPolicy,
    PolicyRule,
    SandboxPolicyManager,
    create_policy_manager,
)
from modelbridge.security.securecore import (
    CredentialNotFoundError,
    CredentialStore,  # noqa: F401
    EncryptedCredentialStore,  # noqa: F401
    FallbackCredentialStore,  # noqa: F401
    KeyringVault,  # noqa: F401
    SecureCoreError,
    VaultUnavailableError,
    create_encrypted_securecore,
    get_securecore,
    reset_securecore_for_testing,
)
from modelbridge.security.sigstore import (
    SigstoreClient,
    SigstoreSignResult,
    SigstoreVerifyResult,
    create_sigstore_release_workflow,
    verify_sigstore_bundle,
)
from modelbridge.security.tls import (
    CACredentials,
    CertificateAuthority,
    CertificateConfig,
    MTLSConfig,
    TLSCertificateStore,
    TLSCredentials,
    create_certificate_authority,
    create_client_credentials,
    create_server_credentials,
)
from modelbridge.security.token_rotation import (
    ReplayProtection,
    RequestSigner,
    SigningConfig,
    TokenManager,
    TokenRotationError,
    create_request_signer,
    create_token_manager,
)

__all__ = [
    "AdapterCapability",
    "AdapterClient",
    "AdapterErrorCode",
    "AdapterException",
    "AdapterMethod",
    "AdapterSandboxProtocol",
    "AegisForgeUnavailableError",
    "CACredentials",
    "Capability",
    "CertificateAuthority",
    "CertificateConfig",
    "ComponentPolicy",
    "CredentialAccessDeniedError",
    "CredentialBroker",
    "CredentialBrokerClient",
    "CredentialError",
    "CredentialNotFoundError",
    "CredentialPolicy",
    "CredentialRequest",
    "CredentialResponse",
    "CredentialType",
    "InMemoryVaultBackend",
    "MTLSConfig",
    "ModelBridgeCrypto",
    "PolicyRule",
    "ReplayProtection",
    "RequestSigner",
    "ResourceLimit",
    "RestartPolicy",
    "SandboxError",
    "SandboxInfo",
    "SandboxLaunchError",
    "SandboxManager",
    "SandboxPolicy",
    "SandboxPolicyManager",
    "SandboxStatus",
    "SandboxedAdapterBase",
    "SecureCoreError",
    "SigningConfig",
    "SigstoreClient",
    "SigstoreSignResult",
    "SigstoreVerifyResult",
    "TLSCertificateStore",
    "TLSCredentials",
    "TokenManager",
    "TokenRotationError",
    "VaultBackend",
    "VaultUnavailableError",
    "WindowsCredentialManagerBackend",
    "create_certificate_authority",
    "create_client_credentials",
    "create_credential_broker",
    "create_encrypted_securecore",
    "create_policy_manager",
    "create_request_signer",
    "create_sandbox_manager",
    "create_server_credentials",
    "create_sigstore_release_workflow",
    "create_token_manager",
    "get_default_policy",
    "get_securecore",
    "reset_securecore_for_testing",
    "verify_sigstore_bundle",
]
