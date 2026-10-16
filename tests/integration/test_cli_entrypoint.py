"""End-to-end smoke test: the installed package must be runnable as a module.

This test intentionally uses a subprocess instead of the in-process CliRunner so
that packaging, the ``modelbridge`` entry point and ``python -m modelbridge``
are exercised for real.
"""

from __future__ import annotations

import subprocess
import sys

from modelbridge import __version__


def run_module(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "modelbridge", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )


def test_module_version_output() -> None:
    result = run_module("--version")
    assert result.returncode == 0
    assert f"modelbridge {__version__}" in result.stdout


def test_module_status_is_runnable() -> None:
    result = run_module("status")
    assert result.returncode == 0
    assert "ModelBridge" in result.stdout
