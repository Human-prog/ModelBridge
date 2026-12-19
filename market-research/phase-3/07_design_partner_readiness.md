# 07 — Design Partner Readiness

ModelBridge v1.0.0 Pre-Launch Readiness Audit
Role: application security reviewer / developer experience specialist
Status: verified findings unless marked assumption

## Summary

A developer could safely and independently test ModelBridge's core local-first switching workflow. Primary risks for design partners: in-memory state resets on restart (context lost), README deployment claims are false (Docker/Windows installer don't exist), and no persistence across restarts. Data privacy and logging are strong (local-first, content-free logs, credential references only).

## Data privacy (Verified good)

- Local-first: no cloud account, API key, or GitHub login required
- Loopback-only by default; remote requires explicit --allow-remote opt-in
- Credentials stored as references in OS-native secure storage (EncryptedCredentialStore)
- Audit log content-free; no secret values in logs or results
- Debug tracer content-free, disabled by default

## Local storage (Verified)

- Config under AppData/Local/modelbridge (Windows)
- Profiles, backups, audit records in data directory (%LOCALAPPDATA%\modelbridge)
- No telemetry or phone-home found

## Data export (Verified)

- `modelbridge models stored` / `models show` — export discovered model knowledge
- Profile list / active profile detection
- Config files are standard JSON (OpenCode rewritten as strict JSON)
- Backup files stored under data directory, SHA-256 verified

## Data deletion (Medium)

- No explicit "delete all data" or "export my data" command found
- Rollback restores backups; backup deletion not documented
- Design partners cannot easily purge their data — gap for privacy compliance

## Permission boundaries (Verified good)

- Loopback-only default; same-host dashboard CORS only
- Bearer auth for remote
- Secret guard prevents storing raw secrets
- "Unknown and unsupported are different answers" — no silent substitution

## Failure recovery (Verified good)

- Transactional switch: preview → approval → backup → minimal edit → verify → rollback on failure
- Rollback verifies SHA-256, takes safety backup, restores, re-validates
- Stale registry entries marked, never deleted

## Logging (Verified good)

- Content-free audit log
- Content-free debug tracer (disabled by default)
- No secret values in logs

## Documentation (Verified good)

- Comprehensive docs/: architecture, data flow, threat model, config change policy, ADRs, integrations, compatibility matrix
- PHASE_STATUS.md authoritative capability state
- CHANGELOG.md release history
- Missing: CONTRIBUTING.md, CODE_OF_CONDUCT.md, troubleshooting section

## Support requirements (Informational)

- No support contract; community/OSS model only
- Issue templates present (bug report with credential safety check)
- No SLA or response-time commitments

## Risks that should block onboarding

1. In-memory state: no persistence across restarts — design partners lose profiles/context on restart (High)
2. README false claims: Docker/Windows installer don't exist — partners may follow nonexistent install paths (Medium)
3. No data deletion command (Medium)
4. Missing CONTRIBUTING.md / CODE_OF_CONDUCT.md (Medium — community health)

## Severity summary

| Severity | Count | Items |
|----------|-------|-------|
| High | 1 | No persistence across restarts (in-memory state) |
| Medium | 3 | No data deletion; False README deployment claims; Missing community docs |
| Low | 0 | — |
| Informational | 1 | Community-only support model; no SLA |

## Verified vs assumption

Verified: privacy, logging, recovery, storage, export behaviors from source and live tests.
Assumption: none for listed behaviors — all traceable to source inspection or live execution.
