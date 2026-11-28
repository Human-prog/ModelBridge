# Security Policy and Practices

## Reporting

Report security issues privately - never in a public issue. This repository is
private; report directly to the repository owner, or use GitHub's private
vulnerability reporting (Security tab -> Report a vulnerability) if it is
enabled for the repository. Once a public repository exists, private
advisories are the required channel.

## Credential handling rules (binding on all code)

1. Credential *values* never appear in connection profiles, previews, audit
   records, logs, exceptions, command output, or serialized operation results.
   Profiles carry opaque references (`credential_ref`).
2. `EndpointConfig` rejects URLs containing userinfo; credentials are never
   interpolated into URLs.
3. `security/redaction.py` is the single redaction implementation; components
   redact at the boundary where text is produced. Security tests assert
   serialized payloads match no credential patterns.
4. OS-native secure storage (SecureCore, Phase 8) is the only place credential
   values may persist. If the vault is unavailable, ModelBridge reports the
   problem; it never silently falls back to plaintext storage.
5. If a secret is ever suspected of leaking into a log or a commit, treat it as
   compromised and rotate it; removing the line is not sufficient.

## Cryptography policy

Use established primitives only; no custom ciphers, hashes, or password
schemes. Planned usage and purpose:

| Primitive | Purpose | Phase |
| --- | --- | --- |
| SHA-256 | File/backup fingerprints, artifact checksums | 2 (backups), 20 |
| HMAC-SHA-256 | Message authentication where an integrity check needs a key | 20 |
| AES-256-GCM | Authenticated encryption if secret files ever must exist (e.g. --insecure-file fallback is explicitly *not* built) | 8, if justified |
| Argon2id | Password-derived keys, only if password-based derivation is actually required | 8, if justified |
| Ed25519 | Release artifact signatures | 20 |
| OS vault (DPAPI/Keychain/libsecret) | Credential storage | 8 |

Notes: SHA-256/SHA-512 are hashes, not encryption; signatures prove integrity
and origin, not confidentiality. Hash values are never presented as "protected
secrets".

## Permissions model

Operations are classified `allow` (safe reads), `ask` (anything that modifies
user state), `deny` (prohibited). Configuration changes are always `ask` with
an explicit preview. ModelBridge never elevates privileges; if a step needs
administrator rights, it is reported as a manual step instead.

## Dependencies and supply chain

- Every new dependency must be justified: capability provided, why the standard
  library is insufficient, security/maintenance implications, and how it is
  tested. The dependencies added for the Ollama -> OpenCode slice are recorded
  in ADR-0003: `httpx` (local HTTP with per-phase timeouts and a first-class
  mock transport for tests) and `json5` (JSONC parsing for OpenCode's
  configuration file, pure Python, no transitive dependencies).
- CI runs `pip-audit`. GitHub Actions are pinned to immutable commit SHAs
  (ADR-0002).
- Release artifacts gain checksums, manifests and Ed25519 verification in
  Phase 20; signing keys live outside the repository, and private key material
  is never committed.
- Obfuscation is never called encryption, and is only considered when a
  concrete distribution requirement exists.

## Scope boundaries

ModelBridge does not defeat malware, does not modify OS security settings, does
not install kernel drivers, and does not execute model-generated commands. The
full threat model is in `docs/security/THREAT_MODEL.md`.

## Network exposure

The local API binds to loopback by default. A non-loopback API bind requires
explicit opt-in and a bearer token (`MODELBRIDGE_API_TOKEN` or `--api-token`).
The dashboard page server has no independent authentication and enforces
loopback-only binding; remote dashboard access is unsupported. In Settings >
API access, the dashboard can attach a bearer token to its API requests. That
token is held only in page memory, is not persisted, and does not authenticate
or enable remote access to the dashboard itself. `modelbridge serve
--allow-remote` applies only to the API; remote API access remains protected
by bearer authentication.
