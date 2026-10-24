"""ModelBridge observability and audit logging.

Phase 13: structured logs with levels; operational metrics; audit extensions for
routing/monitoring events; rotation and retention policy (documented, tested);
bounded content-free diagnostics export.

Logs never contain prompts, completions or secrets (security tests). Rotation/
retention run and are tested; the audit log remains append-only by construction.
A diagnostics export exists, is bounded, and is content-free.

Logging levels:
  TRACE - extremely verbose, development-only detail
  DEBUG - development-focused diagnostics
  INFO - operational events (startup, shutdown, model switched, profile loaded)
  WARN - non-critical but noteworthy events
  ERROR - failures that did not prevent continued operation
  SEVERE - serious failures, data loss, security-relevant events
"""

from modelbridge.logging.audit import (
    AuditEvent,
    AuditExtension,
)
from modelbridge.logging.diagnostics import (
    DiagnosticsExport,
    DiagnosticsExporter,
)
from modelbridge.logging.rotation import (
    RetentionPolicy,
    RotationManager,
    RotationResult,
    run_rotation,
)

__all__ = [
    "AuditEvent",
    "AuditExtension",
    "AuditLogger",
    "DiagnosticsExport",
    "DiagnosticsExporter",
    "RetentionPolicy",
    "RotationManager",
    "RotationResult",
    "run_rotation",
]
