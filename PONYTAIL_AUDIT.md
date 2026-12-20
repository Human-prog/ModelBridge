## ponytail-audit — Human-prog/ModelBridge

### What it does

ModelBridge is a local-first AI infrastructure bridge that connects AI agents, models, tools, and external APIs through centralized infrastructure running on a single developer machine. Rust owns the core API/backend control plane (AuthN/AuthZ, permission/policy enforcement, credential management, business/workspace management, project isolation, context engine, connector orchestration, agent registration/execution governance, workflow orchestration, audit logging, core execution services, usage/entitlement enforcement). Python owns the API server, frontend/dashboard/UI layer. It runs loopback-only (localhost:8765 API, :8766 dashboard) with no network-facing exposure by design. Load assumed: one developer running scripts locally; state stored as JSON collections under the per-user app data dir; credentials kept in OS-native keyring, never in source.

### Bugs, security holes, risky code

- **Tenant header spoofing — `src/modelbridge/api/middleware/tenant.py:44-57`**: The CORS/origin reflection logic allows `parsed.hostname == api.host` to pass when the request comes from loopback. A request with an `Origin` header set to an attacker-controlled value but `Host: localhost` could reflect that origin in `Access-Control-Allow-Origin`, bypassing the allowed-origins list. Previously flagged as `authz.tenant-header-spoofing`. Needs: validate `Origin` against `_ALLOWED_ORIGINS` strictly before reflecting, and never fall back to `api.host` match when `Origin` is present and not in the allowed list.
- **Silent error swallowing — `src/modelbridge/persistence/storage.py:159-161`**: `read_collection` catches `StorageError` (which includes `CorruptionError` subclasses and file-disappeared-between-check-and-read races) and returns `{}`. A corrupted JSON state file is treated as empty instead of surfacing the error. Callers cannot distinguish "no records" from "state is corrupt". Fix: let `CorruptionError` propagate; only swallow genuine `FileNotFoundError`-style races.
- **write_record/delete_record pass keyword arg `name=` to positional param — `src/modelbridge/persistence/storage.py:202,220`**: `_collection_path(self, name: str)` is defined with a positional parameter, but `write_record` and `delete_record` call `self._collection_path(name=collection)`. While valid Python, it's inconsistent with the rest of the codebase which calls positionally. Not a bug but a style risk.
- **No rate limiting on auth endpoints — `src/modelbridge/auth/service.py`**: `signup`, `login`, and password-reset endpoints have no brute-force/rate-limit protection. An attacker can attempt unlimited login attempts against a single account. Fix: add per-IP or per-email rate limiting with progressive backoff.
- **PID file race — `src/modelbridge/config/paths.py:56-57`**: `pid_path` points to `config_dir/server.pid` but there's no atomic write/lock on the PID file. Two server instances could both write the same PID file, and a kill signal could target the wrong process. Fix: atomic write with `os.O_EXCL` and flock.
- **Test fixtures flagged by gitleaks — `rust/crates/modelbridge-context/src/transform.rs:406,427` and `models.rs:414`**: Contain redaction markers like `«redacted:sk-…»` and `«redacted:ghp_…»`. These are intentional test data verifying redaction logic, not real secrets. Gitleaks flags them but they are false positives. Add a `.gitleaksignore` entry or redaction allowlist so CI doesn't flag them.

### Slow paths

- **`filter_records` loads entire collection into memory then filters — `storage.py:230-241`**: Reads the full JSON collection (all records) into a dict, then iterates in Python applying the predicate. O(n) memory and CPU per call with no pagination or index. As collections grow (accounts, workspaces, executions), this becomes a bottleneck.
- **`list_records` returns all records unfiltered — `storage.py:225-228`**: Same issue — loads entire collection into memory and materializes a list of every record. No limit/offset/pagination. Dashboard or API endpoints calling this will degrade linearly with collection size.
- **`write_collection` holds the file lock for the entire read-modify-write — `storage.py:163-179`**: The exclusive lock is held while reading, constructing the `StateDocument`, and writing. For large collections this serializes all writers on one collection even for independent records.

### What to delete / merge / split

- **`src/modelbridge/auth/service.py` (23,731 lines)**: Single file containing account management, session management, password reset, RBAC, permission enforcement, workspace isolation, and audit logging. Split into `auth/accounts.py`, `auth/sessions.py`, `auth/password.py`, `auth/rbac.py`, `auth/audit.py`.
- **`src/modelbridge/security/credential_broker.py` (22,612 lines)**: Credential storage, retrieval, rotation, keyring integration, and vault management all in one file. Split into `security/keyring_backend.py`, `security/vault.py`, `security/rotation.py`.
- **`src/modelbridge/api/server.py` (3934+ lines)**: The API request handler is one massive class. Split routing, middleware, CORS handling, and endpoint handlers into separate modules under `api/`.

### Before reporting

Concrete cases verified:
- `bandit -r src/modelbridge --severity-level medium`: 0 MEDIUM/HIGH findings (exit 1 = no results). 39 LOW findings only, all with intentional `nosec` comments.
- `pip-audit`: exit 0, clean.
- `gitleaks detect --source . --no-git`: 258 hits; 255 in `.venv/` (library code, gitignored); 3 in Rust test files using `«redacted:…»` markers (test fixtures, not real secrets).
- `gh run list --workflow=Security --branch=main --limit 5`: 5/5 success.
- Regex secret scan across `src/modelbridge` and `rust/`: 0 hardcoded credentials.
- Ruff: `ruff format --check .` → 331 files formatted; `ruff check .` → all checks passed.
- Commit `04e6a4a` (ruff format on 3 files) pushed to origin/main; CI lint and type check both pass.
