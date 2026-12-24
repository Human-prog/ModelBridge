"""Provider Configuration CRUD (M4.4).

Manages persistent provider configurations including endpoint settings,
credential references, enabled state, and model registration preferences.
"""

from __future__ import annotations

import builtins
import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any
from uuid import uuid4

from modelbridge.contracts.provider_v1 import EndpointConfig, ProviderType
from modelbridge.core.errors import ModelBridgeError

logger = logging.getLogger(__name__)


class ProviderConfigurationError(ModelBridgeError):
    """Base class for provider configuration errors."""


class ProviderConfigNotFoundError(ProviderConfigurationError):
    """Provider configuration not found."""


class ProviderConfigValidationError(ProviderConfigurationError):
    """Provider configuration validation failed."""


class DuplicateProviderConfigError(ProviderConfigurationError):
    """Provider configuration with same ID already exists."""


class ProviderConfigStatus(Enum):
    """Provider configuration status."""

    ENABLED = "enabled"
    DISABLED = "disabled"
    PENDING = "pending"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class ProviderConfiguration:
    """Persisted provider configuration.

    This is the source of truth for provider connectivity settings,
    separate from the runtime adapter which is created from this config.
    """

    config_id: str
    provider_type: ProviderType
    display_name: str
    endpoint: EndpointConfig
    credential_ref: str | None = None
    status: ProviderConfigStatus = ProviderConfigStatus.ENABLED
    auto_discover_models: bool = True
    model_allowlist: tuple[str, ...] = ()
    model_denylist: tuple[str, ...] = ()
    routing_priority: int = 100
    fallback_for: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_dict(self) -> dict[str, Any]:
        """Serialize to dict for storage."""
        return {
            "config_id": self.config_id,
            "provider_type": self.provider_type.value,
            "display_name": self.display_name,
            "endpoint": self.endpoint.model_dump(),
            "credential_ref": self.credential_ref,
            "status": self.status.value,
            "auto_discover_models": self.auto_discover_models,
            "model_allowlist": list(self.model_allowlist),
            "model_denylist": list(self.model_denylist),
            "routing_priority": self.routing_priority,
            "fallback_for": list(self.fallback_for),
            "metadata": self.metadata,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProviderConfiguration:
        """Deserialize from dict."""
        return cls(
            config_id=data["config_id"],
            provider_type=ProviderType(data["provider_type"]),
            display_name=data["display_name"],
            endpoint=EndpointConfig(**data["endpoint"]),
            credential_ref=data.get("credential_ref"),
            status=ProviderConfigStatus(data.get("status", "enabled")),
            auto_discover_models=data.get("auto_discover_models", True),
            model_allowlist=tuple(data.get("model_allowlist", [])),
            model_denylist=tuple(data.get("model_denylist", [])),
            routing_priority=data.get("routing_priority", 100),
            fallback_for=tuple(data.get("fallback_for", [])),
            metadata=data.get("metadata", {}),
            created_at=datetime.fromisoformat(data["created_at"]),
            updated_at=datetime.fromisoformat(data["updated_at"]),
        )


class ProviderConfigurationManager:
    """Manages persisted provider configurations.

    Stores configurations as JSON files in a configured directory,
    supporting full CRUD operations with validation.
    """

    def __init__(self, config_dir: Path | str) -> None:
        self._config_dir = Path(config_dir)
        self._config_dir.mkdir(parents=True, exist_ok=True)
        self._configs: dict[str, ProviderConfiguration] = {}
        self._load_all()

    def _load_all(self) -> None:
        """Load all configurations from disk."""
        for config_file in self._config_dir.glob("*.json"):
            try:
                with config_file.open("r", encoding="utf-8") as f:
                    data = json.load(f)
                config = ProviderConfiguration.from_dict(data)
                self._configs[config.config_id] = config
            except (json.JSONDecodeError, KeyError, ValueError) as exc:
                # A single corrupted profile must not block loading the rest.
                logger.warning("Skipping unreadable provider config %s: %s", config_file, exc)

    def _save(self, config: ProviderConfiguration) -> None:
        """Save a configuration to disk."""
        config_file = self._config_dir / f"{config.config_id}.json"
        with config_file.open("w", encoding="utf-8") as f:
            json.dump(config.to_dict(), f, indent=2)

    def _delete_file(self, config_id: str) -> None:
        """Delete a configuration file."""
        config_file = self._config_dir / f"{config_id}.json"
        if config_file.exists():
            config_file.unlink()

    # -- CRUD operations -----------------------------------------------------

    def create(
        self,
        provider_type: ProviderType,
        display_name: str,
        endpoint: EndpointConfig,
        credential_ref: str | None = None,
        status: ProviderConfigStatus = ProviderConfigStatus.ENABLED,
        auto_discover_models: bool = True,
        model_allowlist: tuple[str, ...] = (),
        model_denylist: tuple[str, ...] = (),
        routing_priority: int = 100,
        fallback_for: tuple[str, ...] = (),
        metadata: dict[str, Any] | None = None,
        config_id: str | None = None,
    ) -> ProviderConfiguration:
        """Create a new provider configuration."""
        config_id = config_id or f"prov-{uuid4().hex[:12]}"

        if config_id in self._configs:
            raise DuplicateProviderConfigError(f"Configuration {config_id} already exists")

        config = ProviderConfiguration(
            config_id=config_id,
            provider_type=provider_type,
            display_name=display_name,
            endpoint=endpoint,
            credential_ref=credential_ref,
            status=status,
            auto_discover_models=auto_discover_models,
            model_allowlist=model_allowlist,
            model_denylist=model_denylist,
            routing_priority=routing_priority,
            fallback_for=fallback_for,
            metadata=metadata or {},
        )

        self._configs[config_id] = config
        self._save(config)
        return config

    def get(self, config_id: str) -> ProviderConfiguration | None:
        """Get a configuration by ID."""
        return self._configs.get(config_id)

    def get_required(self, config_id: str) -> ProviderConfiguration:
        """Get a configuration by ID, raising if not found."""
        config = self._configs.get(config_id)
        if config is None:
            raise ProviderConfigNotFoundError(f"Provider configuration {config_id!r} not found")
        return config

    def update(self, config_id: str, **updates: Any) -> ProviderConfiguration:
        """Update a provider configuration."""
        config = self.get_required(config_id)

        # Validate allowed updates
        allowed_fields = {
            "display_name",
            "endpoint",
            "credential_ref",
            "status",
            "auto_discover_models",
            "model_allowlist",
            "model_denylist",
            "routing_priority",
            "fallback_for",
            "metadata",
        }
        for key in updates:
            if key not in allowed_fields:
                raise ProviderConfigValidationError(f"Cannot update field: {key}")

        # Create updated config
        data = config.to_dict()
        data.update(updates)
        if "endpoint" in data and not isinstance(data["endpoint"], dict):
            data["endpoint"] = data["endpoint"].model_dump()
        data["updated_at"] = datetime.now(UTC).isoformat()

        updated = ProviderConfiguration.from_dict(data)
        self._configs[config_id] = updated
        self._save(updated)
        return updated

    def delete(self, config_id: str) -> bool:
        """Delete a provider configuration."""
        if config_id not in self._configs:
            raise ProviderConfigNotFoundError(f"Provider configuration {config_id!r} not found")
        del self._configs[config_id]
        self._delete_file(config_id)
        return True

    def list(
        self, status: ProviderConfigStatus | None = None
    ) -> builtins.list[ProviderConfiguration]:
        """List all configurations, optionally filtered by status."""
        configs = list(self._configs.values())
        if status is not None:
            configs = [c for c in configs if c.status == status]
        return sorted(configs, key=lambda c: c.created_at)

    # -- Bulk operations -----------------------------------------------------

    def enable(self, config_id: str) -> ProviderConfiguration:
        """Enable a provider configuration."""
        return self.update(config_id, status=ProviderConfigStatus.ENABLED)

    def disable(self, config_id: str) -> ProviderConfiguration:
        """Disable a provider configuration."""
        return self.update(config_id, status=ProviderConfigStatus.DISABLED)

    def set_credential_ref(self, config_id: str, credential_ref: str) -> ProviderConfiguration:
        """Set the credential reference for a provider."""
        return self.update(config_id, credential_ref=credential_ref)

    def clear_credential_ref(self, config_id: str) -> ProviderConfiguration:
        """Clear the credential reference for a provider."""
        return self.update(config_id, credential_ref=None)

    def get_by_provider_type(
        self, provider_type: ProviderType
    ) -> builtins.list[ProviderConfiguration]:
        """Get all configurations for a specific provider type."""
        return [c for c in self._configs.values() if c.provider_type == provider_type]

    def get_enabled(self) -> builtins.list[ProviderConfiguration]:
        """Get all enabled configurations."""
        return self.list(ProviderConfigStatus.ENABLED)

    def to_dict(self) -> dict[str, Any]:
        """Serialize all configurations."""
        return {cid: cfg.to_dict() for cid, cfg in self._configs.items()}


__all__ = [
    "DuplicateProviderConfigError",
    "ProviderConfigNotFoundError",
    "ProviderConfigStatus",
    "ProviderConfigValidationError",
    "ProviderConfiguration",
    "ProviderConfigurationError",
    "ProviderConfigurationManager",
]
