# Platform adapters

A platform adapter knows how one destination (OpenCode, ...) stores its
provider/model configuration and how to change it safely. Adapters never
orchestrate backups, approvals or rollbacks themselves: the transaction
engine (`core/transactions.py`) runs the sequence
detect -> inspect -> plan -> validate -> preview -> approve -> backup ->
apply -> validate -> verify -> rollback -> audit, and calls the adapter at the
defined points. The protocol is defined in
`src/modelbridge/platforms/base.py`.

## Registered adapters

| Adapter | Platform ID | Configuration mechanism | Since |
| --- | --- | --- | --- |
| OpenCode | `opencode` | JSON file | Phase 2 |
| OpenClaw | `openclaw` | JSON5 file, written through the platform's validated `config patch` | Phase 6 |

## OpenCode

Source: `src/modelbridge/platforms/opencode/adapter.py` and
`config_file.py`. Verified against OpenCode 1.18.33 (npm-installed on
Windows) on 2026-10-15, including the resolution rules below against the
installed binary's own behaviour.

### Configuration file resolution

- **Directory**: `OPENCODE_CONFIG_DIR` -> `$XDG_CONFIG_HOME/opencode` ->
  `~/.config/opencode`. OpenCode uses `~/.config` on Windows too; it does not
  use `%APPDATA%`.
- **File**: first existing of `opencode.jsonc`, `opencode.json`,
  `config.json`. When none exists, ModelBridge targets `opencode.jsonc` - the
  name OpenCode itself creates.
- **`OPENCODE_CONFIG`**: an *additional* file OpenCode merges with the above.
  Its presence is detected and disclosed in plans, but ModelBridge never
  edits it.

### What a switch changes (and nothing else)

1. `provider.<provider_id>`: creates the entry if missing with
   `npm: "@ai-sdk/openai-compatible"` and a display `name`; sets
   `options.baseURL` to the profile endpoint plus `/v1`.
2. `provider.<provider_id>.models`: adds the model key
   (`{"name": "<model_id>"}`) if missing.
3. Top-level `model`: set to `"<provider_id>/<model_id>"`.

Every other key in the file is preserved (the real apply kept the user's
`$schema`). The file is re-read at apply time and merged, so a value added
after planning is not lost - the engine's snapshot-hash check still aborts the
write if the file changed since the approval snapshot.

### Refusals (never edited blindly)

A plan is non-modifying with the reason in its notes when:

- the file is not valid JSON/JSONC, or its top level is not an object;
- `provider`, `provider.<id>.models` or `provider.<id>.options` is not an
  object;
- an existing `provider.<id>` entry uses a different `npm` implementation;
- the rendered document does not round-trip (a safety check that the merge
  produces parseable JSON identical to what was previewed).

Validating or verifying such a plan fails with the refusal reason; nothing is
written.

### Apply semantics

- smallest-possible merge, atomic replacement (temp file + `os.replace` in the
  same directory);
- on failure the file is untouched and the message says so;
- the rendered file is strict JSON, two-space indent, UTF-8, trailing newline:
  comments and original formatting are lost. Every plan preview states this.

### Verification

1. `config.parse` - the resulting file is valid JSON/JSONC;
2. `config.target_state` - provider entry, `options.baseURL`, the model key
   and the top-level `model` match the profile exactly;
3. `platform.live_list` - runs the OpenCode CLI (`<binary> models
   --standalone`, fixed arguments, bounded timeout) with
   `OPENCODE_CONFIG_DIR` forced to the adapter's directory, and checks that
   `"<provider>/<model>"` appears in the listing. `--standalone` starts a
   private server that reads exactly this configuration directory; without it
   the command talks to any running background service, which may be bound to
   a different (or stale) configuration - observed 2026-10-16: a custom
   provider entry written to an isolated config directory was invisible to the
   background service, and the plain command listed only auto-detected/local
   providers. On OpenCode versions that reject the flag, the adapter falls
   back to the plain command and discloses the fallback in the check detail.
   Reaching this check yields `VerificationDepth.LIVE_CONNECTION`.

If the `opencode` binary is unavailable, only the static checks run and the
result is reported at `VerificationDepth.STATIC` with an explicit note - it is
never reported as a live check. A failing static check short-circuits before
the live check runs.

### Inspection

`inspect_configuration()` reports the resolved file path, existence,
readability, writability, last-modified time, notes (including the
`OPENCODE_CONFIG` disclosure), and - since Phase 3 - `active_model_ref`: the
value of the top-level `model` key (the model the configuration selects), or
unknown as `None` with an explicit note when the file is missing, does not
select a model, or cannot be parsed. It never guesses a selection.

### Detection

`detect()` reports `detected` (with the version from `<binary> --version` when
available), `config_missing` (the directory exists but no configuration file
does - run OpenCode once), or `not_installed` (no binary and no directory).
Missing installations are data, never exceptions.

### restore_backup

Verifies the backup's SHA-256 before writing anything back; a corrupted or
missing backup is refused with `user_action_required=true` and no write. The
file is replaced atomically and re-read to confirm the restored bytes match
the recorded SHA-256. Used by the engine's automatic rollback and by the
user-facing `rollback` command (Phase 3). A backup exists only for a file that
existed before the change - see Known limitations for created files.

### Known limitations

- comments and formatting are not preserved by an apply (disclosed in every
  preview);
- a file that a change *created* (for example `opencode.jsonc` did not exist
  before a switch) has no backup artifact, so the user-facing `rollback`
  cannot remove it; automatic in-transaction rollback does remove it;
- `OPENCODE_CONFIG` (extra merged file) is not edited;
- the provider implementation is fixed to `@ai-sdk/openai-compatible`;
- hosted-API providers are excluded until Phase 8 credential handling
  (`accepted_provider_types` = `{local_server, openai_compatible}`);
- capability requirements are not declared by OpenCode itself
  (`required_model_capabilities` is empty; per-profile `--require` flags are
  the caller's tool).


## OpenClaw

Source: `src/modelbridge/platforms/openclaw/adapter.py`, `config_file.py`,
and the shared command runner `src/modelbridge/platforms/command.py`.
Verified against OpenClaw 2026.10.4 (383c124, npm-installed on Windows,
Node 26) on 2026-10-16, including every command and field below against the
real installation; decision 0007 records the apply mechanism.

### Configuration file resolution

- **File**: explicit adapter override -> `OPENCLAW_CONFIG_PATH` ->
  `~/.openclaw/openclaw.json`. **State directory**: override ->
  `OPENCLAW_STATE_DIR` -> `~/.openclaw`. Verified: with both variables set to
  a scratch directory, `openclaw config file` printed exactly that path.
  Every child process the adapter runs receives both variables set to the
  resolved values, so the CLI always reads the file under test.
- A **missing** file is valid (OpenClaw applies documented defaults). An
  **empty** file is not: `openclaw config validate` reports `JSON5 parse
  failed` (verified), so the adapter refuses to treat it as empty
  configuration and points at the platform's remedy (`openclaw doctor
  --fix`).
- Parsing is shared with the OpenCode adapter
  (`platforms/config_file.py`): JSON first, JSON5 fallback (comments,
  trailing commas, unquoted keys).

### What a switch changes (and nothing else)

1. `models.providers.<provider_id>`: created when missing with the profile
   endpoint's `baseUrl` (verbatim), the verified `api` value, and the model
   as `{"id": ..., "name": ...}`.
2. `models.providers.<provider_id>.models`: the target model is appended if
   absent; existing rows are kept verbatim (the array is never shrunk).
3. `agents.defaults.model`: set to `"<provider_id>/<model_id>"` in the form
   the file already uses - a string stays a string; an object keeps its other
   fields and gets `primary`. A configuration with no model field gets
   `{"primary": "<ref>"}` (the form the platform's own examples use).

The verified `api` mapping (against the `openclaw config schema` enum):
`ollama` -> `"ollama"`, `openai-compatible` -> `"openai-completions"`. A
provider with no verified mapping is refused (no guessing), and an existing
entry configured for a different `api` is never rewritten.

### Apply semantics

- **Primary writer (documented validated write)**: the computed patch object
  - only the managed fields, never `apiKey` or other user data - is sent to
  `openclaw config patch --stdin --dry-run --json` first (verified: `ok` /
  machine-readable `errors`, no writes), then to `openclaw config patch
  --stdin`. OpenClaw validates the existing configuration, merges, validates
  the result (including model-reference resolution) and performs one write.
  It rewrites the file as canonical two-space JSON and warns "Config write
  will strip JSON5 comments".
- **Fallback writer**: when the configuration file does not exist (verified:
  patch refuses to create files, exit 1) or the CLI is unavailable,
  ModelBridge writes the same canonical JSON atomically. The operation result
  always names which writer ran.
- Arrays are always sent in full (a superset of existing rows) because patch
  arrays replace; the platform's shrink protection therefore never triggers,
  and `--replace-path` is never used. `--allow-exec` is never passed.
- Platform refusals are reported with OpenClaw's own redacted message;
  nothing is written on failure. Detectable human-decision textures
  ("config is invalid", "requires authentication", "unknown model") set
  `user_action_required`.

### Credentials

Verified keyless behaviour: an explicit `models.providers.ollama` entry with
`baseUrl`/`api`/`models` makes model references resolvable with no credential,
while a reference without an explicit entry falls back to OpenClaw's bundled
catalog, whose Ollama provider demands `OLLAMA_API_KEY`. Because a switch
always creates the explicit entry, local switching needs no key; ModelBridge
never writes credential material into the configuration. The live integration
suite runs with `OLLAMA_API_KEY` removed from the child environment and
passes, so keyless operation is a tested property.

### Verification

1. `config.parse` - the file parses as JSON5 and is non-empty;
2. `config.target_state` - provider entry with the expected `baseUrl`, `api`
   and model row, and `agents.defaults.model` selecting the target;
3. `platform.validate` - runs `<binary> config validate --json` with the
   configuration variables forced, expecting `{"valid": true}` (issues are
   reported verbatim when invalid);
4. `platform.live_list` - runs `<binary> models list --plain` and checks
   that `"<provider>/<model>"` appears. This works without a gateway (it
   warns on stderr that it shows "the local cached model catalog") and
   derives references from the configuration.

Checks 1-3 passing plus check 4 yields `VerificationDepth.LIVE_CONNECTION`.
Without the `openclaw` binary only the static checks run, the result stays
`STATIC` with an explicit "skipped" note, and it is never reported as live.

### Inspection

`inspect_configuration()` reports the resolved path, existence, readability,
writability, last-modified time, notes, and `active_model_ref`: the string
form of `agents.defaults.model` or its `primary` value; `None` with an
explicit note when the file is missing, does not select a default model, or
cannot be parsed.

### Detection

`detect()` reports `detected` (version from `<binary> --version` when
available; a missing configuration file is noted, not an error),
`config_missing` (state directory exists, no configuration file - run
OpenClaw once), or `not_installed`. Detection is configuration-based when the
CLI is absent but a configuration file exists, and says that live
verification will be unavailable.

### restore_backup

Identical discipline to OpenCode: SHA-256 verified before any write,
atomic replacement, re-read to confirm the restored bytes, and
`user_action_required=true` for corrupted/missing backups or write failures.
Used by the engine's automatic rollback and by `rollback`.

### Known limitations

- OpenClaw rewrites the file as canonical JSON and strips JSON5 comments when
  it writes (its own writer does the same); hand-written comments and
  formatting are not preserved - every plan states this;
- a file that a change *created* has no backup artifact (same rule as
  OpenCode; automatic in-transaction rollback removes created files);
- changes go through the platform's validated write when the CLI is
  available, so a configuration OpenClaw itself rejects (schema or
  model-reference errors) is reported and left unchanged instead of being
  overwritten;
- ModelBridge never writes credentials; providers that require
  authentication must be configured manually until SecureCore (Phase 8);
- `accepted_provider_types` = `{local_server, openai_compatible}`; hosted
  APIs and per-agent overrides beyond `agents.defaults.model` are out of
  scope for this phase.
