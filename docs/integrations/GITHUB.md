# GitHub REST Connector

Application-specific connector for the GitHub REST API (v3). Implemented as the first production-ready connector using the ModelBridge connector framework.

## Registration

Source: `src/modelbridge/integrations/github.py`
Registered in `src/modelbridge/integrations/__init__.py` via `register_integration()`.

Descriptor ID: `github-rest`
Connector type: `rest`
Authentication: `credential_ref` (requires `github-token` reference)
Base URL: `https://api.github.com`

## Authentication

Uses `AuthScheme.CREDENTIAL_REF` — the GitHub Personal Access Token is never stored in the connector. It is resolved lazily at call time via `CredentialManager.get_credential("github-token")`.

**Token scopes required:**
| Operation | Required scope |
|-----------|----------------|
| Read (list repos, get repo, list issues, list PRs) | `repo` (public) or `public_repo` |
| Write (create issue, create PR) | `repo` |

The token is cached in-memory only and cleared on `shutdown()`.

## Capabilities

| Capability ID | Interface | HTTP Method | Endpoint | Permission |
|---------------|-----------|-------------|----------|------------|
| `github.repos.list` | `github.repos.list` | GET | `/user/repos` | `github:read` |
| `github.repos.get` | `github.repos.get` | GET | `/repos/{owner}/{repo}` | `github:read` |
| `github.issues.list` | `github.issues.list` | GET | `/repos/{owner}/{repo}/issues` | `github:read` |
| `github.pulls.list` | `github.pulls.list` | GET | `/repos/{owner}/{repo}/pulls` | `github:read` |
| `github.issues.create` | `github.issues.create` | POST | `/repos/{owner}/{repo}/issues` | `github:write` |
| `github.pulls.create` | `github.pulls.create` | POST | `/repos/{owner}/{repo}/pulls` | `github:write` |

## Configuration

No connector-level configuration. Authentication is entirely via the `github-token` credential reference.

### Credential Setup

**Option 1: Environment variable (development)**
```bash
export GITHUB_TOKEN=ghp_xxxxxxxxxxxx
```

**Option 2: Credential manager (production)**
```python
from modelbridge.security.credentials import CredentialManager
from modelbridge.security.audit import AuditLog
from modelbridge.security.securecore import get_securecore

audit_log = AuditLog("my-app")
manager = CredentialManager(
    store=get_securecore(),
    audit_log=audit_log,
    production_mode=True,
)
manager.store_credential("ghp_xxxxxxxxxxxx", "github-token", purpose="GitHub API access")
```

## Usage

```python
from modelbridge.integrations import connector_for

# Create connector (token resolved from credential manager or env)
github = connector_for("github", credential_ref="github-token")

# Health check
health = github.health_check()
print(f"Reachable: {health.reachable}, Message: {health.message}")

# List repositories
result = github.invoke("github.repos.list", {})
if result.ok:
    for repo in result.result:
        print(f"- {repo['full_name']}")

# Get single repository
result = github.invoke("github.repos.get", {"owner": "octocat", "repo": "Hello-World"})
if result.ok:
    repo = result.result
    print(f"{repo['full_name']}: {repo['description']}")

# List issues
result = github.invoke("github.issues.list", {"owner": "octocat", "repo": "Hello-World"})
if result.ok:
    for issue in result.result:
        print(f"#{issue['number']}: {issue['title']}")

# Create issue (requires github:write permission)
result = github.invoke("github.issues.create", {
    "owner": "myorg",
    "repo": "myrepo",
    "title": "Bug report",
    "body": "Steps to reproduce...",
})
if result.ok:
    print(f"Created issue #{result.result['number']}")

# Shutdown clears cached token
github.shutdown()
```

## Health Check

`health_check()` calls `GET /rate_limit` and returns:

| Status | Meaning |
|--------|---------|
| `reachable=True` | Rate limit endpoint responded successfully |
| `reachable=False, message="no token available"` | No credential resolved |
| `reachable=False, message="..."` | Network error, 401, 403, or unexpected response |

Messages are redacted before leaving the connector (token patterns stripped).

## Error Handling

| Scenario | Result |
|----------|--------|
| Invalid/missing token (401) | `ok=False, error="authentication failed"` |
| Insufficient scope (403) | `ok=False, error="forbidden: insufficient scope"` |
| Repository not found (404) | `ok=False, error="not found: ..."` |
| Rate limited (403 + rate limit headers) | `ok=False, error="rate limited"` |
| Network failure | `ok=False, error="network error: ..."` (wraps `ConnectorUnreachableError`) |
| Unknown capability | `ok=False, error="Unknown capability: ..."` |

## Permissions

Declared in `integrations/__init__.py`:

- `github:read` — Grants access to list/get repositories, issues, PRs
- `github:write` — Grants access to create issues and PRs

API layer enforces these; connector validates required parameters per capability.

## Tests

| Test file | Type | Coverage |
|-----------|------|----------|
| `tests/test_github_connector.py` | Unit (mocked) | 30 tests — auth, capabilities, errors, permissions, redaction |
| `tests/integration/test_github_live.py` | Live (real API) | 6 tests — health, list/get repos, issues, PRs, shutdown |

Run unit tests:
```bash
uv run pytest tests/test_github_connector.py -v
```

Run live tests (requires `GITHUB_TOKEN` env var or stored credential):
```bash
uv run pytest tests/integration/test_github_live.py -v
```

## Security Notes

- Token never logged (redacted via `contains_likely_secret` patterns: `ghp_`, `github_pat_`, `gho_`, `ghu_`, `ghs_`, `ghr_`)
- Token not stored in audit records — only reference ID
- Token cached in-memory only, cleared on `shutdown()`
- No bypass of ModelBridge security boundaries
- Server-side permission enforcement via integration registry

## Limitations

- No pagination support (returns first page only)
- No webhook/event subscription support
- No GraphQL API support (REST only)
- No retry logic with exponential backoff for transient errors
- No ETag/If-None-Match conditional requests
- Write operations require `repo` scope on GitHub token (not validated client-side)

## Future Enhancements

- [ ] Pagination via `Link` headers
- [ ] Retry with exponential backoff (respect `Retry-After`)
- [ ] GraphQL connector variant
- [ ] Webhook receiver capability
- [ ] Fine-grained token scope validation
- [ ] Repository dispatch / Actions triggers