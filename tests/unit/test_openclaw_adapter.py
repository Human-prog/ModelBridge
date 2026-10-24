"""Unit tests for the OpenClaw platform adapter.

The real ``openclaw`` binary is never executed here: process invocation is
injected through a recording fake ``CommandRunner``, and every filesystem
effect is confined to ``tmp_path``.  Live behaviour against the real CLI is
covered in ``tests/integration/test_openclaw_live.py``.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from modelbridge.contracts.operation_v1 import (
    BackupReference,
    OperationOutcome,
    OperationPhase,
    OperationType,
    VerificationDepth,
)
from modelbridge.contracts.platform_v1 import (
    ConfigurationMechanism,
    DetectionStatus,
    PlatformFeature,
)
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.contracts.provider_v1 import CapabilityState, EndpointConfig, ProviderType
from modelbridge.core.errors import ContractError
from modelbridge.platforms.command import CommandResult
from modelbridge.platforms.openclaw.adapter import (
    OpenClawAdapter,
    UnsafeConfigError,
    build_desired_config,
    build_patch,
)
from modelbridge.platforms.openclaw.config_file import load_config
from modelbridge.utils.files import sha256_hex

_OLLAMA_URL = "http://127.0.0.1:11434"
_OPENAI_COMPATIBLE_URL = "http://127.0.0.1:11434/v1"
_REF = "ollama/qwen2.5-coder:7b"
_WHICH_TARGET = "modelbridge.platforms.openclaw.adapter.shutil.which"


class FakeRunner:
    """Records argv/env/stdin and returns canned command results.

    The real ``config patch --stdin`` invocation is served by ``patch_apply``,
    a callable that receives the decoded patch object and may simulate the
    platform's write; the default returns success without touching any file.
    """

    def __init__(
        self,
        *,
        version_result: CommandResult | None = None,
        validate_result: CommandResult | None = None,
        models_result: CommandResult | None = None,
        patch_dry_result: CommandResult | None = None,
        patch_apply: Callable[[dict[str, Any]], CommandResult] | None = None,
    ) -> None:
        self.version_result = (
            version_result
            if version_result is not None
            else CommandResult(returncode=0, stdout="OpenClaw 2026.10.4 (383c124)\n", stderr="")
        )
        self.validate_result = (
            validate_result
            if validate_result is not None
            else CommandResult(
                returncode=0,
                stdout='{"valid":true,"path":"x","warnings":[]}\n',
                stderr="",
            )
        )
        self.models_result = (
            models_result
            if models_result is not None
            else CommandResult(returncode=0, stdout=f"{_REF}\n", stderr="")
        )
        self.patch_dry_result = (
            patch_dry_result
            if patch_dry_result is not None
            else CommandResult(returncode=0, stdout='{"ok":true,"operations":3}\n', stderr="")
        )
        self.patch_apply = patch_apply
        self.calls: list[list[str]] = []
        self.envs: list[dict[str, str] | None] = []
        self.stdins: list[str | None] = []

    def __call__(
        self,
        argv: Sequence[str],
        env: Mapping[str, str] | None = None,
        stdin: str | None = None,
    ) -> CommandResult:
        self.calls.append(list(argv))
        self.envs.append(dict(env) if env is not None else None)
        self.stdins.append(stdin)
        if "--version" in argv:
            return self.version_result
        if argv[1:3] == ["config", "validate"]:
            return self.validate_result
        if argv[1:3] == ["config", "patch"]:
            if "--dry-run" in argv:
                return self.patch_dry_result
            patch = json.loads(stdin) if stdin is not None else {}
            if self.patch_apply is not None:
                return self.patch_apply(patch)
            return CommandResult(returncode=0, stdout="Applied 3 config update(s).\n", stderr="")
        if argv[1:3] == ["models", "list"]:
            return self.models_result
        return CommandResult(returncode=1, stdout="", stderr=f"unexpected command: {argv}")


def make_profile(
    *,
    platform_id: str = "openclaw",
    provider_id: str = "ollama",
    model_id: str = "qwen2.5-coder:7b",
    endpoint: EndpointConfig | None = None,
) -> ConnectionProfile:
    fields: dict[str, object] = {
        "name": "test",
        "provider_id": provider_id,
        "model_id": model_id,
        "platform_id": platform_id,
    }
    fields["endpoint"] = endpoint if endpoint is not None else EndpointConfig(base_url=_OLLAMA_URL)
    return ConnectionProfile.model_validate(fields)


def make_adapter(
    tmp_path: Path,
    *,
    config_text: str | None = None,
    config_name: str = "openclaw.json",
    runner: FakeRunner | None = None,
    binary: str | None = "C:/fake/openclaw",
    env: dict[str, str] | None = None,
) -> OpenClawAdapter:
    if config_text is not None:
        (tmp_path / config_name).write_text(config_text, encoding="utf-8")
    return OpenClawAdapter(
        config_path=tmp_path / config_name,
        state_dir=tmp_path / "state",
        binary=binary,
        env={} if env is None else env,
        run_command=runner if runner is not None else FakeRunner(),
    )


def no_binary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_WHICH_TARGET, lambda name: None)


def matching_config() -> dict[str, Any]:
    return {
        "models": {
            "providers": {
                "ollama": {
                    "baseUrl": _OLLAMA_URL,
                    "api": "ollama",
                    "models": [{"id": "qwen2.5-coder:7b", "name": "qwen2.5-coder:7b"}],
                }
            }
        },
        "agents": {"defaults": {"model": {"primary": _REF}}},
    }


class TestDetect:
    def test_detected_with_version(self, tmp_path: Path) -> None:
        detection = make_adapter(tmp_path, config_text="{}").detect()
        assert detection.status is DetectionStatus.DETECTED
        assert detection.version == "2026.10.4"
        assert detection.notes == ()
        assert detection.checked_at.tzinfo is not None

    def test_version_read_from_stderr(self, tmp_path: Path) -> None:
        runner = FakeRunner(
            version_result=CommandResult(returncode=0, stdout="", stderr="OpenClaw 2026.10.4\n")
        )
        detection = make_adapter(tmp_path, config_text="{}", runner=runner).detect()
        assert detection.version == "2026.10.4"

    def test_missing_config_notes_creation(self, tmp_path: Path) -> None:
        detection = make_adapter(tmp_path).detect()
        assert detection.status is DetectionStatus.DETECTED
        assert any("would create" in note for note in detection.notes)

    def test_version_probe_failure_is_noted(self, tmp_path: Path) -> None:
        runner = FakeRunner(
            version_result=CommandResult(
                returncode=-1, stdout="", stderr="", error="command timed out after 60s"
            )
        )
        detection = make_adapter(tmp_path, config_text="{}", runner=runner).detect()
        assert detection.status is DetectionStatus.DETECTED
        assert detection.version is None
        assert any("could not be executed" in note for note in detection.notes)

    def test_config_only_detection_when_cli_missing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        no_binary(monkeypatch)
        detection = make_adapter(tmp_path, config_text="{}", binary=None).detect()
        assert detection.status is DetectionStatus.DETECTED
        assert any("live verification will be unavailable" in note for note in detection.notes)

    def test_state_directory_without_config_is_config_missing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        no_binary(monkeypatch)
        adapter = make_adapter(tmp_path, binary=None)
        detection = adapter.detect()
        assert detection.status is DetectionStatus.CONFIG_MISSING
        assert any("state directory exists" in note for note in detection.notes)

    def test_nothing_installed(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        no_binary(monkeypatch)
        adapter = OpenClawAdapter(
            config_path=tmp_path / "absent" / "openclaw.json",
            state_dir=tmp_path / "absent" / "state",
            binary=None,
            env={},
            run_command=FakeRunner(),
        )
        detection = adapter.detect()
        assert detection.status is DetectionStatus.NOT_INSTALLED
        assert any("no OpenClaw state directory" in note for note in detection.notes)


class TestDescribe:
    def test_descriptor_claims_only_supported_features(self, tmp_path: Path) -> None:
        descriptor = make_adapter(tmp_path).describe()
        assert descriptor.platform_id == "openclaw"
        assert descriptor.display_name == "OpenClaw"
        assert descriptor.config_mechanism is ConfigurationMechanism.JSON_FILE
        for feature in PlatformFeature:
            assert descriptor.features[feature] is CapabilityState.SUPPORTED
        assert descriptor.accepted_provider_types == frozenset(
            {ProviderType.LOCAL_SERVER, ProviderType.OPENAI_COMPATIBLE}
        )
        assert descriptor.required_model_capabilities == frozenset()

    def test_limitations_document_comment_stripping_and_credentials(self, tmp_path: Path) -> None:
        descriptor = make_adapter(tmp_path).describe()
        joined = " ".join(descriptor.limitations)
        assert "comments" in joined
        assert "credentials" in joined
        assert "validated write" in joined


class TestInspectConfiguration:
    def test_missing_file_is_reported(self, tmp_path: Path) -> None:
        summary = make_adapter(tmp_path).inspect_configuration()
        assert summary.exists is False
        assert summary.readable is False
        assert summary.active_model_ref is None
        assert any("does not exist yet" in note for note in summary.notes)
        assert summary.mechanism is ConfigurationMechanism.JSON_FILE
        assert summary.primary_path == str(tmp_path / "openclaw.json")

    def test_string_model_form_is_reported(self, tmp_path: Path) -> None:
        config = json.dumps({"agents": {"defaults": {"model": "opencode/big-pickle"}}})
        summary = make_adapter(tmp_path, config_text=config).inspect_configuration()
        assert summary.exists is True
        assert summary.readable is True
        assert summary.writable is True
        assert summary.active_model_ref == "opencode/big-pickle"
        assert summary.last_modified is not None
        assert summary.notes == ()

    def test_object_model_form_reports_primary(self, tmp_path: Path) -> None:
        config = json.dumps({"agents": {"defaults": {"model": {"primary": _REF}}}})
        summary = make_adapter(tmp_path, config_text=config).inspect_configuration()
        assert summary.active_model_ref == _REF

    def test_no_default_model_is_noted(self, tmp_path: Path) -> None:
        summary = make_adapter(tmp_path, config_text="{}").inspect_configuration()
        assert summary.active_model_ref is None
        assert any("does not select a default model" in note for note in summary.notes)

    def test_unparseable_file_is_noted(self, tmp_path: Path) -> None:
        summary = make_adapter(tmp_path, config_text="{ nope").inspect_configuration()
        assert summary.active_model_ref is None
        assert any("cannot be parsed" in note for note in summary.notes)

    def test_empty_file_is_unparseable(self, tmp_path: Path) -> None:
        summary = make_adapter(tmp_path, config_text="").inspect_configuration()
        assert summary.active_model_ref is None
        assert any("empty" in note for note in summary.notes)

    def test_env_override_is_disclosed(self, tmp_path: Path) -> None:
        path = tmp_path / "openclaw.json"
        adapter = make_adapter(tmp_path, config_text="{}", env={"OPENCLAW_CONFIG_PATH": str(path)})
        summary = adapter.inspect_configuration()
        assert any("OPENCLAW_CONFIG_PATH is set" in note for note in summary.notes)


class TestPlanConfiguration:
    def test_plan_for_missing_file_creates_it(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path)
        plan = adapter.plan_configuration(make_profile())
        assert plan.modifies_files is True
        assert plan.is_destructive is False
        assert plan.affected_paths == (str(tmp_path / "openclaw.json"),)
        assert any("models.providers.ollama: created" in line for line in plan.preview_lines)
        assert any("agents.defaults.model" in line for line in plan.preview_lines)
        assert any("does not exist yet" in note for note in plan.notes)
        assert any("config patch" in note for note in plan.notes)
        assert plan.created_at.tzinfo is not None

    def test_plan_records_diff_for_existing_provider(self, tmp_path: Path) -> None:
        config = json.dumps(
            {
                "models": {
                    "providers": {
                        "ollama": {
                            "baseUrl": "http://127.0.0.1:9999",
                            "api": "ollama",
                            "models": [{"id": "other", "name": "other"}],
                        }
                    }
                },
                "agents": {"defaults": {"model": {"primary": "ollama/other"}}},
            }
        )
        plan = make_adapter(tmp_path, config_text=config).plan_configuration(make_profile())
        assert plan.modifies_files is True
        joined = "\n".join(plan.preview_lines)
        assert "baseUrl: 'http://127.0.0.1:9999' -> 'http://127.0.0.1:11434'" in joined
        assert "models['qwen2.5-coder:7b']: added" in joined
        assert "primary: 'ollama/other' -> 'ollama/qwen2.5-coder:7b'" in joined
        assert any("canonical two-space-indented JSON" in note for note in plan.notes)

    def test_plan_without_changes_is_a_noop(self, tmp_path: Path) -> None:
        config = json.dumps(matching_config())
        plan = make_adapter(tmp_path, config_text=config).plan_configuration(make_profile())
        assert plan.modifies_files is False
        assert plan.affected_paths == ()
        assert any("already selects" in note for note in plan.notes)

    def test_string_model_form_stays_a_string(self, tmp_path: Path) -> None:
        config = json.dumps({"agents": {"defaults": {"model": "opencode/big-pickle"}}})
        adapter = make_adapter(tmp_path, config_text=config)
        plan = adapter.plan_configuration(make_profile())
        assert any(
            "'opencode/big-pickle' -> 'ollama/qwen2.5-coder:7b'" in line
            for line in plan.preview_lines
        )
        desired, _ = build_desired_config(
            load_config(tmp_path / "openclaw.json"),
            provider_id="ollama",
            model_id="qwen2.5-coder:7b",
            base_url=_OLLAMA_URL,
            api="ollama",
        )
        assert desired["agents"]["defaults"]["model"] == _REF

    def test_openai_compatible_mapping_uses_verbatim_v1_url(self, tmp_path: Path) -> None:
        profile = make_profile(
            provider_id="openai-compatible",
            endpoint=EndpointConfig(base_url=_OPENAI_COMPATIBLE_URL),
        )
        plan = make_adapter(tmp_path).plan_configuration(profile)
        joined = "\n".join(plan.preview_lines)
        assert "http://127.0.0.1:11434/v1" in joined
        assert "api 'openai-completions'" in joined

    def test_plan_refuses_api_mismatch(self, tmp_path: Path) -> None:
        config = json.dumps(
            {
                "models": {
                    "providers": {
                        "ollama": {
                            "baseUrl": _OLLAMA_URL,
                            "api": "openai-completions",
                            "models": [{"id": "qwen2.5-coder:7b", "name": "qwen2.5-coder:7b"}],
                        }
                    }
                }
            }
        )
        plan = make_adapter(tmp_path, config_text=config).plan_configuration(make_profile())
        assert plan.modifies_files is False
        assert any("will not rewrite" in note for note in plan.notes)

    def test_plan_refuses_unmapped_provider(self, tmp_path: Path) -> None:
        profile = make_profile(provider_id="custom-thing")
        plan = make_adapter(tmp_path).plan_configuration(profile)
        assert plan.modifies_files is False
        assert any("no verified OpenClaw 'api' value" in note for note in plan.notes)

    def test_plan_refuses_unparseable_config(self, tmp_path: Path) -> None:
        plan = make_adapter(tmp_path, config_text="{ nope").plan_configuration(make_profile())
        assert plan.modifies_files is False
        assert any("cannot be used safely" in note for note in plan.notes)

    def test_plan_refuses_empty_file(self, tmp_path: Path) -> None:
        plan = make_adapter(tmp_path, config_text="").plan_configuration(make_profile())
        assert plan.modifies_files is False
        assert any("cannot be used safely" in note for note in plan.notes)

    def test_plan_env_override_is_disclosed(self, tmp_path: Path) -> None:
        path = str(tmp_path / "openclaw.json")
        adapter = make_adapter(tmp_path, env={"OPENCLAW_CONFIG_PATH": path})
        plan = adapter.plan_configuration(make_profile())
        assert any("OPENCLAW_CONFIG_PATH is set" in note for note in plan.notes)

    def test_plan_requires_matching_platform(self, tmp_path: Path) -> None:
        with pytest.raises(ContractError, match="targets platform"):
            make_adapter(tmp_path).plan_configuration(make_profile(platform_id="opencode"))

    def test_plan_requires_endpoint(self, tmp_path: Path) -> None:
        profile = make_profile().model_copy(update={"endpoint": None})
        with pytest.raises(ContractError, match="concrete endpoint"):
            make_adapter(tmp_path).plan_configuration(profile)


class TestValidateConfiguration:
    def _plan_and_profile(self, tmp_path: Path) -> tuple[OpenClawAdapter, Any, ConnectionProfile]:
        adapter = make_adapter(tmp_path, config_text="{}")
        profile = make_profile()
        plan = adapter.plan_configuration(profile)
        return adapter, plan, profile

    def test_valid_plan_passes(self, tmp_path: Path) -> None:
        adapter, plan, profile = self._plan_and_profile(tmp_path)
        result = adapter.validate_configuration(plan, profile)
        assert result.ok is True
        assert result.errors == ()

    def test_platform_mismatch_is_an_error(self, tmp_path: Path) -> None:
        adapter, plan, profile = self._plan_and_profile(tmp_path)
        tampered = plan.model_copy(update={"platform_id": "opencode"})
        result = adapter.validate_configuration(tampered, profile)
        assert result.ok is False
        assert any("targets platform" in error for error in result.errors)

    def test_affected_path_outside_config_is_an_error(self, tmp_path: Path) -> None:
        adapter, plan, profile = self._plan_and_profile(tmp_path)
        tampered = plan.model_copy(update={"affected_paths": (str(tmp_path / "other.json"),)})
        result = adapter.validate_configuration(tampered, profile)
        assert result.ok is False
        assert any("outside the OpenClaw configuration file" in error for error in result.errors)

    def test_refused_plan_reports_config_problem(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text="{ nope")
        profile = make_profile()
        plan = adapter.plan_configuration(profile)
        result = adapter.validate_configuration(plan, profile)
        assert result.ok is False


class TestApplyConfiguration:
    def test_apply_sends_validated_patch_then_real_write(self, tmp_path: Path) -> None:
        runner = FakeRunner()
        config = matching_config()
        config["agents"]["defaults"]["model"] = {"primary": "opencode/big-pickle"}
        adapter = make_adapter(tmp_path, config_text=json.dumps(config), runner=runner)
        profile = make_profile()
        plan = adapter.plan_configuration(profile)
        assert plan.modifies_files is True
        result = adapter.apply_configuration(plan, profile)
        assert result.outcome is OperationOutcome.SUCCESS
        assert result.operation_type is OperationType.CONFIGURATION_APPLY
        assert result.phase_reached is OperationPhase.APPLY
        assert "openclaw config patch" in result.message
        assert [call[1:3] for call in runner.calls] == [
            ["config", "patch"],
            ["config", "patch"],
        ]
        assert "--dry-run" in runner.calls[0]
        assert "--dry-run" not in runner.calls[1]
        assert runner.stdins[0] == runner.stdins[1] is not None
        patch = json.loads(runner.stdins[0] or "{}")
        entry = patch["models"]["providers"]["ollama"]
        assert entry["baseUrl"] == _OLLAMA_URL
        assert entry["api"] == "ollama"
        assert patch["agents"]["defaults"]["model"] == {"primary": _REF}
        env = runner.envs[-1] or {}
        assert env["OPENCLAW_CONFIG_PATH"] == str(tmp_path / "openclaw.json")
        assert env["OPENCLAW_STATE_DIR"] == str(tmp_path / "state")

    def test_apply_dry_run_failure_leaves_file_untouched(self, tmp_path: Path) -> None:
        before = json.dumps(matching_config())
        runner = FakeRunner(
            patch_dry_result=CommandResult(
                returncode=1,
                stdout=json.dumps(
                    {"ok": False, "errors": [{"kind": "schema", "message": "bad api"}]}
                ),
                stderr="",
            )
        )
        adapter = make_adapter(tmp_path, config_text=before, runner=runner)
        profile = make_profile(model_id="phi4:latest")
        plan = adapter.plan_configuration(profile)
        result = adapter.apply_configuration(plan, profile)
        assert result.outcome is OperationOutcome.FAILURE
        assert "rejected the change before any write" in result.message
        assert "bad api" in result.message
        assert len(runner.calls) == 1  # only the dry run ran
        assert (tmp_path / "openclaw.json").read_text(encoding="utf-8") == before

    def test_apply_dry_run_invalid_config_marks_user_action(self, tmp_path: Path) -> None:
        runner = FakeRunner(
            patch_dry_result=CommandResult(
                returncode=1,
                stdout="",
                stderr=(
                    "OpenClaw config is invalid\n"
                    "  - openclaw.json:2 - agents.defaults.model: Unrecognized key\n"
                    "Fix: openclaw doctor --fix\n"
                ),
            )
        )
        adapter = make_adapter(tmp_path, config_text=json.dumps(matching_config()), runner=runner)
        profile = make_profile(model_id="phi4:latest")
        plan = adapter.plan_configuration(profile)
        result = adapter.apply_configuration(plan, profile)
        assert result.outcome is OperationOutcome.FAILURE
        assert result.user_action_required is True
        assert "config is invalid" in result.message

    def test_apply_real_patch_failure_is_reported(self, tmp_path: Path) -> None:
        runner = FakeRunner(
            patch_apply=lambda patch: CommandResult(
                returncode=1,
                stdout="",
                stderr=(
                    "Refusing to replace models.providers.ollama.models; it would remove "
                    "existing entries: other.\n"
                ),
            )
        )
        adapter = make_adapter(tmp_path, config_text=json.dumps(matching_config()), runner=runner)
        profile = make_profile(model_id="phi4:latest")
        plan = adapter.plan_configuration(profile)
        result = adapter.apply_configuration(plan, profile)
        assert result.outcome is OperationOutcome.FAILURE
        assert "no validated write was performed" in result.message
        assert result.user_action_required is False

    def test_apply_auth_requirement_marks_user_action(self, tmp_path: Path) -> None:
        runner = FakeRunner(
            patch_apply=lambda patch: CommandResult(
                returncode=1,
                stdout="",
                stderr=(
                    "Unknown model: ollama/phi4:latest. Ollama requires authentication to "
                    "be registered as a provider.\n"
                ),
            )
        )
        adapter = make_adapter(tmp_path, config_text=json.dumps(matching_config()), runner=runner)
        profile = make_profile(model_id="phi4:latest")
        plan = adapter.plan_configuration(profile)
        result = adapter.apply_configuration(plan, profile)
        assert result.outcome is OperationOutcome.FAILURE
        assert result.user_action_required is True

    def test_apply_without_cli_writes_desired_config_atomically(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        no_binary(monkeypatch)
        runner = FakeRunner()
        config = matching_config()
        config["agents"]["defaults"]["model"] = {"primary": "opencode/big-pickle"}
        adapter = make_adapter(tmp_path, config_text=json.dumps(config), runner=runner, binary=None)
        profile = make_profile()
        plan = adapter.plan_configuration(profile)
        result = adapter.apply_configuration(plan, profile)
        assert result.outcome is OperationOutcome.SUCCESS
        assert "written atomically by ModelBridge" in result.message
        assert "CLI was not found" in result.message
        assert runner.calls == []
        written = load_config(tmp_path / "openclaw.json")
        assert written["agents"]["defaults"]["model"] == {"primary": _REF}

    def test_apply_creates_missing_file_without_cli(self, tmp_path: Path) -> None:
        runner = FakeRunner()
        adapter = make_adapter(tmp_path, runner=runner)
        profile = make_profile()
        plan = adapter.plan_configuration(profile)
        result = adapter.apply_configuration(plan, profile)
        assert result.outcome is OperationOutcome.SUCCESS
        assert "did not exist" in result.message
        assert runner.calls == []
        written = load_config(tmp_path / "openclaw.json")
        assert written["models"]["providers"]["ollama"] == {
            "baseUrl": _OLLAMA_URL,
            "api": "ollama",
            "models": [{"id": "qwen2.5-coder:7b", "name": "qwen2.5-coder:7b"}],
        }

    def test_apply_no_changes_required(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text=json.dumps(matching_config()))
        profile = make_profile()
        plan = adapter.plan_configuration(profile)
        assert plan.modifies_files is False
        result = adapter.apply_configuration(plan, profile)
        assert result.outcome is OperationOutcome.SUCCESS
        assert "no changes were required" in result.message

    def test_apply_rejects_mismatched_plan(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path)
        plan = adapter.plan_configuration(make_profile())
        other = make_profile(
            provider_id="openai-compatible",
            endpoint=EndpointConfig(base_url=_OPENAI_COMPATIBLE_URL),
        )
        with pytest.raises(ContractError, match="does not match"):
            adapter.apply_configuration(plan, other)

    def test_apply_rejects_plan_without_declared_path(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path)
        profile = make_profile()
        plan = adapter.plan_configuration(profile)
        tampered = plan.model_copy(update={"affected_paths": ()})
        with pytest.raises(ContractError, match="affected_paths"):
            adapter.apply_configuration(tampered, profile)


class TestVerifyConnection:
    def _configured(self, tmp_path: Path) -> OpenClawAdapter:
        return make_adapter(tmp_path, config_text=json.dumps(matching_config()), binary=None)

    def test_static_verification_without_cli(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        no_binary(monkeypatch)
        result = self._configured(tmp_path).verify_connection(make_profile())
        assert result.verified is True
        assert result.depth is VerificationDepth.STATIC
        assert [check.name for check in result.checks] == [
            "config.parse",
            "config.target_state",
            "platform.live_checks",
        ]
        assert all(check.passed for check in result.checks)
        assert "baseUrl" in result.checks[1].detail
        assert "skipped" in result.checks[2].detail

    def test_static_fails_when_target_not_selected(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        no_binary(monkeypatch)
        adapter = make_adapter(
            tmp_path,
            config_text=json.dumps({"agents": {"defaults": {"model": {"primary": "x/y"}}}}),
            binary=None,
        )
        result = adapter.verify_connection(make_profile())
        assert result.verified is False
        assert result.depth is VerificationDepth.STATIC
        assert result.checks[1].passed is False
        assert "does not select the target" in result.checks[1].detail

    def test_static_fails_on_unparseable_config(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        no_binary(monkeypatch)
        adapter = make_adapter(tmp_path, config_text="{ nope", binary=None)
        result = adapter.verify_connection(make_profile())
        assert result.verified is False
        assert result.checks[0].passed is False
        assert result.checks[0].name == "config.parse"

    def test_static_fails_on_empty_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        no_binary(monkeypatch)
        adapter = make_adapter(tmp_path, config_text="", binary=None)
        result = adapter.verify_connection(make_profile())
        assert result.verified is False
        assert "empty" in result.checks[0].detail

    def test_unmapped_provider_fails_target_state(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        no_binary(monkeypatch)
        adapter = self._configured(tmp_path)
        result = adapter.verify_connection(make_profile(provider_id="custom-thing"))
        assert result.verified is False
        assert "no verified OpenClaw 'api' value" in result.checks[1].detail

    def test_live_verification_uses_validate_and_models_list(self, tmp_path: Path) -> None:
        runner = FakeRunner()
        adapter = make_adapter(tmp_path, config_text=json.dumps(matching_config()), runner=runner)
        result = adapter.verify_connection(make_profile())
        assert result.verified is True
        assert result.depth is VerificationDepth.LIVE_CONNECTION
        assert [check.name for check in result.checks] == [
            "config.parse",
            "config.target_state",
            "platform.validate",
            "platform.live_list",
        ]
        assert all(check.passed for check in result.checks)
        assert "OpenClaw accepts the configuration" in result.checks[2].detail
        assert f"'{_REF}' is listed" in result.checks[3].detail
        assert runner.calls[0][1:4] == ["config", "validate", "--json"]
        assert runner.calls[1][1:4] == ["models", "list", "--plain"]
        assert (runner.envs[0] or {})["OPENCLAW_CONFIG_PATH"] == str(tmp_path / "openclaw.json")

    def test_live_validate_failure_is_reported(self, tmp_path: Path) -> None:
        runner = FakeRunner(
            validate_result=CommandResult(
                returncode=1,
                stdout=json.dumps(
                    {
                        "ok": False,
                        "valid": False,
                        "issues": [
                            {
                                "path": "models.providers.ollama",
                                "message": "baseUrl must be a URL",
                            }
                        ],
                    }
                ),
                stderr="",
            )
        )
        adapter = make_adapter(tmp_path, config_text=json.dumps(matching_config()), runner=runner)
        result = adapter.verify_connection(make_profile())
        assert result.verified is False
        assert result.depth is VerificationDepth.LIVE_CONNECTION
        validate = result.checks[2]
        assert validate.passed is False
        assert "models.providers.ollama: baseUrl must be a URL" in validate.detail

    def test_live_missing_reference_is_reported(self, tmp_path: Path) -> None:
        runner = FakeRunner(
            models_result=CommandResult(returncode=0, stdout="openai-compatible/x\n", stderr="")
        )
        adapter = make_adapter(tmp_path, config_text=json.dumps(matching_config()), runner=runner)
        result = adapter.verify_connection(make_profile())
        assert result.verified is False
        assert "is not listed" in result.checks[3].detail

    def test_live_models_list_exit_code_is_reported(self, tmp_path: Path) -> None:
        runner = FakeRunner(models_result=CommandResult(returncode=2, stdout="", stderr="boom\n"))
        adapter = make_adapter(tmp_path, config_text=json.dumps(matching_config()), runner=runner)
        result = adapter.verify_connection(make_profile())
        assert result.verified is False
        assert "exited with code 2" in result.checks[3].detail

    def test_live_command_execution_error_is_reported(self, tmp_path: Path) -> None:
        runner = FakeRunner(
            models_result=CommandResult(
                returncode=-1, stdout="", stderr="", error="command timed out after 60s"
            )
        )
        adapter = make_adapter(tmp_path, config_text=json.dumps(matching_config()), runner=runner)
        result = adapter.verify_connection(make_profile())
        assert result.verified is False
        assert "could not be executed" in result.checks[3].detail


class TestRestoreBackup:
    def _backup(self, tmp_path: Path, content: bytes) -> BackupReference:
        backup_path = tmp_path / "backup.json"
        backup_path.write_bytes(content)
        return BackupReference(
            backup_id="b1",
            source_path=str(tmp_path / "openclaw.json"),
            backup_path=str(backup_path),
            sha256=sha256_hex(content),
            size_bytes=len(content),
            created_at=datetime.now(UTC),
        )

    def test_restore_writes_backup_bytes_back(self, tmp_path: Path) -> None:
        original = b'{\n  "agents": {"defaults": {"model": "original"}}\n}\n'
        backup = self._backup(tmp_path, original)
        (tmp_path / "openclaw.json").write_text("changed", encoding="utf-8")
        adapter = make_adapter(tmp_path)
        result = adapter.restore_backup(backup)
        assert result.outcome is OperationOutcome.SUCCESS
        assert result.operation_type is OperationType.CONFIGURATION_ROLLBACK
        assert result.phase_reached is OperationPhase.ROLLBACK
        assert (tmp_path / "openclaw.json").read_bytes() == original

    def test_restore_rejects_corrupted_backup(self, tmp_path: Path) -> None:
        backup = self._backup(tmp_path, b"original")
        Path(backup.backup_path).write_bytes(b"tampered")
        source = Path(backup.source_path)
        source.write_text("changed", encoding="utf-8")
        result = make_adapter(tmp_path).restore_backup(backup)
        assert result.outcome is OperationOutcome.FAILURE
        assert result.user_action_required is True
        assert "integrity check failed" in result.message
        assert source.read_text(encoding="utf-8") == "changed"

    def test_restore_missing_backup_file_fails(self, tmp_path: Path) -> None:
        content = b"original"
        backup = self._backup(tmp_path, content)
        Path(backup.backup_path).unlink()
        result = make_adapter(tmp_path).restore_backup(backup)
        assert result.outcome is OperationOutcome.FAILURE
        assert result.user_action_required is True

    def test_restore_write_failure_is_reported(self, tmp_path: Path) -> None:
        content = b"original"
        backup = self._backup(tmp_path, content)
        blocked = tmp_path / "openclaw.json"
        blocked.mkdir()
        result = make_adapter(tmp_path).restore_backup(backup)
        assert result.outcome is OperationOutcome.FAILURE
        assert result.user_action_required is True


class TestBuildDesiredConfig:
    def test_from_empty_document_creates_all_sections(self) -> None:
        desired, changes = build_desired_config(
            {},
            provider_id="ollama",
            model_id="qwen2.5-coder:7b",
            base_url=_OLLAMA_URL,
            api="ollama",
        )
        assert desired["models"]["providers"]["ollama"] == {
            "baseUrl": _OLLAMA_URL,
            "api": "ollama",
            "models": [{"id": "qwen2.5-coder:7b", "name": "qwen2.5-coder:7b"}],
        }
        assert desired["agents"]["defaults"]["model"] == {"primary": _REF}
        assert len(changes) == 2

    def test_preserves_unrelated_provider_and_model_fields(self) -> None:
        current: dict[str, Any] = {
            "models": {
                "providers": {
                    "ollama": {
                        "baseUrl": "http://127.0.0.1:9999",
                        "api": "ollama",
                        "headers": {"X-Role": "keepme"},
                        "models": [{"id": "other", "name": "other", "contextWindow": 4096}],
                    }
                }
            },
            "logging": {"level": "info"},
        }
        desired, changes = build_desired_config(
            current,
            provider_id="ollama",
            model_id="qwen2.5-coder:7b",
            base_url=_OLLAMA_URL,
            api="ollama",
        )
        entry = desired["models"]["providers"]["ollama"]
        assert entry["headers"] == {"X-Role": "keepme"}
        assert entry["models"][0] == {"id": "other", "name": "other", "contextWindow": 4096}
        assert [row["id"] for row in entry["models"]] == ["other", "qwen2.5-coder:7b"]
        assert desired["logging"] == {"level": "info"}
        assert current["models"]["providers"]["ollama"]["baseUrl"] == "http://127.0.0.1:9999"
        assert len(changes) == 3

    def test_identical_dict_state_produces_no_changes(self) -> None:
        _desired, changes = build_desired_config(
            matching_config(),
            provider_id="ollama",
            model_id="qwen2.5-coder:7b",
            base_url=_OLLAMA_URL,
            api="ollama",
        )
        assert changes == ()

    def test_identical_string_state_produces_no_changes(self) -> None:
        current = {
            "models": {
                "providers": {
                    "ollama": {
                        "baseUrl": _OLLAMA_URL,
                        "api": "ollama",
                        "models": [{"id": "qwen2.5-coder:7b", "name": "qwen2.5-coder:7b"}],
                    }
                }
            },
            "agents": {"defaults": {"model": _REF}},
        }
        _desired, changes = build_desired_config(
            current,
            provider_id="ollama",
            model_id="qwen2.5-coder:7b",
            base_url=_OLLAMA_URL,
            api="ollama",
        )
        assert changes == ()

    def test_missing_api_value_is_set(self) -> None:
        current = {
            "models": {"providers": {"ollama": {"models": [{"id": "x", "name": "x"}]}}},
        }
        _desired, changes = build_desired_config(
            current,
            provider_id="ollama",
            model_id="qwen2.5-coder:7b",
            base_url=_OLLAMA_URL,
            api="ollama",
        )
        assert any("api: set to 'ollama'" in line for line in changes)

    def test_api_mismatch_is_refused(self) -> None:
        current = {
            "models": {
                "providers": {
                    "ollama": {"baseUrl": _OLLAMA_URL, "api": "openai-completions", "models": []}
                }
            }
        }
        with pytest.raises(UnsafeConfigError, match="different protocol"):
            build_desired_config(
                current,
                provider_id="ollama",
                model_id="qwen2.5-coder:7b",
                base_url=_OLLAMA_URL,
                api="ollama",
            )

    @pytest.mark.parametrize(
        "current",
        [
            {"models": 1},
            {"models": {"providers": []}},
            {"models": {"providers": {"ollama": "nope"}}},
            {"models": {"providers": {"ollama": {"models": "nope"}}}},
            {"models": {"providers": {"ollama": {"models": ["nope"]}}}},
            {"agents": 1},
            {"agents": {"defaults": 1}},
            {"agents": {"defaults": {"model": 5}}},
        ],
    )
    def test_unreasonablestructures_are_refused(self, current: dict[str, Any]) -> None:
        with pytest.raises(UnsafeConfigError):
            build_desired_config(
                current,
                provider_id="ollama",
                model_id="qwen2.5-coder:7b",
                base_url=_OLLAMA_URL,
                api="ollama",
            )


class TestBuildPatch:
    def _desired(self, current: dict[str, Any]) -> dict[str, Any]:
        desired, _changes = build_desired_config(
            current,
            provider_id="ollama",
            model_id="qwen2.5-coder:7b",
            base_url=_OLLAMA_URL,
            api="ollama",
        )
        return desired

    def test_string_form_patch_keeps_string(self) -> None:
        current = {
            "models": matching_config()["models"],
            "agents": {"defaults": {"model": "opencode/big-pickle"}},
        }
        patch = build_patch(self._desired(current), provider_id="ollama")
        assert patch["agents"]["defaults"]["model"] == _REF

    def test_dict_form_patch_uses_primary_object(self) -> None:
        patch = build_patch(self._desired(matching_config()), provider_id="ollama")
        assert patch["agents"]["defaults"]["model"] == {"primary": _REF}

    def test_patch_model_array_is_superset_of_existing_rows(self) -> None:
        current = {
            "models": {
                "providers": {
                    "ollama": {
                        "baseUrl": _OLLAMA_URL,
                        "api": "ollama",
                        "models": [{"id": "keep-me", "name": "keep-me"}],
                    }
                }
            }
        }
        patch = build_patch(self._desired(current), provider_id="ollama")
        ids = [row["id"] for row in patch["models"]["providers"]["ollama"]["models"]]
        assert ids == ["keep-me", "qwen2.5-coder:7b"]
