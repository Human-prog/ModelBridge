"""Unit tests for the OpenCode platform adapter.

The real ``opencode`` binary is never executed here: process invocation is
injected through a recording fake ``CommandRunner``, and every filesystem
effect is confined to ``tmp_path``.  Live behaviour is covered separately in
``tests/integration/test_opencode_live.py``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path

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
from modelbridge.platforms.opencode.adapter import (
    OpenCodeAdapter,
    build_desired_config,
)
from modelbridge.platforms.opencode.config_file import render_config
from modelbridge.utils.files import sha256_hex

_BASE_URL = "http://127.0.0.1:11434/v1"
_WHICH_TARGET = "modelbridge.platforms.opencode.adapter.shutil.which"


class FakeRunner:
    """Records argv/env and returns canned ``--version``/``models`` output."""

    def __init__(
        self,
        *,
        version_result: CommandResult | None = None,
        models_result: CommandResult | None = None,
        models_standalone_result: CommandResult | None = None,
    ) -> None:
        self.version_result = (
            version_result
            if version_result is not None
            else CommandResult(returncode=0, stdout="1.18.33\n", stderr="")
        )
        self.models_result = (
            models_result
            if models_result is not None
            else CommandResult(returncode=0, stdout="opencode/big-pickle\n", stderr="")
        )
        self.models_standalone_result = (
            models_standalone_result if models_standalone_result is not None else self.models_result
        )
        self.calls: list[list[str]] = []
        self.envs: list[dict[str, str] | None] = []

    def __call__(self, argv: Sequence[str], env: Mapping[str, str] | None = None) -> CommandResult:
        self.calls.append(list(argv))
        self.envs.append(dict(env) if env is not None else None)
        if "--version" in argv:
            return self.version_result
        if "--standalone" in argv:
            return self.models_standalone_result
        return self.models_result


def make_profile(
    *,
    platform_id: str = "opencode",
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
    if endpoint is not None:
        fields["endpoint"] = endpoint
    return ConnectionProfile.model_validate(fields)


def make_adapter(
    tmp_path: Path,
    *,
    config_text: str | None = None,
    config_name: str = "opencode.jsonc",
    runner: FakeRunner | None = None,
    binary: str | None = "C:/fake/opencode",
    env: dict[str, str] | None = None,
) -> OpenCodeAdapter:
    if config_text is not None:
        (tmp_path / config_name).write_text(config_text, encoding="utf-8")
    return OpenCodeAdapter(
        config_dir=tmp_path,
        binary=binary,
        env={} if env is None else env,
        run_command=runner if runner is not None else FakeRunner(),
    )


def desired_content(
    *,
    provider_id: str = "ollama",
    model_id: str = "qwen2.5-coder:7b",
    base_url: str = _BASE_URL,
) -> bytes:
    desired, _changes = build_desired_config(
        {}, provider_id=provider_id, model_id=model_id, base_url=base_url
    )
    return render_config(desired)


class TestDetect:
    def test_detected_with_version(self, tmp_path: Path) -> None:
        detection = make_adapter(tmp_path, config_text="{}").detect()
        assert detection.status is DetectionStatus.DETECTED
        assert detection.version == "1.18.33"
        assert detection.notes == ()
        assert detection.checked_at.tzinfo is not None

    def test_version_read_from_stderr(self, tmp_path: Path) -> None:
        runner = FakeRunner(
            version_result=CommandResult(returncode=0, stdout="", stderr="v1.18.33 win32\n")
        )
        detection = make_adapter(tmp_path, config_text="{}", runner=runner).detect()
        assert detection.version == "1.18.33"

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

    def test_nonzero_version_exit_is_noted(self, tmp_path: Path) -> None:
        runner = FakeRunner(version_result=CommandResult(returncode=2, stdout="", stderr="boom\n"))
        detection = make_adapter(tmp_path, config_text="{}", runner=runner).detect()
        assert detection.version is None
        assert any("exited with code 2" in note for note in detection.notes)

    def test_unparseable_version_is_noted(self, tmp_path: Path) -> None:
        runner = FakeRunner(
            version_result=CommandResult(returncode=0, stdout="no numbers here\n", stderr="")
        )
        detection = make_adapter(tmp_path, config_text="{}", runner=runner).detect()
        assert detection.version is None
        assert any("could not parse" in note for note in detection.notes)

    def test_config_based_detection_without_cli(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(_WHICH_TARGET, lambda _name: None)
        adapter = make_adapter(tmp_path, config_text="{}", binary=None)
        detection = adapter.detect()
        assert detection.status is DetectionStatus.DETECTED
        assert any("configuration-based" in note for note in detection.notes)
        assert any("live verification will be unavailable" in note for note in detection.notes)

    def test_config_missing_when_directory_exists(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(_WHICH_TARGET, lambda _name: None)
        adapter = OpenCodeAdapter(
            config_dir=tmp_path, binary=None, env={}, run_command=FakeRunner()
        )
        detection = adapter.detect()
        assert detection.status is DetectionStatus.CONFIG_MISSING
        assert any("run OpenCode once" in note for note in detection.notes)

    def test_not_installed_without_cli_or_directory(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(_WHICH_TARGET, lambda _name: None)
        adapter = OpenCodeAdapter(
            config_dir=tmp_path / "cfg", binary=None, env={}, run_command=FakeRunner()
        )
        detection = adapter.detect()
        assert detection.status is DetectionStatus.NOT_INSTALLED

    def test_version_command_targets_the_resolved_binary(self, tmp_path: Path) -> None:
        runner = FakeRunner()
        make_adapter(tmp_path, config_text="{}", runner=runner).detect()
        assert runner.calls == [["C:/fake/opencode", "--version"]]
        assert runner.envs[0] is not None
        assert runner.envs[0]["OPENCODE_CONFIG_DIR"] == str(tmp_path)


class TestDescribe:
    def test_capability_card(self, tmp_path: Path) -> None:
        descriptor = make_adapter(tmp_path).describe()
        assert descriptor.platform_id == "opencode"
        assert descriptor.display_name == "OpenCode"
        assert descriptor.config_mechanism is ConfigurationMechanism.JSON_FILE
        assert descriptor.accepted_provider_types == frozenset(
            {ProviderType.LOCAL_SERVER, ProviderType.OPENAI_COMPATIBLE}
        )
        assert descriptor.required_model_capabilities == frozenset()
        assert set(descriptor.features) == set(PlatformFeature)
        assert all(state is CapabilityState.SUPPORTED for state in descriptor.features.values())


class TestInspectConfiguration:
    def test_missing_file(self, tmp_path: Path) -> None:
        summary = make_adapter(tmp_path).inspect_configuration()
        assert summary.exists is False
        assert summary.primary_path == str(tmp_path / "opencode.jsonc")
        assert summary.readable is False
        assert summary.writable is True
        assert any("does not exist yet" in note for note in summary.notes)

    def test_existing_file(self, tmp_path: Path) -> None:
        adapter = make_adapter(
            tmp_path, config_text='{"$schema": "https://opencode.ai/config.json"}'
        )
        summary = adapter.inspect_configuration()
        assert summary.exists is True
        assert summary.primary_path == str(tmp_path / "opencode.jsonc")
        assert summary.readable is True
        assert summary.last_modified is not None
        assert summary.last_modified.tzinfo is not None

    def test_existing_json_is_used_when_no_jsonc(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text="{}", config_name="opencode.json")
        summary = adapter.inspect_configuration()
        assert summary.primary_path == str(tmp_path / "opencode.json")

    def test_legacy_config_json_note(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text="{}", config_name="config.json")
        summary = adapter.inspect_configuration()
        assert summary.primary_path == str(tmp_path / "config.json")
        assert any("legacy" in note for note in summary.notes)

    def test_opencode_config_env_note(self, tmp_path: Path) -> None:
        adapter = make_adapter(
            tmp_path, config_text="{}", env={"OPENCODE_CONFIG": "C:/somewhere/extra.json"}
        )
        summary = adapter.inspect_configuration()
        assert any("OPENCODE_CONFIG" in note for note in summary.notes)

    def test_reports_the_currently_selected_model(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text='{"model": "ollama/qwen2.5-coder:7b"}')
        summary = adapter.inspect_configuration()
        assert summary.active_model_ref == "ollama/qwen2.5-coder:7b"

    def test_missing_selection_is_reported_as_unknown(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text="{}")
        summary = adapter.inspect_configuration()
        assert summary.active_model_ref is None
        assert any("does not select a default model" in note for note in summary.notes)

    def test_unparseable_configuration_keeps_selection_unknown(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text="{not json")
        summary = adapter.inspect_configuration()
        assert summary.active_model_ref is None
        assert any("cannot be parsed" in note for note in summary.notes)


class TestPlanConfiguration:
    def test_creates_file_for_missing_config(self, tmp_path: Path) -> None:
        profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        plan = make_adapter(tmp_path).plan_configuration(profile)
        assert plan.platform_id == "opencode"
        assert plan.provider_id == "ollama"
        assert plan.model_id == "qwen2.5-coder:7b"
        assert plan.profile_id == profile.profile_id
        assert plan.modifies_files is True
        assert plan.is_destructive is False
        assert plan.affected_paths == (str(tmp_path / "opencode.jsonc"),)
        joined = "\n".join(plan.preview_lines)
        assert "provider.ollama: created" in joined
        assert f"baseURL {_BASE_URL}" in joined
        assert any("will be created" in note for note in plan.notes)

    def test_endpoint_already_at_the_openai_root_is_not_doubled(self, tmp_path: Path) -> None:
        profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:1234/v1"))
        plan = make_adapter(tmp_path).plan_configuration(profile)
        joined = "\n".join(plan.preview_lines)
        assert "baseURL http://127.0.0.1:1234/v1" in joined
        assert "1234/v1/v1" not in joined

    def test_plan_does_not_touch_disk(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text='{"theme": "dark"}')
        before = (tmp_path / "opencode.jsonc").read_bytes()
        adapter.plan_configuration(make_profile(endpoint=EndpointConfig(base_url=_BASE_URL)))
        assert (tmp_path / "opencode.jsonc").read_bytes() == before

    def test_merges_into_existing_configuration(self, tmp_path: Path) -> None:
        existing = json.dumps(
            {
                "$schema": "https://opencode.ai/config.json",
                "theme": "dark",
                "provider": {"other": {"npm": "@ai-sdk/openai-compatible"}},
                "model": "other/some-model",
            }
        )
        adapter = make_adapter(tmp_path, config_text=existing)
        plan = adapter.plan_configuration(
            make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        )
        assert plan.modifies_files is True
        joined = "\n".join(plan.preview_lines)
        assert "provider.ollama: created" in joined
        assert "'other/some-model' -> 'ollama/qwen2.5-coder:7b'" in joined
        assert "theme" not in joined
        assert any(
            "comments and original formatting are not preserved" in note for note in plan.notes
        )

    def test_already_configured_is_a_noop_plan(self, tmp_path: Path) -> None:
        (tmp_path / "opencode.jsonc").write_bytes(desired_content())
        plan = make_adapter(tmp_path).plan_configuration(
            make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        )
        assert plan.modifies_files is False
        assert plan.affected_paths == ()
        assert plan.preview_lines == ()
        assert any("already selects" in note for note in plan.notes)

    def test_unparseable_config_refuses(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text="{not json")
        plan = adapter.plan_configuration(
            make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        )
        assert plan.modifies_files is False
        assert any("cannot be used safely" in note for note in plan.notes)

    def test_provider_section_not_an_object_refuses(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text='{"provider": []}')
        plan = adapter.plan_configuration(
            make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        )
        assert plan.modifies_files is False
        assert any("'provider' section is not an object" in note for note in plan.notes)

    def test_different_npm_implementation_refuses(self, tmp_path: Path) -> None:
        adapter = make_adapter(
            tmp_path, config_text='{"provider": {"ollama": {"npm": "@ai-sdk/ollama"}}}'
        )
        plan = adapter.plan_configuration(
            make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        )
        assert plan.modifies_files is False
        assert any("differently implemented" in note for note in plan.notes)

    def test_provider_options_not_an_object_refuses(self, tmp_path: Path) -> None:
        existing = json.dumps(
            {
                "provider": {
                    "ollama": {"npm": "@ai-sdk/openai-compatible", "options": []},
                }
            }
        )
        adapter = make_adapter(tmp_path, config_text=existing)
        plan = adapter.plan_configuration(
            make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        )
        assert plan.modifies_files is False
        assert any("options is not an object" in note for note in plan.notes)

    def test_missing_endpoint_raises(self, tmp_path: Path) -> None:
        with pytest.raises(ContractError, match="concrete endpoint"):
            make_adapter(tmp_path).plan_configuration(make_profile())

    def test_wrong_platform_raises(self, tmp_path: Path) -> None:
        profile = make_profile(
            platform_id="other", endpoint=EndpointConfig(base_url="http://127.0.0.1:11434")
        )
        with pytest.raises(ContractError, match="other"):
            make_adapter(tmp_path).plan_configuration(profile)

    def test_opencode_config_env_is_disclosed_in_notes(self, tmp_path: Path) -> None:
        adapter = make_adapter(
            tmp_path, config_text="{}", env={"OPENCODE_CONFIG": "C:/extra/opencode.json"}
        )
        plan = adapter.plan_configuration(
            make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        )
        assert any("OPENCODE_CONFIG is set" in note for note in plan.notes)


class TestValidateConfiguration:
    def test_valid_plan(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text='{"theme": "dark"}')
        profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        plan = adapter.plan_configuration(profile)
        result = adapter.validate_configuration(plan, profile)
        assert result.ok is True
        assert result.errors == ()

    def test_unparseable_current_config_fails(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text="{broken")
        profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        plan = adapter.plan_configuration(profile)
        result = adapter.validate_configuration(plan, profile)
        assert result.ok is False
        assert result.errors

    def test_plan_without_declared_path_fails(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text="{}")
        profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        plan = adapter.plan_configuration(profile)
        deformed = plan.model_copy(update={"affected_paths": ()})
        result = adapter.validate_configuration(deformed, profile)
        assert result.ok is False
        assert any("affected_paths" in error for error in result.errors)

    def test_plan_declaring_outside_path_fails(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text="{}")
        profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        plan = adapter.plan_configuration(profile)
        deformed = plan.model_copy(update={"affected_paths": (str(tmp_path / "elsewhere.json"),)})
        result = adapter.validate_configuration(deformed, profile)
        assert result.ok is False
        assert any("outside" in error for error in result.errors)

    def test_mismatched_plan_fails(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text="{}")
        profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        plan = adapter.plan_configuration(profile)
        deformed = plan.model_copy(update={"model_id": "other-model"})
        result = adapter.validate_configuration(deformed, profile)
        assert result.ok is False
        assert any("model_id" in error for error in result.errors)


class TestApplyConfiguration:
    def test_creates_file(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path)
        profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        plan = adapter.plan_configuration(profile)
        result = adapter.apply_configuration(plan, profile)
        assert result.outcome is OperationOutcome.SUCCESS
        assert result.phase_reached is OperationPhase.APPLY
        assert result.operation_type is OperationType.CONFIGURATION_APPLY
        document = json.loads((tmp_path / "opencode.jsonc").read_text(encoding="utf-8"))
        assert document["provider"]["ollama"]["npm"] == "@ai-sdk/openai-compatible"
        assert document["provider"]["ollama"]["options"]["baseURL"] == _BASE_URL
        assert "qwen2.5-coder:7b" in document["provider"]["ollama"]["models"]
        assert document["model"] == "ollama/qwen2.5-coder:7b"

    def test_merges_and_preserves_unrelated_keys(self, tmp_path: Path) -> None:
        existing = json.dumps(
            {
                "$schema": "https://opencode.ai/config.json",
                "theme": "dark",
                "provider": {"other": {"npm": "@ai-sdk/openai-compatible"}},
            }
        )
        adapter = make_adapter(tmp_path, config_text=existing)
        profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        plan = adapter.plan_configuration(profile)
        result = adapter.apply_configuration(plan, profile)
        assert result.outcome is OperationOutcome.SUCCESS
        document = json.loads((tmp_path / "opencode.jsonc").read_text(encoding="utf-8"))
        assert document["theme"] == "dark"
        assert document["provider"]["other"]["npm"] == "@ai-sdk/openai-compatible"
        assert document["model"] == "ollama/qwen2.5-coder:7b"

    def test_no_temporary_files_left_behind(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path)
        profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        plan = adapter.plan_configuration(profile)
        adapter.apply_configuration(plan, profile)
        assert [entry.name for entry in tmp_path.iterdir()] == ["opencode.jsonc"]

    def test_apply_re_reads_the_file_for_latest_content(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text='{"theme": "dark"}')
        profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        plan = adapter.plan_configuration(profile)
        current = json.loads((tmp_path / "opencode.jsonc").read_text(encoding="utf-8"))
        current["newer"] = True
        (tmp_path / "opencode.jsonc").write_text(json.dumps(current), encoding="utf-8")
        result = adapter.apply_configuration(plan, profile)
        assert result.outcome is OperationOutcome.SUCCESS
        document = json.loads((tmp_path / "opencode.jsonc").read_text(encoding="utf-8"))
        assert document["newer"] is True
        assert document["theme"] == "dark"
        assert document["model"] == "ollama/qwen2.5-coder:7b"

    def test_noop_plan_applies_without_writes(self, tmp_path: Path) -> None:
        (tmp_path / "opencode.jsonc").write_bytes(desired_content())
        adapter = make_adapter(tmp_path)
        profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        plan = adapter.plan_configuration(profile)
        assert plan.modifies_files is False
        before = (tmp_path / "opencode.jsonc").read_bytes()
        result = adapter.apply_configuration(plan, profile)
        assert result.outcome is OperationOutcome.SUCCESS
        assert "no changes were required" in result.message
        assert (tmp_path / "opencode.jsonc").read_bytes() == before

    def test_mismatched_plan_raises(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text="{}")
        profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        plan = adapter.plan_configuration(profile)
        with pytest.raises(ContractError, match="does not match"):
            adapter.apply_configuration(plan.model_copy(update={"provider_id": "other"}), profile)

    def test_plan_without_declared_path_raises(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text="{}")
        profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        plan = adapter.plan_configuration(profile)
        deformed = plan.model_copy(update={"affected_paths": ()})
        with pytest.raises(ContractError, match="does not declare"):
            adapter.apply_configuration(deformed, profile)

    def test_apply_failure_reports_that_the_file_is_unchanged(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text='{"theme": "dark"}')
        profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        plan = adapter.plan_configuration(profile)
        config_path = tmp_path / "opencode.jsonc"
        config_path.unlink()
        config_path.mkdir()
        result = adapter.apply_configuration(plan, profile)
        assert result.outcome is OperationOutcome.FAILURE
        assert result.phase_reached is OperationPhase.APPLY
        assert "unchanged" in result.message


class _Configured:
    """Tiny helper: adapter + profile with the target state already applied."""

    def __init__(self, tmp_path: Path, runner: FakeRunner) -> None:
        self.adapter = make_adapter(tmp_path, config_text="{}", runner=runner)
        self.profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        plan = self.adapter.plan_configuration(self.profile)
        result = self.adapter.apply_configuration(plan, self.profile)
        assert result.outcome is OperationOutcome.SUCCESS


class TestVerifyConnection:
    def test_live_verified(self, tmp_path: Path) -> None:
        runner = FakeRunner(
            models_result=CommandResult(
                returncode=0,
                stdout="opencode/big-pickle\nollama/qwen2.5-coder:7b\n",
                stderr="",
            )
        )
        configured = _Configured(tmp_path, runner)
        verification = configured.adapter.verify_connection(configured.profile)
        assert verification.verified is True
        assert verification.depth is VerificationDepth.LIVE_CONNECTION
        assert all(check.passed for check in verification.checks)
        assert [check.name for check in verification.checks] == [
            "config.parse",
            "config.target_state",
            "platform.live_list",
        ]
        assert any("is listed" in check.detail for check in verification.checks)
        assert runner.calls[-1] == ["C:/fake/opencode", "models", "--standalone"]
        assert runner.envs[-1] is not None
        assert runner.envs[-1]["OPENCODE_CONFIG_DIR"] == str(tmp_path)

    def test_standalone_unsupported_falls_back_to_the_background_service(
        self, tmp_path: Path
    ) -> None:
        runner = FakeRunner(
            models_standalone_result=CommandResult(
                returncode=1, stdout="", stderr="Error: unknown flag: --standalone\n"
            ),
            models_result=CommandResult(
                returncode=0,
                stdout="opencode/big-pickle\nollama/qwen2.5-coder:7b\n",
                stderr="",
            ),
        )
        configured = _Configured(tmp_path, runner)
        verification = configured.adapter.verify_connection(configured.profile)
        assert verification.verified is True
        assert verification.depth is VerificationDepth.LIVE_CONNECTION
        live = next(check for check in verification.checks if check.name == "platform.live_list")
        assert "is listed" in live.detail
        assert "background service" in live.detail
        assert runner.calls[-2:] == [
            ["C:/fake/opencode", "models", "--standalone"],
            ["C:/fake/opencode", "models"],
        ]

    def test_model_not_listed_fails(self, tmp_path: Path) -> None:
        runner = FakeRunner(
            models_result=CommandResult(returncode=0, stdout="opencode/big-pickle\n", stderr="")
        )
        configured = _Configured(tmp_path, runner)
        verification = configured.adapter.verify_connection(configured.profile)
        assert verification.verified is False
        assert verification.depth is VerificationDepth.LIVE_CONNECTION
        assert any("is not listed" in check.detail for check in verification.checks)

    def test_cli_error_fails_verification(self, tmp_path: Path) -> None:
        runner = FakeRunner(
            models_result=CommandResult(
                returncode=-1, stdout="", stderr="", error="command timed out after 60s"
            )
        )
        configured = _Configured(tmp_path, runner)
        verification = configured.adapter.verify_connection(configured.profile)
        assert verification.verified is False
        assert any("could not be executed" in check.detail for check in verification.checks)

    def test_cli_nonzero_exit_fails_verification(self, tmp_path: Path) -> None:
        runner = FakeRunner(models_result=CommandResult(returncode=2, stdout="", stderr="boom\n"))
        configured = _Configured(tmp_path, runner)
        verification = configured.adapter.verify_connection(configured.profile)
        assert verification.verified is False
        assert any("exited with code 2" in check.detail for check in verification.checks)

    def test_static_only_when_cli_is_missing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(_WHICH_TARGET, lambda _name: None)
        runner = FakeRunner()
        adapter = make_adapter(tmp_path, config_text="{}", runner=runner, binary=None)
        profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        plan = adapter.plan_configuration(profile)
        adapter.apply_configuration(plan, profile)
        verification = adapter.verify_connection(profile)
        assert verification.verified is True
        assert verification.depth is VerificationDepth.STATIC
        assert runner.calls == []
        assert any("static verification only" in check.detail for check in verification.checks)

    def test_static_failure_blocks_live_check(self, tmp_path: Path) -> None:
        runner = FakeRunner()
        adapter = make_adapter(tmp_path, config_text="{}", runner=runner)
        profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        verification = adapter.verify_connection(profile)
        assert verification.verified is False
        assert verification.depth is VerificationDepth.STATIC
        assert runner.calls == []
        assert any(
            check.name == "config.target_state" and not check.passed
            for check in verification.checks
        )

    def test_unparseable_config_fails_static_verification(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path, config_text="{broken")
        profile = make_profile(endpoint=EndpointConfig(base_url="http://127.0.0.1:11434"))
        verification = adapter.verify_connection(profile)
        assert verification.verified is False
        assert verification.depth is VerificationDepth.STATIC
        assert verification.checks[0].name == "config.parse"
        assert verification.checks[0].passed is False


class TestRestoreBackup:
    def _reference(self, tmp_path: Path) -> tuple[BackupReference, Path]:
        source = tmp_path / "opencode.jsonc"
        source.write_text('{"original": true}', encoding="utf-8")
        data = source.read_bytes()
        backup_path = tmp_path / "backup.bin"
        backup_path.write_bytes(data)
        reference = BackupReference(
            backup_id="b1",
            source_path=str(source),
            backup_path=str(backup_path),
            sha256=sha256_hex(data),
            size_bytes=len(data),
            created_at=datetime.now().astimezone(),
        )
        return reference, source

    def test_restores_content(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path)
        reference, source = self._reference(tmp_path)
        source.write_text('{"modified": true}', encoding="utf-8")
        result = adapter.restore_backup(reference)
        assert result.outcome is OperationOutcome.SUCCESS
        assert result.operation_type is OperationType.CONFIGURATION_ROLLBACK
        assert result.phase_reached is OperationPhase.ROLLBACK
        assert source.read_text(encoding="utf-8") == '{"original": true}'

    def test_corrupted_backup_is_refused(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path)
        reference, source = self._reference(tmp_path)
        source.write_text('{"modified": true}', encoding="utf-8")
        Path(reference.backup_path).write_bytes(b"tampered")
        result = adapter.restore_backup(reference)
        assert result.outcome is OperationOutcome.FAILURE
        assert result.user_action_required is True
        assert "integrity check failed" in result.message
        assert source.read_text(encoding="utf-8") == '{"modified": true}'

    def test_missing_backup_file_is_a_failure(self, tmp_path: Path) -> None:
        adapter = make_adapter(tmp_path)
        reference, _source = self._reference(tmp_path)
        Path(reference.backup_path).unlink()
        result = adapter.restore_backup(reference)
        assert result.outcome is OperationOutcome.FAILURE
        assert result.user_action_required is True
        assert "could not be read" in result.message


class TestBuildDesiredConfig:
    def test_no_changes_for_matching_document(self) -> None:
        desired, first_changes = build_desired_config(
            {}, provider_id="ollama", model_id="qwen2.5-coder:7b", base_url=_BASE_URL
        )
        again, second_changes = build_desired_config(
            desired, provider_id="ollama", model_id="qwen2.5-coder:7b", base_url=_BASE_URL
        )
        assert first_changes != ()
        assert second_changes == ()
        assert again == desired

    def test_existing_provider_is_extended_not_replaced(self) -> None:
        current = {
            "provider": {
                "ollama": {
                    "npm": "@ai-sdk/openai-compatible",
                    "name": "Ollama (local)",
                    "options": {"baseURL": _BASE_URL},
                    "models": {"phi4-mini:latest": {"name": "phi4-mini:latest"}},
                }
            }
        }
        desired, changes = build_desired_config(
            current, provider_id="ollama", model_id="qwen2.5-coder:7b", base_url=_BASE_URL
        )
        models = desired["provider"]["ollama"]["models"]
        assert set(models) == {"phi4-mini:latest", "qwen2.5-coder:7b"}
        assert changes == (
            "provider.ollama.models['qwen2.5-coder:7b']: added",
            "model: None -> 'ollama/qwen2.5-coder:7b'",
        )
        assert desired["model"] == "ollama/qwen2.5-coder:7b"

    def test_current_document_is_not_mutated(self) -> None:
        current: dict[str, object] = {"theme": "dark"}
        build_desired_config(
            current, provider_id="ollama", model_id="qwen2.5-coder:7b", base_url=_BASE_URL
        )
        assert current == {"theme": "dark"}
