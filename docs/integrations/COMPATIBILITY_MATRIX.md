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
| openclaw | yes | yes | no (excluded until Phase 8 credential handling) |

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

## Evaluated combinations (2026-10-16, Windows 11) - OpenClaw

Platform: OpenClaw 2026.10.4 (383c124, npm-installed on Windows).
Sources: the automated live suite `tests/integration/test_openclaw_live.py`
(isolated `OPENCLAW_STATE_DIR`/`OPENCLAW_CONFIG_PATH` temporary directories;
`OLLAMA_API_KEY` removed from the child environment on purpose) and one real
`modelbridge switch --platform openclaw --yes` run through the CLI against an
isolated directory. **The user's real `~/.openclaw` configuration was never
modified**: at verification time it did not exist (`platforms inspect
openclaw` reported the resolved path with `Exists: no` and the honest note
that a switch would create it), and every applied switch ran with the
environment variables above pointing at a scratch directory the test owns.

| Provider / model | Real switch / live verification |
| --- | --- |
| Ollama `qwen2.5-coder:7b` | **yes** - applied through OpenClaw's documented `config patch` validated write; `live_connection` verification (`openclaw config validate` accepts the file; `openclaw models list` lists `ollama/qwen2.5-coder:7b`); backup recorded with SHA-256; audit record written. Exercised both by the automated live suite and by a real CLI `switch --yes` run |
| Ollama `phi4-mini:latest`, `phi4:latest`, `gemma4:26b` | not exercised (the provider serves them; only the four installed models exist on the verification machine and one was switched; the assessment inputs are identical per model) |
| OpenAI-compatible adapter (Ollama `/v1` layer) `qwen2.5-coder:7b` | **yes** - `api: "openai-completions"` with the verbatim `/v1` root; `live_connection` verification lists `openai-compatible/qwen2.5-coder:7b`; automated live suite |
| Creating a configuration file that did not exist | **yes** - applied by ModelBridge's atomic writer (OpenClaw's `config patch` cannot create missing files; verified), then validated and live-verified by the real CLI |

OpenClaw-specific notes:

- Keyless operation is a tested property, not an assumption: the live suite
  removes `OLLAMA_API_KEY` from the child environment and the switch still
  verifies - an explicit `models.providers.ollama` entry makes the model
  reference resolvable with no credential.
- Compatibility assessments for this platform carry the three documented
  OpenClaw limitations (comment stripping on write; credentials never
  written; platform-rejected configurations are reported, not overwritten),
  hence `compatible_with_limitations`.
- A configuration OpenClaw itself rejects (schema or model-reference
  errors) cannot be switched through the platform's validated write; the
  platform's message is reported, the file is left unchanged, and
  `user_action_required` is set. Exercised by unit tests against recorded
  platform messages and by a live dry-run probe during development.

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
| Ollama x Cursor | the Cursor adapter arrives in Phase 7 |
| A real end-user `~/.openclaw/openclaw.json` switch | the file did not exist on the verification machine; all applied OpenClaw switches ran against isolated temporary directories (see the OpenClaw section above) - the first switch on a real machine goes through the same code path and will create the file |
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
modelbridge platforms list
modelbridge platforms inspect openclaw
modelbridge compatibility check --provider ollama --model qwen2.5-coder:7b --platform openclaw
modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform openclaw --dry-run
```

An applied OpenClaw switch can be re-run safely against an isolated
environment (nothing under the user's real `~/.openclaw` is touched) by
setting `OPENCLAW_STATE_DIR` and `OPENCLAW_CONFIG_PATH` to a scratch
directory before running `modelbridge switch --platform openclaw --yes`; the
live suite does exactly this, with `OLLAMA_API_KEY` removed from the child
environment to assert keyless operation.
