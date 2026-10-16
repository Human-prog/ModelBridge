"""ModelBridge: local-first model provider connection and switching for AI development tools.

Track A (core product): provider/platform adapters, compatibility evaluation,
connection profiles, and safe configuration transactions.

Track B (security support): credential protection, redaction, build and release
integrity, read-only system diagnostics.

Phase 3 adds saved connection profiles, model-to-model switching, audit-log
history and recorded-backup restore on top of the Phase 2 audited
configuration transactions; see ``docs/PHASE_STATUS.md`` for the verified
state of the repository.
"""

from __future__ import annotations

__version__ = "0.3.0"
