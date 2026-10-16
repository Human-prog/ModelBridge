"""OpenCode platform adapter.

Verified facts driving this adapter (2026-10-15, OpenCode 1.18.33 on Windows):

* OpenCode configures providers in its global configuration file under the
  top-level ``provider`` key.  A local, OpenAI-compatible provider is declared
  with ``npm: "@ai-sdk/openai-compatible"`` and ``options.baseURL``; available
  models are listed under ``provider.<id>.models``.  The default model is the
  top-level ``model`` field in ``"<provider>/<model>"`` form.  This matches the
  provider example published at https://opencode.ai/docs/providers/.
* ``opencode models`` is OpenCode's documented way to list available models
  and prints one ``provider/model`` reference per line.  Live verification uses
  exactly that command with fixed arguments and a bounded timeout, preferring
  the documented ``--standalone`` flag so a private server reads exactly the
  adapter's configuration directory: without it the command talks to any
  running background service, which may be bound to a different (or stale)
  configuration (observed 2026-10-16 during Phase 5: a custom provider entry
  written to an isolated config directory was invisible to the background
  service).  On OpenCode versions without the flag a plain ``opencode models``
  fallback is used and the fallback is disclosed in the check detail.

What a switch changes (and nothing else):

* ensures ``provider.<provider_id>`` exists with the OpenAI-compatible npm
  package and the profile endpoint's ``baseURL``;
* ensures the model key is present under that provider's ``models``;
* sets the top-level ``model`` to ``<provider_id>/<model_id>``.

Everything else in the file is preserved.  A provider entry that uses a
*different* npm implementation is never rewritten: the plan refuses with an
explanation instead (``UserActionRequired``-style refusal via plan notes).

Verification honesty: static verification proves the file parses and carries
the expected values; live verification additionally requires
``opencode models`` to list the target reference.  When the CLI is not
available, the result is reported at ``STATIC`` depth and never claims more.
"""

from __future__ import annotations

import copy
import os
import re
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar

from modelbridge.contracts.operation_v1 import (
    BackupReference,
    ConfigurationPlan,
    OperationOutcome,
    OperationPhase,
    OperationResult,
    OperationType,
    ValidationResult,
    VerificationCheck,
    VerificationDepth,
    VerificationResult,
)
from modelbridge.contracts.platform_v1 import (
    ConfigurationMechanism,
    ConfigurationSummary,
    DetectionStatus,
    PlatformDescriptor,
    PlatformDetection,
    PlatformFeature,
)
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.contracts.provider_v1 import CapabilityState, ProviderType
from modelbridge.core.errors import ContractError, ModelBridgeError
from modelbridge.platforms.opencode.config_file import (
    ConfigFileError,
    find_config_file,
    load_config,
    parse_config_text,
    render_config,
    resolve_config_dir,
)
from modelbridge.security.redaction import redact_text
from modelbridge.utils.files import atomic_write_bytes, sha256_hex

_NPM_PACKAGE = "@ai-sdk/openai-compatible"
_COMMAND_TIMEOUT_SECONDS = 60
_VERSION_PATTERN = re.compile(r"\d+\.\d+\.\d+\S*")
_DETAIL_LIMIT = 2048
_PROVIDER_DISPLAY_NAMES = {"ollama": "Ollama (local)"}

_OPENAI_COMPATIBLE_PATH_SUFFIX = "/v1"


class UnsafeConfigError(ModelBridgeError):
    """Merging the change would require rewriting data ModelBridge cannot reason about."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True, slots=True)
class CommandResult:
    """Outcome of running a platform command.

    ``error`` is set when the command could not be executed or timed out; in
    that case ``returncode`` is negative and ``stdout``/``stderr`` are empty.
    """

    returncode: int
    stdout: str
    stderr: str
    error: str | None = None


CommandRunner = Callable[[Sequence[str], Mapping[str, str] | None], CommandResult]


def _default_command_runner(
    argv: Sequence[str], env: Mapping[str, str] | None = None
) -> CommandResult:
    """Run *argv* with a bounded timeout, capturing text output.

    Only fixed argument lists and resolved absolute binary paths are used; the
    command string never contains user-controlled fragments (threat ``T8``).
    """
    try:
        completed = subprocess.run(  # noqa: S603 - fixed argv, absolute binary, shell=False
            list(argv),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_COMMAND_TIMEOUT_SECONDS,
            check=False,
            env=dict(env) if env is not None else None,
        )
    except subprocess.TimeoutExpired:
        return CommandResult(
            returncode=-1,
            stdout="",
            stderr="",
            error=f"command timed out after {_COMMAND_TIMEOUT_SECONDS}s",
        )
    except OSError as exc:  # includes FileNotFoundError
        return CommandResult(
            returncode=-1,
            stdout="",
            stderr="",
            error=redact_text(str(exc)) or type(exc).__name__,
        )
    return CommandResult(
        returncode=completed.returncode,
        stdout=completed.stdout or "",
        stderr=completed.stderr or "",
    )


def build_desired_config(
    current: dict[str, Any],
    *,
    provider_id: str,
    model_id: str,
    base_url: str,
) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Compute the desired configuration document and a human-readable diff.

    Returns ``(desired_document, change_lines)``; an empty ``change_lines``
    means the current document already selects the target.

    Raises:
        UnsafeConfigError: when merging would require rewriting structures
            (provider sections that are not objects, providers implemented
            with a different npm package).
    """
    doc = copy.deepcopy(current)
    changes: list[str] = []

    providers = doc.get("provider")
    if providers is None:
        providers = {}
        doc["provider"] = providers
    if not isinstance(providers, dict):
        raise UnsafeConfigError("the 'provider' section is not an object; refusing to modify it")

    entry = providers.get(provider_id)
    if entry is None:
        providers[provider_id] = _new_provider_entry(provider_id, model_id, base_url)
        changes.append(f"provider.{provider_id}: created ({_NPM_PACKAGE}, baseURL {base_url})")
    else:
        if not isinstance(entry, dict):
            raise UnsafeConfigError(
                f"provider.{provider_id} is not an object; refusing to modify it"
            )
        npm = entry.get("npm")
        if npm is None:
            entry["npm"] = _NPM_PACKAGE
            changes.append(f"provider.{provider_id}.npm: set to {_NPM_PACKAGE}")
        elif npm != _NPM_PACKAGE:
            raise UnsafeConfigError(
                f"provider.{provider_id} uses npm {npm!r}; ModelBridge will not "
                "rewrite a differently implemented provider"
            )
        if "name" not in entry:
            display_name = _display_name_for(provider_id)
            entry["name"] = display_name
            changes.append(f"provider.{provider_id}.name: set to {display_name!r}")

        options = entry.get("options")
        if options is None:
            options = {}
            entry["options"] = options
        if not isinstance(options, dict):
            raise UnsafeConfigError(
                f"provider.{provider_id}.options is not an object; refusing to modify it"
            )
        previous_url = options.get("baseURL")
        if previous_url != base_url:
            options["baseURL"] = base_url
            changes.append(
                f"provider.{provider_id}.options.baseURL: {previous_url!r} -> {base_url!r}"
            )

        models = entry.get("models")
        if models is None:
            models = {}
            entry["models"] = models
        if not isinstance(models, dict):
            raise UnsafeConfigError(
                f"provider.{provider_id}.models is not an object; refusing to modify it"
            )
        if model_id not in models:
            models[model_id] = {"name": model_id}
            changes.append(f"provider.{provider_id}.models[{model_id!r}]: added")

    target_ref = f"{provider_id}/{model_id}"
    current_ref = doc.get("model")
    if current_ref != target_ref:
        doc["model"] = target_ref
        changes.append(f"model: {current_ref!r} -> {target_ref!r}")

    return doc, tuple(changes)


def _new_provider_entry(provider_id: str, model_id: str, base_url: str) -> dict[str, Any]:
    return {
        "npm": _NPM_PACKAGE,
        "name": _display_name_for(provider_id),
        "options": {"baseURL": base_url},
        "models": {model_id: {"name": model_id}},
    }


def _display_name_for(provider_id: str) -> str:
    return _PROVIDER_DISPLAY_NAMES.get(provider_id, f"{provider_id} (ModelBridge)")


class OpenCodeAdapter:
    """Platform adapter for OpenCode's global JSON/JSONC configuration."""

    platform_id: ClassVar[str] = "opencode"
    display_name: ClassVar[str] = "OpenCode"

    def __init__(
        self,
        *,
        config_dir: Path | None = None,
        binary: str | None = None,
        env: Mapping[str, str] | None = None,
        run_command: CommandRunner | None = None,
    ) -> None:
        self._env = dict(os.environ if env is None else env)
        self._config_dir = resolve_config_dir(override=config_dir, env=self._env)
        self._binary_override = binary
        self._run_command = run_command if run_command is not None else _default_command_runner

    @property
    def config_dir(self) -> Path:
        """The OpenCode configuration directory this adapter manages."""
        return self._config_dir

    @property
    def config_path(self) -> Path:
        """The configuration file OpenCode would read first from this directory."""
        return find_config_file(self._config_dir)

    def detect(self) -> PlatformDetection:
        notes: list[str] = []
        version: str | None = None
        binary = self._resolve_binary()
        if binary is not None:
            result = self._run([binary, "--version"])
            if result.error is not None:
                notes.append(f"'opencode --version' could not be executed: {result.error}")
            elif result.returncode != 0:
                notes.append(f"'opencode --version' exited with code {result.returncode}")
            else:
                version = _first_version_token(result.stdout) or _first_version_token(result.stderr)
                if version is None:
                    notes.append("could not parse a version from 'opencode --version'")
        config_exists = self.config_path.is_file()
        dir_exists = self._config_dir.is_dir()
        if binary is not None:
            status = DetectionStatus.DETECTED
            if not config_exists:
                notes.append(
                    "no OpenCode configuration file exists yet; a switch would create "
                    f"{self.config_path.name}"
                )
        elif config_exists:
            status = DetectionStatus.DETECTED
            notes.append(
                "opencode CLI not found on PATH; detection is configuration-based and "
                "live verification will be unavailable"
            )
        elif dir_exists:
            status = DetectionStatus.CONFIG_MISSING
            notes.append(
                "the configuration directory exists but contains no OpenCode configuration "
                "file; run OpenCode once before switching"
            )
        else:
            status = DetectionStatus.NOT_INSTALLED
            notes.append("opencode CLI not found on PATH and no configuration directory exists")
        return PlatformDetection(
            status=status, checked_at=datetime.now(UTC), version=version, notes=tuple(notes)
        )

    def describe(self) -> PlatformDescriptor:
        features = {
            PlatformFeature.PROVIDER_SWITCH: CapabilityState.SUPPORTED,
            PlatformFeature.MODEL_SELECT: CapabilityState.SUPPORTED,
            PlatformFeature.CUSTOM_ENDPOINT: CapabilityState.SUPPORTED,
            PlatformFeature.CONNECTION_VERIFY: CapabilityState.SUPPORTED,
            PlatformFeature.AUTOMATED_APPLY: CapabilityState.SUPPORTED,
            PlatformFeature.AUTOMATED_ROLLBACK: CapabilityState.SUPPORTED,
        }
        return PlatformDescriptor(
            platform_id=self.platform_id,
            display_name=self.display_name,
            config_mechanism=ConfigurationMechanism.JSON_FILE,
            features=features,
            accepted_provider_types=frozenset(
                {ProviderType.LOCAL_SERVER, ProviderType.OPENAI_COMPATIBLE}
            ),
            required_model_capabilities=frozenset(),
            limitations=(),
        )

    def inspect_configuration(self) -> ConfigurationSummary:
        config_path = self.config_path
        exists = config_path.is_file()
        notes: list[str] = []
        last_modified: datetime | None = None
        if exists:
            try:
                stat_result = config_path.stat()
                last_modified = datetime.fromtimestamp(stat_result.st_mtime, tz=UTC)
            except OSError:
                last_modified = None
        else:
            notes.append(
                "the configuration file does not exist yet; a switch would create it "
                "at the default OpenCode location"
            )
        active_model_ref: str | None = None
        if exists:
            try:
                document = load_config(config_path)
            except ConfigFileError as exc:
                notes.append(
                    f"the configuration cannot be parsed ({exc.reason}); its current "
                    "selection is unknown"
                )
            else:
                model_ref = document.get("model")
                if isinstance(model_ref, str) and model_ref.strip():
                    active_model_ref = model_ref
                else:
                    notes.append("the configuration does not select a default model")
        if config_path.name == "config.json":
            notes.append(
                "this installation uses the legacy config.json name; opencode.jsonc or "
                "opencode.json would take precedence if created later"
            )
        extra_config = self._env.get("OPENCODE_CONFIG", "").strip()
        if extra_config:
            notes.append(
                "OPENCODE_CONFIG is set; OpenCode merges that file after the global "
                "configuration and it can override these values"
            )
        return ConfigurationSummary(
            mechanism=ConfigurationMechanism.JSON_FILE,
            primary_path=str(config_path),
            additional_paths=(),
            exists=exists,
            readable=exists and os.access(config_path, os.R_OK),
            writable=_writable_or_creatable(config_path),
            last_modified=last_modified,
            active_model_ref=active_model_ref,
            notes=tuple(notes),
        )

    def plan_configuration(self, profile: ConnectionProfile) -> ConfigurationPlan:
        self._require_profile(profile)
        created_at = datetime.now(UTC)
        config_path = self.config_path
        try:
            current = load_config(config_path)
            desired, changes = build_desired_config(
                current,
                provider_id=profile.provider_id,
                model_id=profile.model_id,
                base_url=_expected_base_url(profile),
            )
        except (ConfigFileError, UnsafeConfigError) as exc:
            reason = exc.reason
            return ConfigurationPlan(
                platform_id=self.platform_id,
                profile_id=profile.profile_id,
                provider_id=profile.provider_id,
                model_id=profile.model_id,
                modifies_files=False,
                affected_paths=(),
                preview_lines=(),
                notes=(
                    f"the existing configuration at {config_path} cannot be used safely "
                    f"({reason}); ModelBridge will not modify it",
                ),
                created_at=created_at,
            )
        del desired
        if not changes:
            return ConfigurationPlan(
                platform_id=self.platform_id,
                profile_id=profile.profile_id,
                provider_id=profile.provider_id,
                model_id=profile.model_id,
                modifies_files=False,
                affected_paths=(),
                preview_lines=(),
                notes=(
                    "the configuration already selects "
                    f"{profile.provider_id}/{profile.model_id}; no changes are required",
                ),
                created_at=created_at,
            )
        preview_lines = tuple(f"{config_path.name}: {line}" for line in changes)
        notes: list[str] = []
        if config_path.is_file():
            notes.append(
                f"{config_path.name} will be rewritten as two-space-indented JSON; "
                "comments and original formatting are not preserved"
            )
        else:
            notes.append(f"{config_path.name} will be created")
        if self._env.get("OPENCODE_CONFIG", "").strip():
            notes.append(
                "OPENCODE_CONFIG is set; OpenCode merges that file after the global "
                "configuration and it can override these values"
            )
        return ConfigurationPlan(
            platform_id=self.platform_id,
            profile_id=profile.profile_id,
            provider_id=profile.provider_id,
            model_id=profile.model_id,
            modifies_files=True,
            is_destructive=False,
            affected_paths=(str(config_path),),
            preview_lines=preview_lines,
            notes=tuple(notes),
            created_at=created_at,
        )

    def validate_configuration(
        self, plan: ConfigurationPlan, profile: ConnectionProfile
    ) -> ValidationResult:
        errors: list[str] = []
        warnings: list[str] = []
        try:
            self._require_profile(profile)
        except ContractError as exc:
            errors.append(redact_text(str(exc)))
        if plan.platform_id != self.platform_id:
            errors.append(f"plan targets platform {plan.platform_id!r}, not {self.platform_id!r}")
        if plan.provider_id != profile.provider_id:
            errors.append("plan provider_id does not match the profile")
        if plan.model_id != profile.model_id:
            errors.append("plan model_id does not match the profile")
        config_path = self.config_path
        if plan.modifies_files:
            if str(config_path) not in plan.affected_paths:
                errors.append(f"plan does not declare {config_path} in affected_paths")
            outside = [path for path in plan.affected_paths if Path(path) != config_path]
            if outside:
                errors.append("plan declares paths outside the OpenCode configuration file")
        try:
            current = load_config(config_path)
            desired, _changes = build_desired_config(
                current,
                provider_id=profile.provider_id,
                model_id=profile.model_id,
                base_url=_expected_base_url(profile),
            )
            rendered = render_config(desired)
            reparsed = parse_config_text(rendered.decode("utf-8"), path=config_path)
            if reparsed != desired:
                errors.append("the rendered configuration does not round-trip")
        except (ConfigFileError, UnsafeConfigError) as exc:
            errors.append(redact_text(str(exc)))
        return ValidationResult(ok=not errors, errors=tuple(errors), warnings=tuple(warnings))

    def apply_configuration(
        self, plan: ConfigurationPlan, profile: ConnectionProfile
    ) -> OperationResult:
        started_at = datetime.now(UTC)
        self._require_profile(profile)
        if (
            plan.platform_id != self.platform_id
            or plan.provider_id != profile.provider_id
            or plan.model_id != profile.model_id
        ):
            raise ContractError("plan does not match this adapter and profile")
        if not plan.modifies_files:
            return self._apply_result(
                OperationOutcome.SUCCESS,
                "no changes were required",
                profile,
                started_at,
            )
        if str(self.config_path) not in plan.affected_paths:
            raise ContractError(f"plan does not declare {self.config_path} in affected_paths")
        try:
            current = load_config(self.config_path)
            desired, _changes = build_desired_config(
                current,
                provider_id=profile.provider_id,
                model_id=profile.model_id,
                base_url=_expected_base_url(profile),
            )
            atomic_write_bytes(self.config_path, render_config(desired))
        except (ConfigFileError, UnsafeConfigError, OSError) as exc:
            detail = redact_text(str(exc))[:_DETAIL_LIMIT]
            return self._apply_result(
                OperationOutcome.FAILURE,
                f"apply failed before the configuration was replaced; "
                f"the file is unchanged ({detail})",
                profile,
                started_at,
            )
        return self._apply_result(
            OperationOutcome.SUCCESS,
            f"configuration updated to {profile.provider_id}/{profile.model_id}",
            profile,
            started_at,
        )

    def verify_connection(self, profile: ConnectionProfile) -> VerificationResult:
        self._require_profile(profile)
        checks: list[VerificationCheck] = []
        config_path = self.config_path
        try:
            current = load_config(config_path)
        except ConfigFileError as exc:
            checks.append(
                VerificationCheck(
                    name="config.parse",
                    passed=False,
                    detail=redact_text(str(exc))[:_DETAIL_LIMIT],
                )
            )
            return VerificationResult(
                verified=False, depth=VerificationDepth.STATIC, checks=tuple(checks)
            )
        checks.append(
            VerificationCheck(
                name="config.parse",
                passed=True,
                detail=f"{config_path.name} is valid JSON/JSONC",
            )
        )
        try:
            _desired, changes = build_desired_config(
                current,
                provider_id=profile.provider_id,
                model_id=profile.model_id,
                base_url=_expected_base_url(profile),
            )
        except UnsafeConfigError as exc:
            checks.append(
                VerificationCheck(
                    name="config.target_state",
                    passed=False,
                    detail=redact_text(str(exc))[:_DETAIL_LIMIT],
                )
            )
            return VerificationResult(
                verified=False, depth=VerificationDepth.STATIC, checks=tuple(checks)
            )
        if changes:
            checks.append(
                VerificationCheck(
                    name="config.target_state",
                    passed=False,
                    detail="the configuration does not select the target: " + "; ".join(changes),
                )
            )
            return VerificationResult(
                verified=False, depth=VerificationDepth.STATIC, checks=tuple(checks)
            )
        checks.append(
            VerificationCheck(
                name="config.target_state",
                passed=True,
                detail=(
                    f"{profile.provider_id}/{profile.model_id} is configured with "
                    f"baseURL {_expected_base_url(profile)}"
                ),
            )
        )
        binary = self._resolve_binary()
        if binary is None:
            checks.append(
                VerificationCheck(
                    name="platform.live_list",
                    passed=True,
                    detail=("skipped: opencode CLI not found on PATH; static verification only"),
                )
            )
            return VerificationResult(
                verified=True, depth=VerificationDepth.STATIC, checks=tuple(checks)
            )
        result, isolated = self._run_models_listing(binary)
        reference = f"{profile.provider_id}/{profile.model_id}"
        mode_note = (
            ""
            if isolated
            else (
                " (checked via the background service; this OpenCode version does "
                "not support --standalone)"
            )
        )
        if result.error is not None:
            checks.append(
                VerificationCheck(
                    name="platform.live_list",
                    passed=False,
                    detail=redact_text(f"'opencode models' could not be executed: {result.error}")[
                        :_DETAIL_LIMIT
                    ],
                )
            )
        elif result.returncode != 0:
            output = redact_text((result.stderr or result.stdout).strip())[:400]
            checks.append(
                VerificationCheck(
                    name="platform.live_list",
                    passed=False,
                    detail=(
                        f"'opencode models' exited with code {result.returncode}: "
                        f"{output or 'no output'}{mode_note}"
                    ),
                )
            )
        else:
            listed = {
                line.strip()
                for line in result.stdout.splitlines()
                if line.strip() and "/" in line and " " not in line.strip()
            }
            if reference in listed:
                checks.append(
                    VerificationCheck(
                        name="platform.live_list",
                        passed=True,
                        detail=(
                            f"'{reference}' is listed by 'opencode models' "
                            f"({len(listed)} model references){mode_note}"
                        ),
                    )
                )
            else:
                checks.append(
                    VerificationCheck(
                        name="platform.live_list",
                        passed=False,
                        detail=(
                            f"'{reference}' is not listed by 'opencode models' "
                            f"({len(listed)} model references); OpenCode may not have "
                            f"accepted the configuration{mode_note}"
                        ),
                    )
                )
        verified = all(check.passed for check in checks)
        return VerificationResult(
            verified=verified,
            depth=VerificationDepth.LIVE_CONNECTION,
            checks=tuple(checks),
        )

    def restore_backup(self, backup: BackupReference) -> OperationResult:
        started_at = datetime.now(UTC)
        backup_path = Path(backup.backup_path)
        source_path = Path(backup.source_path)

        def failure(message: str, *, user_action_required: bool = False) -> OperationResult:
            return OperationResult(
                operation_type=OperationType.CONFIGURATION_ROLLBACK,
                outcome=OperationOutcome.FAILURE,
                phase_reached=OperationPhase.ROLLBACK,
                message=message[:4096],
                platform_id=self.platform_id,
                user_action_required=user_action_required,
                started_at=started_at,
                finished_at=datetime.now(UTC),
            )

        try:
            data = backup_path.read_bytes()
        except OSError as exc:
            return failure(
                redact_text(f"backup file {backup_path} could not be read: {exc}"),
                user_action_required=True,
            )
        actual_sha = sha256_hex(data)
        if actual_sha != backup.sha256:
            return failure(
                f"backup integrity check failed for {backup_path}: expected SHA-256 "
                f"{backup.sha256}, found {actual_sha}",
                user_action_required=True,
            )
        try:
            atomic_write_bytes(source_path, data)
        except OSError as exc:
            return failure(
                redact_text(f"restoring {source_path} failed: {exc}"),
                user_action_required=True,
            )
        try:
            restored_sha = sha256_hex(source_path.read_bytes())
        except OSError:
            restored_sha = None
        if restored_sha != backup.sha256:
            return failure(
                f"{source_path} was written but its SHA-256 does not match the backup",
                user_action_required=True,
            )
        return OperationResult(
            operation_type=OperationType.CONFIGURATION_ROLLBACK,
            outcome=OperationOutcome.SUCCESS,
            phase_reached=OperationPhase.ROLLBACK,
            message=f"{source_path} was restored from backup {backup.backup_id}",
            platform_id=self.platform_id,
            started_at=started_at,
            finished_at=datetime.now(UTC),
        )

    def _apply_result(
        self,
        outcome: OperationOutcome,
        message: str,
        profile: ConnectionProfile,
        started_at: datetime,
    ) -> OperationResult:
        return OperationResult(
            operation_type=OperationType.CONFIGURATION_APPLY,
            outcome=outcome,
            phase_reached=OperationPhase.APPLY,
            message=message[:4096],
            platform_id=self.platform_id,
            provider_id=profile.provider_id,
            model_id=profile.model_id,
            started_at=started_at,
            finished_at=datetime.now(UTC),
        )

    def _require_profile(self, profile: ConnectionProfile) -> None:
        if profile.platform_id != self.platform_id:
            raise ContractError(
                f"profile {profile.name!r} targets platform {profile.platform_id!r}; "
                f"this adapter manages {self.platform_id!r}"
            )
        if profile.endpoint is None:
            raise ContractError(
                "OpenCode plans require a concrete endpoint in the profile; the caller "
                "must fill in the provider's default endpoint"
            )

    def _resolve_binary(self) -> str | None:
        if self._binary_override is not None:
            return self._binary_override
        return shutil.which("opencode")

    def _run(self, argv: Sequence[str]) -> CommandResult:
        child_env = {**self._env, "OPENCODE_CONFIG_DIR": str(self._config_dir)}
        return self._run_command(argv, child_env)

    def _run_models_listing(self, binary: str) -> tuple[CommandResult, bool]:
        """List models, preferring the isolated ``--standalone`` mode.

        Returns the command result and whether isolated mode was used.  On
        OpenCode versions that reject the flag, the plain command is used as a
        fallback and the caller discloses that in the check detail.
        """
        result = self._run([binary, "models", "--standalone"])
        if result.error is None and result.returncode != 0 and _is_unknown_flag(result):
            return self._run([binary, "models"]), False
        return result, True


def _expected_base_url(profile: ConnectionProfile) -> str:
    endpoint = profile.endpoint
    if endpoint is None:
        raise ContractError(
            "OpenCode plans require a concrete endpoint in the profile; the caller "
            "must fill in the provider's default endpoint"
        )
    base_url = endpoint.base_url
    if base_url.endswith(_OPENAI_COMPATIBLE_PATH_SUFFIX):
        # The endpoint already is an OpenAI API root (for example LM Studio's
        # http://127.0.0.1:1234/v1); OpenCode needs exactly this baseURL.
        return base_url
    return f"{base_url}{_OPENAI_COMPATIBLE_PATH_SUFFIX}"


def _is_unknown_flag(result: CommandResult) -> bool:
    """True when the command output looks like a rejected/unknown CLI flag."""
    text = f"{result.stderr or ''}\n{result.stdout or ''}".lower()
    return "unknown" in text and ("flag" in text or "argument" in text)


def _first_version_token(text: str) -> str | None:
    match = _VERSION_PATTERN.search(text)
    return match.group(0) if match else None


def _writable_or_creatable(path: Path) -> bool:
    """Filesystem writability observation for *path* or its nearest existing parent."""
    current = path
    while True:
        if current.exists():
            return os.access(current, os.W_OK)
        parent = current.parent
        if parent == current:
            return False
        current = parent
