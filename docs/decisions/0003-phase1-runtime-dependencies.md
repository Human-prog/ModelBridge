# ADR-0003: Phase 1 runtime dependencies (httpx, json5)

- Status: accepted (2026-10-15)
- Context: Phase 1 (Ollama -> OpenCode vertical slice)

## Context

Phase 0 shipped a deliberately small runtime dependency set (typer, rich,
pydantic, platformdirs). The Phase 1 vertical slice needs two capabilities
those do not provide:

1. **HTTP access to a local Ollama server** with per-phase timeouts, connection
   reuse within one command, a response-size bound, typed errors for
   timeout/unreachable/malformed responses, and - critically - a way to test
   request/response handling deterministically without sockets.
2. **JSONC parsing** for OpenCode's configuration files: OpenCode reads
   JSON with comments and trailing commas (`opencode.jsonc` is the name it
   creates), and ModelBridge must parse a file as-is before deciding whether
   it can be edited safely.

## Decision

1. Add **httpx** (`httpx>=0.27`) as a runtime dependency:
   - granular timeouts (`httpx.Timeout(connect, read, write, pool)`) map
     directly onto the provider error taxonomy;
   - `httpx.MockTransport` is a first-class test seam: unit tests drive the
     adapter's real request-building code against canned responses with zero
     sockets, while the live integration tests use the same code path against
     a real server;
   - no credentials are ever interpolated into URLs or headers; profiles carry
     `credential_ref` values, and `EndpointConfig` rejects userinfo URLs.
   `urllib.request` was the considered alternative: no per-phase timeouts, no
   connection pooling, no transport-level test seam, and a hand-rolled
   exception adaptation on every call. `requests` was rejected as a heavier
   dependency offering nothing beyond httpx that this project needs.
2. Add **json5** (`json5>=0.9.14`) as a runtime dependency:
   - parses JSONC (comments, trailing commas) in one step; hand-rolled
     comment/trailing-comma stripping is exactly the fragile text surgery the
     project forbids for configuration it must not corrupt;
   - pure Python, no transitive dependencies, no network or IO surface.
   Writes never use json5: rendered configuration is always strict JSON via
   the standard-library `json` module.

## Consequences

- `pip-audit` now covers httpx (with its pure-Python dependency tree: anyio,
  certifi, httpcore, idna) and json5 in CI; neither pulls native extensions.
- json5 is more lenient than JSON (unquoted keys, single quotes, `NaN`, ...).
  For *reading* a user-authored OpenCode file this is acceptable - ModelBridge
  only edits known keys and refuses shapes it does not understand - and
  ModelBridge never *emits* non-standard JSON.
- The OpenCode adapter rewrites the parsed document as strict two-space JSON:
  comments and original formatting are lost. Every plan preview states this
  explicitly, so the user approves it with full information.
- If either dependency ever fails audit or becomes unmaintained, the fallback
  is documented in advance: stdlib `urllib.request` behind the same
  `providers/http.py` seam for HTTP, and a strict JSON-only mode that refuses
  JSONC files for configuration.
