"""Unit tests for the OpenClaw platform adapter (Phase 6).

The real ``openclaw`` binary is never executed here: process invocation is
injected through a recording fake ``CommandRunner``, and every filesystem
effect is confined to a temporary directory.  Live behaviour against the real
CLI is covered in ``tests/integration/test_openclaw_live.py``.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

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
        self.version_result = version_result or CommandResult(
            returncode=0, stdout="OpenClaw 2026.10.4\n", stderr=""
        )
        self.validate_result = validate_result or CommandResult(returncode=0, stdout="", stderr="")
        self.models_result = models_result or CommandResult(
            returncode=0,
            stdout=json.dumps([{"id": "qwen2.5-coder:7b", "name": "qwen2.5-coder:7b"}]),
            stderr="",
        )
        self.patch_dry_result = patch_dry_result or CommandResult(
            returncode=0,
            stdout=json.dumps({"ok": True}),
            stderr="",
        )
        self.patch_apply = patch_apply or (
            lambda patch: CommandResult(returncode=0, stdout="", stderr="")
        )
        self.calls: list[list[str]] = []
        self.stdins: list[str | None] = []
        self.envs: list[dict[str, str] | None] = []

    def __call__(
        self,
        argv: Sequence[str],
        env: Mapping[str, str] | None = None,
        stdin: str | None = None,
    ) -> CommandResult:
        self.calls.append(list(argv))
        self.stdins.append(stdin)
        self.envs.append(dict(env) if env else None)
        if "--version" in argv:
            return self.version_result
        if argv[1:3] == ["config", "validate"]:
            return self.validate_result
        if argv[1:3] == ["config", "patch"]:
            if "--dry-run" in argv:
                return self.patch_dry_result
            return self.patch_apply(json.loads(stdin) if stdin is not None else {})
        if argv[1:3] == ["models", "list"]:
            return self.models_result
        return CommandResult(returncode=1, stdout="", stderr=f"unexpected command: {argv}")


def make_profile(
    *,
    provider_id: str = "ollama",
    endpoint: EndpointConfig | None = None,
    model_id: str = "qwen2.5-coder:7b",
    platform_id: str = "openclaw",
) -> ConnectionProfile:
    return ConnectionProfile(
        name="openclaw unit test",
        platform_id=platform_id,
        provider_id=provider_id,
        endpoint=endpoint or EndpointConfig(base_url=_OLLAMA_URL),
        model_id=model_id,
    )


def make_adapter(
    dir_path: Path | str,
    *,
    config_text: str | None = None,
    config_name: str = "openclaw.json",
    runner: FakeRunner | None = None,
    binary: str | None = "C:/fake/openclaw",
    env: dict[str, str] | None = None,
) -> OpenClawAdapter:
    root = Path(dir_path)
    config_path = root / config_name
    if config_text is not None:
        config_path.write_text(config_text, encoding="utf-8")
    return OpenClawAdapter(
        config_path=config_path,
        state_dir=root / "state",
        binary=binary,
        env=env,
        run_command=runner or FakeRunner(),
    )


@contextmanager
def no_binary():
    with patch(_WHICH_TARGET, lambda name: None):
        yield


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


class TestDetect(unittest.TestCase):
    def test_detected_with_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            detection = make_adapter(tmp, config_text="{}").detect()
            self.assertIs(detection.status, DetectionStatus.DETECTED)
            self.assertEqual(detection.version, "2026.10.4")
            self.assertEqual(detection.notes, ())
            self.assertIsNotNone(detection.checked_at.tzinfo)

    def test_version_read_from_stderr(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner(
                version_result=CommandResult(returncode=0, stdout="", stderr="OpenClaw 2026.10.4\n")
            )
            detection = make_adapter(tmp, config_text="{}", runner=runner).detect()
            self.assertEqual(detection.version, "2026.10.4")

    def test_missing_config_notes_creation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            detection = make_adapter(tmp).detect()
            self.assertIs(detection.status, DetectionStatus.DETECTED)
            self.assertTrue(any("would create" in note for note in detection.notes))

    def test_version_probe_failure_is_noted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner(
                version_result=CommandResult(
                    returncode=-1, stdout="", stderr="", error="command timed out after 60s"
                )
            )
            detection = make_adapter(tmp, config_text="{}", runner=runner).detect()
            self.assertIs(detection.status, DetectionStatus.DETECTED)
            self.assertIsNone(detection.version)
            self.assertTrue(any("could not be executed" in note for note in detection.notes))

    def test_config_only_detection_when_cli_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with no_binary():
                detection = make_adapter(tmp, config_text="{}", binary=None).detect()
            self.assertIs(detection.status, DetectionStatus.DETECTED)
            self.assertTrue(
                any("live verification will be unavailable" in note for note in detection.notes)
            )

    def test_state_directory_without_config_is_config_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "state").mkdir(parents=True, exist_ok=True)
            with no_binary():
                adapter = make_adapter(tmp, binary=None)
                detection = adapter.detect()
        self.assertIs(detection.status, DetectionStatus.CONFIG_MISSING)
        self.assertTrue(any("state directory exists" in note for note in detection.notes))

    def test_nothing_installed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            adapter = OpenClawAdapter(
                config_path=Path(tmp) / "absent" / "openclaw.json",
                state_dir=Path(tmp) / "absent" / "state",
                binary=None,
                env={},
                run_command=FakeRunner(),
            )
            with no_binary():
                detection = adapter.detect()
            self.assertIs(detection.status, DetectionStatus.NOT_INSTALLED)
            self.assertTrue(any("no OpenClaw state directory" in note for note in detection.notes))


class TestDescribe(unittest.TestCase):
    def test_descriptor_claims_only_supported_features(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            descriptor = make_adapter(tmp).describe()
            self.assertEqual(descriptor.platform_id, "openclaw")
            self.assertEqual(descriptor.display_name, "OpenClaw")
            self.assertIs(descriptor.config_mechanism, ConfigurationMechanism.JSON_FILE)
            for feature in PlatformFeature:
                self.assertIs(descriptor.features[feature], CapabilityState.SUPPORTED)
            self.assertEqual(
                descriptor.accepted_provider_types,
                frozenset({ProviderType.LOCAL_SERVER, ProviderType.OPENAI_COMPATIBLE}),
            )
            self.assertEqual(descriptor.required_model_capabilities, frozenset())

    def test_limitations_document_comment_stripping_and_credentials(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            joined = " ".join(make_adapter(tmp).describe().limitations)
            self.assertIn("comments", joined)
            self.assertIn("credentials", joined)
            self.assertIn("validated write", joined)


class TestInspectConfiguration(unittest.TestCase):
    def test_missing_file_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary = make_adapter(tmp).inspect_configuration()
            self.assertFalse(summary.exists)
            self.assertFalse(summary.readable)
            self.assertIsNone(summary.active_model_ref)
            self.assertTrue(any("does not exist yet" in note for note in summary.notes))
            self.assertIs(summary.mechanism, ConfigurationMechanism.JSON_FILE)
            self.assertEqual(summary.primary_path, str(Path(tmp) / "openclaw.json"))

    def test_string_model_form_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = json.dumps({"agents": {"defaults": {"model": "opencode/big-pickle"}}})
            summary = make_adapter(tmp, config_text=config).inspect_configuration()
            self.assertTrue(summary.exists)
            self.assertTrue(summary.readable)
            self.assertTrue(summary.writable)
            self.assertEqual(summary.active_model_ref, "opencode/big-pickle")
            self.assertIsNotNone(summary.last_modified)
            self.assertEqual(summary.notes, ())

    def test_object_model_form_reports_primary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = json.dumps({"agents": {"defaults": {"model": {"primary": _REF}}}})
            summary = make_adapter(tmp, config_text=config).inspect_configuration()
            self.assertEqual(summary.active_model_ref, _REF)

    def test_no_default_model_is_noted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary = make_adapter(tmp, config_text="{}").inspect_configuration()
            self.assertIsNone(summary.active_model_ref)
            self.assertTrue(any("does not select a default model" in note for note in summary.notes))

    def test_unparseable_file_is_noted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary = make_adapter(tmp, config_text="{ nope").inspect_configuration()
            self.assertIsNone(summary.active_model_ref)
            self.assertTrue(any("cannot be parsed" in note for note in summary.notes))

    def test_empty_file_is_unparseable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary = make_adapter(tmp, config_text="").inspect_configuration()
            self.assertIsNone(summary.active_model_ref)
            self.assertTrue(any("empty" in note for note in summary.notes))

    def test_env_override_is_disclosed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "openclaw.json"
            adapter = make_adapter(tmp, config_text="{}", env={"OPENCLAW_CONFIG_PATH": str(path)})
            summary = adapter.inspect_configuration()
            self.assertTrue(any("OPENCLAW_CONFIG_PATH is set" in note for note in summary.notes))


class TestPlanConfiguration(unittest.TestCase):
    def test_plan_for_missing_file_creates_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            adapter = make_adapter(tmp)
            plan = adapter.plan_configuration(make_profile())
            self.assertTrue(plan.modifies_files)
            self.assertFalse(plan.is_destructive)
            self.assertEqual(plan.affected_paths, (str(Path(tmp) / "openclaw.json"),))
            self.assertTrue(any("models.providers.ollama: created" in line for line in plan.preview_lines))
            self.assertTrue(any("agents.defaults.model" in line for line in plan.preview_lines))
            self.assertTrue(any("does not exist yet" in note for note in plan.notes))
            self.assertTrue(any("config patch" in note for note in plan.notes))
            self.assertIsNotNone(plan.created_at.tzinfo)

    def test_plan_records_diff_for_existing_provider(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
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
            plan = make_adapter(tmp, config_text=config).plan_configuration(make_profile())
            self.assertTrue(plan.modifies_files)
            joined = "\n".join(plan.preview_lines)
            self.assertIn("baseUrl: 'http://127.0.0.1:9999' -> 'http://127.0.0.1:11434'", joined)
            self.assertIn("models['qwen2.5-coder:7b']: added", joined)
            self.assertIn("primary: 'ollama/other' -> 'ollama/qwen2.5-coder:7b'", joined)
            self.assertTrue(any("canonical two-space-indented JSON" in note for note in plan.notes))

    def test_plan_without_changes_is_a_noop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = make_adapter(tmp, config_text=json.dumps(matching_config())).plan_configuration(
                make_profile()
            )
            self.assertFalse(plan.modifies_files)
            self.assertEqual(plan.affected_paths, ())
            self.assertTrue(any("already selects" in note for note in plan.notes))

    def test_string_model_form_stays_a_string(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = json.dumps({"agents": {"defaults": {"model": "opencode/big-pickle"}}})
            adapter = make_adapter(tmp, config_text=config)
            plan = adapter.plan_configuration(make_profile())
            self.assertTrue(
                any(
                    "'opencode/big-pickle' -> 'ollama/qwen2.5-coder:7b'" in line
                    for line in plan.preview_lines
                )
            )
            desired, _ = build_desired_config(
                load_config(Path(tmp) / "openclaw.json"),
                provider_id="ollama",
                model_id="qwen2.5-coder:7b",
                base_url=_OLLAMA_URL,
                api="ollama",
            )
            self.assertEqual(desired["agents"]["defaults"]["model"], _REF)

    def test_openai_compatible_mapping_uses_verbatim_v1_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            profile = make_profile(
                provider_id="openai-compatible",
                endpoint=EndpointConfig(base_url=_OPENAI_COMPATIBLE_URL),
            )
            plan = make_adapter(tmp).plan_configuration(profile)
            joined = "\n".join(plan.preview_lines)
            self.assertIn("http://127.0.0.1:11434/v1", joined)
            self.assertIn("api 'openai-completions'", joined)

    def test_plan_refuses_api_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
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
            plan = make_adapter(tmp, config_text=config).plan_configuration(make_profile())
            self.assertFalse(plan.modifies_files)
            self.assertTrue(any("will not rewrite" in note for note in plan.notes))

    def test_plan_refuses_unmapped_provider(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            profile = make_profile(provider_id="custom-thing")
            plan = make_adapter(tmp).plan_configuration(profile)
            self.assertFalse(plan.modifies_files)
            self.assertTrue(any("no verified OpenClaw 'api' value" in note for note in plan.notes))

    def test_plan_refuses_unparseable_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = make_adapter(tmp, config_text="{ nope").plan_configuration(make_profile())
            self.assertFalse(plan.modifies_files)
            self.assertTrue(any("cannot be used safely" in note for note in plan.notes))

    def test_plan_refuses_empty_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = make_adapter(tmp, config_text="").plan_configuration(make_profile())
            self.assertFalse(plan.modifies_files)
            self.assertTrue(any("cannot be used safely" in note for note in plan.notes))

    def test_plan_env_override_is_disclosed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "openclaw.json")
            adapter = make_adapter(tmp, env={"OPENCLAW_CONFIG_PATH": path})
            plan = adapter.plan_configuration(make_profile())
            self.assertTrue(any("OPENCLAW_CONFIG_PATH is set" in note for note in plan.notes))

    def test_plan_requires_matching_platform(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ContractError) as raised:
                make_adapter(tmp).plan_configuration(make_profile(platform_id="opencode"))
            self.assertRegex(str(raised.exception), "targets platform")

    def test_plan_requires_endpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            profile = make_profile().model_copy(update={"endpoint": None})
            with self.assertRaises(ContractError) as raised:
                make_adapter(tmp).plan_configuration(profile)
            self.assertRegex(str(raised.exception), "concrete endpoint")


class TestValidateConfiguration(unittest.TestCase):
    def _plan_and_profile(self, tmp: str) -> tuple[OpenClawAdapter, Any, ConnectionProfile]:
        adapter = make_adapter(tmp, config_text="{}")
        profile = make_profile()
        plan = adapter.plan_configuration(profile)
        return adapter, plan, profile

    def test_valid_plan_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            adapter, plan, profile = self._plan_and_profile(tmp)
            result = adapter.validate_configuration(plan, profile)
            self.assertTrue(result.ok)
            self.assertEqual(result.errors, ())

    def test_platform_mismatch_is_an_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            adapter, plan, profile = self._plan_and_profile(tmp)
            tampered = plan.model_copy(update={"platform_id": "opencode"})
            result = adapter.validate_configuration(tampered, profile)
            self.assertFalse(result.ok)
            self.assertTrue(any("targets platform" in error for error in result.errors))

    def test_affected_path_outside_config_is_an_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            adapter, plan, profile = self._plan_and_profile(tmp)
            tampered = plan.model_copy(update={"affected_paths": (str(Path(tmp) / "other.json"),)})
            result = adapter.validate_configuration(tampered, profile)
            self.assertFalse(result.ok)
            self.assertTrue(
                any("outside the OpenClaw configuration file" in error for error in result.errors)
            )

    def test_refused_plan_reports_config_problem(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            adapter = make_adapter(tmp, config_text="{ nope")
            profile = make_profile()
            plan = adapter.plan_configuration(profile)
            result = adapter.validate_configuration(plan, profile)
            self.assertFalse(result.ok)


class TestApplyConfiguration(unittest.TestCase):
    def test_apply_sends_validated_patch_then_real_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner()
            config = matching_config()
            config["agents"]["defaults"]["model"] = {"primary": "opencode/big-pickle"}
            adapter = make_adapter(tmp, config_text=json.dumps(config), runner=runner)
            profile = make_profile()
            plan = adapter.plan_configuration(profile)
            self.assertTrue(plan.modifies_files)
            result = adapter.apply_configuration(plan, profile)
            self.assertIs(result.outcome, OperationOutcome.SUCCESS)
            self.assertIs(result.operation_type, OperationType.CONFIGURATION_APPLY)
            self.assertIs(result.phase_reached, OperationPhase.APPLY)
            self.assertIn("openclaw config patch", result.message)
            self.assertEqual([call[1:3] for call in runner.calls], [["config", "patch"], ["config", "patch"]])
            self.assertIn("--dry-run", runner.calls[0])
            self.assertNotIn("--dry-run", runner.calls[1])
            self.assertEqual(runner.stdins[0], runner.stdins[1])
            self.assertIsNotNone(runner.stdins[0])
            patch = json.loads(runner.stdins[0] or "{}")
            entry = patch["models"]["providers"]["ollama"]
            self.assertEqual(entry["baseUrl"], _OLLAMA_URL)
            self.assertEqual(entry["api"], "ollama")
            self.assertEqual(patch["agents"]["defaults"]["model"], {"primary": _REF})
            env = runner.envs[-1] or {}
            self.assertEqual(env["OPENCLAW_CONFIG_PATH"], str(Path(tmp) / "openclaw.json"))
            self.assertEqual(env["OPENCLAW_STATE_DIR"], str(Path(tmp) / "state"))

    def test_apply_dry_run_failure_leaves_file_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            before = json.dumps(matching_config())
            runner = FakeRunner(
                patch_dry_result=CommandResult(
                    returncode=1,
                    stdout=json.dumps({"ok": False, "errors": [{"kind": "schema", "message": "bad api"}]}),
                    stderr="",
                )
            )
            adapter = make_adapter(tmp, config_text=before, runner=runner)
            profile = make_profile(model_id="phi4:latest")
            plan = adapter.plan_configuration(profile)
            result = adapter.apply_configuration(plan, profile)
            self.assertIs(result.outcome, OperationOutcome.FAILURE)
            self.assertIn("rejected the change before any write", result.message)
            self.assertIn("bad api", result.message)
            self.assertEqual(len(runner.calls), 1)
            self.assertEqual(Path(tmp, "openclaw.json").read_text(encoding="utf-8"), before)

    def test_apply_dry_run_invalid_config_marks_user_action(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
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
            adapter = make_adapter(tmp, config_text=json.dumps(matching_config()), runner=runner)
            profile = make_profile(model_id="phi4:latest")
            plan = adapter.plan_configuration(profile)
            result = adapter.apply_configuration(plan, profile)
            self.assertIs(result.outcome, OperationOutcome.FAILURE)
            self.assertTrue(result.user_action_required)
            self.assertIn("config is invalid", result.message)

    def test_apply_real_patch_failure_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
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
            adapter = make_adapter(tmp, config_text=json.dumps(matching_config()), runner=runner)
            profile = make_profile(model_id="phi4:latest")
            plan = adapter.plan_configuration(profile)
            result = adapter.apply_configuration(plan, profile)
            self.assertIs(result.outcome, OperationOutcome.FAILURE)
            self.assertIn("no validated write was performed", result.message)
            self.assertFalse(result.user_action_required)

    def test_apply_auth_requirement_marks_user_action(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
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
            adapter = make_adapter(tmp, config_text=json.dumps(matching_config()), runner=runner)
            profile = make_profile(model_id="phi4:latest")
            plan = adapter.plan_configuration(profile)
            result = adapter.apply_configuration(plan, profile)
            self.assertIs(result.outcome, OperationOutcome.FAILURE)
            self.assertTrue(result.user_action_required)

    def test_apply_without_cli_writes_desired_config_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with no_binary():
                runner = FakeRunner()
                config = matching_config()
                config["agents"]["defaults"]["model"] = {"primary": "opencode/big-pickle"}
                adapter = make_adapter(
                    tmp, config_text=json.dumps(config), runner=runner, binary=None
                )
                profile = make_profile()
                plan = adapter.plan_configuration(profile)
                result = adapter.apply_configuration(plan, profile)
                self.assertIs(result.outcome, OperationOutcome.SUCCESS)
                self.assertIn("written atomically by ModelBridge", result.message)
                self.assertIn("CLI was not found", result.message)
                self.assertEqual(runner.calls, [])
                written = load_config(Path(tmp) / "openclaw.json")
                self.assertEqual(written["agents"]["defaults"]["model"], {"primary": _REF})

    def test_apply_creates_missing_file_without_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner()
            adapter = make_adapter(tmp, runner=runner)
            profile = make_profile()
            plan = adapter.plan_configuration(profile)
            result = adapter.apply_configuration(plan, profile)
            self.assertIs(result.outcome, OperationOutcome.SUCCESS)
            self.assertIn("did not exist", result.message)
            self.assertEqual(runner.calls, [])
            written = load_config(Path(tmp) / "openclaw.json")
            self.assertEqual(
                written["models"]["providers"]["ollama"],
                {
                    "baseUrl": _OLLAMA_URL,
                    "api": "ollama",
                    "models": [{"id": "qwen2.5-coder:7b", "name": "qwen2.5-coder:7b"}],
                },
            )

    def test_apply_no_changes_required(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            adapter = make_adapter(tmp, config_text=json.dumps(matching_config()))
            profile = make_profile()
            plan = adapter.plan_configuration(profile)
            self.assertFalse(plan.modifies_files)
            result = adapter.apply_configuration(plan, profile)
            self.assertIs(result.outcome, OperationOutcome.SUCCESS)
            self.assertIn("no changes were required", result.message)

    def test_apply_rejects_mismatched_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            adapter = make_adapter(tmp)
            plan = adapter.plan_configuration(make_profile())
            other = make_profile(
                provider_id="openai-compatible",
                endpoint=EndpointConfig(base_url=_OPENAI_COMPATIBLE_URL),
            )
            with self.assertRaises(ContractError) as raised:
                adapter.apply_configuration(plan, other)
            self.assertRegex(str(raised.exception), "does not match")

    def test_apply_rejects_plan_without_declared_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            adapter = make_adapter(tmp)
            profile = make_profile()
            plan = adapter.plan_configuration(profile)
            tampered = plan.model_copy(update={"affected_paths": ()})
            with self.assertRaises(ContractError) as raised:
                adapter.apply_configuration(tampered, profile)
            self.assertRegex(str(raised.exception), "affected_paths")


class TestVerifyConnection(unittest.TestCase):
    def _configured(self, tmp: str) -> OpenClawAdapter:
        return make_adapter(tmp, config_text=json.dumps(matching_config()), binary=None)

    def test_static_verification_without_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with no_binary():
                adapter = self._configured(tmp)
                result = adapter.verify_connection(make_profile())
            self.assertTrue(result.verified)
            self.assertIs(result.depth, VerificationDepth.STATIC)
            self.assertEqual(
                [check.name for check in result.checks],
                ["config.parse", "config.target_state", "platform.live_checks"],
            )
            self.assertTrue(all(check.passed for check in result.checks))
            self.assertIn("baseUrl", result.checks[1].detail)
            self.assertIn("skipped", result.checks[2].detail)

    def test_static_fails_when_target_not_selected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            adapter = self._configured(tmp)
            profile = make_profile(model_id="qwen-plus")
            result = adapter.verify_connection(profile)
            self.assertFalse(result.verified)
            self.assertIs(result.depth, VerificationDepth.STATIC)
            self.assertFalse(result.checks[1].passed)
            self.assertEqual(result.checks[1].name, "config.target_state")
            self.assertIn("qwen-plus", result.checks[1].detail)

    def test_static_fails_on_unparseable_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            adapter = make_adapter(tmp, config_text="{ nope")
            profile = make_profile()
            result = adapter.verify_connection(profile)
            self.assertFalse(result.verified)
            self.assertIs(result.depth, VerificationDepth.STATIC)
            self.assertFalse(result.checks[0].passed)
            self.assertEqual(result.checks[0].name, "config.parse")
            self.assertIn("cannot be parsed", result.checks[0].detail)

    def test_static_fails_on_empty_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            adapter = make_adapter(tmp, config_text="")
            profile = make_profile()
            result = adapter.verify_connection(profile)
            self.assertFalse(result.verified)
            self.assertIs(result.depth, VerificationDepth.STATIC)
            self.assertFalse(result.checks[0].passed)
            self.assertEqual(result.checks[0].name, "config.parse")
            self.assertIn("empty", result.checks[0].detail)

    def test_unmapped_provider_fails_target_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            adapter = self._configured(tmp)
            profile = make_profile(provider_id="custom-thing")
            result = adapter.verify_connection(profile)
            self.assertFalse(result.verified)
            self.assertIs(result.depth, VerificationDepth.STATIC)
            self.assertFalse(result.checks[1].passed)
            self.assertEqual(result.checks[1].name, "config.target_state")

    def test_live_verification_uses_validate_and_models_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner(
                validate_result=CommandResult(
                    returncode=0,
                    stdout=json.dumps({"valid": True}),
                    stderr="",
                ),
                models_result=CommandResult(
                    returncode=0,
                    stdout=f"{_REF}\n",
                    stderr="",
                ),
            )
            adapter = make_adapter(
                tmp, config_text=json.dumps(matching_config()), runner=runner
            )
            with no_binary():
                result = adapter.verify_connection(make_profile())
            self.assertTrue(result.verified)
            self.assertIs(result.depth, VerificationDepth.LIVE_CONNECTION)
            self.assertEqual(runner.calls[0][1:4], ["config", "validate", "--json"])
            self.assertEqual(runner.calls[1][1:4], ["models", "list", "--plain"])
            self.assertTrue(all(check.passed for check in result.checks))
            self.assertEqual(len(result.checks), 4)
            self.assertIn("OpenClaw accepts the configuration", result.checks[2].detail)
            self.assertIn(f"'{_REF}' is listed", result.checks[3].detail)
            self.assertEqual(
                (runner.envs[0] or {})["OPENCLAW_CONFIG_PATH"],
                str(Path(tmp) / "openclaw.json"),
            )

    def test_live_validate_failure_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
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
            adapter = make_adapter(
                tmp, config_text=json.dumps(matching_config()), runner=runner
            )
            result = adapter.verify_connection(make_profile())
            self.assertFalse(result.verified)
            self.assertIs(result.depth, VerificationDepth.LIVE_CONNECTION)
            validate = result.checks[2]
            self.assertFalse(validate.passed)
            self.assertIn("models.providers.ollama: baseUrl must be a URL", validate.detail)

    def test_live_missing_reference_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner(
                models_result=CommandResult(returncode=0, stdout="openai-compatible/x\n", stderr="")
            )
            adapter = make_adapter(
                tmp, config_text=json.dumps(matching_config()), runner=runner
            )
            result = adapter.verify_connection(make_profile())
            self.assertFalse(result.verified)
            self.assertIs(result.depth, VerificationDepth.LIVE_CONNECTION)
            self.assertIn("is not listed", result.checks[3].detail)

    def test_live_models_list_exit_code_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner(models_result=CommandResult(returncode=2, stdout="", stderr="boom\n"))
            adapter = make_adapter(
                tmp, config_text=json.dumps(matching_config()), runner=runner
            )
            result = adapter.verify_connection(make_profile())
            self.assertFalse(result.verified)
            self.assertIs(result.depth, VerificationDepth.LIVE_CONNECTION)
            self.assertIn("exited with code 2", result.checks[3].detail)

    def test_live_command_execution_error_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner(
                models_result=CommandResult(
                    returncode=-1, stdout="", stderr="", error="command timed out after 60s"
                )
            )
            adapter = make_adapter(
                tmp, config_text=json.dumps(matching_config()), runner=runner
            )
            result = adapter.verify_connection(make_profile())
            self.assertFalse(result.verified)
            self.assertIs(result.depth, VerificationDepth.LIVE_CONNECTION)
            self.assertIn("could not be executed", result.checks[3].detail)


class TestRestoreBackup(unittest.TestCase):
    def _make_backup(self, config_path: Path, backup_path: Path, content: str) -> BackupReference:
        return BackupReference(
            backup_id="openclaw-20260101000000",
            source_path=str(config_path),
            backup_path=str(backup_path),
            sha256=sha256_hex(content.encode("utf-8")),
            size_bytes=len(content.encode("utf-8")),
            created_at=datetime.now(UTC),
        )

    def test_restore_backup_restores_from_cli_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "openclaw.json"
            backup_path = Path(tmp) / "backup" / "openclaw.json"
            content = json.dumps(matching_config())
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            backup_path.write_text(content, encoding="utf-8")
            adapter = make_adapter(tmp)
            backup = self._make_backup(config_path, backup_path, content)
            result = adapter.restore_backup(backup)
            self.assertIs(result.outcome, OperationOutcome.SUCCESS)
            self.assertIn("restored", result.message)
            written = load_config(config_path)
            self.assertEqual(
                written["models"]["providers"]["ollama"],
                {
                    "baseUrl": _OLLAMA_URL,
                    "api": "ollama",
                    "models": [{"id": "qwen2.5-coder:7b", "name": "qwen2.5-coder:7b"}],
                },
            )

    def test_restore_backup_creates_state_dir_when_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "openclaw.json"
            backup_path = Path(tmp) / "backup" / "openclaw.json"
            content = json.dumps(matching_config())
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            backup_path.write_text(content, encoding="utf-8")
            adapter = make_adapter(tmp)
            backup = self._make_backup(config_path, backup_path, content)
            shutil.rmtree(Path(tmp) / "state", ignore_errors=True)
            result = adapter.restore_backup(backup)
            self.assertIs(result.outcome, OperationOutcome.SUCCESS)
            self.assertTrue(config_path.exists())
            self.assertTrue((Path(tmp) / "state").exists())

    def test_restore_backup_rejects_foreign_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "openclaw.json"
            adapter = make_adapter(tmp)
            backup = self._make_backup(
                Path(tmp) / "foreign.json", Path(tmp) / "other.json", json.dumps({})
            )
            with self.assertRaises(ContractError) as raised:
                adapter.restore_backup(backup)
            self.assertRegex(str(raised.exception), "OpenClaw")

    def test_restore_backup_rejects_missing_backup_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "openclaw.json"
            adapter = make_adapter(tmp)
            backup = self._make_backup(config_path, Path(tmp) / "backup.json", "{}")
            with self.assertRaises(ContractError) as raised:
                adapter.restore_backup(backup)
            self.assertRegex(str(raised.exception), "OpenClaw")


class TestBuildDesiredConfig(unittest.TestCase):
    def test_from_empty_document_creates_all_sections(self) -> None:
        desired, changes = build_desired_config(
            {},
            provider_id="ollama",
            model_id="qwen2.5-coder:7b",
            base_url=_OLLAMA_URL,
            api="ollama",
        )
        self.assertEqual(
            desired["models"]["providers"]["ollama"],
            {
                "baseUrl": _OLLAMA_URL,
                "api": "ollama",
                "models": [{"id": "qwen2.5-coder:7b", "name": "qwen2.5-coder:7b"}],
            },
        )
        self.assertEqual(desired["agents"]["defaults"]["model"], {"primary": _REF})
        self.assertEqual(len(changes), 2)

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
        self.assertEqual(entry["headers"], {"X-Role": "keepme"})
        self.assertEqual(entry["models"][0], {"id": "other", "name": "other", "contextWindow": 4096})
        self.assertEqual([row["id"] for row in entry["models"]], ["other", "qwen2.5-coder:7b"])
        self.assertEqual(desired["logging"], {"level": "info"})
        self.assertEqual(current["models"]["providers"]["ollama"]["baseUrl"], "http://127.0.0.1:9999")
        self.assertEqual(len(changes), 3)

    def test_identical_dict_state_produces_no_changes(self) -> None:
        _desired, changes = build_desired_config(
            matching_config(),
            provider_id="ollama",
            model_id="qwen2.5-coder:7b",
            base_url=_OLLAMA_URL,
            api="ollama",
        )
        self.assertEqual(changes, ())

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
        self.assertEqual(changes, ())

    def test_missing_api_value_is_set(self) -> None:
        current = {"models": {"providers": {"ollama": {"models": [{"id": "x", "name": "x"}]}}}}
        _desired, changes = build_desired_config(
            current,
            provider_id="ollama",
            model_id="qwen2.5-coder:7b",
            base_url=_OLLAMA_URL,
            api="ollama",
        )
        self.assertTrue(any("api: set to 'ollama'" in line for line in changes))

    def test_api_mismatch_is_refused(self) -> None:
        current = {
            "models": {
                "providers": {
                    "ollama": {
                        "baseUrl": _OLLAMA_URL,
                        "api": "openai-completions",
                        "models": [],
                    }
                }
            }
        }
        with self.assertRaises(UnsafeConfigError) as raised:
            build_desired_config(
                current,
                provider_id="ollama",
                model_id="qwen2.5-coder:7b",
                base_url=_OLLAMA_URL,
                api="ollama",
            )
        self.assertRegex(str(raised.exception), "different protocol")

    def test_unreasonable_structures_are_refused(self) -> None:
        bad_inputs = [
            {"models": 1},
            {"models": {"providers": []}},
            {"models": {"providers": {"ollama": "nope"}}},
            {"models": {"providers": {"ollama": {"models": "nope"}}}},
            {"models": {"providers": {"ollama": {"models": ["nope"]}}}},
            {"agents": 1},
            {"agents": {"defaults": 1}},
            {"agents": {"defaults": {"model": 5}}},
        ]
        for current in bad_inputs:
            with self.subTest(current=current):
                with self.assertRaises(UnsafeConfigError):
                    build_desired_config(
                        current,
                        provider_id="ollama",
                        model_id="qwen2.5-coder:7b",
                        base_url=_OLLAMA_URL,
                        api="ollama",
                    )


class TestBuildPatch(unittest.TestCase):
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
        self.assertEqual(patch["agents"]["defaults"]["model"], _REF)

    def test_dict_form_patch_uses_primary_object(self) -> None:
        patch = build_patch(self._desired(matching_config()), provider_id="ollama")
        self.assertEqual(patch["agents"]["defaults"]["model"], {"primary": _REF})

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
        self.assertEqual(ids, ["keep-me", "qwen2.5-coder:7b"])


if __name__ == "__main__":
    unittest.main()
