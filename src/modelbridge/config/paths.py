"""Application path resolution.

All ModelBridge state lives in per-user application directories resolved through
``platformdirs``.  Explicit environment overrides exist for development, testing,
and portable installs:

* ``MODELBRIDGE_CONFIG_DIR`` -> :attr:`AppPaths.config_dir`
* ``MODELBRIDGE_DATA_DIR``   -> :attr:`AppPaths.data_dir`
* ``MODELBRIDGE_CACHE_DIR``  -> :attr:`AppPaths.cache_dir`

Directories are only *resolved* here, never created implicitly.  Components that
need to write state create directories at the moment of an approved operation.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_cache_dir, user_config_dir, user_data_dir

APP_NAME = "modelbridge"


@dataclass(frozen=True, slots=True)
class AppPaths:
    """Resolved application directories (not created automatically)."""

    config_dir: Path
    data_dir: Path
    cache_dir: Path

    @property
    def backup_dir(self) -> Path:
        """Directory where configuration backups are stored (Phase 1)."""
        return self.data_dir / "backups"

    @property
    def audit_log_path(self) -> Path:
        """JSON Lines audit log for redacted operation records (Phase 1)."""
        return self.data_dir / "audit" / "operations.jsonl"


def resolve_paths(env: Mapping[str, str] | None = None) -> AppPaths:
    """Resolve application directories, honouring explicit environment overrides."""
    source = os.environ if env is None else env

    def _pick(variable: str, default: Path) -> Path:
        raw = source.get(variable, "")
        return Path(raw).expanduser() if raw else default

    return AppPaths(
        config_dir=_pick("MODELBRIDGE_CONFIG_DIR", Path(user_config_dir(APP_NAME))),
        data_dir=_pick("MODELBRIDGE_DATA_DIR", Path(user_data_dir(APP_NAME))),
        cache_dir=_pick("MODELBRIDGE_CACHE_DIR", Path(user_cache_dir(APP_NAME))),
    )
