# ADR-0007: OpenClaw configuration surface and apply mechanism

- Status: accepted (2026-10-16)
- Context: Phase 6 (OpenClaw platform adapter)

## Context

Phase 6 adds a platform adapter for OpenClaw. Unlike OpenCode - where
ModelBridge writes the file directly - OpenClaw ships its own documented
configuration write path, `openclaw config patch --stdin` ("Patch config from
a JSON5 object in one validated write. Objects merge recursively,
arrays/scalars replace, and null deletes a path."). Four questions needed
explicit answers, each verified against OpenClaw 2026.10.4 (383c124) on
Windows on 2026-10-16 rather than assumed from documentation:

1. where the configuration lives and how an isolated environment is selected;
2. which fields a switch may touch, and what the values mean;
3. which writer applies the change - the platform's validated write or
   ModelBridge's own atomic replacement - and how the two interoperate;
4. how credentials behave, given that OpenClaw's bundled provider catalog
   demands keys while ModelBridge never writes them.

## Decision

1. **Path resolution follows the platform's own environment mechanics.**
   Explicit adapter override, then `OPENCLAW_CONFIG_PATH`, then
   `~/.openclaw/openclaw.json`; the state directory resolves the same way
   through `OPENCLAW_STATE_DIR` / `~/.openclaw`. Verified: with both variables
   set to a scratch directory, `openclaw config file` printed exactly the
   overridden path. Every child process the adapter spawns receives both
   variables set to the resolved values, so the CLI and the adapter can never
   disagree about which file is current. OpenClaw's CLI-level `--profile`
   flag is intentionally not replicated - the environment variables are the
   mechanism the CLI documents and reports.
2. **Only verified fields are managed.** A switch ensures
   `models.providers.<provider_id>` exists with the profile endpoint's
   `baseUrl` (written verbatim, no path suffixing), the provider's verified
   `api` value, and the model present in the provider's `models` array as
   `{"id", "name"}`; and sets `agents.defaults.model` to
   `"<provider_id>/<model_id>"` in the form the file already uses (a string
   stays a string; an object keeps its other fields and gets `primary`).
   The `api` mapping was verified against the `openclaw config schema` enum:
   `ollama` -> `"ollama"`, `openai-compatible` -> `"openai-completions"`. A
   provider with no verified mapping is refused - ModelBridge does not guess
   `api` values. A provider entry configured for a *different* `api` is never
   rewritten (the plan refuses with the reason).
3. **The platform's validated write is the primary apply mechanism.**
   When the CLI is available and the configuration file exists, the adapter
   computes the desired document, sends only the managed fields as a patch
   object to `openclaw config patch --stdin --dry-run --json` first (verified:
   machine-readable `ok`/`errors`, no writes), and only on success runs the
   real `openclaw config patch --stdin`. OpenClaw then validates the existing
   configuration, merges the patch, validates the *result* including model
   reference resolution, and performs the single write (canonical two-space
   JSON; it warns "Config write will strip JSON5 comments"). This is strictly
   stronger than a blind file write and keeps OpenClaw's own `meta`
   bookkeeping consistent.
   Two verified behaviours shape the fallback path: patch **does not create a
   missing file** (exit 1, no file), and it refuses to replace a `models`
   array with a shorter one (the adapter always sends the full desired array,
   a superset of existing rows; `--replace-path` is never needed and never
   used). When the file does not exist, or the CLI is unavailable,
   ModelBridge writes the same canonical JSON atomically itself and the
   operation result names which writer ran.
4. **Only managed fields travel; unrelated data is preserved by merge.**
   The patch contains `models.providers.<id>.{baseUrl,api,models}` and
   `agents.defaults.model` and nothing else - in particular `apiKey` and all
   other user fields are never echoed back (verified: recursive object merge
   preserves them). Arrays are sent in full because they replace.
5. **Credentials are never written.** Verified keyless behaviour: an explicit
   `models.providers.ollama` entry with `baseUrl`/`api`/`models` makes model
   references resolvable with no credential at all, while a reference without
   an explicit entry falls back to OpenClaw's bundled catalog, whose Ollama
   provider demands `OLLAMA_API_KEY`. Because a switch always creates or
   updates the explicit entry, keyless local switching is the tested default.
   `--allow-exec` (which could execute SecretRef resolution commands) is
   intentionally never passed. Credential handling remains SecureCore
   (Phase 8) work.
6. **Platform-side refusals become honest operation results.**
   A dry-run/apply failure is reported with OpenClaw's own redacted message
   and nothing is written; detectable human-decision textures - "config is
   invalid", "requires authentication", "unknown model" - set
   `user_action_required` so callers know a retry will not help.

## Alternatives considered

- **Always write the file directly (skip the CLI)** - rejected: it would
  bypass OpenClaw's validation of the *resulting* configuration (including
  model-reference resolution) and could plant a file the platform itself
  refuses to boot with; the documented "single validated write" path is the
  safer primary mechanism when available.
- **Always use the CLI (no fallback)** - rejected: patch cannot create a
  missing file, so a first-ever switch on a fresh machine would be
  impossible; the fallback writes the identical canonical document and says
  so in the result.
- **Preserve JSON5 comments by editing text** - rejected: no JSON5-preserving
  round-trip editor exists in the dependency set, and OpenClaw itself strips
  comments on every write (the platform's own writer rewrites the file as
  canonical JSON), so the property cannot be preserved platform-side either.
  Plans disclose the canonicalization.
- **`openclaw config set` key by key** - rejected: multiple separate writes
  with no single-merge semantics; patch is the documented merging write and
  the dry run validates the whole change at once.
- **`--replace-path` to control arrays** - rejected: only needed to shrink an
  array, which a switch never does; sending the full desired array keeps the
  merge a superset by construction.
- **Write an `apiKey` or the bundled `OLLAMA_API_KEY` value** - rejected:
  model credentials are never stored or written by ModelBridge before
  SecureCore; the explicit provider entry makes it unnecessary for local
  endpoints.
- **Treat an empty configuration file as "no configuration"** - rejected:
  verified that OpenClaw rejects an empty file (`JSON5 parse failed`) where a
  missing file is valid; the adapter refuses with the reason and points at
  the platform's remedy (`openclaw doctor --fix`) instead of silently
  replacing content a user may have truncated mid-edit.

## Consequences

- On a machine where OpenClaw is installed but its configuration file does
  not exist yet, the first switch is applied by ModelBridge's atomic writer
  (patch cannot create files); subsequent switches go through the platform's
  validated write. The operation result always names the writer used, and
  live verification (`openclaw config validate`, `openclaw models list`)
  runs against the real CLI either way.
- A configuration OpenClaw itself considers invalid (schema or
  model-reference errors) cannot be switched through the platform: the
  platform's message is reported, the file is left unchanged, and
  `user_action_required` is set for the invalid-config case.
- The adapter's live verification depth stays `LIVE_CONNECTION` (validate +
  model listing); `END_TO_END` remains unverified until later phases.
- Comment stripping is disclosed twice: in every plan preview and in the
  adapter descriptor's limitations.
- The mapping table (`_API_BY_PROVIDER`) is deliberately tiny and grows only
  from verified `openclaw config schema` enum values; a new provider
  integration must extend it in a reviewed change.
