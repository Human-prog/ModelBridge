"""Core orchestration: registries, compatibility evaluation, and (Phase 2)
planning, transactions, verification, rollback and diagnostics.

The core orchestrator contains no platform-specific configuration logic.  It
requests standardised operations from adapters that implement the provider and
platform contracts.
"""

from __future__ import annotations
