"""Cursor configuration file utilities (Phase 7, unverified)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

_DETAIL_LIMIT = 2048


def load_config(path: Path) -> dict[str, Any]:
    """Load a JSON configuration file; raises on missing or malformed file."""
    if not path.is_file():
        raise FileNotFoundError(f"Cursor configuration file not found: {path}")
    try:
        with open(path, encoding="utf-8") as f:
            return cast(dict[str, Any], json.load(f))
    except (json.JSONDecodeError, OSError) as exc:
        raise ValueError(f"could not parse Cursor configuration: {exc}") from exc


def render_config(document: dict[str, Any]) -> bytes:
    """Render a configuration document as canonical two-space-indented JSON."""
    return json.dumps(document, indent=2, ensure_ascii=False).encode("utf-8")


def find_config_file(config_dir: Path | None = None) -> Path:
    """Look for a Cursor configuration file in the given directory.

    Phase 7: no verified search pattern; this placeholder looks for
    ``cursor_config.json`` and ``cursor.json``.
    """
    directory = config_dir or Path.cwd()
    for name in ("cursor_config.json", "cursor.json", "cursor_config.py"):
        p = directory / name
        if p.is_file():
            return p
    raise FileNotFoundError("no Cursor configuration file found in " + str(directory))
