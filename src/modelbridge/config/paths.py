"""Application path resolution.

All ModelBridge state lives in per-user application directories resolved through
``platformdirs``.  Explicit environment overrides exist for development, testing,
and portable installs:

* ``MODELBRIDGE_CONFIG_DIR`` -> :attr:`AppPaths.config_dir`
* ``MODELBRIDGE_DATA_DIR``   -> :attr:`AppPaths.data_dir`
* ``MODELBRIDGE_CACHE_DIR``  -> :attr:`AppPaths.cache_dir`

``appauthor=False`` is passed deliberately so the application name is not
duplicated in the path on Windows (``%LOCALAPPDATA%\\modelbridge`` rather than
``%LOCALAPPDATA%\\modelbridge\\modelbridge``).  On Windows and macOS the
platform convention is that configuration and data share one base directory;
ModelBridge keeps its state separated through its own child names
(``profiles.json`` and ``models.json`` in the config directory, ``backups/``
and ``audit/`` in the data directory), so a shared base is not a collision.

Directories are only *resolved* here, never created implicitly.  Components that
need to write state create directories at the moment of an approved operation.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from platformdirs import PlatformDirs

APP_NAME = "modelbridge"


@dataclass(frozen=True, slots=True)
class AppPaths:
    """Resolved application directories (not created automatically)."""

    config_dir: Path
    data_dir: Path
    cache_dir: Path
    web_url: str = "http://localhost:8766"

    @property
    def backup_dir(self) -> Path:
        """Directory where configuration backups are stored (Phase 2)."""
        return self.data_dir / "backups"

    @property
    def audit_log_path(self) -> Path:
        """JSON Lines audit log for redacted operation records (Phase 2)."""
        return self.data_dir / "audit" / "operations.jsonl"

    @property
    def pid_path(self) -> Path:
        """PID file for a running local server instance (halt target for ``kill``)."""
        return self.config_dir / "server.pid"

    @property
    def profiles_path(self) -> Path:
        """Connection profile store (Phase 3)."""
        return self.config_dir / "profiles.json"

    @property
    def models_path(self) -> Path:
        """Model discovery registry (Phase 4)."""
        return self.config_dir / "models.json"

    @property
    def storage_dir(self) -> Path:
        """Directory for JSON-backed durable state records (Milestone 2).

        Persistent application records (projects, agents, workflows,
        executions, checkpoints, audits) live here as separate JSON
        collections, never in temporary directories.
        """
        return self.data_dir / "storage"


def resolve_paths(env: Mapping[str, str] | None = None) -> AppPaths:
    """Resolve application directories, honouring explicit environment overrides."""
    source = os.environ if env is None else env
    dirs = PlatformDirs(APP_NAME, appauthor=False, ensure_exists=False)

    def _pick(variable: str, default: Path) -> Path:
        raw = source.get(variable, "")
        return Path(raw).expanduser() if raw else default

    return AppPaths(
        config_dir=_pick("MODELBRIDGE_CONFIG_DIR", dirs.user_config_path),
        data_dir=_pick("MODELBRIDGE_DATA_DIR", dirs.user_data_path),
        cache_dir=_pick("MODELBRIDGE_CACHE_DIR", dirs.user_cache_path),
    )
