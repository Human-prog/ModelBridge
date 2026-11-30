"""Premium plugin packages with encrypted distribution for ModelBridge (Option C).

Provides encrypted plugin content using AEGISFORGE-X envelope encryption (AES-256-GCM).
Premium plugins are delivered encrypted and can only be decrypted with a valid license key.

Usage::

    from modelbridge.security import ModelBridgeCrypto
    from modelbridge.plugins.marketplace.packages import encrypt_plugin_content, \
        decrypt_plugin_content, get_plugin_metadata

    crypto = ModelBridgeCrypto(master_key)
    plugin_name = "premium-filters"
    content = b'{"filters": ["gradient", "blur"]}'

    # Encrypt for distribution
    envelope_hex = encrypt_plugin_content(plugin_name, crypto, content)

    # Decrypt with valid license
    decrypted = decrypt_plugin_content(plugin_name, crypto, envelope_hex)
"""

from __future__ import annotations

import logging
from typing import Any

from modelbridge.core.errors import ModelBridgeError
from modelbridge.security.aegisforge_adapter import ModelBridgeCrypto

_LOGGER = logging.getLogger(__name__)

# Premium plugin metadata
PREMIUM_PLUGINS: dict[str, dict[str, Any]] = {
    "premium-filters": {
        "name": "premium-filters",
        "version": "1.0.0",
        "description": "Advanced UI filter components",
        "category": "ui-enhancements",
        "features": ["gradient-filters", "blur-effects", "border-radius"],
    },
    "admin-dashboard": {
        "name": "admin-dashboard",
        "version": "2.0.0",
        "description": "Full admin dashboard with analytics",
        "category": "admin-tools",
        "features": ["real-time-metrics", "user-management", "export"],
    },
}


class PackageError(ModelBridgeError):
    """Base error for package operations."""


class PackageNotFoundError(PackageError):
    """Raised when a premium package is not found."""


class LicenseRequiredError(PackageError):
    """Raised when a valid license key is required but not provided."""


def get_plugin_metadata(plugin_name: str) -> dict[str, Any]:
    """Get premium plugin metadata.

    Args:
        plugin_name: Name of the premium plugin.

    Returns:
        Plugin metadata dictionary.

    Raises:
        PackageNotFoundError: If the plugin is not found.
    """
    if plugin_name not in PREMIUM_PLUGINS:
        raise PackageNotFoundError(f"Premium plugin '{plugin_name}' not found")
    return PREMIUM_PLUGINS[plugin_name]


def encrypt_plugin_content(plugin_name: str, crypto: ModelBridgeCrypto, content: bytes) -> str:
    """Encrypt plugin content with AEGISFORGE-X envelope encryption.

    Args:
        plugin_name: Name of the premium plugin.
        crypto: Configured ModelBridgeCrypto instance with master key.
        content: Raw plugin content bytes to encrypt.

    Returns:
        Hex-encoded envelope representing the encrypted content.

    Raises:
        PackageError: If AEGISFORGE-X is unavailable or encryption fails.
    """
    if not crypto.available():
        raise PackageError("AEGISFORGE-X is not available for encryption")

    try:
        # Get plugin metadata for AAD (Additional Authenticated Data)
        get_plugin_metadata(plugin_name)
        aad = f"plugin:{plugin_name}".encode()

        # Encrypt the content
        envelope = crypto.seal_profile(content, aad=aad)

        # Return hex-encoded envelope for storage/transmission
        envelope_hex = envelope.hex()
        _LOGGER.info("Encrypted plugin content for %s", plugin_name)
        return envelope_hex

    except Exception as exc:
        _LOGGER.exception("Failed to encrypt plugin content")
        raise PackageError(f"Failed to encrypt plugin content: {exc}") from exc


def decrypt_plugin_content(plugin_name: str, crypto: ModelBridgeCrypto, envelope_hex: str) -> bytes:
    """Decrypt plugin content with AEGISFORGE-X envelope encryption.

    Args:
        plugin_name: Name of the premium plugin.
        crypto: Configured ModelBridgeCrypto instance with master key.
        envelope_hex: Hex-encoded envelope from encrypt_plugin_content.

    Returns:
        Decrypted plugin content bytes.

    Raises:
        PackageError: If decryption fails or license is invalid.
        PackageNotFoundError: If the plugin is not found.
    """
    if not crypto.available():
        raise PackageError("AEGISFORGE-X is not available for decryption")

    try:
        # Get plugin metadata for AAD
        get_plugin_metadata(plugin_name)
        aad = f"plugin:{plugin_name}".encode()

        # Decrypt the content
        envelope = bytes.fromhex(envelope_hex)
        plaintext = crypto.open_profile(envelope, aad=aad)

        _LOGGER.info("Decrypted plugin content for %s", plugin_name)
        return plaintext

    except Exception as exc:
        _LOGGER.exception("Failed to decrypt plugin content")
        raise PackageError(f"Failed to decrypt plugin content: {exc}") from exc


def get_available_plugins() -> list[dict[str, Any]]:
    """Get list of available premium plugins with metadata.

    Returns:
        List of plugin dictionaries with name, version, description, and features.
    """
    plugins = []
    for _name, metadata in PREMIUM_PLUGINS.items():
        plugins.append(
            {
                "name": metadata["name"],
                "version": metadata["version"],
                "description": metadata["description"],
                "category": metadata.get("category", "unknown"),
                "features": metadata.get("features", []),
            }
        )
    return plugins


_PLUMBING_DB: dict[str, dict[str, Any]] = {
    "plumbing-basic": {
        "name": "plumbing-basic",
        "version": "1.0.0",
        "description": "Basic plumbing utilities",
        "category": "utilities",
        "is_subscription": False,
        "trial_days": 7,
    },
    "plumbing-pro": {
        "name": "plumbing-pro",
        "version": "2.0.0",
        "description": "Professional plumbing tools",
        "category": "utilities",
        "is_subscription": True,
        "trial_days": 0,
    },
}
