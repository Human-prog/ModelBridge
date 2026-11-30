"""Profile management commands."""

from __future__ import annotations

import sys

import typer
from pydantic import ValidationError
from rich.table import Table

from modelbridge.cli import (
    _REQUIRE_OPTION,
    _endpoint_from_option,
    _fail,
    _load_platform,
    _load_provider,
    _parse_required_capabilities,
    _profile_store,
    _render_profile_detail,
    _resolve_profile_endpoint,
    console,
)
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.core.errors import (
    DuplicateProfileError,
    ModelBridgeError,
    ProfileStoreError,
    UnknownModelError,
    UnknownProfileError,
)
from modelbridge.security.redaction import redact_exception

profile_app = typer.Typer(help="Manage named connection profiles.", no_args_is_help=True)


@profile_app.command("create")
def profile_create(
    name: str = typer.Argument(help="Unique profile name, for example 'local-coder'."),
    provider: str = typer.Option(
        ..., "--provider", help="Provider adapter id, for example 'ollama'."
    ),
    model: str = typer.Option(..., "--model", help="Model id exactly as the provider reports it."),
    platform: str = typer.Option("opencode", "--platform", help="Platform adapter id."),
    endpoint: str | None = typer.Option(
        None, "--endpoint", help="Non-secret base URL override for the provider."
    ),
    credential_ref: str | None = typer.Option(
        None,
        "--credential-ref",
        help="Opaque reference to a stored credential (never the secret value).",
    ),
    require: list[str] = _REQUIRE_OPTION,
    force: bool = typer.Option(
        False, "--force", help="Replace an existing profile with the same name."
    ),
) -> None:
    """Save a named connection profile bound to a provider model and platform.

    The provider is asked for the model so a typo fails now instead of at the
    next switch.  The profile stores no secret material, only a
    ``credential_ref`` placeholder when one is given.
    """
    endpoint_config = _endpoint_from_option(endpoint)
    provider_adapter = _load_provider(provider, endpoint_config)
    _load_platform(platform)
    try:
        descriptor = provider_adapter.discover()
        provider_adapter.describe_model(model)
    except UnknownModelError as exc:
        _fail(
            f"{exc}; run 'modelbridge models list --provider {provider}' to list available models"
        )
    except ModelBridgeError as exc:
        _fail(redact_exception(exc))
    try:
        profile = ConnectionProfile(
            name=name,
            provider_id=provider,
            model_id=model,
            platform_id=platform,
            endpoint=endpoint_config if endpoint_config is not None else descriptor.endpoint,
            credential_ref=credential_ref,
            required_capabilities=_parse_required_capabilities(require),
        )
    except ValidationError as exc:
        _fail(f"invalid profile: {redact_exception(exc)}")
    store = _profile_store()
    try:
        saved = store.add(profile, overwrite=force)
    except (DuplicateProfileError, ProfileStoreError) as exc:
        _fail(str(exc))
    console.print(f"Profile [bold]{saved.name}[/bold] saved to {store.path}")
    _render_profile_detail(saved)


@profile_app.command("list")
def profile_list() -> None:
    """List saved connection profiles."""
    store = _profile_store()
    try:
        profiles = store.load()
    except ProfileStoreError as exc:
        _fail(str(exc))
    if not profiles:
        console.print(
            "No profiles are saved. Create one with 'modelbridge profile create "
            "--provider ... --model ...', or seed one per installed model with "
            "'modelbridge profile seed --provider ollama'."
        )
        return
    table = Table("Name", "Provider", "Model", "Platform", "Endpoint")
    for profile in profiles:
        endpoint = profile.endpoint.base_url if profile.endpoint else "(provider default)"
        table.add_row(
            profile.name, profile.provider_id, profile.model_id, profile.platform_id, endpoint
        )
    console.print(table)
    console.print(f"{len(profiles)} profile(s) saved at {store.path}")


@profile_app.command("show")
def profile_show(
    name: str = typer.Argument(help="Saved profile name."),
) -> None:
    """Show one saved profile in full."""
    store = _profile_store()
    try:
        profile = store.get(name)
    except (UnknownProfileError, ProfileStoreError) as exc:
        _fail(str(exc))
    _render_profile_detail(profile)


@profile_app.command("remove")
def profile_remove(
    name: str = typer.Argument(help="Saved profile name."),
    yes: bool = typer.Option(False, "--yes", help="Remove without the interactive prompt."),
) -> None:
    """Remove a saved profile (the platform configuration is not touched)."""
    store = _profile_store()
    try:
        profile = store.get(name)
    except (UnknownProfileError, ProfileStoreError) as exc:
        _fail(str(exc))
    if not yes:
        if not sys.stdin.isatty():
            _fail(
                "removal requires confirmation, but this session is not interactive; "
                "re-run with --yes to remove the profile (nothing was changed)"
            )
        if not typer.confirm(f"Remove profile {profile.name!r}?", default=False):
            console.print("Cancelled; nothing was changed.")
            raise typer.Exit(code=1)
    try:
        store.remove(name)
    except (UnknownProfileError, ProfileStoreError) as exc:
        _fail(str(exc))
    console.print(f"Profile {name!r} removed. The platform configuration was not changed.")


@profile_app.command("seed")
def profile_seed(
    provider: str = typer.Option(
        ..., "--provider", help="Provider adapter id to seed profiles from."
    ),
    platform: str = typer.Option(
        "opencode", "--platform", help="Platform adapter id for the new profiles."
    ),
    yes: bool = typer.Option(
        False, "--yes", help="Create the profiles without the interactive prompt."
    ),
) -> None:
    """Create one profile per installed model of a provider (idempotent)."""
    provider_adapter = _load_provider(provider, None)
    _load_platform(platform)
    try:
        descriptor = provider_adapter.discover()
        models = provider_adapter.list_models()
    except ModelBridgeError as exc:
        _fail(redact_exception(exc))
    if not models:
        console.print(f"Provider {provider!r} reports no models; nothing to seed.")
        return
    store = _profile_store()
    try:
        existing = {profile.name for profile in store.load()}
    except ProfileStoreError as exc:
        _fail(str(exc))
    to_create: list[ConnectionProfile] = []
    skipped: list[str] = []
    for model in models:
        name = f"{provider}/{model.model_id}"
        if len(name) > 128:
            skipped.append(f"{name}: name longer than 128 characters")
            continue
        if name in existing:
            skipped.append(f"{name}: already saved")
            continue
        to_create.append(
            ConnectionProfile(
                name=name,
                provider_id=provider,
                model_id=model.model_id,
                platform_id=platform,
                endpoint=descriptor.endpoint,
            )
        )
    if not to_create:
        console.print(f"Nothing to do: {len(models)} model(s) reported, all already have profiles.")
        for item in skipped:
            console.print(f"  [dim]skipped {item}[/dim]")
        return
    console.print(f"{len(to_create)} profile(s) to create:")
    for profile in to_create:
        console.print(f"  - {profile.name}")
    for item in skipped:
        console.print(f"  [dim]skipped {item}[/dim]")
    if not yes:
        if not sys.stdin.isatty():
            _fail(
                "approval is required, but this session is not interactive; re-run "
                "with --yes to create the profiles (nothing was changed)"
            )
        if not typer.confirm(f"Create {len(to_create)} profile(s)?", default=False):
            console.print("Cancelled; nothing was changed.")
            raise typer.Exit(code=1)
    saved: list[ConnectionProfile] = []
    try:
        for profile in to_create:
            saved.append(store.add(profile))
    except (DuplicateProfileError, ProfileStoreError) as exc:
        _fail(f"{exc} (profiles saved before the failure remain; re-run 'profile seed')")
    console.print(f"{len(saved)} profile(s) saved to {store.path}.")


@profile_app.command("active")
def profile_active(
    platform: str = typer.Option("opencode", "--platform", help="Platform adapter id."),
) -> None:
    """Report which saved profile matches the platform's current configuration.

    A profile matches when the platform would change nothing to apply it.  A
    configuration edited outside ModelBridge (hand-edited, or selecting another
    model) matches no profile and is reported as such - it is never shown as
    active.
    """
    platform_adapter = _load_platform(platform)
    store = _profile_store()
    try:
        profiles = [profile for profile in store.load() if profile.platform_id == platform]
    except ProfileStoreError as exc:
        _fail(str(exc))
    if not profiles:
        console.print(f"No saved profiles target platform {platform!r}; nothing to compare.")
        raise typer.Exit(code=1)
    try:
        summary = platform_adapter.inspect_configuration()
    except ModelBridgeError as exc:
        _fail(redact_exception(exc))
    matches: list[ConnectionProfile] = []
    problems: list[str] = []
    for profile in profiles:
        try:
            filled = _resolve_profile_endpoint(profile)
            plan = platform_adapter.plan_configuration(filled)
            validation = platform_adapter.validate_configuration(plan, filled)
        except ModelBridgeError as exc:
            problems.append(f"{profile.name}: {redact_exception(exc)}")
            continue
        if validation.ok and not plan.modifies_files:
            matches.append(profile)
    if len(matches) == 1:
        active = matches[0]
        console.print(
            f"[green]Active profile:[/green] [bold]{active.name}[/bold] "
            f"({active.provider_id}/{active.model_id} -> {active.platform_id})"
        )
        return
    if len(matches) > 1:
        names = ", ".join(profile.name for profile in matches)
        console.print(
            "[yellow]Ambiguous:[/yellow] several saved profiles match the current "
            f"configuration: {names}"
        )
        console.print("Remove or edit the duplicates so exactly one profile matches.")
        raise typer.Exit(code=1)
    console.print("[yellow]No saved profile matches the current configuration.[/yellow]")
    if summary is not None and summary.active_model_ref:
        console.print(f"The configuration currently selects: {summary.active_model_ref}")
    else:
        console.print("The platform did not report a current selection.")
    console.print(
        "The configuration may have been changed outside ModelBridge, or it selects "
        "a model that has no saved profile (run 'modelbridge profile list')."
    )
    for problem in problems:
        console.print(f"  [dim]- {problem}[/dim]")
    raise typer.Exit(code=1)
