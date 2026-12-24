#!/usr/bin/env python3
r"""
ModelBridge One-Click Setup Script

Combines all setup steps into a single command:
  1. Check Python 3.11+ prerequisite
  2. Create/verify Python virtual environment
  3. Install ModelBridge package in editable mode
  4. Run the full test suite (validation)
  5. Create desktop shortcuts
  6. Set up OpenCode conversation data directory
  7. Verify installation (smoke test)

Usage:
    python setup.py [--skip-tests] [--skip-shortcuts] [--skip-opencode]

Run with:
    .venv\Scripts\python.exe setup.py
"""

from __future__ import annotations

import argparse
import logging
import os
import subprocess
import sys
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s %(message)s",
)
log = logging.getLogger("modelbridge-setup")

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
VENV_PYTHON = VENV / "Scripts" / "python.exe" if os.name == "nt" else VENV / "bin" / "python"
OPENCODE_DATA = Path.home() / ".opencode"


def run(
    cmd: list[str], *, cwd: Path | None = None, check: bool = True
) -> subprocess.CompletedProcess:
    """Run a command and log output."""
    log.info("> %s", " ".join(cmd))
    result = subprocess.run(cmd, cwd=str(cwd or ROOT), capture_output=True, text=True)  # noqa: S603 - trusted list args, no shell
    if result.stdout:
        for line in result.stdout.splitlines():
            log.info("   %s", line)
    if result.stderr:
        for line in result.stderr.splitlines():
            log.warning("   %s", line)
    if check and result.returncode != 0:
        log.error("Command failed (exit %d): %s", result.returncode, " ".join(cmd))
        sys.exit(1)
    return result


def check_python() -> None:
    """Verify Python 3.11+ is available."""
    result = subprocess.run([sys.executable, "--version"], capture_output=True, text=True)  # noqa: S603 - trusted list args, no shell
    version_str = result.stdout.strip() or result.stderr.strip()
    log.info("Python version: %s", version_str)

    major = sys.version_info.major
    minor = sys.version_info.minor
    if major < 3 or (major == 3 and minor < 11):
        log.error("Python 3.11+ required, found %s.%s", major, minor)
        sys.exit(1)
    log.info("Python %d.%d is supported", major, minor)


def create_venv(skip_if_exists: bool = True) -> None:
    """Create the virtual environment if missing."""
    if VENV.exists() and skip_if_exists:
        log.info("Virtual environment already exists at %s", VENV)
        return
    log.info("Creating virtual environment at %s", VENV)
    run([sys.executable, "-m", "venv", str(VENV)])
    log.info("Virtual environment created.")


def install_package(editable: bool = True) -> None:
    """Install ModelBridge into the venv."""
    venv_python = str(VENV_PYTHON)
    args = [venv_python, "-m", "pip", "install"]
    if editable:
        args.append("-e")
    args.append(str(ROOT))
    run(args)
    log.info("ModelBridge installed.")


def run_tests(skip: bool = False) -> None:
    """Run the full test suite."""
    if skip:
        log.info("Skipping test suite (--skip-tests).")
        return
    venv_python = str(VENV_PYTHON)
    run([venv_python, "-m", "pytest", "tests/", "-q"])
    log.info("Test suite passed.")


def create_shortcuts(skip: bool = False) -> None:
    """Create desktop/start-menu shortcuts."""
    if skip:
        log.info("Skipping shortcuts (--skip-shortcuts).")
        return
    shortcuts_bat = ROOT / "installer" / "create_shortcuts.bat"
    shortcuts_ps1 = ROOT / "installer" / "create_shortcuts.ps1"
    if shortcuts_bat.exists():
        run(["cmd", "/c", str(shortcuts_bat)], check=False)
    elif shortcuts_ps1.exists():
        run(["powershell", "-File", str(shortcuts_ps1)], check=False)
    else:
        log.warning("No shortcut script found.")
    log.info("Shortcuts created (or manual step noted).")


def setup_opencode_data(skip: bool = False) -> None:
    """Create OpenCode conversation data directory."""
    if skip:
        log.info("Skipping OpenCode data setup (--skip-opencode).")
        return
    OPENCODE_DATA.mkdir(parents=True, exist_ok=True)
    log.info("OpenCode data directory ready at %s", OPENCODE_DATA)


def smoke_test() -> None:
    """Run a quick smoke test to verify the package imports."""
    venv_python = str(VENV_PYTHON)
    run(
        [
            venv_python,
            "-c",
            "from modelbridge.context import ContextPackage; print('ModelBridge import OK')",
        ]
    )
    log.info("Smoke test passed.")


def main() -> None:
    parser = argparse.ArgumentParser(description="ModelBridge One-Click Setup")
    parser.add_argument("--skip-tests", action="store_true", help="Skip running the test suite")
    parser.add_argument("--skip-shortcuts", action="store_true", help="Skip shortcut creation")
    parser.add_argument("--skip-opencode", action="store_true", help="Skip OpenCode data setup")
    args = parser.parse_args()

    log.info("=" * 60)
    log.info("ModelBridge One-Click Setup")
    log.info("Root directory: %s", ROOT)
    log.info("=" * 60)

    check_python()
    create_venv()
    install_package()
    run_tests(skip=args.skip_tests)
    create_shortcuts(skip=args.skip_shortcuts)
    setup_opencode_data(skip=args.skip_opencode)
    smoke_test()

    log.info("=" * 60)
    log.info("Setup complete!")
    log.info("Run ModelBridge with: .venv\\Scripts\\python -m modelbridge.cli serve")
    log.info("=" * 60)


if __name__ == "__main__":
    main()
