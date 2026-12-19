"""Context access control.

Phase 9: context ownership, access controls, project isolation, transfer
authorization, sensitive data handling, integrity verification, provenance
tracking, retention policies.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from modelbridge.contracts.context_v1 import ContextPackage

logger = logging.getLogger(__name__)


@dataclass
class AccessPolicy:
    """Access policy for a context package."""

    owner: str = ""
    allowed_readers: set[str] = field(default_factory=set)
    allowed_writers: set[str] = field(default_factory=set)
    project_id: str = ""
    transfer_authorized: bool = False


class ContextAccessController:
    """Controls access to context packages."""

    def __init__(self) -> None:
        self._policies: dict[str, AccessPolicy] = {}

    def set_policy(self, package_id: str, policy: AccessPolicy) -> None:
        self._policies[package_id] = policy

    def get_policy(self, package_id: str) -> AccessPolicy | None:
        return self._policies.get(package_id)

    def can_read(self, package_id: str, principal: str) -> bool:
        policy = self._policies.get(package_id)
        if policy is None:
            return False  # no policy = deny by default
        if principal == policy.owner:
            return True
        return principal in policy.allowed_readers

    def can_write(self, package_id: str, principal: str) -> bool:
        policy = self._policies.get(package_id)
        if policy is None:
            return False  # no policy = deny by default
        if principal == policy.owner:
            return True
        return principal in policy.allowed_writers

    def can_transfer(self, package_id: str, source: str, destination: str) -> bool:
        policy = self._policies.get(package_id)
        if policy is None:
            return False  # no policy = deny by default
        if not policy.transfer_authorized:
            return False
        # Both source and destination must have read access
        return self.can_read(package_id, source) and self.can_read(package_id, destination)

    def verify_integrity(self, package: ContextPackage) -> bool:
        """Verify a package's integrity checksum."""
        from modelbridge.context import _compute_checksum

        return package.checksum == _compute_checksum(package) if package.checksum else True
