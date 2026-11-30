"""Provider adapter protocol.

A provider adapter knows how to talk to one kind of model source (a local
Ollama server, a hosted API, a generic OpenAI-compatible endpoint).  Adapters
are registered in the :class:`modelbridge.core.registry.ProviderRegistry`.

Failure policy
--------------
Expected, well-defined outcomes are returned as contract objects: an
unreachable server yields ``ProviderHealth(status=UNREACHABLE)`` rather than an
exception, and a missing model is reported through
:class:`modelbridge.core.errors.UnknownModelError` because callers must handle
it explicitly.  Genuinely unexpected internal failures raise
:class:`modelbridge.core.errors.ModelBridgeError` subclasses; the orchestrator
normalises them into redacted operation results.

Safety rules for implementations
--------------------------------
* Never download a model implicitly; installing models is always a separate,
  explicitly approved action.
* Never substitute a different model than the one requested.
* Redact ``ProviderHealth.message`` and diagnostics before returning them.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import ClassVar, Protocol, runtime_checkable

from modelbridge.contracts.provider_v1 import (
    ModelDescriptor,
    ProviderDescriptor,
    ProviderHealth,
    ProviderType,
)


@runtime_checkable
class ProviderAdapter(Protocol):
    """Structural interface every provider adapter implements."""

    provider_id: ClassVar[str]
    """Stable identifier, for example ``"ollama"``."""
    display_name: ClassVar[str]
    """Human-readable name for CLI display."""
    provider_type: ClassVar[ProviderType]
    """Coarse classification used by the compatibility engine."""

    def discover(self) -> ProviderDescriptor:
        """Return the adapter's identity card under its current endpoint.

        Discovery is read-only and must not require credentials beyond what the
        caller explicitly provided.
        """
        ...

    def health_check(self) -> ProviderHealth:
        """Probe endpoint reachability and report the outcome as data.

        This method must not raise for ordinary failures (unreachable server,
        timeout); those are health statuses, not exceptions.
        """
        ...

    def list_models(self) -> list[ModelDescriptor]:
        """Return installed/available models exactly as the provider reports them.

        The returned list may be empty.  Capabilities not positively known must
        be reported as ``CapabilityState.UNKNOWN``.
        """
        ...

    def describe_model(self, model_id: str) -> ModelDescriptor:
        """Return one model by its verbatim identifier.

        Raises:
            UnknownModelError: if the provider does not offer ``model_id``.
        """
        ...


@dataclass(frozen=True, slots=True)
class GenerationResult:
    """One completed provider generation result."""

    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
    finish_reason: str = "stop"


@dataclass(frozen=True, slots=True)
class GenerationChunk:
    """One bounded provider generation chunk."""

    content: str
    finish_reason: str | None = None


@runtime_checkable
class GeneratingProviderAdapter(Protocol):
    """Optional provider capability for chat/completions generation."""

    provider_id: ClassVar[str]

    def generate(
        self,
        *,
        model_id: str,
        messages: Sequence[dict[str, str]],
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> GenerationResult:
        """Generate one completion without streaming."""
        ...

    def stream_generate(
        self,
        *,
        model_id: str,
        messages: Sequence[dict[str, str]],
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> Iterator[GenerationChunk]:
        """Yield completion chunks. Implementations must remain bounded."""
        ...
