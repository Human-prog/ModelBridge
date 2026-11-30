"""Compatibility check command."""

from __future__ import annotations

import typer

from modelbridge.cli import (
    _PROCEEDABLE_STATUSES,
    _REQUIRE_OPTION,
    _endpoint_from_option,
    _fail,
    _load_platform,
    _load_provider,
    _parse_required_capabilities,
    _render_assessment,
)
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.core.compatibility import evaluate_compatibility
from modelbridge.core.errors import ModelBridgeError, UnknownModelError
from modelbridge.security.redaction import redact_exception

compatibility_app = typer.Typer(
    help="Evaluate provider/model/platform compatibility.", no_args_is_help=True
)


@compatibility_app.command("check")
def compatibility_check(
    provider: str = typer.Option(..., "--provider", help="Provider adapter id."),
    model: str = typer.Option(..., "--model", help="Model id exactly as the provider reports it."),
    platform: str = typer.Option("opencode", "--platform", help="Platform adapter id."),
    endpoint: str | None = typer.Option(
        None, "--endpoint", help="Non-secret base URL override for the provider."
    ),
    require: list[str] = _REQUIRE_OPTION,
) -> None:
    """Assess whether a provider/model/platform combination can be connected."""
    endpoint_config = _endpoint_from_option(endpoint)
    provider_adapter = _load_provider(provider, endpoint_config)
    platform_adapter = _load_platform(platform)
    required_capabilities = _parse_required_capabilities(require)
    try:
        descriptor = provider_adapter.discover()
        health = provider_adapter.health_check()
        model_descriptor = provider_adapter.describe_model(model)
        platform_descriptor = platform_adapter.describe()
    except UnknownModelError as exc:
        _fail(str(exc))
    except ModelBridgeError as exc:
        _fail(redact_exception(exc))
    profile = ConnectionProfile(
        name=f"{provider}/{model} -> {platform}",
        provider_id=provider,
        model_id=model,
        platform_id=platform,
        endpoint=descriptor.endpoint,
        required_capabilities=required_capabilities,
    )
    assessment = evaluate_compatibility(
        provider=descriptor,
        model=model_descriptor,
        platform=platform_descriptor,
        profile=profile,
        health=health,
    )
    _render_assessment(assessment)
    if assessment.status not in _PROCEEDABLE_STATUSES:
        raise typer.Exit(code=1)
