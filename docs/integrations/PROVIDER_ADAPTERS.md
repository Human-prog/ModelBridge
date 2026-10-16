# Provider adapters

A provider adapter knows how to talk to one kind of model source. It is
registered in the `ProviderRegistry` (`core/registry.py`) and never changes
configuration itself; platform adapters and the transaction engine handle
that. The protocol is defined in `src/modelbridge/providers/base.py`.

## Registered adapters

| Adapter | Provider ID | Type | Since |
| --- | --- | --- | --- |
| Ollama | `ollama` | `local_server` | Phase 2 |
| OpenAI-compatible server | `openai-compatible` | `openai_compatible` | Phase 5 |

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

## OpenAI-compatible servers

Source: `src/modelbridge/providers/openai_compatible/adapter.py`.
Verified 2026-10-16 against Ollama's documented OpenAI compatibility layer
(`http://127.0.0.1:11434/v1`, a real local OpenAI-compatible server on this
machine; Ollama 0.35.1) and against real-socket fixture servers in the
integration suite. LM Studio, llama.cpp and vLLM share the same documented
models-list shape; no such server was installed on this machine for testing
(recorded as a limitation in `docs/PHASE_STATUS.md`).

### Endpoints used

| Endpoint | Purpose | Notes |
| --- | --- | --- |
| `GET {base_url}/models` | health probe, model listing, single-model detail | the OpenAI HTTP API's documented models list; `base_url` is the API root exactly as an OpenAI client uses it, including the `/v1` segment when the server mounts the API there |

Default endpoint: `http://127.0.0.1:1234/v1` (LM Studio's documented listen
address; a convenience default, not a claim that a server is running). Override
per profile or with `--endpoint` (llama.cpp commonly `http://127.0.0.1:8080/v1`,
vLLM `http://127.0.0.1:8000/v1`). Timeout comes from
`EndpointConfig.timeout_seconds`; responses are size-bounded.

The single-model retrieve route (`GET {base_url}/models/{id}`) is deliberately
**not** used: local servers do not uniformly implement it. `describe_model()`
reads the list and matches the identifier verbatim.

### Credential policy (loopback-first, decision 0006)

- Loopback endpoints (`localhost`, `127.0.0.0/8`, `::1`, and the unspecified
  address `0.0.0.0`/`::` which connects to the local machine) work without
  credentials; no `Authorization` header is sent.
- Non-loopback endpoints are treated as remote: `discover()` reports
  `credential_required`, so the compatibility engine blocks a profile without a
  `credential_ref` (`profile.credential_missing`), and the adapter refuses to
  send any request without an `api_key` - no anonymous probe of a remote
  endpoint, ever.
- A supplied `api_key` is an in-memory value used only to build an
  `Authorization: Bearer` header. It is never stored, serialized or logged;
  secure credential storage (`credential_ref` resolution) arrives with
  SecureCore (Phase 8).
- URLs containing userinfo (`http://user:pass@host`) are rejected by
  `EndpointConfig` before the adapter is even constructed.

### Health states

`health_check()` never raises; it maps failures onto `HealthStatus` values the
same way the Ollama adapter does:

- `reachable` - the server answered and the body parses as a JSON object with a
  `data` list; a reachable server whose body is not a models list is
  `reachable` with a warning message (the base URL may be wrong);
- `timeout` / `unreachable` - connection-level problems;
- `auth_failed` - HTTP 401/403 (the endpoint requires credentials);
- `misconfigured` - other HTTP error statuses, or a non-loopback endpoint with
  no credential configured (refused without any request).

### Capability mapping

The models list carries no capability data, so **every capability stays
`UNKNOWN`**. ModelBridge never infers support from a model's name or from the
endpoint type; an OpenAI-compatible endpoint is therefore reported as
compatible with limitations, never as verified capability support.
`owned_by` is kept as a display attribute when present.

### Failure behaviour

- `list_models()` raises `ProviderResponseError` for malformed responses
  (missing `data` list, non-object entries, missing/blank/non-string `id`) and
  the typed transport errors (`ProviderTimeoutError`, `ProviderUnreachableError`)
  for connection problems; identifiers are used verbatim.
- `describe_model()` raises `UnknownModelError` for identifiers the server does
  not list.
- A non-loopback endpoint without a credential raises `ProviderError` before
  any request is made.
- `health_check()` messages are redacted before leaving the adapter; the
  `Authorization` value never appears in any diagnostic.

### Tests

- Unit: `tests/unit/test_openai_compatible_adapter.py` (MockTransport: health
  mapping, malformed payloads, verbatim identifiers, unknown capabilities,
  loopback policy, secret handling).
- Live: `tests/integration/test_openai_compatible_live.py` (real-socket fixture
  servers for the happy path, auth, wrong base URL and non-OpenAI bodies; a
  probe for a real local server on the common ports - Ollama's `/v1` layer
  answers on this machine; and a full switch through the real OpenCode binary
  asserting the endpoint is written verbatim).

## Adding a provider

1. Create `providers/<name>/adapter.py` implementing the protocol with
   `provider_id`, `display_name` and `provider_type`.
2. Register the instance in `core/registry.py::create_provider_registry()`.
3. Endpoints must be documented from official documentation and verified
   against a real installation - never guessed.
4. Add unit tests (MockTransport) and a live test that skips cleanly.
5. Document the endpoint and capability mapping here.
