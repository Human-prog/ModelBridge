"""ModelBridge Plugin Marketplace.

Option C paywall model: core open source, premium plugins paid.
JWT-signed license keys with HS256 for license management.
AEGISFORGE-X envelope encryption for premium plugin content.
Stripe payment provider integration for plugin purchases.
"""

from modelbridge.plugins.marketplace.packages import (
    _PLUMBING_DB,
    PREMIUM_PLUGINS,
    decrypt_plugin_content,
    encrypt_plugin_content,
    get_available_plugins,
    get_plugin_metadata,
)

__all__ = [
    "PREMIUM_PLUGINS",
    "_PLUMBING_DB",
    "decrypt_plugin_content",
    "encrypt_plugin_content",
    "get_available_plugins",
    "get_plugin_metadata",
]
