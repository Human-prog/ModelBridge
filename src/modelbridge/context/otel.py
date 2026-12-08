"""OpenTelemetry instrumentation for context operations (Phase 1).

Optional OpenTelemetry tracing. Imported lazily and gracefully degraded
when the ``opentelemetry`` package is not installed — ModelBridge runs
without it. No FastAPI, Node, PostgreSQL, Redis, or WebSocket dependencies
(D-3).
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class _NoOpTracer:
    """Tracer that records nothing; used when OpenTelemetry is unavailable."""

    def start_as_current_span(self, name: str, **kwargs: Any) -> _NoOpSpan:
        return _NoOpSpan()

    def start_span(self, name: str, **kwargs: Any) -> _NoOpSpan:
        return _NoOpSpan()


class _NoOpSpan:
    def __enter__(self) -> _NoOpSpan:
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def set_attribute(self, key: str, value: Any) -> None:
        return None

    def set_status(self, status: Any) -> None:
        return None

    def end(self) -> None:
        return None


_otel_trace: Any = None
_OTELTracerProvider: Any = None
_SimpleSpanProcessor: Any = None
_HAS_OTEL = False

try:  # pragma: no cover - optional dependency
    from opentelemetry import trace

    _otel_trace = trace
    from opentelemetry.sdk.trace import TracerProvider

    _OTELTracerProvider = TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor

    _SimpleSpanProcessor = SimpleSpanProcessor

    _HAS_OTEL = True
except ImportError:  # pragma: no cover - optional dependency
    pass


_otel_tracer: _NoOpTracer | Any = _NoOpTracer()


def init_otel(
    service_name: str = "modelbridge-context",
    exporter_endpoint: str | None = None,
) -> None:
    """Initialize OpenTelemetry tracing if the package is installed.

    Safe to call multiple times. When OpenTelemetry is not installed,
    this is a no-op and all spans are no-ops.
    """
    global _otel_tracer
    if not _HAS_OTEL:
        logger.debug("init_otel: OpenTelemetry not installed; no-op")
        return
    if _otel_trace is None or _OTELTracerProvider is None:
        logger.debug("init_otel: OpenTelemetry modules unavailable; no-op")
        return
    logger.debug(
        "init_otel: initializing OpenTelemetry (service_name=%s, exporter_endpoint=%s)",
        service_name,
        exporter_endpoint,
    )
    provider = _OTELTracerProvider()
    if exporter_endpoint is not None:  # pragma: no cover - exporter wiring
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
            OTLPSpanExporter as _OTLPSpanExporter,
        )

        provider.add_span_processor(
            _SimpleSpanProcessor(_OTLPSpanExporter(endpoint=exporter_endpoint))
        )
    _otel_trace.set_tracer_provider(provider)
    _otel_tracer = provider.get_tracer(service_name)


def tracer() -> Any:
    """Return the OpenTelemetry tracer (or a no-op tracer if unavailable)."""
    return _otel_tracer


def trace_context_operation(operation: str) -> Any:
    """Context manager for tracing a context operation.

    Usage::

        with trace_context_operation("context.store"):
            store.package(pkg)

    Returns a no-op span when OpenTelemetry is unavailable.
    """
    logger.debug("trace_context_operation: starting span (operation=%s)", operation)
    return _otel_tracer.start_as_current_span(operation)


__all__ = ["_HAS_OTEL", "init_otel", "trace_context_operation", "tracer"]
