"""Unit tests for Secure Credential Management (M4.2).

Uses the in-memory ``FallbackCredentialStore`` (no OS keyring required) and a
temporary audit log file so no real credentials or keyring are touched.
"""

from __future__ import annotations

import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from modelbridge.security.audit import AuditLog
from modelbridge.security.credentials import (
    CredentialError,
    CredentialManager,
    CredentialNotManagedError,
)
from modelbridge.security.securecore import (
    FallbackCredentialStore,
    VaultUnavailableError,
    reset_securecore_for_testing,
)


@pytest.fixture
def audit_path() -> Iterator[Path]:
    with tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False) as fh:
        path = Path(fh.name)
    yield path
    path.unlink(missing_ok=True)


@pytest.fixture
def manager(audit_path: Path) -> CredentialManager:
    reset_securecore_for_testing()
    store = FallbackCredentialStore()
    audit_log = AuditLog(audit_path)
    return CredentialManager(store=store, audit_log=audit_log, production_mode=False)


class TestCredentialManagerStore:
    def test_store_returns_reference(self, manager: CredentialManager) -> None:
        ref = manager.store_credential("super-secret", purpose="test-api-key")
        assert isinstance(ref, str)
        assert len(ref) > 0

    def test_store_empty_refuses(self, manager: CredentialManager) -> None:
        with pytest.raises(CredentialError, match="empty"):
            manager.store_credential("", purpose="test")

    def test_store_custom_reference(self, manager: CredentialManager) -> None:
        ref = manager.store_credential("secret", purpose="test", reference="my-ref")
        assert ref == "my-ref"

    def test_get_round_trip(self, manager: CredentialManager) -> None:
        ref = manager.store_credential("my-secret", purpose="test")
        assert manager.get_credential(ref) == "my-secret"

    def test_get_unknown_raises(self, manager: CredentialManager) -> None:
        with pytest.raises(CredentialNotManagedError):
            manager.get_credential("does-not-exist")

    def test_rotate_returns_new_reference(self, manager: CredentialManager) -> None:
        old_ref = manager.store_credential("old-secret", purpose="test")
        new_ref = manager.rotate_credential(old_ref, "new-secret")
        assert new_ref != old_ref
        assert manager.get_credential(new_ref) == "new-secret"

    def test_rotate_empty_refuses(self, manager: CredentialManager) -> None:
        ref = manager.store_credential("secret", purpose="test")
        with pytest.raises(CredentialError, match="empty"):
            manager.rotate_credential(ref, "")

    def test_rotate_unknown_creates_new_reference(self, manager: CredentialManager) -> None:
        # rotate_credential does not validate old reference existence
        # (existing SecureCore behavior); it just creates a new reference.
        new_ref = manager.rotate_credential("does-not-exist", "new-secret")
        assert manager.get_credential(new_ref) == "new-secret"

    def test_delete_removes_credential(self, manager: CredentialManager) -> None:
        ref = manager.store_credential("secret", purpose="test")
        manager.delete_credential(ref)
        with pytest.raises(CredentialNotManagedError):
            manager.get_credential(ref)

    def test_delete_unknown_raises(self, manager: CredentialManager) -> None:
        with pytest.raises(CredentialNotManagedError):
            manager.delete_credential("does-not-exist")

    def test_revoke_then_get_raises(self, manager: CredentialManager) -> None:
        ref = manager.store_credential("secret", purpose="revoke-test")
        manager.revoke_credential(ref)
        with pytest.raises(CredentialNotManagedError, match="revoked"):
            manager.get_credential(ref)

    def test_revoke_unknown_raises(self, manager: CredentialManager) -> None:
        with pytest.raises(CredentialNotManagedError):
            manager.revoke_credential("does-not-exist")

    def test_revoke_idempotent(self, manager: CredentialManager) -> None:
        ref = manager.store_credential("secret", purpose="idempotent-test")
        manager.revoke_credential(ref)
        # Second revocation of the same reference is a no-op, not an error.
        manager.revoke_credential(ref)
        with pytest.raises(CredentialNotManagedError, match="revoked"):
            manager.get_credential(ref)

    def test_revoke_audit_no_secret(self, manager: CredentialManager, audit_path: Path) -> None:
        ref = manager.store_credential("top-secret-value", purpose="audit-revoke")
        manager.revoke_credential(ref)
        log = audit_path.read_text(encoding="utf-8")
        assert "top-secret-value" not in log
        assert "revoked" in log

    def test_production_mode_requires_vault(self, audit_path: Path) -> None:
        reset_securecore_for_testing()
        store = FallbackCredentialStore()
        audit_log = AuditLog(audit_path)
        with pytest.raises(VaultUnavailableError, match="Production mode"):
            CredentialManager(
                store=store,
                audit_log=audit_log,
                production_mode=True,
            )

    def test_audit_log_written(self, manager: CredentialManager, audit_path: Path) -> None:
        ref = manager.store_credential("secret", purpose="audit-test")
        lines = audit_path.read_text(encoding="utf-8").strip().splitlines()
        assert len(lines) >= 1
        # No raw credential in the audit log
        assert "secret" not in audit_path.read_text(encoding="utf-8")


class TestCredentialManagerDefaultStore:
    def test_default_uses_active_securecore(self, audit_path: Path) -> None:
        reset_securecore_for_testing()
        audit_log = AuditLog(audit_path)
        manager = CredentialManager(audit_log=audit_log, production_mode=False)
        ref = manager.store_credential("default-secret", purpose="default")
        assert manager.get_credential(ref) == "default-secret"
