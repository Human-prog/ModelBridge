"""Shared platform configuration file reading, parsing and rendering.

Platform adapters manage JSON or JSON-with-comments configuration documents.
The parsing rules are identical across platforms, so they live here once:

* ``json`` is tried first; ``json5`` (comments, trailing commas, unquoted
  keys) is the fallback.  Anything that parses under neither is reported as a
  :class:`ConfigFileError` carrying the file path and a reason.
* The top-level value must be an object; anything else is refused rather than
  reshaped.
* Rendering is always strict JSON with two-space indentation, UTF-8, and a
  trailing newline.  Comments and original formatting are therefore not
  preserved by a rewrite; platform plans state this explicitly.

Callers decide how a *missing* file is treated (adapters load it as ``{}``)
and whether an *empty* file is acceptable (OpenCode tolerates it; OpenClaw
rejects it and its adapter says so).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import json5

from modelbridge.core.errors import ModelBridgeError


class ConfigFileError(ModelBridgeError):
    """A platform configuration file exists but cannot be used."""

    def __init__(self, path: Path, reason: str) -> None:
        self.path = path
        self.reason = reason
        super().__init__(f"{path}: {reason}")


def read_config_text(path: Path) -> str | None:
    """Read *path* as UTF-8 text; ``None`` when the file does not exist.

    Raises:
        ConfigFileError: for unreadable files and invalid encodings.
    """
    try:
        return path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise ConfigFileError(path, f"cannot be read ({exc})") from exc
    except UnicodeDecodeError as exc:
        raise ConfigFileError(path, "is not valid UTF-8") from exc


def parse_config_text(
    text: str, *, path: Path, description: str = "JSON or JSONC"
) -> dict[str, Any]:
    """Parse configuration text (JSON, falling back to JSON5) into a mapping.

    ``description`` names the accepted format in error messages so each
    platform reports the flavour it actually documents.

    Raises:
        ConfigFileError: when the text is not valid JSON/JSON5 or the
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
            raise ConfigFileError(path, f"not valid {description} ({exc})") from exc
    if not isinstance(data, dict):
        raise ConfigFileError(path, f"top-level value must be an object, got {type(data).__name__}")
    return data


def load_config(path: Path) -> dict[str, Any]:
    """Load the configuration at *path*; a missing (or empty) file loads as ``{}``.

    Raises:
        ConfigFileError: for unreadable or invalid files.
    """
    text = read_config_text(path)
    if text is None:
        return {}
    return parse_config_text(text, path=path)


def render_config(data: dict[str, Any]) -> bytes:
    """Render configuration data as strict JSON: two-space indent, UTF-8, newline."""
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
