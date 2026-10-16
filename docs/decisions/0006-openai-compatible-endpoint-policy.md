# ADR-0006: OpenAI-compatible endpoint policy (loopback-first, transient keys)

- Status: accepted (2026-10-16)
- Context: Phase 5 (OpenAI-compatible provider adapter)

## Context

Phase 5 adds a generic adapter for local OpenAI-compatible servers (LM Studio,
llama.cpp, vLLM, ...). Unlike Ollama, there is no single default port, the
protocol carries no capability data, and the same adapter class would happily
speak to a remote (hosted) endpoint with the same wire protocol. Three
questions needed an explicit, security-relevant answer:

1. which endpoints may be contacted without credentials, and how non-loopback
   endpoints are gated;
2. how an API key (required by some local servers and all remote ones) can be
   used without introducing storage or leakage before SecureCore (Phase 8)
   exists;
3. what `base_url` means for this provider, and how it maps onto the OpenCode
   platform's `options.baseURL`.

A fourth, verification-relevant fact was discovered during implementation and
is recorded here because it changes verification semantics.

## Decision

1. **Loopback-first.** The endpoint counts as local when its host is
   `localhost` (case-insensitive, trailing dot tolerated), an IP in a loopback
   range (`127.0.0.0/8`, `::1`), or the unspecified address (`0.0.0.0`, `::`,
   which connects to the local machine). Local endpoints work without
   credentials and send no `Authorization` header.
2. **Non-loopback endpoints require a credential.** `discover()` reports
   `credential_required = not loopback`; the compatibility engine then blocks
   any profile without a `credential_ref`
   (`profile.credential_missing`, `MISCONFIGURED`), and the adapter refuses to
   send any request without an `api_key` - no anonymous probe of a remote
   endpoint, ever. Unparseable hosts fail closed (treated as remote).
3. **Keys are transient, never stored.** The adapter accepts an `api_key`
   constructor argument used only to build an `Authorization: Bearer` header
   for its own requests. It is never serialized, never attached to
   descriptors, endpoints or audit records, and the existing redaction layer
   strips bearer tokens from any message. Resolution of `credential_ref`
   values (vault) remains Phase 8 work; until then, only loopback endpoints are
   usable in practice, which is exactly the local-first scope of the phase.
4. **`base_url` is the OpenAI API root** (what an OpenAI client would pass as
   `base_url`), including the `/v1` segment when the server mounts the API
   there. Requests append `/models`; the default is LM Studio's documented
   `http://127.0.0.1:1234/v1` and it is a convenience default, not a claim
   that a server is running. URLs with userinfo are rejected by
   `EndpointConfig` contract validation.
5. **No capability inference.** The models list carries no capability data, so
   all capabilities stay `UNKNOWN`; the adapter documents this as a limitation
   on the descriptor and the engine reports `compatible_with_limitations`.
6. **OpenCode live verification runs `opencode models --standalone`.** Without
   the flag the command talks to any running background service, which may be
   bound to a different or stale configuration; observed 2026-10-16: a custom
   provider entry written to an isolated config directory was invisible to the
   background service, while `--standalone` listed it. On OpenCode versions
   that reject the flag, the adapter falls back to the plain command and
   discloses the fallback in the verification detail.

## Alternatives considered

- **Treat non-loopback endpoints as ordinary endpoints (no credential gate)**
  - rejected: it would silently allow anonymous network traffic to remote
    servers from a local-first tool, violating least surprise and the threat
    model's outbound-traffic expectations.
- **Require credentials for all endpoints, including loopback** - rejected:
  it breaks the local-first promise (a local LM Studio needs no key) and
  provides no security benefit for traffic that never leaves the machine.
- **Store the API key in the profile or a side file now** - rejected: without
  the Phase 8 vault this would create a secret at rest outside the security
  design; `credential_ref` stays opaque until SecureCore resolves it.
- **Probe `GET {base_url}/models/{id}` for `describe_model`** - rejected:
  local servers do not uniformly implement the retrieve route; using the list
  keeps the adapter within verified behavior.
- **Keep plain `opencode models` for live verification** - rejected: it can
  report a stale or unrelated configuration, which would turn verification
  into a false positive (as it silently did for the isolate-config test
  setups before the flag was used).

## Consequences

- `models list` / `models refresh` (and the other endpoint-aware commands)
  accept `--endpoint` for this provider; `models refresh --endpoint` requires
  exactly one `--provider` because one override applies to one endpoint.
- The registry records discovered models per `provider_id`; records discovered
  through an overridden endpoint do not store the endpoint, so a later refresh
  against a different endpoint may mark them stale ("not listed ... during the
  refresh") until a refresh through the reachable endpoint confirms them
  again. This is honest staleness, and endpoint provenance is future work
  (a `*_v2` registry document if it becomes necessary).
- Non-loopback support becomes end-to-end usable when SecureCore (Phase 8)
  resolves `credential_ref`; the adapter already accepts the key value.
- Live verification is stronger than before: `--standalone` reads exactly the
  configuration under test, and the Phase 2 live test now passes for the
  correct reason (previously it could also have passed via auto-detected
  Ollama models).
