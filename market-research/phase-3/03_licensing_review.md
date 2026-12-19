# 03 — Licensing Review

ModelBridge v1.0.0 Pre-Launch Readiness Audit
Role: SaaS product strategist / release auditor
Status: verified findings unless marked assumption. Unresolved legal questions are identified, not concluded.

## Summary

Apache License 2.0 is a sound OSS choice. Primary gaps: no source file copyright headers (Apache EXHIBIT requires them), no contributor license mechanism (CONTRIBUTING.md absent), third-party license attribution not yet assembled, and unresolved questions around the marketplace/Stripe commercial plugin.

## Findings

### License selection: Apache-2.0 (Informational — verified)
LICENSE file present (164 lines), standard Apache License 2.0. README links to opensource.org/licenses/Apache-2.0. Suitable for public OSS release.

### Missing source copyright headers (Medium)
No copyright notices found in any source file under src/modelbridge/. Apache-2.0 EXHIBIT requires applying the license to each file with copyright notices. Recommendation: add SPDX header or copyright + license notice to each source file before release.

### pyproject.toml license field (Low — unverified)
pyproject.toml (3,129 chars) declares version 0.6.0 and optional `marketplace` extra. License field not confirmed in this review. Recommendation: verify license field present and correct.

### Third-party license attribution (Medium)
Dependencies include: httpx, json5, keyring, pydantic, platformdirs, rich, typer (runtime); pytest, ruff, mypy, pip-audit, bandit, gitleaks (dev); stripe, fastapi, uvicorn, pyjwt (marketplace extra). No NOTICE file or aggregated third-party license list exists. OSS best practice: add NOTICE or dependency-attribution section.

### Copyright notices (Medium)
See missing source copyright headers. No project-wide copyright statement found beyond LICENSE file.

### Contribution guidelines (Medium)
CONTRIBUTING.md absent. .github/pull_request_template.md exists with Definition of Done but no contribution workflow docs. No CLA or DCO mechanism documented.

### Code of conduct (Medium)
CODE_OF_CONDUCT.md absent. OSS projects typically adopt Contributor Covenant.

### Security reporting policy (Low — verified present)
SECURITY.md present with credential, cryptography and reporting policy. No dedicated security issue template (see 02_security_review).

### Versioning (Medium)
pyproject.toml and __init__.py both declare 0.6.0. Project marketing references v1.0.0. CHANGELOG.md documents versions through 0.6.0 with "No tagged releases exist yet." Version must be reconciled before tagging a release.

### Release notes (Low)
CHANGELOG.md present (12,790 chars, Keep a Changelog format) through 0.6.0. No release notes for a claimed v1.0.0 because no such version exists in tooling.

### README accuracy (High)
See 01_repository_audit: README advertises Docker/Ubuntu/Windows installer that do not exist. This is a licensing-adjacent accuracy issue because it misrepresents what is being released.

### Unresolved legal/licensing questions (not conclusions)
1. Marketplace plugin (stripe, fastapi) implies planned commercial/paid features — no terms of service, no payment terms, no refund policy documented. Whether this is compatible with Apache-2.0 for end users is unresolved.
2. No contributor license agreement or DCO — unclear how external contributions are licensed.
3. pyproject.toml declares "Development Status :: 2 - Pre-Alpha" — inconsistent with release readiness claims.
4. Third-party dependencies' licenses not audited for Apache-2.0 compatibility (e.g., stripe commercial terms).

## Severity summary

| Severity | Count | Items |
|----------|-------|-------|
| High | 1 | README deployment claims false (licensing accuracy) |
| Medium | 4 | Missing source copyright headers; Missing CONTRIBUTING.md/CODE_OF_CONDUCT.md; Third-party attribution missing; Version mismatch 0.6.0 vs v1.0.0 |
| Low | 3 | pyproject license field unconfirmed; No tagged releases; Missing SECURITY issue template |
| Informational | 1 | Apache-2.0 selected; CHANGELOG present; Unresolved legal questions listed |

## Verified vs assumption

Verified: LICENSE present, CHANGELOG format, pyproject version value, absence of source headers, absence of CONTRIBUTING/CODE_OF_CONDUCT.
Assumption: Apache-2.0 suitability conclusion (not legal advice); third-party license compatibility not audited.
