"""OpenCode configuration file discovery.

Facts verified 2026-10-15 against a real OpenCode 1.18.33 installation
(Windows) and the installed binary's own resolution logic:

* The global configuration directory is ``OPENCODE_CONFIG_DIR`` when set,
  otherwise ``$XDG_CONFIG_HOME/opencode``, falling back to
  ``~/.config/opencode``.  OpenCode uses ``~/.config`` on Windows too - it does
  *not* use ``%APPDATA%``.
* Within that directory OpenCode reads ``opencode.jsonc``, ``opencode.json``
  and ``config.json`` (first existing wins for edits; all existing files are
  merged with ``opencode.jsonc`` having the highest precedence).  When none
  exists, OpenCode creates ``opencode.jsonc``.  ModelBridge follows exactly the
  same rule so it always edits the file OpenCode would read first.
* Files may be JSON or JSONC (``//`` and ``/* */`` comments, trailing commas).
  Parsing and rendering are shared with the other platform adapters via
  :mod:`modelbridge.platforms.config_file`; ModelBridge always renders strict
  JSON with two-space indentation, so comments and original formatting are not
  preserved by an apply - the configuration plan states this explicitly.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from modelbridge.platforms.config_file import (
    ConfigFileError,
    load_config,
    parse_config_text,
    render_config,
)

CONFIG_FILE_NAMES: tuple[str, ...] = ("opencode.jsonc", "opencode.json", "config.json")
"""Candidate file names in OpenCode's own precedence order."""

DEFAULT_CONFIG_FILE_NAME = "opencode.jsonc"
"""Name OpenCode itself creates when no configuration file exists."""

__all__ = [
    "CONFIG_FILE_NAMES",
    "DEFAULT_CONFIG_FILE_NAME",
    "ConfigFileError",
    "find_config_file",
    "load_config",
    "parse_config_text",
    "render_config",
    "resolve_config_dir",
]


def resolve_config_dir(
    *,
    override: Path | None = None,
    env: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> Path:
    """Resolve the OpenCode configuration directory.

    Precedence (matching OpenCode's own behaviour): explicit *override*,
    ``OPENCODE_CONFIG_DIR``, ``XDG_CONFIG_HOME/opencode``, then
    ``~/.config/opencode``.  Directories are only resolved, never created.
    """
    source = os.environ if env is None else env
    if override is not None:
        return Path(override)
    env_dir = source.get("OPENCODE_CONFIG_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser()
    xdg = source.get("XDG_CONFIG_HOME", "").strip()
    if xdg:
        return Path(xdg).expanduser() / "opencode"
    home_dir = Path(home) if home is not None else Path.home()
    return home_dir / ".config" / "opencode"


def find_config_file(config_dir: Path) -> Path:
    """Return the configuration file OpenCode would edit in *config_dir*.

    The first existing candidate wins; when none exists the path OpenCode
    itself would create (``opencode.jsonc``) is returned.
    """
    for name in CONFIG_FILE_NAMES:
        candidate = config_dir / name
        if candidate.is_file():
            return candidate
    return config_dir / DEFAULT_CONFIG_FILE_NAME
