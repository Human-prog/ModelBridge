"""Platform adapter protocol.

A platform adapter knows how one destination (OpenCode, OpenClaw, Cursor, ...)
is configured and how to change it safely.  Adapters are registered in the
:class:`modelbridge.core.registry.PlatformRegistry`.

Failure policy
--------------
* Missing installation or configuration is reported as data
  (``PlatformDetection``, ``ConfigurationSummary``), not exceptions.
* ``plan_configuration`` and ``validate_configuration`` never modify the
  filesystem.
* ``apply_configuration`` performs exactly the change described by the given
  plan and nothing else; the surrounding transaction (backup, approval,
  verification, rollback) is orchestrated by the core, never by the adapter.

Safety rules for implementations
--------------------------------
* Preserve unrelated configuration fields; never rewrite whole files when a
  targeted change is possible.
* Use atomic replacement semantics and detect concurrent modification
  (compare the file hash seen at plan time with the hash at apply time).
* Never claim success because a file write succeeded; success comes from
  validation and verification.
* Report anything not safely automatable through ``ConfigurationPlan.notes`` or
  the returned result instead of attempting risky workarounds.
"""

from __future__ import annotations

from typing import ClassVar, Protocol, runtime_checkable

from modelbridge.contracts.operation_v1 import (
    BackupReference,
    ConfigurationPlan,
    OperationResult,
    ValidationResult,
    VerificationResult,
)
from modelbridge.contracts.platform_v1 import (
    ConfigurationSummary,
    PlatformDescriptor,
    PlatformDetection,
)
from modelbridge.contracts.profile_v1 import ConnectionProfile


@runtime_checkable
class PlatformAdapter(Protocol):
    """Structural interface every platform adapter implements."""

    platform_id: ClassVar[str]
    """Stable identifier, for example ``"opencode"``."""
    display_name: ClassVar[str]
    """Human-readable name for CLI display."""

    def detect(self) -> PlatformDetection:
        """Report whether the platform is installed and where its configuration lives."""
        ...

    def describe(self) -> PlatformDescriptor:
        """Return the platform's capability card for compatibility evaluation.

        Only positive, verified claims belong here.  Unknown automation support
        is ``CapabilityState.UNKNOWN``, not a guess.
        """
        ...

    def inspect_configuration(self) -> ConfigurationSummary:
        """Summarise the current configuration read-only; never modify anything."""
        ...

    def plan_configuration(self, profile: ConnectionProfile) -> ConfigurationPlan:
        """Build, in memory, the change that would connect ``profile``.

        The plan lists every file it would touch (``affected_paths``) and a
        redacted human-readable preview.  No writes may happen here.
        """
        ...

    def validate_configuration(
        self, plan: ConfigurationPlan, profile: ConnectionProfile
    ) -> ValidationResult:
        """Check a plan (or an applied change) for correctness without side effects.

        The profile carries the target values the plan was computed from; both
        are needed to re-derive and validate the proposed state.
        """
        ...

    def apply_configuration(
        self, plan: ConfigurationPlan, profile: ConnectionProfile
    ) -> OperationResult:
        """Apply an approved plan using the smallest possible change.

        The change is the one described by *plan* for *profile*; nothing else
        may be written.  The surrounding transaction (backup, approval,
        verification, rollback) is orchestrated by the core.

        Raises:
            ConfigurationApplyError: for unexpected failures; expected
                permission/concurrency problems are returned as failed results.
        """
        ...

    def verify_connection(self, profile: ConnectionProfile) -> VerificationResult:
        """Verify, at an explicit depth, that the platform can use the target model.

        ``STATIC`` verification must not be reported as proof that the model
        works; only ``LIVE_CONNECTION`` or ``END_TO_END`` checks support that.
        """
        ...

    def restore_backup(self, backup: BackupReference) -> OperationResult:
        """Restore a previously created backup of a configuration file."""
        ...
