"""Generic HTTP agent adapter.

Connects to any agent that exposes a simple HTTP API for health checks,
context reception, and status reporting.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from modelbridge.agents.base import AgentAdapter
from modelbridge.contracts.agent_v1 import (
    AgentCapability,
    AgentDescriptor,
    AgentFramework,
    AgentHealth,
    AgentHealthStatus,
    CapabilityState,
    ContextFormat,
)

logger = logging.getLogger(__name__)

_TIMEOUT = 10.0


class GenericHTTPAgentAdapter(AgentAdapter):
    """Adapter for a generic HTTP-based agent."""

    def __init__(
        self,
        agent_id: str,
        name: str,
        endpoint: str,
        *,
        model: str = "",
        capabilities: list[str] | None = None,
        supported_formats: list[ContextFormat] | None = None,
        produced_formats: list[ContextFormat] | None = None,
    ) -> None:
        self._agent_id = agent_id
        self._name = name
        self._endpoint = endpoint.rstrip("/")
        self._model = model
        self._capabilities = capabilities or []
        self._supported_formats = supported_formats or [ContextFormat.CANONICAL]
        self._produced_formats = produced_formats or [ContextFormat.CANONICAL]

    @property
    def agent_id(self) -> str:
        return self._agent_id

    def describe(self) -> AgentDescriptor:
        return AgentDescriptor(
            agent_id=self._agent_id,
            name=self._name,
            framework=AgentFramework.GENERIC_HTTP,
            endpoint=self._endpoint,
            model=self._model,
            capabilities=[
                AgentCapability(name=c, state=CapabilityState.UNKNOWN) for c in self._capabilities
            ],
            supported_context_formats=self._supported_formats,
            produced_context_formats=self._produced_formats,
        )

    def health_check(self) -> AgentHealth:
        try:
            with httpx.Client(timeout=_TIMEOUT) as client:
                resp = client.get(f"{self._endpoint}/health")
            if resp.status_code == 200:
                return AgentHealth(
                    agent_id=self._agent_id,
                    status=AgentHealthStatus.HEALTHY,
                )
            return AgentHealth(
                agent_id=self._agent_id,
                status=AgentHealthStatus.DEGRADED,
                error=f"HTTP {resp.status_code}",
            )
        except Exception as exc:  # broad: health probe must not crash
            logger.debug("Health check failed for %s: %s", self._agent_id, exc)
            return AgentHealth(
                agent_id=self._agent_id,
                status=AgentHealthStatus.OFFLINE,
                error=str(exc),
            )

    def supported_context_formats(self) -> list[ContextFormat]:
        return list(self._supported_formats)

    def produced_context_formats(self) -> list[ContextFormat]:
        return list(self._produced_formats)

    def receive_context(self, package: Any) -> bool:
        try:
            with httpx.Client(timeout=_TIMEOUT) as client:
                resp = client.post(
                    f"{self._endpoint}/context",
                    json=package if isinstance(package, dict) else {"package": str(package)},
                )
            return resp.status_code in (200, 201, 202)
        except Exception as exc:  # broad: delivery must not crash the service
            logger.debug("Context delivery failed for %s: %s", self._agent_id, exc)
            return False
