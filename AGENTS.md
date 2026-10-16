# AGENTS.md - Working agreement for AI agents and contributors

This file binds every agent or contributor working in this repository. Read it
before changing anything.

## Read order before acting

1. `docs/ROADMAP.md` - the authoritative 20-phase plan and per-phase
   acceptance criteria; the mission summary is at its top.
2. `docs/PHASE_STATUS.md` - verified state; trust this over any assumption.
3. `docs/architecture/` (`ARCHITECTURE.md`, `DATA_FLOW.md`) and
   `docs/security/` (`THREAT_MODEL.md`, `CONFIGURATION_CHANGE_POLICY.md`) -
   design and safety rules. (`MODELBRIDGE_MASTER_PROMPT.md` is kept for
   history; it used the original numbering.)
4. `docs/integrations/` - registered adapters and verified compatibility.
5. The actual file tree, `git status`, and recent commits - inspect before
   modifying. Preserve working code.

## Non-negotiable rules

- **Follow the roadmap in order.** The mission is local-first model
  connection, routing and orchestration across providers and platforms (see
  `docs/ROADMAP.md`). Build the core routing and security foundations before
  the dashboard or broad integrations; one phase at a time, no skipping.
- **Never claim what was not tested.** Mocked tests are not integrations;
  written config files are not working connections; green CI is not proof that
  a platform works. `docs/PHASE_STATUS.md` must stay honest.
- **Never commit secrets.** No API keys, tokens, private keys or `.env` files.
  Profiles carry `credential_ref` values only.
- **Configuration changes are transactions.** Follow
  `docs/security/CONFIGURATION_CHANGE_POLICY.md`: dry-run first, approval,
  backup, minimal change, validate, verify, rollback, redacted audit.
- **No invented interfaces.** Do not guess configuration fields, commands or
  URL paths for a platform or provider. Verify against current documentation
  and a real installation; if unverifiable, report `unknown`/`manual`.
- **No destructive git operations.** No force pushes, no history rewrites, no
  deleting branches or user work. Reviews happen via PRs/branches.
- **No silent scope creep.** One coherent vertical slice per change; record
  architectural deviations in `docs/decisions/`.

## Engineering workflow

1. **Inspect** - as above.
2. **Plan** - outcome, files, tests, risks, acceptance criteria. For substantial
   changes, state the plan before coding.
3. **Implement** - follow existing structure and naming; keep diffs reviewable;
   do not create placeholder modules without responsibility.
4. **Verify** with the real tools:

   ```powershell
   .venv\Scripts\python.exe -m ruff check .
   .venv\Scripts\python.exe -m ruff format --check .
   .venv\Scripts\python.exe -m mypy
   .venv\Scripts\python.exe -m pytest -q
   .venv\Scripts\python.exe -m pip_audit
   ```

5. **Audit** - secrets, unintended config changes, unsafe execution, privilege
   use, dependency bloat, rollback completeness, doc accuracy.
6. **Report** - what changed, commands run, exact outcomes, mocked vs real,
   limitations, next task. Then **stop at the phase gate**.

## Conventions

- Python 3.11+; Ruff (incl. `S`/`T20` security lint), mypy strict, pytest.
- Contracts: pydantic v2, frozen, `extra="forbid"`, explicit `schema_version`.
  Breaking changes create `*_v2` modules plus a decision record.
- Adapters: return contract results for expected outcomes; raise
  `ModelBridgeError` subclasses only for exceptional ones.
- Model identifiers are verbatim strings from the provider; never normalised,
  never used to build paths or commands.
- Capability absence of knowledge is `UNKNOWN`, never inferred as
  supported/unsupported.
- New dependencies require written justification (see `SECURITY.md`).

## Definition of done

A feature is done only when purpose, contracts, error behaviour, implementation,
unit tests, integration tests where practical, security tests where relevant,
docs, recovery plan and an accurate status entry all exist (see the checklist
in `.github/pull_request_template.md`).
