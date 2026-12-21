# Rust Workspace

The Rust implementation is a standalone Cargo workspace rooted at
[`rust/Cargo.toml`](../../rust/Cargo.toml). The repository root intentionally
has no `Cargo.toml`; run every Rust command from inside `rust/`.

## Workspace

| Setting | Value |
|---|---|
| Workspace name | `modelbridge-workspace` |
| Version | `1.0.0` |
| Edition | `2024` |
| Minimum Rust | `1.99` |
| Resolver | `2` |
| Lockfile | `rust/Cargo.lock` (committed) |
| Members | 12 crates |

The workspace contains the core domain, authentication, persistence, connector,
context, project, tenancy, permissions, credential, database, and infrastructure
layers. The crate map below mirrors the module declarations in each crate's
`src/lib.rs`.

| Crate | Responsibility |
|---|---|
| `modelbridge-auth` | Password hashing, JWT and session tokens, TOTP, principals. |
| `modelbridge-common` | Shared errors, logging, and configuration helpers. |
| `modelbridge-business` | Business/workspace membership, teams, projects, and agent permissions. |
| `modelbridge-context` | Immutable context packages, ingestion, transformation, delivery, access control, and audit. |
| `modelbridge-connectors` | Connector framework, registry, capabilities, and fail-closed integration behavior. |
| `modelbridge-credentials` | Credential management; storage is fail-closed and raw secrets are not persisted. |
| `modelbridge-core` | Compatibility engine, connection profiles, registries, and transaction support. |
| `modelbridge-database` | SQLite persistence layer. |
| `modelbridge-infrastructure-monitor` | Health checks and infrastructure monitoring. |
| `modelbridge-permissions` | Authorization engine. |
| `modelbridge-projects` | Project models and project management. |
| `modelbridge-tenancy` | Tenant middleware and tenant context. |

## Build, test, and format

Run commands from the workspace root:

```bash
cd rust
cargo check --workspace --locked
cargo test --workspace --no-fail-fast
cargo fmt --all --check
```

`cargo check --workspace --locked` builds the full workspace and confirms that
the committed lockfile satisfies the manifests. `cargo test --workspace
--no-fail-fast` runs all crate tests and doctests without stopping at the first
failure.

### Verification result

On 2026-12-21:

- `cargo check --workspace --locked` — success. Two manifest-level warnings
  remain for unused dependencies in `modelbridge-infrastructure-monitor` and
  `modelbridge-projects`; they are warnings, not build failures.
- `cargo test --workspace --no-fail-fast` — success: 170 test cases across 25
  cargo test targets, with no failures.
- `cargo fmt --all --check` — one pre-existing cosmetic diff in
  `modelbridge-context/src/transform.rs:476` (a test assertion that rustfmt
  wants wrapped). It does not affect compilation or test results.

## Operational notes

- The workspace is deliberately independent of the Python application. Python
  and Rust share domain behavior and contracts, but the Rust crates are not
  build dependencies of the Python package.
- Crate versions are resolved through the committed `Cargo.lock`; pass `--locked`
  in CI and development commands so dependency drift is visible.
- New crates should be added to `members` and, when applicable, shared dependencies
  should be declared under `[workspace.dependencies]`.
- Infrastructure monitoring and project manifests currently carry unused
  dependency warnings. They are harmless today but should be cleaned up before
  CI enables warnings as errors.