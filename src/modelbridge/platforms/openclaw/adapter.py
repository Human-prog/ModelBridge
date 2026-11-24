"""OpenClaw platform adapter.

Verified facts driving this adapter (2026-10-16, OpenClaw 2026.10.4 (383c124)
on Windows, Node 26):

* OpenClaw configures providers under ``models.providers.<id>`` with
  ``baseUrl``, ``api`` and a ``models`` array of ``{"id": ..., "name": ...}``
  entries; the default model is ``agents.defaults.model``, either the plain
  string ``"<provider>/<model>"`` or an object carrying ``primary``.  Both
  forms were accepted by ``openclaw config validate`` during verification.
* ``openclaw config patch --stdin`` is the documented validated write: "Patch
  config from a JSON5 object in one validated write.  Objects merge
  recursively, arrays/scalars replace, and null deletes a path."  Its
  ``--dry-run --json`` mode reports ``ok``/``errors`` without touching the
  file.  Verified behaviours that shape the apply flow:

  - it validates the *existing* configuration first and refuses to patch a
    file it considers invalid (its remedy: ``openclaw doctor --fix``);
  - it validates the *resulting* configuration including model-reference
    resolution: an explicit ``models.providers`` entry makes the reference
    resolvable without any credential, while a reference without such an
    entry falls back to OpenClaw's bundled catalogs (its bundled Ollama
    provider then demands ``OLLAMA_API_KEY``);
  - it refuses to replace ``models.providers.<id>.models`` with an array that
    would remove existing entries unless ``--replace-path`` is passed
    ("Refusing to replace ... it would remove existing entries"), so this
    adapter only ever sends the full desired array (a superset of the rows
    already present);
  - it does not create a missing configuration file (verified: exit 1, no
    file);
  - when it does write, the file becomes canonical two-space JSON and the
    CLI warns "Config write will strip JSON5 comments".
* ``openclaw config validate --json`` reports ``{"valid": true, ...}`` (exit
  0) or machine-readable ``issues`` (exit 1).
* ``openclaw models list --plain`` works without a gateway (it warns on
  stderr that it shows "the local cached model catalog"), exits 0, and prints
  one ``provider/model`` reference per line derived from the configuration.

What a switch changes (and nothing else):

* ensures ``models.providers.<provider_id>`` exists with the profile
  endpoint's ``baseUrl`` written verbatim and the ``api`` value documented for
  that provider (``ollama`` -> ``"ollama"``, ``openai-compatible`` ->
  ``"openai-completions"``; both verified against the ``openclaw config
  schema`` api enum).  A provider entry configured for a different ``api`` is
  never rewritten - the plan refuses and explains instead;
* ensures the model is present in that provider's ``models`` array;
* sets ``agents.defaults.model`` to ``<provider_id>/<model_id>`` in the form
  the configuration already uses (a string stays a string, an object keeps
  its other fields).

Apply mechanism: when the file exists and the ``openclaw`` CLI is available,
the computed patch object is sent to ``openclaw config patch --stdin`` after a
``--dry-run`` validation; OpenClaw itself rewrites the file.  When the file
does not exist (patch cannot create it) or the CLI is unavailable,
ModelBridge writes the same canonical JSON atomically itself and says so in
the result.  Credentials are never written: local endpoints need none, and
non-loopback endpoints are refused upstream by the loopback-first provider
policy, so no key could safely be resolved at this phase anyway.

Verification honesty: static verification proves the file parses as JSON5 and
carries the expected values; live verification additionally requires
``openclaw config validate`` to accept the file and ``openclaw models list``
to show the target reference.  Without the CLI the result stays at ``STATIC``
depth and never claims more.
"""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
from collections.abc import Callable, Mapping, Sequence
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
from modelbridge.platforms.command import CommandResult
from modelbridge.platforms.command import run_command as _default_command_runner
from modelbridge.platforms.openclaw.config_file import (
    CONFIG_PATH_ENV_VAR,
    STATE_DIR_ENV_VAR,
    ConfigFileError,
    load_config,
    render_config,
    resolve_config_path,
    resolve_state_dir,
)
from modelbridge.security.redaction import redact_text
from modelbridge.utils.files import atomic_write_bytes, sha256_hex, writable_or_creatable

_API_BY_PROVIDER: dict[str, str] = {
    "ollama": "ollama",
    "openai-compatible": "openai-completions",
}
"""Verified OpenClaw ``api`` value per ModelBridge provider id (config schema enum)."""

_VERSION_PATTERN = re.compile(r"\d+\.\d+\.\d+\S*")
_DETAIL_LIMIT = 2048

_USER_ACTION_MARKERS: tuple[str, ...] = (
    "config is invalid",
    "requires authentication",
    "unknown model",
)
"""Problem textures that need a human decision, not a retry."""


class UnsafeConfigError(ModelBridgeError):
    """Merging the change would require rewriting data ModelBridge cannot reason about."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


CommandRunner = Callable[[Sequence[str], Mapping[str, str] | None, str | None], CommandResult]
"""Runs a platform command with an explicit child environment and optional stdin data."""


def build_desired_config(
    current: dict[str, Any],
    *,
    provider_id: str,
    model_id: str,
    base_url: str,
    api: str,
) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Compute the desired configuration document and a human-readable diff.

    Returns ``(desired_document, change_lines)``; an empty ``change_lines``
    means the current document already selects the target.

    Raises:
        UnsafeConfigError: when merging would require rewriting structures
            (sections that are not objects, provider entries configured for a
            different ``api``, model lists ModelBridge cannot reason about).
    """
    doc = copy.deepcopy(current)
    changes: list[str] = []

    models = doc.get("models")
    if models is None:
        models = {}
        doc["models"] = models
    if not isinstance(models, dict):
        raise UnsafeConfigError("the 'models' section is not an object; refusing to modify it")

    providers = models.get("providers")
    if providers is None:
        providers = {}
        models["providers"] = providers
    if not isinstance(providers, dict):
        raise UnsafeConfigError("models.providers is not an object; refusing to modify it")

    entry = providers.get(provider_id)
    if entry is None:
        providers[provider_id] = {
            "baseUrl": base_url,
            "api": api,
            "models": [{"id": model_id, "name": model_id}],
        }
        changes.append(
            f"models.providers.{provider_id}: created (api {api!r}, baseUrl {base_url!r})"
        )
    else:
        if not isinstance(entry, dict):
            raise UnsafeConfigError(
                f"models.providers.{provider_id} is not an object; refusing to modify it"
            )
        existing_api = entry.get("api")
        if existing_api is None:
            entry["api"] = api
            changes.append(f"models.providers.{provider_id}.api: set to {api!r}")
        elif existing_api != api:
            raise UnsafeConfigError(
                f"models.providers.{provider_id} uses api {existing_api!r}; ModelBridge "
                f"will not rewrite a provider configured for a different protocol "
                f"(expected {api!r})"
            )
        previous_url = entry.get("baseUrl")
        if previous_url != base_url:
            entry["baseUrl"] = base_url
            changes.append(
                f"models.providers.{provider_id}.baseUrl: {previous_url!r} -> {base_url!r}"
            )
        rows = entry.get("models")
        if rows is None:
            rows = []
            entry["models"] = rows
        if not isinstance(rows, list):
            raise UnsafeConfigError(
                f"models.providers.{provider_id}.models is not a list; refusing to modify it"
            )
        if any(not isinstance(row, dict) for row in rows):
            raise UnsafeConfigError(
                f"models.providers.{provider_id}.models contains entries ModelBridge "
                "cannot reason about; refusing to modify it"
            )
        if not any(row.get("id") == model_id for row in rows):
            rows.append({"id": model_id, "name": model_id})
            changes.append(f"models.providers.{provider_id}.models[{model_id!r}]: added")

    target_ref = f"{provider_id}/{model_id}"
    agents = doc.get("agents")
    if agents is None:
        agents = {}
        doc["agents"] = agents
    if not isinstance(agents, dict):
        raise UnsafeConfigError("the 'agents' section is not an object; refusing to modify it")
    defaults = agents.get("defaults")
    if defaults is None:
        defaults = {}
        agents["defaults"] = defaults
    if not isinstance(defaults, dict):
        raise UnsafeConfigError("agents.defaults is not an object; refusing to modify it")
    model_field = defaults.get("model")
    if model_field is None:
        defaults["model"] = {"primary": target_ref}
        changes.append(f"agents.defaults.model: set (primary {target_ref!r})")
    elif isinstance(model_field, str):
        if model_field != target_ref:
            defaults["model"] = target_ref
            changes.append(f"agents.defaults.model: {model_field!r} -> {target_ref!r}")
    elif isinstance(model_field, dict):
        previous_primary = model_field.get("primary")
        if previous_primary != target_ref:
            model_field["primary"] = target_ref
            changes.append(f"agents.defaults.model.primary: {previous_primary!r} -> {target_ref!r}")
    else:
        raise UnsafeConfigError(
            "agents.defaults.model is neither a string nor an object; refusing to modify it"
        )

    return doc, tuple(changes)


def build_patch(desired: dict[str, Any], *, provider_id: str) -> dict[str, Any]:
    """Compute the ``openclaw config patch`` object for a desired document.

    Only the fields ModelBridge manages are included: the provider entry's
    ``baseUrl``/``api``/``models`` (the full desired array, always a superset
    of the existing rows, so OpenClaw's array-shrink protection never
    triggers) and ``agents.defaults.model`` in the form the configuration
    already uses.  Unrelated provider fields (headers, keys) are preserved by
    OpenClaw's recursive merge and are never echoed back.
    """
    entry = desired["models"]["providers"][provider_id]
    model_field = desired["agents"]["defaults"]["model"]
    if isinstance(model_field, str):
        model_patch: Any = model_field
    else:
        model_patch = {"primary": model_field["primary"]}
    return {
        "models": {
            "providers": {
                provider_id: {
                    "baseUrl": entry["baseUrl"],
                    "api": entry["api"],
                    "models": entry["models"],
                }
            }
        },
        "agents": {"defaults": {"model": model_patch}},
    }


class OpenClawAdapter:
    """Platform adapter for OpenClaw's JSON5 configuration."""

    platform_id: ClassVar[str] = "openclaw"
    display_name: ClassVar[str] = "OpenClaw"

    def __init__(
        self,
        *,
        config_path: Path | None = None,
        state_dir: Path | None = None,
        binary: str | None = None,
        env: Mapping[str, str] | None = None,
        run_command: CommandRunner | None = None,
    ) -> None:
        self._env = dict(os.environ if env is None else env)
        self._config_path = resolve_config_path(override=config_path, env=self._env)
        self._state_dir = resolve_state_dir(override=state_dir, env=self._env)
        self._binary_override = binary
        self._run_command = run_command if run_command is not None else _default_command_runner

    @property
    def config_path(self) -> Path:
        """The configuration file OpenClaw reads for this environment."""
        return self._config_path

    @property
    def state_dir(self) -> Path:
        """The OpenClaw state directory used for child processes."""
        return self._state_dir

    def detect(self) -> PlatformDetection:
        notes: list[str] = []
        version: str | None = None
        binary = self._resolve_binary()
        if binary is not None:
            result = self._run([binary, "--version"])
            if result.error is not None:
                notes.append(f"'openclaw --version' could not be executed: {result.error}")
            elif result.returncode != 0:
                notes.append(f"'openclaw --version' exited with code {result.returncode}")
            else:
                version = _first_version_token(result.stdout) or _first_version_token(result.stderr)
                if version is None:
                    notes.append("could not parse a version from 'openclaw --version'")
        config_exists = self.config_path.is_file()
        dir_exists = self.config_path.parent.is_dir()
        if binary is not None:
            status = DetectionStatus.DETECTED
            if not config_exists:
                notes.append(
                    "no OpenClaw configuration file exists yet; a switch would create "
                    f"{self.config_path.name}"
                )
        elif config_exists:
            status = DetectionStatus.DETECTED
            notes.append(
                "openclaw CLI not found on PATH; detection is configuration-based and "
                "live verification will be unavailable"
            )
        elif dir_exists:
            status = DetectionStatus.CONFIG_MISSING
            notes.append(
                "the OpenClaw state directory exists but contains no configuration file; "
                "run OpenClaw once before switching"
            )
        else:
            status = DetectionStatus.NOT_INSTALLED
            notes.append("openclaw CLI not found on PATH and no OpenClaw state directory exists")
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
            limitations=(
                "OpenClaw rewrites the configuration file as canonical JSON and strips "
                "JSON5 comments when it writes (its own writer does the same); "
                "hand-written comments and formatting are not preserved",
                "ModelBridge never writes credentials into the configuration; "
                "providers that require authentication must be configured manually",
                "changes go through OpenClaw's validated write when the CLI is "
                "available, so a configuration OpenClaw itself rejects (schema or "
                "model-reference errors) is reported and left unchanged instead of "
                "being overwritten",
            ),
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
                "the configuration file does not exist yet; OpenClaw runs with "
                "built-in defaults and a switch would create it"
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
                active_model_ref = _active_model_ref(document)
                if active_model_ref is None:
                    notes.append("the configuration does not select a default model")
        if self._env.get(CONFIG_PATH_ENV_VAR, "").strip():
            notes.append(
                f"{CONFIG_PATH_ENV_VAR} is set; that variable selects the effective "
                f"OpenClaw configuration file ({config_path})"
            )
        return ConfigurationSummary(
            mechanism=ConfigurationMechanism.JSON_FILE,
            primary_path=str(config_path),
            additional_paths=(),
            exists=exists,
            readable=exists and os.access(config_path, os.R_OK),
            writable=writable_or_creatable(config_path),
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
                api=_api_for(profile),
            )
        except (ConfigFileError, UnsafeConfigError) as exc:
            reason = redact_text(str(exc))[:_DETAIL_LIMIT]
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
                f"{config_path.name} will be updated through OpenClaw's documented "
                "'config patch' command (a validated single write) when the openclaw "
                "CLI is available; otherwise ModelBridge rewrites the file atomically "
                "itself"
            )
            notes.append(
                "either writer produces canonical two-space-indented JSON; JSON5 "
                "comments and original formatting are not preserved"
            )
        else:
            notes.append(
                f"{config_path.name} does not exist yet; ModelBridge will create it "
                "(OpenClaw's 'config patch' command does not create missing files)"
            )
        if self._env.get(CONFIG_PATH_ENV_VAR, "").strip():
            notes.append(
                f"{CONFIG_PATH_ENV_VAR} is set; that variable selects the effective "
                "OpenClaw configuration file"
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
                errors.append("plan declares paths outside the OpenClaw configuration file")
        try:
            current = load_config(config_path)
            desired, _changes = build_desired_config(
                current,
                provider_id=profile.provider_id,
                model_id=profile.model_id,
                base_url=_expected_base_url(profile),
                api=_api_for(profile),
            )
            patch = build_patch(desired, provider_id=profile.provider_id)
            providers = patch.get("models", {}).get("providers", {})
            if profile.provider_id not in providers:
                errors.append("the computed patch does not contain the provider entry")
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
        config_path = self.config_path
        if str(config_path) not in plan.affected_paths:
            raise ContractError(f"plan does not declare {config_path} in affected_paths")
        target = f"{profile.provider_id}/{profile.model_id}"
        try:
            current = load_config(config_path)
            desired, _changes = build_desired_config(
                current,
                provider_id=profile.provider_id,
                model_id=profile.model_id,
                base_url=_expected_base_url(profile),
                api=_api_for(profile),
            )
        except (ConfigFileError, UnsafeConfigError) as exc:
            detail = redact_text(str(exc))[:_DETAIL_LIMIT]
            return self._apply_result(
                OperationOutcome.FAILURE,
                "apply failed before the configuration was replaced; "
                f"the file is unchanged ({detail})",
                profile,
                started_at,
            )
        binary = self._resolve_binary()
        created = not config_path.is_file()
        if created or binary is None:
            reason = (
                "the configuration file did not exist and OpenClaw's 'config patch' "
                "does not create missing files"
                if created
                else "the openclaw CLI was not found on PATH"
            )
            try:
                atomic_write_bytes(config_path, render_config(desired))
            except OSError as exc:
                detail = redact_text(str(exc))[:_DETAIL_LIMIT]
                return self._apply_result(
                    OperationOutcome.FAILURE,
                    "apply failed before the configuration was replaced; "
                    f"the file is unchanged ({detail})",
                    profile,
                    started_at,
                )
            return self._apply_result(
                OperationOutcome.SUCCESS,
                f"configuration updated to {target} (written atomically by ModelBridge: {reason})",
                profile,
                started_at,
            )
        patch_text = json.dumps(build_patch(desired, provider_id=profile.provider_id))
        dry_run = self._run(
            [binary, "config", "patch", "--stdin", "--dry-run", "--json"], stdin=patch_text
        )
        problem = _patch_problem(dry_run)
        if problem is not None:
            return self._apply_result(
                OperationOutcome.FAILURE,
                f"the platform rejected the change before any write ({problem})",
                profile,
                started_at,
                user_action_required=_needs_user_action(problem),
            )
        applied = self._run([binary, "config", "patch", "--stdin"], stdin=patch_text)
        if applied.error is not None:
            return self._apply_result(
                OperationOutcome.FAILURE,
                "applying the configuration through 'openclaw config patch' failed: "
                f"{applied.error}",
                profile,
                started_at,
            )
        if applied.returncode != 0:
            output = redact_text((applied.stderr or applied.stdout).strip())[:400]
            detail = output or "no output"
            return self._apply_result(
                OperationOutcome.FAILURE,
                f"the platform refused the change; no validated write was performed ({detail})",
                profile,
                started_at,
                user_action_required=_needs_user_action(detail),
            )
        return self._apply_result(
            OperationOutcome.SUCCESS,
            f"configuration updated to {target} "
            "(applied through the documented 'openclaw config patch' command)",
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
                    detail=redact_text(
                        f"the configuration at {config_path.name} cannot be parsed "
                        f"({exc.reason})"
                    )[:_DETAIL_LIMIT],
                )
            )
            return VerificationResult(
                verified=False, depth=VerificationDepth.STATIC, checks=tuple(checks)
            )
        checks.append(
            VerificationCheck(
                name="config.parse",
                passed=True,
                detail=f"{config_path.name} is valid JSON5",
            )
        )
        try:
            desired, changes = build_desired_config(
                current,
                provider_id=profile.provider_id,
                model_id=profile.model_id,
                base_url=_expected_base_url(profile),
                api=_api_for(profile),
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
        entry = desired["models"]["providers"][profile.provider_id]
        checks.append(
            VerificationCheck(
                name="config.target_state",
                passed=True,
                detail=(
                    f"{profile.provider_id}/{profile.model_id} is configured with "
                    f"baseUrl {entry['baseUrl']!r} (api {entry['api']!r})"
                ),
            )
        )
        binary = self._resolve_binary()
        if binary is None:
            checks.append(
                VerificationCheck(
                    name="platform.live_checks",
                    passed=True,
                    detail="skipped: openclaw CLI not found on PATH; static verification only",
                )
            )
            return VerificationResult(
                verified=True, depth=VerificationDepth.STATIC, checks=tuple(checks)
            )
        checks.append(_validate_check(self._run([binary, "config", "validate", "--json"])))
        checks.append(
            _listing_check(
                self._run([binary, "models", "list", "--plain"]),
                reference=f"{profile.provider_id}/{profile.model_id}",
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

        declared_source = Path(backup.source_path)
        if declared_source != self._config_path:
            raise ContractError(
                f"OpenClaw backup {backup.backup_id} was taken for "
                f"{declared_source}; this adapter manages {self._config_path}"
            )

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
            raise ContractError(
                f"OpenClaw backup {backup.backup_id} at {backup_path} could not "
                f"be read: {exc}"
            ) from exc
        actual_sha = sha256_hex(data)
        if actual_sha != backup.sha256:
            return failure(
                f"backup integrity check failed for {backup_path}: expected SHA-256 "
                f"{backup.sha256}, found {actual_sha}",
                user_action_required=True,
            )
        try:
            atomic_write_bytes(source_path, data)
            self._state_dir.mkdir(parents=True, exist_ok=True)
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
        *,
        user_action_required: bool = False,
    ) -> OperationResult:
        return OperationResult(
            operation_type=OperationType.CONFIGURATION_APPLY,
            outcome=outcome,
            phase_reached=OperationPhase.APPLY,
            message=message[:4096],
            platform_id=self.platform_id,
            provider_id=profile.provider_id,
            model_id=profile.model_id,
            user_action_required=user_action_required,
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
                "OpenClaw plans require a concrete endpoint in the profile; the caller "
                "must fill in the provider's default endpoint"
            )

    def _resolve_binary(self) -> str | None:
        if self._binary_override is not None:
            return self._binary_override
        return shutil.which("openclaw")

    def _run(self, argv: Sequence[str], *, stdin: str | None = None) -> CommandResult:
        child_env = {
            **self._env,
            CONFIG_PATH_ENV_VAR: str(self._config_path),
            STATE_DIR_ENV_VAR: str(self._state_dir),
        }
        return self._run_command(argv, child_env, stdin)


def _expected_base_url(profile: ConnectionProfile) -> str:
    """Return the profile endpoint's base URL, written to ``baseUrl`` verbatim.

    Both verified mappings use the endpoint exactly as recorded: the Ollama
    entry carries the plain root (``api: "ollama"``) and the OpenAI-compatible
    entry carries the profile's OpenAI API root, including any ``/v1`` suffix
    (``api: "openai-completions"``), so ModelBridge adds no path segments.
    """
    endpoint = profile.endpoint
    if endpoint is None:
        raise ContractError(
            "OpenClaw plans require a concrete endpoint in the profile; the caller "
            "must fill in the provider's default endpoint"
        )
    return endpoint.base_url


def _api_for(profile: ConnectionProfile) -> str:
    api = _API_BY_PROVIDER.get(profile.provider_id)
    if api is None:
        known = ", ".join(sorted(_API_BY_PROVIDER))
        raise UnsafeConfigError(
            f"provider {profile.provider_id!r} has no verified OpenClaw 'api' value; "
            f"ModelBridge will not guess one (mapped providers: {known})"
        )
    return api


def _active_model_ref(document: dict[str, Any]) -> str | None:
    agents = document.get("agents")
    if not isinstance(agents, dict):
        return None
    defaults = agents.get("defaults")
    if not isinstance(defaults, dict):
        return None
    model_field = defaults.get("model")
    if isinstance(model_field, str) and model_field.strip():
        return model_field
    if isinstance(model_field, dict):
        primary = model_field.get("primary")
        if isinstance(primary, str) and primary.strip():
            return primary
    return None


def _patch_problem(result: CommandResult) -> str | None:
    """Interpret an ``openclaw config patch --dry-run --json`` result.

    Returns a redacted problem description, or ``None`` when the dry run
    reported success.
    """
    if result.error is not None:
        return f"'openclaw config patch --dry-run' could not be executed: {result.error}"
    payload = _load_json_object(result.stdout)
    if result.returncode == 0 and isinstance(payload, dict) and payload.get("ok") is True:
        return None
    messages: list[str] = []
    if isinstance(payload, dict):
        raw_errors = payload.get("errors")
        if isinstance(raw_errors, list):
            for item in raw_errors[:3]:
                if isinstance(item, dict) and isinstance(item.get("message"), str):
                    messages.append(item["message"])
    if not messages:
        fallback = redact_text((result.stderr or result.stdout).strip())
        messages.append(fallback[:400] or "no output")
    return redact_text("; ".join(messages))[:400]


def _load_json_object(text: str) -> dict[str, Any] | None:
    """Best-effort extraction of a JSON object from CLI output."""
    stripped = text.strip()
    candidates = [stripped]
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start != -1 and end > start:
        candidates.append(stripped[start : end + 1])
    for candidate in candidates:
        if not candidate:
            continue
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data
    return None


def _validate_check(result: CommandResult) -> VerificationCheck:
    name = "platform.validate"
    if result.error is not None:
        return VerificationCheck(
            name=name,
            passed=False,
            detail=redact_text(f"'openclaw config validate' could not be executed: {result.error}")[
                :_DETAIL_LIMIT
            ],
        )
    payload = _load_json_object(result.stdout)
    if result.returncode == 0 and isinstance(payload, dict) and payload.get("valid") is True:
        warnings = payload.get("warnings")
        warning_note = ""
        if isinstance(warnings, list) and warnings:
            warning_note = f" ({len(warnings)} warning(s))"
        return VerificationCheck(
            name=name,
            passed=True,
            detail=(
                f"OpenClaw accepts the configuration (schema and model references){warning_note}"
            ),
        )
    detail_parts: list[str] = []
    if isinstance(payload, dict):
        issues = payload.get("issues")
        if isinstance(issues, list):
            for item in issues[:3]:
                if isinstance(item, dict) and isinstance(item.get("message"), str):
                    path = item.get("path")
                    detail_parts.append(f"{path}: {item['message']}" if path else item["message"])
        if not detail_parts:
            error = payload.get("error")
            if isinstance(error, dict) and isinstance(error.get("message"), str):
                detail_parts.append(error["message"])
    detail = "; ".join(detail_parts)
    if not detail:
        detail = redact_text((result.stderr or result.stdout).strip())[:400] or "no output"
    return VerificationCheck(name=name, passed=False, detail=redact_text(detail)[:_DETAIL_LIMIT])


def _listing_check(result: CommandResult, reference: str) -> VerificationCheck:
    name = "platform.live_list"
    if result.error is not None:
        return VerificationCheck(
            name=name,
            passed=False,
            detail=redact_text(f"'openclaw models list' could not be executed: {result.error}")[
                :_DETAIL_LIMIT
            ],
        )
    if result.returncode != 0:
        output = redact_text((result.stderr or result.stdout).strip())[:400]
        return VerificationCheck(
            name=name,
            passed=False,
            detail=(
                f"'openclaw models list' exited with code {result.returncode}: "
                f"{output or 'no output'}"
            ),
        )
    listed = {
        line.strip()
        for line in result.stdout.splitlines()
        if line.strip() and "/" in line and " " not in line.strip()
    }
    if reference in listed:
        return VerificationCheck(
            name=name,
            passed=True,
            detail=(
                f"'{reference}' is listed by 'openclaw models list' "
                f"({len(listed)} model references)"
            ),
        )
    return VerificationCheck(
        name=name,
        passed=False,
        detail=(
            f"'{reference}' is not listed by 'openclaw models list' "
            f"({len(listed)} model references); OpenClaw may not have accepted "
            "the configuration"
        ),
    )


def _needs_user_action(detail: str) -> bool:
    lowered = detail.lower()
    return any(marker in lowered for marker in _USER_ACTION_MARKERS)


def _first_version_token(text: str) -> str | None:
    match = _VERSION_PATTERN.search(text)
    return match.group(0) if match else None
