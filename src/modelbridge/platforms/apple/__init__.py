"""Apple platform adapter package.

Phase: Apple Dev integration.

Provides macOS-specific integration including:
- Apple Silicon (arm64) vs Intel detection
- macOS version and memory reporting
- macOS Keychain integration via keyring
- AppleScript automation support via osascript
"""

from modelbridge.platforms.apple.adapter import ApplePlatformAdapter, create_apple_adapter

__all__ = ["ApplePlatformAdapter", "create_apple_adapter"]
