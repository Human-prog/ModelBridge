"""Shared platform-command execution for platform adapters.

Platform adapters invoke platform CLIs only with fixed argument lists and
resolved absolute binary paths; model identifiers and endpoints travel as data
(standard input where a command consumes it), never as interpolated command
fragments (threat ``T8``).  Output is captured with a bounded timeout, decoded
leniently, and error text is redacted before it can reach diagnostics.

Adapters inject their own runner in tests; the default runner here is the only
place that actually spawns a process.
"""

from __future__ import annotations

import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from modelbridge.security.redaction import redact_text

_COMMAND_TIMEOUT_SECONDS = 60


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


def run_command(
    argv: Sequence[str],
    env: Mapping[str, str] | None = None,
    stdin: str | None = None,
) -> CommandResult:
    """Run *argv* with a bounded timeout, capturing text output.

    ``stdin`` is optional data piped to the process for commands that read a
    payload from standard input (for example OpenClaw's ``config patch
    --stdin``); it is data, never part of the argument list.
    """
    try:
        completed = subprocess.run(  # noqa: S603 - fixed argv, absolute binary, shell=False
            list(argv),
            input=stdin,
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
