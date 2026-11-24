"""ModelBridge: local-first model provider connection and switching for AI development tools.

Track A (core product): provider/platform adapters, compatibility evaluation,
connection profiles, and safe configuration transactions.

Track B (security support): credential protection, redaction, build and release
integrity, read-only system diagnostics.

Phase 5 adds the generic OpenAI-compatible provider adapter (local servers
through their documented ``GET {base_url}/models`` endpoint, loopback-first
credential policy) on top of the Phase 4 model registry, Phase 3 profiles,
switching, history and rollback; see ``docs/PHASE_STATUS.md`` for the verified
state of the repository.
"""

from __future__ import annotations

__version__ = "0.6.0"

# Re-export the public SDK surface for external connector developers.
from modelbridge.sdk import (  # noqa: E402
    AuthScheme,
    BaseConnector,
    CapabilityState,
    ConnectorCallResult,
    ConnectorCapability,
    ConnectorDescriptor,
    ConnectorHealth,
    ConnectorManifest,
    ConnectorType,
)

__all__ = [
    "__version__",
    "AuthScheme",
    "BaseConnector",
    "CapabilityState",
    "ConnectorCallResult",
    "ConnectorCapability",
    "ConnectorDescriptor",
    "ConnectorHealth",
    "ConnectorManifest",
    "ConnectorType",
]
