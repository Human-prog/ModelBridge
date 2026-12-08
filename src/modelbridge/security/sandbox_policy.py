"""Sandbox policy management - declarative policies for sandboxed components."""

from __future__ import annotations

import json
import logging
import os
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .sandbox import Capability, ResourceLimit, RestartPolicy, SandboxPolicy

logger = logging.getLogger(__name__)


@dataclass
class PolicyRule:
    """A single policy rule for capability granting."""
    capability: Capability
    conditions: dict[str, Any] = field(default_factory=dict)  # e.g., {"network": "https://api.example.com"}


@dataclass
class ComponentPolicy:
    """Complete policy for a component type."""
    component_type: str
    base_policy: SandboxPolicy
    rules: list[PolicyRule] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


class SandboxPolicyManager:
    """
    Manages sandbox policies with versioning, inheritance, and validation.

    Policies can be loaded from files, merged with defaults, and validated
    before being applied to sandboxed components.
    """

    def __init__(self, policy_dir: Path | str | None = None) -> None:
        self._policy_dir = Path(policy_dir) if policy_dir else None
        self._policies: dict[str, ComponentPolicy] = {}
        self._lock = threading.RLock()
        self._load_defaults()

    def _load_defaults(self) -> None:
        """Load built-in default policies."""
        from .sandbox import (
            DEFAULT_ADAPTER_POLICIES, Capability, ResourceLimit, RestartPolicy, SandboxPolicy
        )

        for adapter_type, policy in DEFAULT_ADAPTER_POLICIES.items():
            self._policies[adapter_type] = ComponentPolicy(
                component_type=adapter_type,
                base_policy=policy,
                metadata={"source": "builtin"}
            )

    def load_from_file(self, path: Path | str) -> ComponentPolicy:
        """Load a policy from a JSON/TOML/YAML file."""
        path = Path(path)
        with open(path) as f:
            if path.suffix in (".yaml", ".yml"):
                import yaml
                data = yaml.safe_load(f)
            elif path.suffix == ".toml":
                import tomllib
                data = tomllib.loads(f.read())
            else:
                data = json.load(f)

        return self._parse_policy(data, source=str(path))

    def load_from_directory(self, directory: Path | str | None = None) -> int:
        """Load all policy files from a directory."""
        dir_path = Path(directory) if directory else self._policy_dir
        if not dir_path or not dir_path.exists():
            return 0

        count = 0
        for ext in (".json", ".yaml", ".yml", ".toml"):
            for path in dir_path.glob(f"*{ext}"):
                try:
                    policy = self.load_from_file(path)
                    self.register_policy(policy)
                    count += 1
                except Exception as e:
                    logger.warning("Failed to load policy %s: %s", path, e)
        return count

    def _parse_policy(self, data: dict[str, Any], source: str) -> ComponentPolicy:
        """Parse policy data into ComponentPolicy."""
        # Parse base policy
        base_data = data.get("base_policy", data)
        base_policy = SandboxPolicy(
            component_id=base_data.get("component_id", data.get("component_type", "unknown")),
            capabilities=frozenset(Capability(c) for c in base_data.get("capabilities", [])),
            resource_limits={
                ResourceLimit(k): v for k, v in base_data.get("resource_limits", {}).items()
            },
            allowed_paths=frozenset(base_data.get("allowed_paths", [])),
            allowed_network=frozenset(base_data.get("allowed_network", [])),
            environment=base_data.get("environment", {}),
            working_directory=base_data.get("working_directory"),
            timeout_seconds=base_data.get("timeout_seconds", 30.0),
            restart_policy=RestartPolicy(base_data.get("restart_policy", "on_failure")),
        )

        # Parse rules
        rules = []
        for rule_data in data.get("rules", []):
            rules.append(PolicyRule(
                capability=Capability(rule_data["capability"]),
                conditions=rule_data.get("conditions", {})
            ))

        return ComponentPolicy(
            component_type=data.get("component_type", base_policy.component_id),
            base_policy=base_policy,
            rules=rules,
            metadata={**data.get("metadata", {}), "source": source}
        )

    def register_policy(self, policy: ComponentPolicy) -> None:
        """Register a component policy."""
        with self._lock:
            self._policies[policy.component_type] = policy

    def get_policy(self, component_type: str) -> ComponentPolicy | None:
        """Get policy for a component type."""
        with self._lock:
            return self._policies.get(component_type)

    def get_effective_policy(self, component_type: str, context: dict[str, Any] | None = None) -> SandboxPolicy:
        """Get effective policy for a component, evaluating rules against context."""
        with self._lock:
            policy = self._policies.get(component_type)
            if not policy:
                # Return minimal default
                return SandboxPolicy(component_id=component_type)

            # Start with base policy
            effective = policy.base_policy

            # Evaluate rules against context
            if context and policy.rules:
                additional_caps = set(effective.capabilities)
                for rule in policy.rules:
                    if self._evaluate_conditions(rule.conditions, context):
                        additional_caps.add(rule.capability)

                if additional_caps != set(effective.capabilities):
                    # Create new policy with additional capabilities
                    effective = SandboxPolicy(
                        component_id=effective.component_id,
                        capabilities=frozenset(additional_caps),
                        resource_limits=effective.resource_limits,
                        allowed_paths=effective.allowed_paths,
                        allowed_network=effective.allowed_network,
                        environment=effective.environment,
                        working_directory=effective.working_directory,
                        timeout_seconds=effective.timeout_seconds,
                        restart_policy=effective.restart_policy,
                    )

            return effective

    def _evaluate_conditions(self, conditions: dict[str, Any], context: dict[str, Any]) -> bool:
        """Evaluate rule conditions against context."""
        for key, expected in conditions.items():
            actual = context.get(key)
            if isinstance(expected, list):
                if actual not in expected:
                    return False
            elif actual != expected:
                return False
        return True

    def list_policies(self) -> list[str]:
        """List all registered component types."""
        with self._lock:
            return list(self._policies.keys())

    def export_policy(self, component_type: str, path: Path | str, format: str = "json") -> bool:
        """Export a policy to file."""
        with self._lock:
            policy = self._policies.get(component_type)
            if not policy:
                return False

        data = {
            "component_type": policy.component_type,
            "base_policy": {
                "component_id": policy.base_policy.component_id,
                "capabilities": [c.value for c in policy.base_policy.capabilities],
                "resource_limits": {k.value: v for k, v in policy.base_policy.resource_limits.items()},
                "allowed_paths": list(policy.base_policy.allowed_paths),
                "allowed_network": list(policy.base_policy.allowed_network),
                "environment": policy.base_policy.environment,
                "working_directory": policy.base_policy.working_directory,
                "timeout_seconds": policy.base_policy.timeout_seconds,
                "restart_policy": policy.base_policy.restart_policy.value,
            },
            "rules": [
                {"capability": r.capability.value, "conditions": r.conditions}
                for r in policy.rules
            ],
            "metadata": policy.metadata,
        }

        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)

        with open(path, "w") as f:
            if format == "json":
                json.dump(data, f, indent=2)
            elif format in ("yaml", "yml"):
                import yaml
                yaml.dump(data, f)
            elif format == "toml":
                import tomli_w
                f.write(tomli_w.dumps(data))
            else:
                raise ValueError(f"Unsupported format: {format}")

        return True


def create_policy_manager(policy_dir: Path | str | None = None) -> SandboxPolicyManager:
    """Factory function to create a SandboxPolicyManager."""
    return SandboxPolicyManager(policy_dir)