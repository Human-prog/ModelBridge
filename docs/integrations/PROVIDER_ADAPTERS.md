# Provider adapters

A provider adapter knows how to talk to one kind of model source. It is
registered in the `ProviderRegistry` (`core/registry.py`) and never changes
configuration itself; platform adapters and the transaction engine handle
that. The protocol is defined in `src/modelbridge/providers/base.py`.

## Registered adapters

| Adapter | Provider ID | Type | Since |
| --- | --- | --- | --- |
| Ollama | `ollama` | `local_server` | Phase 2 |

## Ollama

Source: `src/modelbridge/providers/ollama/adapter.py`.
Verified against a live Ollama 0.35.1 (Windows) on 2026-10-15, and against the
Ollama API documentation.

### Endpoints used

| Endpoint | Purpose | Notes |
| --- | --- | --- |
| `GET /` | health check | any 2xx body identifying as Ollama passes; a body that does not is a reachable-with-warning result |
| `GET /api/tags` | model listing | `name`, `size`, `digest`, `modified_at`, `details`, `capabilities` |
| `POST /api/show` (`{"model": "<id>"}`) | single-model detail | HTTP 404 becomes `UnknownModelError`; other malformed responses raise `ProviderResponseError` |

Default endpoint: `http://127.0.0.1:11434` (Ollama's documented default).
No credentials are required or sent. Timeout comes from
`EndpointConfig.timeout_seconds` (default 10 s); responses are size-bounded.

### Health states

`health_check()` never raises; it maps failures onto `HealthStatus` values:

- `reachable` - the server answered and the body identifies as Ollama;
- `timeout` / `unreachable` - connection-level problems;
- `misconfigured` - the endpoint answered with an HTTP error or an
  unusable body (for example, something else is listening on the port).

### Capability mapping

| Ollama capability | Contract capability | Rule |
| --- | --- | --- |
| `tools` | `tool_calling` | `SUPPORTED` when listed |
| `vision` | `vision` | `SUPPORTED` when listed |
| `completion`, `thinking`, `insert`, anything else | - | display attribute only (`attributes["capabilities"]`) |

- capabilities list present, mapped capability absent -> `UNSUPPORTED` (the
  list is treated as complete);
- capabilities list absent entirely -> `UNKNOWN` (absence of a list is never
  evidence of absence of the capability);
- Ollama exposes no structured-output flag, so ModelBridge never claims
  `structured_output` for an Ollama model.

### Model identifiers

Ollama model names (`qwen2.5-coder:7b`) are used verbatim everywhere: display,
plans, and `POST /api/show` request bodies. They are never normalised, never
split, and never used to build file paths or shell commands.

### Failure behaviour

- `list_models()` / `describe_model()` raise typed errors for malformed
  responses (`ProviderResponseError`) and transport failures
  (`ProviderTimeoutError`, `ProviderUnreachableError`).
- `describe_model()` raises `UnknownModelError` when Ollama answers 404.
- `health_check()` messages are redacted before leaving the adapter.

### Tests

- Unit: `tests/unit/test_ollama_adapter.py` (MockTransport with payloads
  mirroring real Ollama responses), `tests/unit/test_provider_http.py` (the
  shared HTTP helper behaviour: timeouts, size bounds, redaction).
- Live: `tests/integration/test_ollama_live.py` (skips with an explicit
  reason when no server is reachable; results recorded in `docs/PHASE_STATUS.md`).

## Adding a provider

1. Create `providers/<name>/adapter.py` implementing the protocol with
   `provider_id`, `display_name` and `provider_type`.
2. Register the instance in `core/registry.py::create_provider_registry()`.
3. Endpoints must be documented from official documentation and verified
   against a real installation - never guessed.
4. Add unit tests (MockTransport) and a live test that skips cleanly.
5. Document the endpoint and capability mapping here.
