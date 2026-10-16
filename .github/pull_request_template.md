# Pull Request

## Summary

<!-- What does this change do, and which phase does it belong to? -->

## Definition of done (see docs/PHASE_STATUS.md for phase context)

- [ ] Purpose documented (code docstrings and/or docs/)
- [ ] Contracts / error behaviour defined or explicitly unaffected
- [ ] Unit tests added or updated
- [ ] Integration tests added or explicitly not applicable
- [ ] Security-sensitive behaviour covered by tests (redaction, paths, permissions)
- [ ] `ruff check .`, `ruff format --check .`, `mypy`, `pytest` all pass locally
- [ ] Documentation reflects actual, verified behaviour
- [ ] No secrets, tokens or private keys anywhere in the diff
- [ ] Configuration-changing code follows docs/security/CONFIGURATION_CHANGE_POLICY.md
- [ ] Report states exactly what was tested (mocked vs real)

## Verification evidence

<!-- Commands run and observed results. "Tests pass" is not evidence; paste the summary lines. -->

## Rollback / recovery

<!-- For configuration-affecting changes: how does a user recover if this misbehaves? -->
