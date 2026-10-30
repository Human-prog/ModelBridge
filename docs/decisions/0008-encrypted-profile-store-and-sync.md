# ADR-0008: Encrypted profile store and cross-platform sync

- Status: accepted (2026-10-25)
- Context: post-roadmap extensions MB-2 (encrypted profiles) and MB-3
  (cross-platform profile sync)

## Context

ADR-0004 decided that profiles live in one versioned JSON document at
`<config_dir>/profiles.json`, credential-free by contract. That is the right
default for a local-first tool: the file is inspectable, diffable and safe to
back up.

Two requirements arrived after the roadmap closed:

1. **MB-2 - encryption at rest.** Users on shared machines, synced home
   directories or cloud-backed folders may not want provider endpoints,
   model preferences and account identifiers readable by anything that can
   read the config directory. Profile files remain credential-free, but they
   are still user data worth protecting.
2. **MB-3 - moving profiles between machines.** A user with a Windows desktop
   and an Ubuntu server should be able to carry profiles across without
   hand-copying JSON or writing provider settings again.

Both requirements build on MB-1 (`ModelBridgeCrypto`, AES-256-GCM envelopes
from AEGISFORGE-X). The existing rules still hold: no silent data loss, no
plaintext secret material, no dependency beyond an optional `crypto` extra.

## Decision

### MB-2: `EncryptedProfileStore`

`core/encrypted_profiles.py` mirrors the `ProfileStore` surface (`load`,
`save`, `add`, `remove`, `get`, `names`) and adds:

- **One file, optional encryption.** File bytes are either:
  - `b"MBENC1:" + envelope` when a `master_key` was supplied, or
  - the plaintext v1 JSON document when `allow_plaintext=True` and no key
    was supplied.
- **Explicit format detection.** The `MBENC1:` prefix decides how to read a
  file. There is no guessing and no fallback from encrypted to plaintext.
- **AAD binds the purpose.** Envelopes are sealed and opened with
  `aad=b"profile-store"`. A credential envelope (AAD
  `b"modelbridge:credential"`) or a sync envelope cannot be substituted for a
  profile store even with the right key.
- **Strict reads.** A profile store that is encrypted but opened without a
  key raises `ProfileStoreError` ("requires a master key"). A ciphertext that
  fails authentication raises `ProfileStoreError` ("cannot decrypt"). A
  plaintext file opened by a store that expects encryption raises
  `ProfileStoreError` unless `allow_plaintext=True`. Corrupt JSON raises
  `ProfileStoreError` with the path and the first validation problem. None of
  these reset the store to empty.
- **Atomic writes.** Encryption (if any) happens before
  `utils.files.atomic_write_bytes`, so a crash never leaves a half-written or
  half-encrypted file.
- **Migration is explicit.** `migrate_to_encrypted()` reads a plaintext v1
  document, rewrites it as an encrypted envelope, and returns `False` when
  the file is already encrypted. It refuses to run without a master key and
  never partially rewrites: validation happens before the atomic write.
- **Error wrapping is the contract.** The store catches backend exceptions
  (AEGISFORGE-X `InvalidTagError`, `ValueError`, JSON errors) at its boundary
  and re-raises `ProfileStoreError`. Callers get one store-level failure type;
  tests assert on that type rather than on optional-dependency internals.

### MB-3: `ProfileSync`

`core/profile_sync.py` exports and imports profiles as encrypted payloads:

- **Payload shape.** `SyncPayload` is `schema_version` (currently `1`),
  `platform`, `app_version`, `timestamp` (ISO-8601 UTC) and `profiles` (v1
  `ConnectionProfile` objects, serialized with `model_dump(mode="json")`).
  Unknown schema versions are rejected with an error in `SyncResult`; there is
  no silent downgrade.
- **Envelope.** The JSON payload is UTF-8 encoded and sealed with
  `ModelBridgeCrypto.seal_profile`. The AAD is
  `SYNC_AAD_TAG + b":" + platform` (`b"modelbridge-profile-sync-v1"`), which
  separates sync payloads from profile stores and credentials and labels the
  originating platform inside the authenticated data.
- **Import.** `import_profiles(envelope, existing=...)` decrypts, validates the
  schema, and merges by profile name:
  - a name that exists only in the payload is **imported**;
  - a name present on both sides is **updated** when the incoming
    `updated_at` is strictly newer, otherwise **skipped** and reported in
    `conflicts`;
  - payload profiles replace the local entry in `merged_profiles`, so the
    caller can persist the result directly.
- **Conflict policy is last-write-wins on `updated_at`.** Ties keep the local
  profile. Every skip is reported; nothing is dropped silently.
- **Failures are data, not exceptions.** A bad AAD, a malformed payload, an
  unsupported schema or a decryption failure lands in `SyncResult.errors`,
  with `imported == updated == 0`. Only "AEGISFORGE-X is not available" raises;
  that is a programming/configuration error rather than a payload outcome.
- **Inspection without decryption.** `inspect_payload()` exposes the envelope
  header (version, mode, nonce size) for diagnostics without touching the key
  or the plaintext.

### Packaging

AEGISFORGE-X keeps its crypto backends as optional extras upstream
(`argon2-cffi` for the KDF, `cryptography` for AES-GCM). ModelBridge's
`crypto` extra installs those backends:

```toml
crypto = [
    "cryptography>=41",
    "argon2-cffi>=23",
]
```

Cipher is intentionally local-only and is not declared as a package-index
dependency. To enable the integration while developing from sibling checkouts,
install it separately with `pip install -e "../Cipher[aes-gcm,kdf]"`, then
install ModelBridge's `crypto` extra.

Without the extra, `ModelBridgeCrypto.available()` is `False`, the
encryption-dependent tests skip, and the plaintext `ProfileStore` path keeps
working unchanged. CI does not install the extra, so every module that is
imported there must type-check and import cleanly without `aegisforge`.

## Alternatives considered

- **Encrypt the whole config directory.** Rejected: it would drag key
  management into every unrelated file (logs are redacted elsewhere, model
  registry is intentionally inspectable) and would not compose with the
  existing v1 store contract.
- **A new `profile_store_v2` contract module.** Rejected for now: the
  underlying document is still v1 JSON; only the on-disk wrapping changes.
  The `MBENC1:` prefix is an encoding marker, not a schema change, so a v2
  contract would duplicate validation rules for no gain.
- **Plaintext sync file plus a detached signature.** Rejected: profiles
  contain endpoints and account identifiers, and a detached signature would
  still leak them. Encryption and authentication come from the same
  AEGISFORGE-X envelope.
- **Bidirectional merge by field.** Rejected: profiles are small, whole-object
  documents; field-level merging would need per-field timestamps that the v1
  contract does not carry, and would make conflicts harder to explain.
- **Automatic background sync over the network.** Out of scope: MB-3 is a
  transport-agnostic payload format. Moving bytes (USB, scp, cloud folder) is
  the user's choice; ModelBridge does not open a listener or phone home.

## Consequences

- Encrypting profiles is opt-in through the `crypto` extra and a master key;
  the default ADR-0004 plaintext path is unchanged. A user who loses the key
  cannot recover the file - the store reports "cannot decrypt" rather than
  silently starting over.
- The `MBENC1:` prefix is a stable part of the format. Any future encoding
  (for example a new envelope version) must use a different prefix or bump the
  sync schema, never reinterpret existing files.
- Sync AAD includes the sender's platform label. The importer tries the known
  platform labels (`windows`, `macos`, `linux`, `android`, `ios`); a payload
  from an unknown platform must be re-exported or imported by a build that
  knows the label. This is an honest limitation of v1, documented here rather
  than silently widening the AAD.
- `ProfileSync.available` is `False` when the crypto extra is missing; export
  and import raise `RuntimeError` in that state. The CLI wiring and a key
  management UX (deriving the master key from a passphrase with
  `derive_key_from_password`) remain follow-up work; this ADR covers the
  storage and payload layer only.
- Tests: 11 for `EncryptedProfileStore`, 9 for `ProfileSync`, 12 for
  `EncryptedCredentialStore` and 10 for the adapter. They pass with the
  `crypto` extra installed and skip cleanly without it. Verified on
  2026-10-25 with `aegisforge-x 0.1.0.dev0`, `cryptography 50.0.2` and
  `argon2-cffi 25.1.0`.
