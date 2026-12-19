# ModelBridge Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- GitHub connector write capabilities (commit d85ff8f)
  - `github.pulls.list` — List pull requests for a repository
  - `github.issues.create` — Create a new issue
  - `github.pulls.create` — Create a new pull request
  - Added `github:write` permission scope for write operations
  - Updated ConnectorCapability declarations with appropriate READ/WRITE scopes
- Fixed `_auth_headers()` to properly resolve token from credential manager when not explicitly provided
- Added `ConnectorUnreachableError` handling in `invoke()` method for graceful failure
- Extended `_fetch` signature to support POST requests with method/body parameters

### Fixed
- GitHub connector authentication header resolution bug
- Connection failure handling now returns proper `ConnectorCallResult` instead of raising exception

### Testing
- All 30 GitHub connector unit tests pass
- Full test suite: 1340 tests collected, all pass
- Code quality: ruff, mypy (strict), bandit all pass

### Changed
- GitHub connector now follows consistent pattern for all 6 capabilities (3 read, 3 write)

## [1.0.0] - 2024-XX-XX (Initial baseline)

### Security
- Default-deny authorization architecture implemented
- Credential reference-based authentication (no raw secrets)
- Audit logging with secret redaction
- Business/project isolation with default-deny permissions
- Centralized AuthorizationEngine (ALLOW/ASK/DENY, fail closed)

### Architecture
- Connector framework with ConnectorAdapter protocol
- CapabilityExecutionService for end-to-end authorization
- 37 concrete connector implementations
- Multi-business hierarchy (Account → Organization → Business → Project)
- Credential management with OS-native keyring (Windows/macOS/Linux)

### Known Issues (from baseline audit)
- `api/server.py` truncated to 29 lines (broken)
- `aegisforge` dependency used but not declared in pyproject.toml
- `jwcrypto` declared but unused
- Three stub functions in business.py return None
- Two parallel billing systems (charging.py and marketplace/billing.py)
- 50+ untracked artifacts at repository root
- Limited security test coverage (only 2 files in tests/security/)
