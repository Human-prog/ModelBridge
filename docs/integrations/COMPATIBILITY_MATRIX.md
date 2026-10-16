# Compatibility matrix

This matrix lists combinations **evaluated by ModelBridge** with the
rule-based compatibility engine (`core/compatibility.py`) and, where noted,
exercised in a real run. Statuses have precise meanings and nothing here
claims more than what was recorded; the assessment is based on declared
capabilities, descriptor data and a live health check - not on running
inference.

## Status meanings

| Status | Meaning |
| --- | --- |
| `verified_compatible` | reachable provider + no declared mismatch or unknown at assessment time (not end-to-end proof by itself) |
| `compatible_with_limitations` | usable, with declared limitations carried into the operation |
| `unknown_untested` | something required for the decision is unknown (never assumed in either direction) |
| `unsupported` | a declared capability or provider-type mismatch |
| `misconfigured` | incoherent identity or missing required credential reference |
| `temporarily_unavailable` | provider unreachable at assessment time |

The transaction engine proceeds only for `verified_compatible` and
`compatible_with_limitations`.

## Declared provider-type support

| Platform | `local_server` | `openai_compatible` | `hosted_api` |
| --- | --- | --- | --- |
| opencode | yes | yes | no (excluded until Phase 8 credential handling) |

## Evaluated combinations (2026-10-15, Windows 11)

Provider: Ollama 0.35.1 at `http://127.0.0.1:11434` (`local_server`).
Platform: OpenCode 1.18.33.

| Model | `compatibility check` | Real switch / live verification |
| --- | --- | --- |
| `phi4-mini:latest` | `verified_compatible` | not exercised |
| `phi4:latest` | `verified_compatible` | not exercised |
| `gemma4:26b` | `verified_compatible` | not exercised |
| `qwen2.5-coder:7b` | `verified_compatible` | **yes** - applied, `live_connection` verification (`opencode models` lists `ollama/qwen2.5-coder:7b`), backup recorded |

## Evaluated combinations (2026-10-16, Windows 11)

Provider: OpenAI-compatible adapter at `http://127.0.0.1:11434/v1`
(Ollama's documented OpenAI compatibility layer; `openai_compatible` type).
Platform: OpenCode 1.18.33.

| Model | `compatibility check` | Real switch / live verification |
| --- | --- | --- |
| `qwen2.5-coder:7b` | `compatible_with_limitations` (no capability data is reported by the models list) | **yes** - applied by the automated live suite against an isolated config dir, `live_connection` verification (`opencode models --standalone` lists `openai-compatible/qwen2.5-coder:7b`), backup recorded |
| `phi4-mini:latest`, `phi4:latest`, `gemma4:26b` | `compatible_with_limitations` (same reason) | not exercised |

Notes:

- Requiring a capability that the models list cannot prove (for example
  `--require vision`) yields `unknown_untested` and the engine refuses the
  switch - unknown support is never assumed.
- Real local servers of the LM Studio / llama.cpp / vLLM families were not
  installed on the verification machine; their shared documented models-list
  shape is covered by the real-socket fixture servers in
  `tests/integration/test_openai_compatible_live.py` and recorded as a
  limitation in `docs/PHASE_STATUS.md`.

Notes:

- These four models are exactly the models installed on the verification
  machine; the matrix is extended only from recorded runs, never from
  expectations.
- "not exercised" means no `switch` was run for that model; the assessment is
  health + declared data only.
- The engine refusing a combination is a feature: `--require` capabilities
  that a model does not declare (for example `vision` on a model without the
  capability list) produce `unknown_untested` or `unsupported`, not a silent
  proceed.

## Not evaluated

| Combination | Why |
| --- | --- |
| Ollama x any other platform | no other platform adapter exists yet (OpenClaw: Phase 6, Cursor: Phase 7) |
| OpenAI-compatible adapter x LM Studio / llama.cpp / vLLM / other servers | none installed on the verification machine; the shared models-list protocol is covered by real-socket fixture servers and by Ollama's `/v1` layer |
| Non-loopback OpenAI-compatible endpoints | refused by policy without a credential; `credential_ref` resolution arrives with SecureCore (Phase 8) |
| Hosted APIs | credentials arrive with SecureCore (Phase 8) |
| Ollama models other than the four above | not yet run on the verification machine |

## Re-verifying

```powershell
modelbridge providers inspect ollama
modelbridge models list --provider ollama
modelbridge providers inspect openai-compatible
modelbridge models list --provider openai-compatible --endpoint http://127.0.0.1:11434/v1
modelbridge platforms inspect opencode
modelbridge compatibility check --provider ollama --model qwen2.5-coder:7b --platform opencode
modelbridge compatibility check --provider openai-compatible --model qwen2.5-coder:7b --platform opencode --endpoint http://127.0.0.1:11434/v1
modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform opencode --dry-run
modelbridge switch --provider openai-compatible --model qwen2.5-coder:7b --platform opencode --endpoint http://127.0.0.1:11434/v1 --dry-run
```
