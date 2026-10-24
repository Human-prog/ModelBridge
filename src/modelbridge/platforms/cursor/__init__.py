"""Cursor platform adapter package.

Phase 7: no verified Cursor installation available on this machine.
All capability claims are UNKNOWN; no file modifications are attempted.
"""

from __future__ import annotations

from modelbridge.platforms.cursor.adapter import CursorAdapter
from modelbridge.platforms.cursor.config_file import find_config_file, load_config, render_config

__all__ = ["CursorAdapter", "find_config_file", "load_config", "render_config"]
