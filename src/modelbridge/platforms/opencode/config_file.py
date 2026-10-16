"""OpenCode configuration file discovery, parsing and rendering.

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
  ModelBridge parses both (``json`` first, ``json5`` as the fallback for
  comments/trailing commas) and always renders strict JSON with two-space
  indentation.  Comments and original formatting are therefore not preserved
  by an apply; the configuration plan states this explicitly in its preview.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import json5

from modelbridge.core.errors import ModelBridgeError

CONFIG_FILE_NAMES: tuple[str, ...] = ("opencode.jsonc", "opencode.json", "config.json")
"""Candidate file names in OpenCode's own precedence order."""

DEFAULT_CONFIG_FILE_NAME = "opencode.jsonc"
"""Name OpenCode itself creates when no configuration file exists."""


class ConfigFileError(ModelBridgeError):
    """An OpenCode configuration file exists but cannot be used."""

    def __init__(self, path: Path, reason: str) -> None:
        self.path = path
        self.reason = reason
        super().__init__(f"{path}: {reason}")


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


def parse_config_text(text: str, *, path: Path) -> dict[str, Any]:
    """Parse OpenCode configuration text (JSON or JSONC) into a mapping.

    Raises:
        ConfigFileError: when the text is not valid JSON/JSONC or the
            top-level value is not an object.
    """
    stripped = text.strip()
    if not stripped:
        return {}
    data: object
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError:
        try:
            data = json5.loads(stripped)
        except Exception as exc:  # json5 raises several exception types
            raise ConfigFileError(path, f"not valid JSON or JSONC ({exc})") from exc
    if not isinstance(data, dict):
        raise ConfigFileError(path, f"top-level value must be an object, got {type(data).__name__}")
    return data


def load_config(path: Path) -> dict[str, Any]:
    """Load the configuration at *path*; a missing file loads as ``{}``.

    Raises:
        ConfigFileError: for unreadable or invalid files.
    """
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise ConfigFileError(path, f"cannot be read ({exc})") from exc
    except UnicodeDecodeError as exc:
        raise ConfigFileError(path, "is not valid UTF-8") from exc
    return parse_config_text(text, path=path)


def render_config(data: dict[str, Any]) -> bytes:
    """Render configuration data as strict JSON: two-space indent, UTF-8, newline."""
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
