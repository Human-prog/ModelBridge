"""Security support track: redaction controls shipping in Phase 1.

SecureCore (credential storage), CodeShield (release integrity) and KernelGuard
(system posture diagnostics) arrive in later phases; see ``docs/ROADMAP.md``.

AEGISFORGE-X envelope encryption (Phase MB-1) provides an additional
defense-in-depth layer: profile/config data is encrypted with AES-256-GCM
before being stored, so even if the OS vault is compromised the plaintext
remains protected.
"""

from __future__ import annotations

from modelbridge.security.aegisforge_adapter import (
    AegisForgeUnavailableError,
    ModelBridgeCrypto,
)
from modelbridge.security.securecore import (
    CredentialNotFoundError,
    CredentialStore,
    EncryptedCredentialStore,
    FallbackCredentialStore,
    KeyringVault,
    SecureCoreError,
    VaultUnavailableError,
    create_encrypted_securecore,
    get_securecore,
    reset_securecore_for_testing,
)

__all__ = [
    "AegisForgeUnavailableError",
    "CredentialNotFoundError",
    "CredentialStore",
    "EncryptedCredentialStore",
    "FallbackCredentialStore",
    "KeyringVault",
    "ModelBridgeCrypto",
    "SecureCoreError",
    "VaultUnavailableError",
    "create_encrypted_securecore",
    "get_securecore",
    "reset_securecore_for_testing",
]
