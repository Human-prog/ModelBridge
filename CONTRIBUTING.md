# ModelBridge Contributing Guide

Thank you for considering a contribution to ModelBridge. This project is a
local-first model provider connection and switching system for AI development
tools. We welcome bug reports, feature ideas, documentation improvements, and
code contributions.

## Table of Contents

1. [Code of Conduct](#code-of-conduct)
2. [How to Contribute](#how-to-contribute)
3. [Development Setup](#development-setup)
4. [Testing Requirements](#testing-requirements)
5. [Pull Request Process](#pull-request-process)
6. [Coding Standards](#coding-standards)
7. [Release and Versioning](#release-and-versioning)
8. [Contact](#contact)

## Code of Conduct

This project follows the [Contributor Covenant Code of Conduct](CODE_OF_CONDUCT.md).
By participating, you agree to abide by its terms. Please read it before
contributing.

## How to Contribute

### Reporting bugs

Open an issue on the repository. Include:

- ModelBridge version (`modelbridge --version`)
- Operating system and Python version
- Steps to reproduce
- Expected vs. actual behavior
- Any relevant error output (redact secrets first — see SECURITY.md)

### Suggesting features

Open an issue describing the use case, why it matters to local-first,
offline-capable workflows, and any design thoughts. Feature proposals are
discussed before implementation.

### Submitting changes

1. Fork the repository and create a feature branch from `main`.
2. Make your change, including tests and documentation updates.
3. Run the quality gates (see Testing Requirements).
4. Open a pull request against `main`.
5. Address review feedback. A maintainer will merge once checks pass.

## Development Setup

These steps are verified against a clean clone on Windows. The same commands
apply on Linux/macOS with the appropriate shell path separators.

```powershell
git clone <repository-url>
cd modelbridge
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

On Linux/macOS:

```bash
git clone <repository-url>
cd modelbridge
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Verify the install:

```bash
modelbridge --version
modelbridge status
```

The CLI entry point `modelbridge` is declared in `pyproject.toml` under
`[project.scripts]`.

## Testing Requirements

ModelBridge uses `pytest` with `ruff`, `mypy` (strict), and `pip-audit` as
quality gates. All of these run in CI on Python 3.11–3.13.

### Run the unit test suite

```bash
python -m pytest -q
```

### Run lint, format check, and type check

```bash
python -m ruff check .
python -m ruff format --check .
python -m mypy
```

### Dependency audit

```bash
python -m pip-audit
```

### Requirements for a pull request

- All unit tests pass (`pytest -q`).
- `ruff check` and `ruff format --check` are clean.
- `mypy` strict type-checking is clean.
- New functionality includes unit tests; new user-facing behavior includes
  documentation updates.
- No new hardcoded secrets or credentials. Secret scanning (gitleaks) must be
  clean.

Integration tests against live Ollama/OpenCode/OpenClaw installations are
opt-in and skip cleanly when those tools are not installed. Do not rely on
integration-only behavior in unit tests.

## Pull Request Process

1. Open the PR against `main` from your feature branch.
2. Link the issue this PR resolves, if any.
3. Ensure CI checks pass (lint, type-check, tests, audit).
4. Request review from a maintainer.
5. Squash or rebase as requested; keep commit messages concise and
   descriptive.
6. A maintainer merges after approval. Do not self-merge without review.

## Coding Standards

- Python 3.11+ target (`requires-python = ">=3.11"` in `pyproject.toml`).
- Type annotations on all public functions; `mypy strict` must pass.
- Docstrings on public modules, classes, and functions.
- `ruff` formatting and lint rules as configured in `pyproject.toml`.
- No `shell=True` subprocess use. No hardcoded secrets.
- Loopback-first network binding by default; non-loopback requires an explicit
  opt-in flag.
- Secrets are never written to logs or config files; use the credential vault.

## Release and Versioning

ModelBridge uses [Semantic Versioning](https://semver.org/). The current
version is `0.6.0`, declared in `pyproject.toml` and
`src/modelbridge/__init__.py`.

Releases are tagged and published only by a maintainer with explicit approval.
No release, tag, or publish is triggered by a pull request. See
`market-research/phase-3.1/versioning_decision.md` for the versioning rationale.

## Contact

For questions about contributing, open an issue on the repository. There is no
separate support email or phone number; the repository issue tracker is the
supported contact channel.

## Security

For vulnerability disclosures, see [SECURITY.md](SECURITY.md). Do not report
security issues in public issues or pull requests.
