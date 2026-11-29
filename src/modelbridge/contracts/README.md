# ModelBridge Contracts

Contracts are the stable boundary between the core orchestrator, provider
adapters, platform adapters, the CLI and any future API consumers. Adapters
exchange only the data structures defined in this package.

## Modules

| Module | Schema | Contents |
| --- | --- | --- |
| `provider_v1.py` | 1 | `ProviderDescriptor`, `ProviderHealth`, `ModelDescriptor`, `ModelCapabilities`, `EndpointConfig`, capability enums |
| `platform_v1.py` | 1 | `PlatformDescriptor`, `PlatformDetection`, `ConfigurationSummary`, `PlatformInspection`, feature/mechanism enums |
| `profile_v1.py` | 1 | `ConnectionProfile` |
| `operation_v1.py` | 1 | `OperationResult`, `ConfigurationPlan`, `BackupReference`, `ValidationResult`, `VerificationResult`, phase/outcome enums |
| `compatibility_v1.py` | 1 | `CompatibilityStatus`, `CompatibilityFinding`, `CompatibilityAssessment` |
| `agent_v1.py` | 1 | `AgentDescriptor`, `AgentHealth`, `AgentRegistration`, `AgentCapability`, `AgentCommunicationMessage`, agent enums |
| `context_v1.py` | 1 | `ContextPackage`, `ContextTransfer`, `TransformationRecord`, context enums |
| `workflow_v1.py` | 1 | `WorkflowDefinition`, `TaskDefinition`, `Checkpoint`, `WorkflowExecutionRecord`, workflow enums |

## Versioning policy

- Every serialized contract declares a `schema_version` field, currently `1`
  across all modules.
- Breaking changes (removing fields, changing semantics, changing enum values)
  require a new module (`foo_v2.py`) plus an entry in `docs/decisions/`
  describing the migration. Additive optional fields with safe defaults MAY be
  added to version 1.
- Pydantic models are frozen and reject unknown fields (`extra="forbid"`), so
  schema drift fails loudly instead of being silently ignored.

## Invariants

- **No secrets.** No structure in this package may carry credential values.
  `ConnectionProfile.credential_ref` is an opaque reference resolved through
  secure storage; values that look like raw secrets are rejected at validation.
- **No invented defaults for capabilities.** Missing capability information is
  `CapabilityState.UNKNOWN`, never an assumed `SUPPORTED`/`UNSUPPORTED`.
- **Model identifiers are verbatim.** `ModelDescriptor.model_id` is exactly what
  the provider reports and must be passed back unmodified.
- **Redaction at the boundary.** `message`/`diagnostics`/`preview_lines` fields
  are populated by components that already redacted their input (see
  `modelbridge.security.redaction`).

## Testing

Contract behaviour is covered in `tests/contract/` (validation, serialization
round-trips, secret rejection, schema-version enforcement).
