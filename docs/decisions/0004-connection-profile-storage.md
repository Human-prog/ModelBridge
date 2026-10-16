# ADR-0004: Connection profile storage

- Status: accepted (2026-10-16)
- Context: Phase 3 (connection profiles and switching)

## Context

Phase 3 introduces named connection profiles: users create, seed, list and
switch between them, and the CLI resolves profile names to
`ConnectionProfile` contracts. The store must be:

1. **User-visible and inspectable** - profiles are user data; a hand-edited,
   diffable file is worth more than an opaque blob.
2. **Credential-free by contract** - profiles carry `credential_ref`
   placeholders only; the file must be safe to back up, review and (in the
   future) sync.
3. **Strictly validated** - a corrupted store must be reported with its
   location, never silently treated as empty (an empty store would silently
   "lose" every profile).
4. **Dependency-free** - the project's minimal-dependency rule stands; no new
   runtime dependency is justified for this.

## Decision

Profiles are stored as **one versioned JSON document** at
`<config_dir>/profiles.json` (`AppPaths.profiles_path`), shaped by the
existing `ProfileStoreDocument` contract (`contracts/profile_v1.py`,
`schema_version = 1`). `core/profiles.py` implements the store on top of it:

- `load()` parses strictly through pydantic (`extra="forbid"`); duplicate
  profile names are rejected by a document validator; a malformed document
  raises `ProfileStoreError` naming the file and the first validation problem.
- A genuinely missing file reads as an empty store; a `FileNotFoundError`
  caused by a non-directory parent (Windows reports this the same way) is
  treated as a read failure, not as "no profiles".
- `save()` writes atomically (temp file + `os.replace` in the same directory),
  so a reader never observes a half-written store.
- Profiles are ordered by name (casefold) for stable display; profile ids
  remain the audit reference (`AuditEvent.profile_id`), names are display
  data.
- The `ConnectionProfile` contract already forbids secret-looking
  `credential_ref` values and blank identifiers.

The file is resolved through `config/paths.py` like every other ModelBridge
path, and created only when the user saves a profile.

## Alternatives considered

- **TOML** - friendlier to hand-edit, but adds a parser dependency (tomllib is
  read-only; writing requires tomli-w), and the pydantic contract layer is
  already JSON-native.
- **YAML** - rejected: another dependency plus a large parsing surface for no
  benefit here.
- **Directory of one file per profile** - more merge-friendly in theory, but
  brings multi-file consistency problems (partial writes, duplicate names
  across files) that a single atomically-replaced document avoids.
- **SQLite** - rejected: a database dependency and binary format for a file
  that comfortably fits in one JSON document; the project rule is no database.

## Consequences

- The store is easy to back up, review and diff, and the strict schema means a
  damaged file surfaces as an error with the file path instead of data loss.
- Concurrency is single-writer: two ModelBridge processes writing profiles at
  the same time end with the later write winning (atomic replace, no lock).
  This is documented as a known limitation; profile writes are short,
  interactive commands.
- Breaking changes to the document shape follow the contract conventions: a
  new `*_v2` module plus a decision record, keeping v1 importable.
- The same document repeatedly round-trips through `ProfileStoreDocument`, so
  saved profiles are validated by the same rules regardless of whether they
  came from `profile create`, `profile seed` or a hand edit.
