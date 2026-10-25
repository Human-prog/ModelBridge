"""Unit tests for the Apple platform adapter.

The adapter is macOS-specific but must behave honestly on every host, so the
OS probes (``platform.system``/``machine``, ``sw_vers``, ``sysctl``,
``osascript`` and ``keyring``) are replaced with deterministic doubles.  No
test touches the real Keychain or runs a real AppleScript.
"""

from __future__ import annotations

import platform
import subprocess
import sys
from typing import Any

import pytest

from modelbridge.platforms.apple.adapter import (
    ApplePlatformAdapter,
    create_apple_adapter,
)
from tests.fixtures.factories import make_profile


def _completed(stdout: str = "", returncode: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr="")


def _fake_darwin(
    monkeypatch: pytest.MonkeyPatch,
    *,
    machine: str = "arm64",
    sw_vers_output: str = "14.5\n",
) -> list[list[str]]:
    """Install a fake Darwin host and return every subprocess invocation."""
    calls: list[list[str]] = []

    def fake_run(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        if command[:2] == ["sw_vers", "-productVersion"]:
            return _completed(sw_vers_output)
        if command[:2] == ["sysctl", "-n"]:
            return _completed("17179869184\n")  # 16 GiB
        if command and command[0] == "osascript":
            return _completed("")
        raise AssertionError(f"unexpected subprocess call: {command}")

    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(platform, "machine", lambda: machine)
    monkeypatch.setattr(subprocess, "run", fake_run)
    # Keep memory detection deterministic even on a machine with psutil.
    monkeypatch.setitem(sys.modules, "psutil", None)
    return calls


def _fake_keyring(monkeypatch: pytest.MonkeyPatch, stored: dict[tuple[str, str], str]) -> None:
    import keyring

    def get_password(service: str, account: str) -> str | None:
        return stored.get((service, account))

    def set_password(service: str, account: str, value: str) -> None:
        stored[(service, account)] = value

    def delete_password(service: str, account: str) -> None:
        stored.pop((service, account), None)

    monkeypatch.setattr(keyring, "get_password", get_password)
    monkeypatch.setattr(keyring, "set_password", set_password)
    monkeypatch.setattr(keyring, "delete_password", delete_password)


class TestNonDarwin:
    @pytest.fixture
    def adapter(self, monkeypatch: pytest.MonkeyPatch) -> ApplePlatformAdapter:
        monkeypatch.setattr(platform, "system", lambda: "Windows")
        monkeypatch.setattr(platform, "machine", lambda: "AMD64")
        return ApplePlatformAdapter()

    def test_detection_is_not_installed(self, adapter: ApplePlatformAdapter) -> None:
        detection = adapter.detect()
        assert detection.status == "not_installed"
        assert detection.version is None
        assert any("Not running on macOS" in note for note in detection.notes)

    def test_descriptor_reports_limitation(self, adapter: ApplePlatformAdapter) -> None:
        descriptor = adapter.describe()
        assert descriptor.platform_id == "apple"
        assert "Not running on macOS" in descriptor.limitations
        assert descriptor.config_mechanism.value == "none"

    def test_verification_is_not_verified(self, adapter: ApplePlatformAdapter) -> None:
        result = adapter.verify_connection(make_profile())
        assert result.verified is False
        assert result.depth.value == "static"
        check = result.checks[0]
        assert check.name == "apple.platform"
        assert check.passed is False
        assert "Windows" in str(check.detail)

    def test_applescript_and_notifications_are_refused(self, adapter: ApplePlatformAdapter) -> None:
        assert adapter.applescript_available() is False
        assert adapter.show_notification("Title", "Message") is False

    def test_keychain_helpers_do_not_touch_the_host_vault(
        self, adapter: ApplePlatformAdapter, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import keyring

        def fail(*_args: Any, **_kwargs: Any) -> None:
            raise AssertionError("keyring must not be touched off macOS")

        monkeypatch.setattr(keyring, "get_password", fail)
        monkeypatch.setattr(keyring, "set_password", fail)
        monkeypatch.setattr(keyring, "delete_password", fail)

        assert adapter.get_keychain_item("service", "account") is None
        assert adapter.set_keychain_item("service", "account", "secret") is False
        assert adapter.delete_keychain_item("service", "account") is False

    def test_configuration_surface_is_a_noop(self, adapter: ApplePlatformAdapter) -> None:
        plan = adapter.plan_configuration(make_profile())
        assert plan.modifies_files is False
        assert plan.is_destructive is False
        assert plan.affected_paths == ()

        validation = adapter.validate_configuration(plan, make_profile())
        assert validation.ok is True

        result = adapter.apply_configuration(plan, make_profile())
        assert result.outcome.value == "success"
        assert result.phase_reached.value == "complete"


class TestDarwin:
    def test_apple_silicon_detection(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = _fake_darwin(monkeypatch, machine="arm64", sw_vers_output="15.1\n")
        adapter = ApplePlatformAdapter()

        detection = adapter.detect()
        assert detection.status == "detected"
        assert detection.version == "15.1"
        assert any("Apple Silicon" in note for note in detection.notes)
        assert adapter._is_apple_silicon is True
        assert ["sw_vers", "-productVersion"] in calls

    def test_intel_reports_the_limitation(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _fake_darwin(monkeypatch, machine="x86_64")
        adapter = ApplePlatformAdapter()
        descriptor = adapter.describe()
        assert any("Intel Mac" in limitation for limitation in descriptor.limitations)
        assert adapter._is_apple_silicon is False

    def test_verification_includes_platform_and_memory(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _fake_darwin(monkeypatch)
        adapter = ApplePlatformAdapter()
        result = adapter.verify_connection(make_profile())
        names = {check.name for check in result.checks}
        assert result.verified is True
        assert names == {"apple.platform", "apple.memory"}
        memory_check = next(c for c in result.checks if c.name == "apple.memory")
        assert "16.0 GB" in str(memory_check.detail)

    def test_sw_vers_failure_falls_back_to_platform_release(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def fake_run(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
            return _completed("", returncode=1)

        monkeypatch.setattr(platform, "system", lambda: "Darwin")
        monkeypatch.setattr(platform, "machine", lambda: "arm64")
        monkeypatch.setattr(platform, "release", lambda: "23.6.0")
        monkeypatch.setattr(subprocess, "run", fake_run)
        monkeypatch.setitem(sys.modules, "psutil", None)

        adapter = ApplePlatformAdapter()
        assert adapter._macos_version == "23.6.0"

    def test_missing_memory_is_reported_as_a_limitation(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(platform, "system", lambda: "Darwin")
        monkeypatch.setattr(platform, "machine", lambda: "arm64")
        monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: _completed("", returncode=1))
        monkeypatch.setitem(sys.modules, "psutil", None)

        adapter = ApplePlatformAdapter()
        assert adapter._memory_gb is None
        assert "Memory information unavailable" in adapter.describe().limitations

    def test_applescript_available_uses_osascript(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = _fake_darwin(monkeypatch)
        adapter = ApplePlatformAdapter()
        assert adapter.applescript_available() is True
        assert any(call[0] == "osascript" for call in calls)

    def test_notification_escapes_applescript_literals(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = _fake_darwin(monkeypatch)
        adapter = ApplePlatformAdapter()

        sent = adapter.show_notification('A "title"', 'line 1\nline 2 \\ "quoted"')

        assert sent is True
        script_calls = [call for call in calls if call[0] == "osascript"]
        script = script_calls[-1][-1]
        assert '\\"title\\"' in script
        assert "\\n" in script
        assert "\\\\" in script
        assert "\n" not in script

    def test_keychain_round_trip(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _fake_darwin(monkeypatch)
        stored: dict[tuple[str, str], str] = {}
        _fake_keyring(monkeypatch, stored)
        adapter = ApplePlatformAdapter()

        assert adapter.set_keychain_item("modelbridge", "token", "secret-value") is True
        assert adapter.get_keychain_item("modelbridge", "token") == "secret-value"
        assert adapter.delete_keychain_item("modelbridge", "token") is True
        assert adapter.get_keychain_item("modelbridge", "token") is None

    def test_system_info_reports_the_fake_host(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _fake_darwin(monkeypatch)
        _fake_keyring(monkeypatch, {})
        adapter = ApplePlatformAdapter()
        info = adapter.system_info()
        assert info["system"] == "Darwin"
        assert info["machine"] == "arm64"
        assert info["is_apple_silicon"] is True
        assert info["memory_gb"] == 16.0
        assert info["applescript_available"] is True
        assert info["keychain_available"] is True


class TestFactory:
    def test_factory_returns_an_adapter(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(platform, "system", lambda: "Windows")
        monkeypatch.setattr(platform, "machine", lambda: "AMD64")
        adapter = create_apple_adapter()
        assert isinstance(adapter, ApplePlatformAdapter)
        assert adapter.platform_id == "apple"
