"""History and rollback commands."""

from __future__ import annotations

import sys

import typer
from rich.table import Table

import modelbridge.cli as cli
from modelbridge.cli import (
    _audit_log,
    _fail,
    _load_platform,
    _recorded_backups,
    _render_restore_outcome,
    _render_restore_preview,
    _select_recorded_backups,
    app,
    redact_exception,
)
from modelbridge.core.errors import ModelBridgeError
from modelbridge.core.transactions import ConfigurationTransactionEngine
from modelbridge.security.audit import AuditLog


@app.command()
def history(
    limit: int = typer.Option(20, "--limit", help="Maximum number of records to show."),
) -> None:
    """Show recent switch/audit history for saved profiles."""
    log = _audit_log()
    try:
        records, problems = log.read_events()
    except ModelBridgeError as exc:
        _fail(redact_exception(exc))
    if not records:
        cli.console.print("No operations are recorded yet")
        if problems:
            for problem in problems:
                cli.console.print(f"{problem}; audit line could not be read")
        return
    profile_names: dict[str, str] = {}
    try:
        profile_names = {
            profile.profile_id: profile.name for profile in cli._profile_store().load()
        }
    except Exception:
        profile_names = {}
    for problem in problems:
        cli.console.print(f"{problem}; audit line could not be read")
    shown = list(reversed(records[-limit:]))
    if len(records) > len(shown):
        cli.console.print(f"{len(shown)} of {len(records)} record(s) shown")
    for record in shown:
        timestamp = record.timestamp.strftime("%Y-%m-%d %H:%M:%S")
        action = record.operation_type.value
        profile = (
            profile_names.get(record.profile_id, record.profile_id)
            if record.profile_id
            else "(none)"
        )
        model = record.model_id or "(none)"
        provider = record.provider_id or "(none)"
        result = record.outcome.value if record.outcome else "(unknown)"
        cli.console.print(f"[{timestamp}] {action}: {profile} -> {provider}/{model} ({result})")


@app.command()
def rollback(
    backup: str | None = typer.Option(None, "--backup", help="Recorded backup id or backup path."),
    list_backups: bool = typer.Option(False, "--list", help="List recorded restore points."),
    yes: bool = typer.Option(False, "--yes", help="Roll back without confirmation."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview restore without writing."),
) -> None:
    """Restore a recorded configuration backup through the transaction engine."""
    log = _audit_log()
    try:
        records, _problems = log.read_events()
    except ModelBridgeError as exc:
        _fail(redact_exception(exc))
    available, unusable = _recorded_backups(records)
    if list_backups:
        if not available:
            cli.console.print("No recorded backups exist.")
            if unusable:
                cli.console.print("Some audit records have no integrity metadata")
            return
        table = Table("Backup ID", "Source", "Recorded", "Provider", "Model")
        for item in available:
            table.add_row(
                item.reference.backup_id,
                item.reference.source_path,
                item.recorded_at.strftime("%Y-%m-%d %H:%M:%S"),
                item.provider_id or "(none)",
                item.model_id or "(none)",
            )
        cli.console.print(table)
        return
    if backup is None:
        _fail("provide --backup with a recorded backup ID or path")
    matches = _select_recorded_backups(available, backup)
    if not matches:
        _fail("no recorded backup matches that ID or path; run 'modelbridge rollback --list'")
    if len(matches) > 1:
        _fail("backup ID matches multiple files; provide one exact backup path")
    selected = matches[0]
    platform_id = selected.platform_id
    if platform_id is None:
        _fail("recorded backup has no platform context")
    platform = _load_platform(platform_id)
    paths = cli.resolve_paths()
    engine = ConfigurationTransactionEngine(
        paths=paths,
        audit=AuditLog(paths.audit_log_path),
    )

    def approve(preview: object) -> bool:
        _render_restore_preview(preview)  # type: ignore[arg-type]
        if dry_run:
            return False
        if yes:
            return True
        if not sys.stdin.isatty():
            cli.console.print(
                "[yellow]CANCELLED[/yellow]: restore preview requires --yes because this session is not interactive"
            )
            return False
        return typer.confirm("Restore this recorded backup?", default=False)

    try:
        outcome = engine.restore(
            platform=platform,
            backup=selected.reference,
            approve=approve,
            dry_run=dry_run,
            provider_id=selected.provider_id,
            model_id=selected.model_id,
        )
    except ModelBridgeError as exc:
        _fail(redact_exception(exc))
    _render_restore_outcome(outcome, verbose=False)
    if outcome.result.outcome.value not in {"success", "dry_run"}:
        raise typer.Exit(code=1)
