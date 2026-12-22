//! OpenTelemetry instrumentation for context operations.
//!
//! Ported from Python `modelbridge.context.otel`.
//!
//! Optional OpenTelemetry tracing. Gracefully degraded when the
//! `opentelemetry` package is not installed — ModelBridge runs without it.

/// No-op tracer used when OpenTelemetry is unavailable.
pub struct NoOpTracer;

impl NoOpTracer {
    /// Start a new span (no-op).
    pub fn start_span(&self, _name: &str) -> NoOpSpan {
        NoOpSpan
    }
}

/// No-op span used when OpenTelemetry is unavailable.
pub struct NoOpSpan;

impl NoOpSpan {
    /// Enter the span (no-op).
    pub fn enter(&self) -> NoOpSpanGuard {
        NoOpSpanGuard
    }
}

/// No-op span guard used when OpenTelemetry is unavailable.
pub struct NoOpSpanGuard;

impl Drop for NoOpSpanGuard {
    fn drop(&mut self) {}
}

/// Get or initialize the OpenTelemetry tracer.
pub fn tracer() -> Box<dyn Tracer + Send + Sync> {
    Box::new(NoOpTracer)
}

/// Initialize OpenTelemetry tracing if the package is installed.
pub fn init_otel(_service_name: &str, _exporter_endpoint: Option<&str>) {
    // OpenTelemetry initialization would go here when the feature is enabled
}

/// Context manager for tracing a context operation.
pub fn trace_context_operation(operation: &str) -> Box<dyn SpanGuard> {
    let tracer = tracer();
    let span = tracer.start_span(operation);
    span.enter()
}

/// Trait for OpenTelemetry tracers.
pub trait Tracer: Send + Sync {
    fn start_span(&self, name: &str) -> Box<dyn Span>;
}

/// Trait for OpenTelemetry spans.
pub trait Span: Send + Sync {
    fn enter(&self) -> Box<dyn SpanGuard>;
}

/// Trait for OpenTelemetry span guards.
pub trait SpanGuard: Send + Sync {}

impl Tracer for NoOpTracer {
    fn start_span(&self, _name: &str) -> Box<dyn Span> {
        Box::new(NoOpSpan)
    }
}

impl Span for NoOpSpan {
    fn enter(&self) -> Box<dyn SpanGuard> {
        Box::new(NoOpSpanGuard)
    }
}

impl SpanGuard for NoOpSpanGuard {}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tracer_returns_noop_when_otel_disabled() {
        let tracer = tracer();
        let span = tracer.start_span("test_operation");
        let _guard = span.enter();
        // No-op tracer should not panic
    }

    #[test]
    fn trace_context_operation_returns_guard() {
        let _guard = trace_context_operation("test_operation");
        // No-op tracer should not panic
    }
}
