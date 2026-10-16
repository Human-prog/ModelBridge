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
