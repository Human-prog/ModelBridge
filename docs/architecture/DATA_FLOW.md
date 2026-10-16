# Data Flow

This document traces what data moves where, and where trust boundaries sit.

## 1. Provider discovery (read-only)

```
CLI -> ProviderRegistry -> ProviderAdapter
                              |                |
                    GET / (health)   GET /api/tags (list), POST /api/show (detail)
                              |                |
                          Ollama server (local, untrusted input)
                                       |
                          Strict parsing -> contract models
                                       |
                        CLI table (no persistence, no secrets)
```

Trust boundary: the provider response is untrusted data. It is parsed into
strict contract models, bounds-checked, and never executed. Model identifiers
are opaque strings used verbatim in later requests only.

OpenAI-compatible adapters (Phase 5) follow the same pattern with a single
endpoint:

```
CLI -> ProviderRegistry -> OpenAICompatibleProviderAdapter
                              |
                    GET {base_url}/models    (health probe + listing + detail)
                              |
                    loopback endpoints: no credentials, no Authorization header
                    non-loopback endpoints: refused without an in-memory
                    api_key; descriptor sets credential_required so the
                    compatibility engine blocks profiles without a
                    credential_ref (decision 0006 - nothing stored, ever)
```

## 2. Compatibility evaluation (no I/O)

```
ProviderDescriptor + ModelDescriptor + PlatformDescriptor
                 + ConnectionProfile + ProviderHealth
                       |
              core.compatibility.evaluate_compatibility()
                       |
              CompatibilityAssessment (findings + status)
```

Pure function: no filesystem, no network, no secrets. The assessment is
serializable and shows up in CLI output and audit records.

## 3. Configuration transaction and restore (Phases 2-3)

```
profile -----> PlatformAdapter.plan_configuration() --> ConfigurationPlan
                (reads config, builds in-memory change)   |
                                                          v
                                       Preview shown to user (redacted)
                                                          |
                                             explicit approval
                                                          v
                                       Backup (copy + SHA-256)
                                                          |
                                       Atomic write (temp + os.replace)
                                                          |
                                       Validate + verify (depth recorded)
                                                          |
                    +-------------------------------------+------------------+
                    |                                                        |
                 success                                                  failure
                    |                                                        |
          Audit event (redacted JSONL)                          Rollback from backup
                                                                         |
                                                          Verify rollback + audit event
```

Trust boundaries:

- The platform configuration file is untrusted input: parsed as strict data,
  paths validated, no code paths derived from its content.
- The preview is generated from the plan in memory; it never re-reads or
  re-parses untrusted data after approval (no TOCTOU through content swap; the
  hash check covers file replacement).
- The audit log receives identifiers and categories only - never credential
  material, prompts or response bodies.

Restoring a recorded backup (`modelbridge rollback`, Phase 3) is the same
transaction with the backup as the change source:

```
recorded backup (audit event: path + SHA-256 + size)
        |
        v
verify backup SHA-256  -- mismatch --> abort, nothing written
        |
        v
snapshot current file into a fresh safety backup (recovery point)
        |
        v
adapter restore (atomic write) -> engine re-reads and compares SHA-256
        |
   failure -> roll back to the snapshotted pre-restore state
        |
        v
audit event (configuration_rollback; backup = the safety backup)
```

## 4. Profiles (Phase 3)

```
CLI profile commands --> ProfileStore (core/profiles.py)
                              |            |
                     profiles.json     ProfileStoreDocument
                     (atomic write)    (strict parse; corruption reported,
                                        never treated as empty)
                              |
                     ConnectionProfile (endpoint, ids, credential_ref)
                              |
                     engine.switch(profile=...) -> plan against the live
                     platform configuration (stored data is declarative,
                     never executed; names are never used to build paths)
                              |
                     audit event carries the profile id (CLI resolves the
                     display name from the store; unknown ids are labeled)
```

Trust boundaries: `profiles.json` is user-editable input, parsed strictly;
duplicate names and malformed documents are rejected with the file location
instead of guessing. Profiles carry no credential values, only
`credential_ref` references, and the redaction layer still guards every
log/error/serialization path.

## 5. Model discovery registry (Phase 4)

```
CLI models refresh --> ModelRegistry.refresh(adapters)
                            |            |
                 ProviderAdapter       models.json (atomic write)
                 health_check -> /     (one versioned document)
                 list_models  -> provider listing (/api/tags, /v1/models, ...)
                            |
                 merge by (provider_id, model_id):
                 add / update (fingerprint changed) / confirm (last seen)
                            |
                 unreachable provider or vanished model:
                 mark stale with the reason - never delete
                            |
                 CLI models stored / models show
                 (tri-state capabilities, staleness, provenance)
```

Trust boundaries: provider listings are untrusted data parsed into strict
contract models before they reach the registry; model identifiers are stored
verbatim and are never used to build paths or commands. The registry file
itself is user-editable input on the next read - a corrupt file is reported
with the documented rebuild path instead of being trusted or silently reset.
A refresh never deletes entries and never invents capability states: what the
provider does not report stays `unknown`.

## 6. Credentials (Phase 8 target state)

```
ConnectionProfile.credential_ref  (opaque id, safe to serialize/commit)
            |
            v
SecureCore.resolve(ref)   ->  OS vault (DPAPI / Keychain / Secret Service)
            |
            v
Adapter request construction (in memory)
            |
            v
Redaction layer guards every log/exception/serialization path
```

Credentials exist in process memory only for the duration of one approved
request. They are never written to profiles, backups, previews, audit records
or command output. Phases 1-2 ship the redaction layer, the redacted audit log
and the reference-only profile schema; no credential values exist anywhere yet.

## 7. What is persisted, and where

| Data | Location | Contents |
| --- | --- | --- |
| Profiles (Phase 3) | `<config_dir>/profiles.json` | One versioned document; no secret values, credential references only |
| Model registry (Phase 4) | `<config_dir>/models.json` | One versioned document; discovered facts, provenance, fingerprint, first/last seen, staleness |
| Backups (Phases 2-3) | `<data_dir>/backups/` | Verbatim copies of platform config files + fingerprint metadata (SHA-256, size, timestamp) |
| Audit log (Phases 2-3) | `<data_dir>/audit/operations.jsonl` | Redacted operation records; since Phase 3 also the backup SHA-256/size used to verify a restore |
| Credentials (Phase 8) | OS-native vault | Values, never files managed by ModelBridge |

Directories are resolved via `config/paths.py` and are only created when an
approved operation needs them.

## 8. Network exposure

- Outbound only: provider HTTP APIs via explicit, timeout-bounded clients.
- No listening sockets in the CLI. The unified local API (Phase 9) binds
  loopback by default and requires documented authentication, authorization,
  validation and explicit opt-in before any non-loopback binding.
