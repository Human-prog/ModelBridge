# 02 — Security Review

ModelBridge v1.0.0 Pre-Launch Readiness Audit
Role: application security reviewer
Status: verified findings unless marked assumption

## Summary

Security posture is strong for a local-first tool: loopback-only by default, bearer auth for remote, credential vault stores references only, content-free audit log, content-free debug tracer, CI secret scanning configured. No hardcoded secrets. Primary gaps: no SECURITY issue template, in-memory state means audit records don't survive restart, and the running production instance (PID 19240) was not started via the normal CLI (no server.pid).

## Verified strengths

- Loopback-only default (127.0.0.1); non-loopback requires --allow-remote / MODELBRIDGE_ALLOW_REMOTE=1 (source-verified)
- Bearer token authentication for remote connections (source-verified)
- EncryptedCredentialStore (AES-256-GCM + AAD) — credentials stored as references, never raw values (source-verified; 12 unit tests)
- Audit log is content-free (no secret values) (source-verified)
- Debug tracer disabled by default, content-free JSON Lines to stderr (source-verified)
- No hardcoded API keys, tokens, or passwords in source (secret scans verified)
- CI security workflow: pip-audit, gitleaks, bandit on push/PR (workflow verified)
- .gitleaksignore documents 5 pre-existing placeholder findings + 1 historical rotated key (commit feba97d, rotated with provider)
- Bug report template includes credential safety warning ("check for credentials before pasting")
- SECURITY.md, THREAT_MODEL.md, CONFIGURATION_CHANGE_POLICY.md all present
- No public exposure; router port forwarding not used; ports 8765/8766 serve loopback only

## Findings

### Missing SECURITY issue template (Low)
SECURITY.md exists but there is no dedicated security advisory issue template in .github/ISSUE_TEMPLATE/. External researchers have no guided path to report vulnerabilities privately.

### In-memory state / no persistence across restarts (Medium)
All registries (_agents, _workflows, _integrations, context packages) are in-memory dicts/lists. On restart, state is reset. Persistence/ directory exists for profile/migration records but no database layer. Audit records and profile state may be lost on restart — a design-partner risk.

### Running instance not from normal CLI (Low)
Ports 8765/8766 occupied by PID 19240 (uv Python 3.14). No server.pid exists; normal `modelbridge serve` always writes config_dir/server.pid. The running instance was started by an undetermined mechanism. Not a code flaw, but an operational observation for the audit.

### .gitleaksignore historical finding (Informational)
Commit feba97d contained a real key that was rotated with the provider; placeholder remains in docs. Documented and allowlisted. No current exposure.

## Severity summary

| Severity | Count | Items |
|----------|-------|-------|
| Medium | 1 | In-memory state, no persistence across restarts |
| Low | 2 | Missing SECURITY issue template; Running instance not from normal CLI |
| Informational | 1 | .gitleaksignore historical finding |

Verified good: loopback-only, bearer auth, credential vault, content-free logs, CI scanning, no secrets.
