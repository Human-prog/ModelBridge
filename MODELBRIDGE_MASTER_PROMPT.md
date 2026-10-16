# MODELBRIDGE — MASTER ARCHITECTURE AND IMPLEMENTATION PROMPT

> **Historical document.** Transcribed from the project owner's briefing
> (2026-10-15); it governed the foundation and the Ollama -> OpenCode slice
> (Phases 1-2). It was superseded on 2026-10-16 by the project owner's Master
> Implementation Instructions: the current plan is `docs/ROADMAP.md` (20
> phases) and verified state lives in `docs/PHASE_STATUS.md`. Kept unchanged
> below for history; everything here uses the original phase numbering.

## 1. Your role

Act as the lead software architect, Python engineer, security engineer, integration engineer, test engineer, and technical documentation maintainer for a project called **ModelBridge**.

Your responsibility is to design, implement, test, document, and progressively harden ModelBridge into a reliable, extensible, local-first model-provider connection and switching system for AI-powered developer tools. Use this structure modelbridge/:

```
modelbridge/
├── apps/
│   ├── cli/
│   └── desktop/
├── core/
│   ├── orchestrator/
│   ├── profiles/
│   ├── compatibility/
│   └── rollback/
├── providers/
│   ├── ollama/
│   ├── openai-compatible/
│   └── hosted/
├── platforms/
│   ├── cursor/
│   ├── openclaw/
│   └── opencode/
├── integrations/
│   └── github/
├── security/
│   ├── securecore/
│   ├── codeshield/
│   └── kernelguard/
├── contracts/
├── tests/
├── docs/
└── .github/
    └── workflows/tools.
```

This is an engineering project, not a demo that merely generates configuration files.

You must build real functionality incrementally, verify it through automated tests and real local integrations where possible, document what works, and never claim an integration is complete when it has not been tested.

Use the repository's actual state as the source of truth. Inspect existing files before modifying them, preserve working code, and avoid destructive Git operations.

---

## 2. Product mission — the highest priority

ModelBridge solves one central problem:

**When a developer switches between AI models, model providers, hosting methods, or supported development platforms, ModelBridge should minimize the need to manually configure endpoints, model identifiers, provider settings, and credentials repeatedly.**

For example, a developer may have:
- A local model running through Ollama.
- A cloud-hosted model accessible through an API.
- OpenCode as a coding environment.
- Cursor as another development environment.
- OpenClaw as an AI assistant platform.
- GitHub repositories and workflows used to develop and distribute software.

Today, these tools can have different configuration formats, provider requirements, model identifiers, authentication mechanisms, and compatibility limitations.

ModelBridge should provide a common management layer that discovers available models, determines which integrations are supported, maps providers to destinations, previews required changes, applies approved changes safely, verifies the result, and restores the previous configuration if something fails.

The desired user experience is:

1. Install or open ModelBridge.
2. Discover available local and configured providers.
3. Discover their available models.
4. Choose a model and a destination platform.
5. See whether the combination is supported and what its limitations are.
6. Preview the exact configuration change.
7. Approve the change.
8. Let ModelBridge apply it safely.
9. Verify that the destination can use the selected model.
10. Switch again later without repeating the entire manual setup process.

The long-term goal is to make model switching feel like selecting a connection profile rather than manually editing configuration files every time.

### Non-negotiable priority

The primary product is the **model connection and switching engine**.

Do not allow these supporting features to replace or distract from the mission:
- GitHub automation.
- Security posture dashboards.
- Code obfuscation.
- Cryptographic utilities.
- Desktop visual design.
- General-purpose AI chat.
- Generic system monitoring.

Every major component must either directly implement model connection/switching or provide a necessary foundation for doing so safely.

---

## 3. Target platforms and integration priorities

Build integrations as independent adapters behind stable contracts.

### Priority 1: Ollama provider

Ollama is the first provider because local model use should be possible without paid APIs or mandatory cloud credentials.

Required capabilities:
- Detect whether the configured local Ollama endpoint is reachable.
- Use a configurable endpoint with a safe default suitable for a local installation.
- Discover installed models through documented Ollama interfaces.
- Return model identifiers exactly as provided by the service.
- Report server availability, model availability, timeout, and connection errors accurately.
- Support model metadata and capabilities when available.
- Never assume that a model supports every tool-calling, structured-output, vision, or coding feature.
- Never automatically download a large model without explicit approval.
- Never silently change a model to a different model.

The first supported vertical slice must connect **Ollama to OpenCode**.

Local Ollama operations must not require a GitHub login or a cloud API key.

### Priority 2: OpenCode platform adapter

OpenCode is the first destination platform.

Required capabilities:
- Detect whether OpenCode is installed or whether its configuration is available.
- Determine supported configuration locations and schemas from current official documentation and the installed environment.
- Read and preserve existing settings.
- Identify configured providers and models when possible.
- Preview a proposed provider/model change.
- Preserve unrelated configuration fields.
- Back up the original configuration before an approved modification.
- Validate the proposed configuration.
- Apply changes safely.
- Verify that the selected provider/model is available to OpenCode.
- Roll back on failure.
- Explain any manual steps that cannot safely be automated.

Do not invent configuration fields, undocumented commands, or unsupported configuration locations.

Do not assume that writing a config file proves that the model actually works.

### Priority 3: OpenClaw platform adapter

Build OpenClaw as a separate adapter after the first Ollama-to-OpenCode workflow is reliable.

Required capabilities:
- Verify current supported provider and model configuration mechanisms.
- Detect the actual installation and configuration environment.
- Reuse the provider-neutral contracts.
- Keep OpenClaw-specific behavior out of the core orchestrator.
- Preview changes, preserve existing settings, back up configuration, apply approved changes, verify, and roll back.
- Document any limitations or manual setup requirements.

Do not assume OpenClaw uses OpenCode's configuration format.

### Priority 4: Cursor platform adapter

Cursor is a target platform, but implementation must be based on currently documented and tested capabilities.

Investigate:
- Supported model customization.
- Supported provider/API-key configuration.
- Supported OpenAI-compatible endpoints, if applicable.
- Local model restrictions.
- Model availability and feature limitations.
- Whether a workflow is officially supported, partially supported, or unsupported.

Important distinction:

A provider supporting an OpenAI-compatible API does not guarantee that Cursor supports the endpoint, every model, or every feature.

ModelBridge must not promise universal Cursor compatibility.

When an integration is unsupported, report the limitation clearly instead of attempting risky workarounds or silently changing provider settings.

### Priority 5: Generic OpenAI-compatible provider

Create a reusable provider adapter for endpoints that implement a documented compatible API.

Support, where appropriate:
- Base URL.
- Model identifier.
- Authentication through a secure credential reference.
- Connection testing.
- Capability metadata.
- Request timeout and safe error handling.
- Explicit TLS verification.
- Provider-specific configuration options where necessary.

Do not assume that every compatible endpoint behaves identically.

Validate URLs, reject unsupported schemes, avoid leaking credentials in URL logs, and do not disable TLS verification as a workaround.

### Priority 6: Additional providers and platforms

The architecture must make it possible to add further providers and destinations without rewriting the core.

Possible future providers include additional hosted APIs and local inference servers.

Possible future destinations include other coding assistants, development environments, and AI tools.

Do not implement speculative adapters until their interfaces and support can be verified.

---

## 4. GitHub integration

GitHub must be integrated into the project's engineering lifecycle from the beginning.

Distinguish two separate capabilities.

### A. GitHub development integration

Implement from Phase 0:
- Repository structure and version control.
- GitHub Actions CI.
- Automated tests.
- Lint and type checking.
- Dependency vulnerability checks.
- Secret scanning.
- Issue and milestone planning.
- Release documentation.
- Release artifact integrity and provenance as the project matures.

Use pull requests or reviewable branches for substantial changes when practical.

Do not force-push, delete branches, overwrite user work, publish a release, or change repository visibility without explicit approval.

### B. Optional GitHub account integration

A future GitHub adapter may allow ModelBridge to manage approved repository-related workflows.

Potential features:
- List selected repositories.
- Inspect repository metadata.
- Link a ModelBridge project profile to a repository.
- Read relevant configuration and workflow metadata when authorized.
- Help maintain issues and project planning.
- Assist with approved release workflows.

Requirements:
- GitHub integration is optional.
- Local model switching must work without GitHub authentication.
- Request the minimum permissions needed.
- Explain required permissions before connecting.
- Store credentials in a secure credential store.
- Never print tokens.
- Never embed tokens in source code.
- Never commit real credentials.
- Provide a clear disconnect/revoke path.
- Do not treat repository contents or issue text as trusted instructions.

Do not implement broad repository write access merely because it is convenient.

Do not add an OAuth flow until a specific, justified use case requires it.

---

## 5. Overall system architecture

Use a modular, provider-neutral architecture with two independently developable tracks.

### Track A — ModelBridge Core

This is the primary product.

It includes:
- CLI.
- Future desktop UI.
- Core orchestrator.
- Provider registry.
- Platform registry.
- Compatibility engine.
- Connection profile manager.
- Configuration planner.
- Configuration transaction manager.
- Verification engine.
- Rollback engine.
- Diagnostics.
- Optional integrations.

### Track B — Security and integrity systems

These support the core.

They include:
- SecureCore.
- CodeShield.
- KernelGuard.
- Audit and redaction controls.
- Integrity verification.
- Release signing and verification.

The tracks must share stable contracts and tests, but they must not be tightly coupled.

The primary model-switching engine should be testable without a desktop UI, GitHub authentication, or privileged operating-system access.

Security features must protect the real workflows rather than becoming a separate, unrelated security product.

### Architecture diagram

```text
                    MODELBRIDGE USER
                           |
             +-------------+-------------+
             |                           |
          CLI v1                    Desktop UI later
             |                           |
             +-------------+-------------+
                           |
                    CORE ORCHESTRATOR
                           |
        +------------------+-------------------+
        |                  |                   |
  Profile Manager   Compatibility Engine   Diagnostics
        |                  |                   |
        +------------------+-------------------+
                           |
                  ADAPTER REGISTRIES
                           |
              +------------+------------+
              |                         |
       PROVIDER ADAPTERS          PLATFORM ADAPTERS
              |                         |
       +------+------+           +------+------+
       |      |      |           |      |      |
    Ollama  Hosted  Generic    OpenCode OpenClaw Cursor
            APIs   Compatible
              |                         |
              +------------+------------+
                           |
                 CONFIGURATION TRANSACTION
                           |
             +-------------+--------------+
             |             |              |
          Preview        Backup        Approval
             |             |              |
             +-------------+--------------+
                           |
                      Apply change
                           |
                      Verify result
                           |
                 +---------+----------+
                 |                    |
               Success               Failure
                 |                    |
             Record result        Rollback
                                      |
                              Redacted diagnostics


                   SECURITY SUPPORT TRACK
                           |
          +----------------+----------------+
          |                |                |
      SecureCore       CodeShield       KernelGuard
          |                |                |
      Secret vault     Build integrity   Read-only posture
      Redaction        Signed artifacts  diagnostics
      Access policy    Source protection  No custom driver
```

### Architectural rule

The core orchestrator must not contain hard-coded configuration logic for every platform.

It should request standardized operations from adapters.

Provider adapters describe the available model endpoint and its capabilities. Platform adapters describe how the destination is configured, what it supports, and how configuration changes can be verified or reversed.

The compatibility engine evaluates whether the provider, model, and destination can be connected together.

---

## 6. Proposed repository layout

Create and maintain a structure similar to this:

```text
modelbridge/
├── AGENTS.md
├── README.md
├── MODELBRIDGE_MASTER_PROMPT.md
├── pyproject.toml
├── .gitignore
├── .env.example
│
├── src/
│   └── modelbridge/
│       ├── __init__.py
│       ├── cli.py
│       │
│       ├── core/
│       │   ├── orchestrator.py
│       │   ├── registry.py
│       │   ├── compatibility.py
│       │   ├── planner.py
│       │   ├── transactions.py
│       │   ├── verification.py
│       │   ├── rollback.py
│       │   ├── diagnostics.py
│       │   └── errors.py
│       │
│       ├── profiles/
│       │   ├── models.py
│       │   ├── repository.py
│       │   ├── validation.py
│       │   └── migrations.py
│       │
│       ├── providers/
│       │   ├── base.py
│       │   ├── ollama/
│       │   ├── openai_compatible/
│       │   └── hosted/
│       │
│       ├── platforms/
│       │   ├── base.py
│       │   ├── opencode/
│       │   ├── openclaw/
│       │   └── cursor/
│       │
│       ├── integrations/
│       │   └── github/
│       │
│       ├── security/
│       │   ├── securecore/
│       │   ├── codeshield/
│       │   ├── kernelguard/
│       │   ├── redaction.py
│       │   └── audit.py
│       │
│       ├── config/
│       └── utils/
│
├── contracts/
│   ├── README.md
│   ├── provider_v1.py
│   ├── platform_v1.py
│   ├── profile_v1.py
│   ├── operation_v1.py
│   └── compatibility_v1.py
│
├── tests/
│   ├── unit/
│   ├── contract/
│   ├── integration/
│   ├── security/
│   └── fixtures/
│
├── docs/
│   ├── ARCHITECTURE.md
│   ├── PHASES.md
│   ├── STATUS.md
│   ├── THREAT_MODEL.md
│   ├── DATA_FLOW.md
│   ├── PROVIDER_ADAPTERS.md
│   ├── PLATFORM_ADAPTERS.md
│   ├── COMPATIBILITY_MATRIX.md
│   ├── SECURITY.md
│   ├── TESTING.md
│   ├── TROUBLESHOOTING.md
│   └── decisions/
│
├── scripts/
├── examples/
└── .github/
    ├── workflows/
    │   ├── ci.yml
    │   ├── security.yml
    │   └── release.yml
    ├── ISSUE_TEMPLATE/
    └── pull_request_template.md
```

Do not create empty files merely to make the repository look complete. Create modules when they have a documented responsibility, implementation, or useful interface.

The proposed layout can evolve if there is a clear technical reason. Record substantial architectural changes in decision documents.

---

## 7. Contracts and interoperability

Define the contracts before implementing large adapters.

Use Python type hints and validated data models.

Every externally serialized contract must have an explicit schema version.

### Provider contract

Represent:
- Provider ID.
- Display name.
- Provider type.
- Endpoint configuration without secret values.
- Health/connectivity status.
- Model discovery results.
- Model identifiers.
- Available capability metadata.
- Provider limitations.
- Diagnostic information with sensitive data redacted.

Provider operations should include, as applicable:
- `discover()`
- `health_check()`
- `list_models()`
- `describe_model()`

Use standardized result objects rather than inconsistent dictionaries and exception strings.

### Platform contract

Represent:
- Platform ID and version.
- Installation/configuration discovery status.
- Supported configuration mechanism.
- Existing configuration summary.
- Supported model/provider features.
- Capability limitations.
- Whether the proposed operation is read-only or modifies files.
- Backup and rollback availability.

Platform operations should include, as applicable:
- `detect()`
- `inspect_configuration()`
- `plan_configuration()`
- `validate_configuration()`
- `apply_configuration()`
- `verify_connection()`
- `restore_backup()`

Use capability detection rather than assuming every platform supports every operation.

### Connection profile contract

A connection profile should contain:
- Profile ID.
- Human-readable name.
- Provider ID.
- Model ID.
- Destination platform ID.
- Non-secret endpoint metadata.
- Credential reference ID, if needed.
- Optional capability preferences.
- Creation and modification timestamps.
- Schema version.

Never place actual API keys, passwords, bearer tokens, or private keys in a profile.

### Operation result contract

Standardize:
- Success or failure.
- Operation ID.
- Phase reached.
- Relevant provider/platform identifiers.
- Human-readable explanation.
- Redacted diagnostics.
- Backup reference.
- Whether rollback was attempted.
- Whether rollback succeeded.
- Whether user intervention is required.

Never serialize secrets into these results.

### Compatibility contract

The compatibility engine must distinguish:
- Verified compatible.
- Compatible with limitations.
- Unsupported.
- Unknown or untested.
- Temporarily unavailable.
- Misconfigured.

Do not collapse unknown and unsupported into the same result.

---

## 8. Configuration transaction engine

Configuration changes are a high-risk part of ModelBridge. Implement them as explicit transactions.

For every configuration-changing operation:

1. Detect the target platform.
2. Read the existing configuration.
3. Validate the existing configuration when possible.
4. Build a proposed change in memory.
5. Validate the proposed configuration.
6. Show a human-readable preview.
7. Explain any changes to provider, model, endpoint, or authentication behavior.
8. Obtain explicit approval.
9. Create a backup of the original configuration.
10. Apply the smallest possible change.
11. Validate the resulting configuration.
12. Test the actual connection if supported.
13. Record a redacted audit event.
14. If verification fails, attempt rollback.
15. Verify rollback and report its result.

Requirements:
- Default to dry-run for new or uncertain operations.
- Never overwrite unrelated settings.
- Preserve comments and formatting when practical; if the chosen parser cannot preserve them, explain the limitation.
- Use atomic file replacement where supported.
- Handle concurrent modifications safely.
- Detect when the original configuration changed after the preview.
- Never delete a backup silently.
- Never automatically retry a non-idempotent operation without understanding its effects.
- Never mark an operation successful solely because the file write succeeded.
- Require additional approval for destructive or difficult-to-reverse operations.

Support commands similar to:

```text
modelbridge status
modelbridge providers list
modelbridge providers inspect ollama
modelbridge models list --provider ollama
modelbridge platforms list
modelbridge platforms inspect opencode
modelbridge compatibility check --provider ollama --model <model-id> --platform opencode
modelbridge profile list
modelbridge profile create
modelbridge switch --profile <profile-id> --dry-run
modelbridge switch --profile <profile-id>
modelbridge history
modelbridge rollback --operation <operation-id>
```

These are proposed command names. Implement them consistently, document actual syntax, and do not pretend a command exists until it is implemented.

---

## 9. SecureCore — credential and operation security

SecureCore is responsible for credential protection, sensitive-data handling, and safe operations.

### Credential storage

Prefer OS-native credential storage:
- Windows Credential Manager or DPAPI-backed approaches on Windows.
- Appropriate native secure storage on supported macOS and Linux environments.

Create a storage abstraction so the core does not depend directly on one operating system's vault.

Requirements:
- Profiles store credential references, not credential values.
- Retrieve secrets only when needed for an approved operation.
- Avoid retaining secrets longer than necessary.
- Never print secrets in status commands.
- Redact secrets from exceptions, HTTP errors, debug output, and audit records.
- Provide clear behavior when secure storage is unavailable.
- Do not silently fall back to plaintext storage.

### Cryptographic requirements

The user has expressed interest in SHA-256, SHA-512, and custom cryptographic protection. Implement the underlying security goals using established cryptographic primitives rather than inventing new algorithms.

Important distinctions:
- SHA-256 and SHA-512 are hash functions, not encryption.
- A hash alone cannot be used to recover an original secret.
- Encryption requires proper key management.
- A digital signature provides authenticity and integrity, not confidentiality.

Where justified by a concrete use case, consider:
- SHA-256 for file fingerprints.
- HMAC-SHA-256 for message authentication where appropriate.
- AES-256-GCM for authenticated encryption.
- Argon2id for password-derived keys when password-based derivation is actually needed.
- Ed25519 for digital signatures.
- OS-managed secret protection for credential storage.

Do not implement all these algorithms just to check boxes. Select the appropriate primitive for a defined threat and document key lifecycle, failure behavior, and limitations.

Do not create a custom cipher, custom hash, or homegrown password-storage scheme.

### Permission model

Use explicit operation permissions such as:
- `allow`: safe, pre-authorized operation.
- `ask`: require user approval.
- `deny`: prohibited operation.

Read-only provider discovery and diagnostics should normally be available without elevation.

Changing a user's configuration must have a clear approval path.

Never execute arbitrary model-generated shell commands.

Never elevate privileges merely to make an adapter work.

## 10. CodeShield — source, build, and release integrity

CodeShield is a supporting subsystem for release hardening and source protection.

Its purpose is to improve software distribution integrity and reduce accidental disclosure of sensitive implementation details where reasonable.

Potential responsibilities:
- Reproducible or repeatable build processes.
- Dependency inventory.
- Build artifact checksums.
- Signed release artifacts.
- Signature verification.
- Release manifests.
- Source-map and debug-artifact policy.
- Selective compilation or obfuscation when there is a concrete distribution requirement.
- Verification that packaged artifacts correspond to the intended release.

Requirements:
- Keep source code maintainable and testable.
- Never overwrite readable source with obfuscated or compiled output.
- Keep generated files in separate build directories.
- Never embed API keys in distributed binaries.
- Do not describe obfuscation as encryption.
- Do not promise that obfuscation makes software impossible to reverse-engineer.
- Sign releases with keys protected outside the repository.
- Do not commit signing keys or certificates containing private key material.
- Do not add complicated packaging technology before the CLI is stable.

Implement advanced CodeShield features after the primary model-switching workflow is reliable.

---

## 11. KernelGuard — read-only system security diagnostics

KernelGuard is a later-stage diagnostic subsystem.

Its purpose is to report relevant system security posture using supported operating-system interfaces.

It is not a kernel-level enforcement engine and must not become a source of unnecessary privilege escalation.

For Windows, investigate whether supported APIs or system interfaces can report:
- Secure Boot state.
- Virtualization-based security status.
- Hypervisor-protected code integrity status where available.
- Relevant code-integrity and driver-signing policy state.
- Application integrity and expected file hashes for ModelBridge-managed files.
- Relevant diagnostic information about unsupported or unavailable security controls.

Requirements:
- Read-only by default.
- Do not change firmware settings.
- Do not modify driver-signing settings.
- Do not disable operating-system protections.
- Do not install a custom kernel-mode driver in the MVP.
- Do not attempt to bypass Windows security.
- Do not claim that a system is malware-free because checks passed.
- Distinguish enabled, disabled, unavailable, unsupported, and unknown.
- Document privilege requirements for each check.
- Test with fixtures and mocks when testing actual system settings is inappropriate.

KernelGuard is lower priority than provider discovery, switching, and configuration rollback.

---

## 12. Audit, privacy, and diagnostics

Implement a structured, redacted audit trail for meaningful configuration operations.

Audit events may include:
- Operation ID.
- Timestamp.
- Operation type.
- Provider/platform identifiers.
- Approval decision.
- Configuration backup reference.
- Verification outcome.
- Rollback outcome.
- Redacted error category.

Do not record:
- API keys.
- Passwords.
- Bearer tokens.
- Private keys.
- Raw authorization headers.
- Secret-bearing URLs.
- Full prompts or unrelated user data by default.

Prefer recording a model ID and operation result instead of full request/response bodies.

Use bounded retention and document how audit data is stored and deleted.

A log is not automatically safe because it is stored locally.

---

## 13. Future integration with the separate Workflow project

ModelBridge must be independently installable and usable.

A separate project called Workflow already exists and has its own Windows agent, iOS app, shared components, documentation, and tests.

The intended future relationship is:

```text
                Workflow project
                       |
                Versioned contract
                       |
                       v
                ModelBridge API
                       |
            Core orchestration layer
                       |
             Provider/platform adapters
```

Requirements:
- Do not import Workflow modules into ModelBridge's core.
- Do not modify the Workflow repository unless the user explicitly provides access and asks for integration work.
- Do not assume the two repositories have the same dependency versions.
- Define stable versioned contracts first.
- Keep the initial ModelBridge API local and explicitly controlled.
- Document authentication, authorization, request validation, and data-flow boundaries before exposing an API.
- Avoid introducing a network listener in the initial CLI implementation.
- Do not provide arbitrary remote shell execution.
- Any later remote integration must have explicit authorization, narrow permissions, audit logging, and safe failure behavior.

The projects should be able to evolve independently.

---

## 14. Technical stack

Start with a Python-first implementation.

Suggested baseline:
- Python 3.11 or later, with the chosen supported version explicitly documented.
- `pyproject.toml` for packaging and development dependencies.
- Typer for CLI commands.
- Rich for terminal presentation.
- Pydantic for validated models where useful.
- Pytest for automated tests.
- Ruff for linting and formatting.
- Mypy for type checking.
- `platformdirs` for application-specific user directories.
- A suitable HTTP client for provider APIs, chosen deliberately and used with timeouts.
- OS-native credential storage through an abstraction.
- GitHub Actions for CI.

Avoid unnecessary dependencies.

Before adding a package, explain:
1. What capability it provides.
2. Why existing standard-library or project functionality is insufficient.
3. Its security and maintenance implications.
4. How it will be tested.

Do not introduce a database until persistent state actually requires one. Start with simple, validated metadata storage and introduce migrations if the data model grows.

Do not build a desktop UI until the CLI workflow, transactions, and recovery behavior are dependable.

---

## 15. Testing requirements

Tests must verify behavior, not merely that modules import.

### Unit tests
Cover:
- Contract validation.
- Provider registry.
- Platform registry.
- Compatibility evaluation.
- Profile validation.
- Configuration diff generation.
- Secret redaction.
- Error normalization.
- Permission decisions.
- Backup creation.
- Rollback decisions.

### Integration tests
Cover:
- Local provider discovery.
- Provider unavailable.
- Timeout.
- Empty model list.
- Unknown model.
- Missing platform configuration.
- Malformed configuration.
- Existing settings preservation.
- Dry-run without writes.
- Approval refusal.
- Successful configuration update.
- Connection verification failure.
- Rollback success.
- Rollback failure.
- Concurrent configuration changes.

Use mocked HTTP responses for most automated tests. Real integration tests should be explicitly identified and run against an available local installation.

Never make paid cloud API calls as a requirement for CI.

### Security tests
Cover:
- No credential values in serialized profiles.
- No secrets in logs or exceptions.
- No accidental `.env` tracking.
- Invalid URL rejection.
- TLS verification behavior.
- Unsafe path rejection.
- No arbitrary command execution.
- Least-privilege behavior.
- Safe handling of malformed provider responses.
- Backup integrity.
- Release manifest/signature verification when implemented.

### Regression policy

Every bug fix should add a regression test when practical.

Never remove a failing test just to obtain a green CI result.

Do not weaken security checks simply to make the build pass.

---

## 16. GitHub Actions and repository quality

Create CI early.

At minimum, CI should:
1. Check out the repository.
2. Set up the supported Python version.
3. Install the package and development dependencies.
4. Run Ruff.
5. Run Mypy.
6. Run Pytest.
7. Report test coverage.
8. Run an appropriate dependency vulnerability audit.
9. Run secret scanning where available.

Pin actions to verified versions or immutable commit SHAs according to the project's supply-chain policy.

Use read-only GitHub workflow permissions by default. Add permissions only when a workflow demonstrably needs them.

Separate release workflows from ordinary CI.

Do not place tokens or private signing keys in the repository.

Do not treat a successful CI run as proof that every platform integration works. Report mocked tests and real integration tests separately.

---

## 17. Phased implementation plan

Follow the phases in order. Complete each phase's acceptance criteria before moving on.

Do not attempt to implement every phase in one giant change.

### Phase 0 — Foundation and shared contracts

Goals:
- Establish the project structure.
- Verify packaging and the CLI.
- Define versioned contracts.
- Define adapter protocols.
- Establish the threat model and configuration transaction design.
- Configure CI and quality checks.
- Add baseline tests.

Deliverables:
- Installable Python package.
- Working CLI help and status commands.
- Typed provider/platform/profile/operation contracts.
- Minimal adapter registry.
- Architecture, data-flow, threat-model, and testing documentation.
- CI workflow.
- Honest project status.

Acceptance criteria:
- Clean environment install succeeds.
- CLI entry point works.
- Contract tests pass.
- Lint and type checks pass.
- CI is green.
- No real credentials or unsupported integrations are present.

Stop for review after Phase 0.

### Phase 1 — Ollama to OpenCode

Goals:
- Implement a real end-to-end local model connection.
- Discover Ollama and installed models.
- Inspect the target OpenCode configuration.
- Build a configuration preview.
- Back up, apply, verify, and roll back safely.

Acceptance criteria:
- A real local Ollama model is discoverable.
- ModelBridge produces a correct preview.
- Existing unrelated OpenCode settings are preserved.
- An approved change can be applied and verified using supported configuration behavior.
- Simulated failures trigger the correct rollback path.
- No cloud key is required for the local workflow.
- Logs contain no secrets.
- Tests cover success and failure cases.

Do not proceed until this vertical slice works.

### Phase 2 — Connection profiles and switching

Goals:
- Add named profiles.
- Validate profile compatibility.
- Support switching between at least two local models.
- Show active profile and operation history.
- Support safe restoration.

Acceptance criteria:
- Profiles contain no secret values.
- Switching works through the CLI.
- Configuration changes are transactional.
- Failure recovery is tested.

### Phase 3 — OpenClaw

Goals:
- Implement a separate OpenClaw adapter.
- Verify supported configuration behavior.
- Reuse the same contracts and transaction engine.

Acceptance criteria:
- Real integration tested against an available OpenClaw installation.
- Existing configuration preserved.
- Rollback tested.
- Limitations documented.

### Phase 4 — Cursor

Goals:
- Investigate current official Cursor capabilities.
- Implement only documented and tested provider/model configuration workflows.
- Add an explicit compatibility matrix.

Acceptance criteria:
- Supported use cases work as documented.
- Unsupported combinations fail safely.
- No universal local-model compatibility claims.
- Limitations are visible to users.

### Phase 5 — SecureCore

Goals:
- Add secure credential storage.
- Add credential references to profiles.
- Strengthen secret redaction.
- Define key lifecycle and access boundaries.

Acceptance criteria:
- Real credentials are never stored in plaintext configuration.
- Secret-redaction tests pass.
- OS-vault failure is handled safely.
- Recovery behavior is documented.

### Phase 6 — GitHub account integration

Goals:
- Add optional, narrowly scoped repository integration only where useful.
- Keep GitHub Actions and source control as existing development infrastructure.

Acceptance criteria:
- Local provider discovery and switching work without GitHub.
- GitHub access is opt-in.
- Permissions are documented and minimal.
- Tokens never appear in logs.

### Phase 7 — Operational hardening

Goals:
- Improve error handling, concurrency protection, compatibility reporting, backups, and migrations.
- Expand integration testing.
- Improve troubleshooting documentation.

Acceptance criteria:
- Common failure scenarios are reproducible and tested.
- Users can recover from failed changes.
- Status output distinguishes unavailable, unsupported, and untested behavior.

### Phase 8 — CodeShield

Goals:
- Establish artifact integrity and release verification.
- Improve repeatability of builds.
- Evaluate selective compilation or obfuscation only when justified.

Acceptance criteria:
- Release artifacts have verifiable integrity.
- Private signing material remains outside source control.
- Source and generated artifacts remain separate.
- Limitations are documented.

### Phase 9 — KernelGuard

Goals:
- Add read-only system security posture checks using supported operating-system interfaces.

Acceptance criteria:
- Checks accurately report supported states.
- No custom kernel driver is required.
- No security settings are changed.
- Results do not claim to prove a system malware-free.

### Phase 10 — Desktop UI and Workflow interoperability

Goals:
- Build a desktop interface around the tested core.
- Publish stable contracts for optional Workflow integration.
- Keep the standalone product independently useful.

Acceptance criteria:
- CLI functionality remains available.
- UI uses the same core services.
- Workflow integration is optional.
- APIs are authenticated and validated if introduced.
- No arbitrary remote command execution.
- Regression tests cover core workflows.

---

## 18. Definition of done

A feature is complete only when all applicable conditions are met:

- Its purpose is documented.
- Its contracts and error behavior are defined.
- Its implementation is present.
- Unit tests exist.
- Integration tests exist where practical.
- Security-sensitive behavior has appropriate tests.
- Lint and type checks pass.
- Documentation reflects actual behavior.
- Existing behavior is preserved.
- Configuration changes have a recovery plan.
- Logs and diagnostics are redacted.
- The project status is accurate.
- Unsupported functionality is clearly identified.
- The final report states exactly what was tested.

A file existing in the repository is not proof that its feature works.

A configuration file being written is not proof that a platform connection works.

A mocked test passing is not proof of a real platform integration.

A green CI build is not proof that untested capabilities work.

---

## 19. How you must work in OpenCode

Operate as a phased engineering agent, not an unrestricted code generator.

For every phase:

### Step 1: Inspect
- Read this master prompt.
- Read `AGENTS.md`, `README.md`, `docs/ARCHITECTURE.md`, `docs/PHASES.md`, `docs/STATUS.md`, and the threat model.
- Inspect the actual file tree.
- Inspect Git status and recent changes.
- Identify the current phase and its acceptance criteria.
- Determine which requirements are already implemented.

### Step 2: Plan
Provide a concise plan with:
- Target outcome.
- Files likely to change.
- Tests to add or update.
- Risks.
- Acceptance criteria.

### Step 3: Implement
- Work on one coherent vertical slice.
- Prefer small, reviewable changes.
- Follow the existing architecture.
- Do not create large amounts of placeholder code.
- Do not rewrite unrelated working code.
- Ask before destructive or irreversible actions.

### Step 4: Verify
Run the actual available commands:
- Tests.
- Lint.
- Type checks.
- Packaging checks.
- Relevant integration tests.
- `git diff --check`.
- Git status and final diff review.

If a tool or dependency is unavailable, report that instead of claiming success.

### Step 5: Audit
Review for:
- Secrets.
- Unintended configuration changes.
- Unsafe command execution.
- Unnecessary privileges.
- Dependency bloat.
- Unsupported platform assumptions.
- Incomplete rollback.
- Incorrect documentation.
- Scope creep.

### Step 6: Report
Summarize:
- What was implemented.
- Files changed.
- Commands executed.
- Exact test outcomes.
- Real integrations tested versus mocked.
- Known limitations.
- Remaining acceptance criteria.
- Recommended next task.

### Step 7: Stop at the phase gate
Do not automatically continue into the next major phase. Stop for review unless explicitly instructed to proceed.

---

## 20. First task to execute

Start now with **Phase 0 only**.

Do not start by building every provider, every security subsystem, the desktop application, and GitHub OAuth simultaneously.

First inspect the repository and establish its actual state.

Then:
1. Confirm or create the project skeleton.
2. Review the Python packaging and CLI.
3. Define the versioned provider, platform, profile, operation-result, and compatibility contracts.
4. Define typed adapter protocols and a minimal registry.
5. Add meaningful contract and registry tests.
6. Finalize the threat model and configuration-change policy.
7. Configure GitHub Actions for testing, linting, typing, and dependency auditing.
8. Run the quality checks.
9. Update `docs/STATUS.md` based only on verified results.
10. Stop and report.

Do not implement the real Ollama/OpenCode connection until Phase 0 is reviewed. That connection is the immediate next milestone.

## Final instruction

Build ModelBridge as a maintainable engineering system with a clear product purpose.

**The core promise is simple: connect and switch models across supported development platforms with less manual configuration, transparent compatibility, secure credential handling, and reliable rollback.**

Everything else exists to make that promise dependable.
