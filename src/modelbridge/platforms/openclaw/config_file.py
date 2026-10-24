"""OpenClaw configuration file resolution and loading.

Verified facts (2026-10-16, OpenClaw 2026.10.4 on Windows) and the CLI's own
resolution behaviour:

* OpenClaw reads an optional JSON5 configuration file.  ``OPENCLAW_CONFIG_PATH``
  overrides its location and ``OPENCLAW_STATE_DIR`` overrides the state
  directory; the defaults are ``~/.openclaw/openclaw.json`` and ``~/.openclaw``.
  Verified: with both variables pointed at an isolated scratch directory,
  ``openclaw config file`` printed exactly the overridden configuration path.
  The CLI's own ``--profile <name>`` flag isolates both under
  ``~/.openclaw-<name>``; that CLI-level feature is intentionally not
  replicated here - ModelBridge resolves the environment-variable mechanics so
  a switch always targets the file the CLI itself reports.
* A missing file is valid (OpenClaw applies documented defaults).  An existing
  but empty file is not: ``openclaw config validate`` reports ``JSON5 parse
  failed: invalid end of input`` (verified, exit code 1), so an empty file is
  reported as unusable instead of being silently replaced.
* Parsing and rendering are shared with the OpenCode adapter
  (:mod:`modelbridge.platforms.config_file`).  OpenClaw itself rewrites the
  file as canonical two-space-indented JSON and strips comments on write
  (verified: the CLI warns ``Config write will strip JSON5 comments from ...``).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from modelbridge.platforms.config_file import (
    ConfigFileError,
    parse_config_text,
    read_config_text,
    render_config,
)

DEFAULT_CONFIG_FILE_NAME = "openclaw.json"
"""Configuration file name inside the state directory."""

DEFAULT_STATE_DIRECTORY_NAME = ".openclaw"
"""State directory name inside the user's home directory."""

CONFIG_PATH_ENV_VAR = "OPENCLAW_CONFIG_PATH"
"""Environment variable that overrides the configuration file path."""

STATE_DIR_ENV_VAR = "OPENCLAW_STATE_DIR"
"""Environment variable that overrides the state directory."""

__all__ = [
    "CONFIG_PATH_ENV_VAR",
    "DEFAULT_CONFIG_FILE_NAME",
    "DEFAULT_STATE_DIRECTORY_NAME",
    "STATE_DIR_ENV_VAR",
    "ConfigFileError",
    "load_config",
    "parse_config_text",
    "render_config",
    "resolve_config_path",
    "resolve_state_dir",
]


def resolve_config_path(
    *,
    override: Path | None = None,
    env: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> Path:
    """Resolve the OpenClaw configuration file path.

    Precedence (matching OpenClaw's own behaviour): explicit *override*,
    ``OPENCLAW_CONFIG_PATH``, then ``~/.openclaw/openclaw.json``.  Paths are
    only resolved, never created.
    """
    source = os.environ if env is None else env
    if override is not None:
        return Path(override)
    env_path = source.get(CONFIG_PATH_ENV_VAR, "").strip()
    if env_path:
        return Path(env_path).expanduser()
    home_dir = Path(home) if home is not None else Path.home()
    return home_dir / DEFAULT_STATE_DIRECTORY_NAME / DEFAULT_CONFIG_FILE_NAME


def resolve_state_dir(
    *,
    override: Path | None = None,
    env: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> Path:
    """Resolve the OpenClaw state directory (caches, agent data, session state).

    Precedence: explicit *override*, ``OPENCLAW_STATE_DIR``, then
    ``~/.openclaw``.  The directory is only resolved, never created.
    """
    source = os.environ if env is None else env
    if override is not None:
        return Path(override)
    env_dir = source.get(STATE_DIR_ENV_VAR, "").strip()
    if env_dir:
        return Path(env_dir).expanduser()
    home_dir = Path(home) if home is not None else Path.home()
    return home_dir / DEFAULT_STATE_DIRECTORY_NAME


def load_config(path: Path) -> dict[str, Any]:
    """Load the OpenClaw configuration at *path*.

    A missing file loads as ``{}`` (OpenClaw uses defaults).  An existing but
    empty or whitespace-only file raises :class:`ConfigFileError`, because
    OpenClaw itself rejects it (verified against OpenClaw 2026.10.4).

    Raises:
        ConfigFileError: for unreadable, empty or invalid files.
    """
    text = read_config_text(path)
    if text is None:
        return {}
    if not text.strip():
        raise ConfigFileError(
            path,
            "the file is empty; OpenClaw requires valid JSON5 there "
            "(its own remedy is 'openclaw doctor --fix')",
        )
    return parse_config_text(text, path=path, description="JSON5")
