"""KernelGuard tests — fixtures and mocks only (Phase 15 read-only posture)."""

from __future__ import annotations

import pytest

from modelbridge.security.kernelguard import KernelGuard


@pytest.fixture
def guard() -> KernelGuard:
    return KernelGuard()


def test_posture_read_only(guard: KernelGuard) -> None:
    report = guard.posture_summary()
    assert report["malware_free_claim"] is False
    assert "posture only" in report["note"]
    # All checks must be present and status must be a valid value
    for name in ["secure_boot", "vbs", "hvci", "driver_signing_policy"]:
        check = report["checks"][name]
        assert check["status"] in {"enabled", "disabled", "unavailable", "unsupported", "unknown"}
        assert "does not" in check.get("notes", "").lower()


def test_posture_never_modifies_firmware(guard: KernelGuard) -> None:
    # KernelGuard must be read-only by design; verify no mutation methods exist.
    assert not any(
        name.startswith("_modify") or name.startswith("set_")
        for name in dir(guard)
        if not name.startswith("__")
    )
