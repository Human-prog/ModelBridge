"""Switch command — change which model a platform routes to."""

from __future__ import annotations

import sys

import typer

import modelbridge.cli as cli
from modelbridge.cli import (
    _REQUIRE_OPTION,
    _endpoint_from_option,
    _fail,
    _load_platform,
    _load_provider,
    _parse_required_capabilities,
    _profile_store,
    _render_plan_preview,
    _render_switch_outcome,
    app,
    console,
    redact_exception,
)
from modelbridge.contracts.compatibility_v1 import CompatibilityAssessment
from modelbridge.contracts.operation_v1 import (
    ConfigurationPlan,
    ValidationResult,
)
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.core.errors import ModelBridgeError
from modelbridge.core.transactions import ConfigurationTransactionEngine
from modelbridge.platforms.base import PlatformAdapter
from modelbridge.providers.base import ProviderAdapter
from modelbridge.security.audit import AuditLog


@app.command()
def switch(
    profile_name: str | None = typer.Option(
        None, "--profile", help="Saved connection profile name."
    ),
    provider: str | None = typer.Option(
        None, "--provider", help="Provider adapter id to route to."
    ),
    model: str | None = typer.Option(None, "--model", help="Model id on the target provider."),
    platform: str = typer.Option(
        "opencode", "--platform", help="Platform adapter id whose routing to change."
    ),
    endpoint: str | None = typer.Option(
        None, "--endpoint", help="Base URL override for the target provider."
    ),
    require: list[str] = _REQUIRE_OPTION,
    yes: bool = typer.Option(False, "--yes", help="Switch without the interactive preview."),
    force: bool = typer.Option(False, "--force", help="Skip capability validation."),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Show the plan preview and exit without applying."
    ),
) -> None:
    """Switch which model the platform routes to.

    When no --provider/--model is given, the active profile on the platform is
    used.  A plan preview is always shown unless --yes; validation reports what
    would change before anything is written.
    """
    profile: ConnectionProfile | None = None
    provider_adapter: ProviderAdapter | None = None
    platform_adapter: PlatformAdapter | None = None
    if profile_name is not None:
        if provider or model:
            _fail("--profile and --provider/--model cannot be used together; not both")
        if endpoint:
            _fail("--endpoint applies to an explicit provider; use a profile endpoint instead")
        store = _profile_store()
        try:
            profile = store.get(profile_name)
        except Exception as exc:
            _fail(f"no saved profile named {profile_name!r}: {redact_exception(exc)}")
        platform = profile.platform_id
        provider_adapter = _load_provider(profile.provider_id, profile.endpoint)
        platform_adapter = _load_platform(platform)
    elif provider or model:
        endpoint_config = _endpoint_from_option(endpoint)
        provider_adapter = _load_provider(provider or "unknown", endpoint_config)
        platform_adapter = _load_platform(platform)
        try:
            descriptor = provider_adapter.discover()
            if model is None:
                _fail("select a model with --model")
            provider_adapter.describe_model(model)
        except ModelBridgeError as exc:
            _fail(redact_exception(exc))
        try:
            profile = ConnectionProfile(
                name=f"{provider or 'unknown'}/{model}",
                provider_id=provider or "unknown",
                model_id=model,
                platform_id=platform,
                endpoint=endpoint_config if endpoint_config is not None else descriptor.endpoint,
                required_capabilities=_parse_required_capabilities(require),
            )
        except Exception as exc:  # pydantic ValidationError
            _fail(f"invalid switch request: {redact_exception(exc)}")
    else:
        store = _profile_store()
        try:
            profiles = [p for p in store.load() if p.platform_id == platform]
        except Exception as exc:
            _fail(str(exc))
        if not profiles:
            _fail("provide --profile NAME or both --provider and --model")
        if len(profiles) == 1:
            profile = profiles[0]
        else:
            _fail(
                f"Multiple profiles for platform {platform!r}; specify --provider and --model "
                "to choose one explicitly."
            )

    if platform_adapter is None:
        platform_adapter = _load_platform(platform)
    if provider_adapter is None:
        provider_adapter = _load_provider(profile.provider_id, profile.endpoint)
    paths = cli.resolve_paths()
    engine = ConfigurationTransactionEngine(
        paths=paths,
        audit=AuditLog(paths.audit_log_path),
    )

    def approval_callback(
        plan: ConfigurationPlan,
        validation: ValidationResult,
        assessment: CompatibilityAssessment | None,
    ) -> bool:
        _render_plan_preview(plan, validation, assessment)
        if dry_run:
            console.print("[yellow]DRY_RUN[/yellow]: preview only; nothing was changed.")
            raise typer.Exit(code=0)
        if yes:
            console.print("Approval: granted via --yes")
            return True
        if not sys.stdin.isatty():
            console.print(
                "[yellow]CANCELLED[/yellow]: confirmation is required, but this session is "
                "not interactive; switch not approved; re-run with --yes "
                "(nothing was changed)"
            )
            raise typer.Exit(code=1)
        if not typer.confirm("Switch to this routing?", default=False):
            console.print("Cancelled; nothing was changed.")
            raise typer.Exit(code=1)
        return True

    try:
        outcome = engine.switch(
            provider=provider_adapter,
            platform=platform_adapter,
            profile=profile,
            approve=approval_callback,
            dry_run=dry_run,
        )
    except ModelBridgeError as exc:
        _fail(redact_exception(exc))

    _render_switch_outcome(outcome, verbose=False, plan_already_shown=True)
    if outcome.result.outcome.value not in {"success", "dry_run"}:
        raise typer.Exit(code=1)
