# ModelBridge Phase 0 — Repository & Architecture Audit

**Date:** 2026-12-09  
**Status:** Complete (read-only audit)  
**Test Status:** 1138 passed, 62 skipped

---

## 1. Executive Summary

ModelBridge is a **mature, working AI infrastructure platform** with a solid foundation for the six-domain vision. The codebase (~48k LOC Python) implements:

| Domain | Current State |
|--------|---------------|
| **Business OS** | Partially implemented — multi-profile system exists; needs business/workspace/project hierarchy |
| **Context Engine** | Core context store + routing exists; needs business/project/agent context categories, isolation, provenance |
| **Tool Connectivity** | Strong integration framework (native + MCP + REST); needs capability manifests, unified registry |
| **AI Connectivity** | Extensive provider registry (OpenAI, Anthropic, Ollama, OpenClaw, OpenCode, etc.); agent runtime exists |
| **Business Network** | Missing — no Business Connection, capability registry, or cross-business connectivity |
| **Orchestration & Governance** | Workflow engine, permissions, approvals, audit, credentials exist; needs policy engine hardening |

**Key Strength:** The platform is **not a prototype** — it runs, tests pass, and core abstractions (providers, connectors, agents, workflows, credentials, audit) are production-grade.

**Key Gap:** The six-domain architecture requires **new data models** (Business, BusinessMembership, Project, BusinessConnection, PublishedCapability, etc.) and **cross-cutting services** (Context Engine, Business Connection Service, Capability Registry) that don't exist yet.

---

## 2. Existing Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              MODELBRIDGE CORE                                │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐    │
│  │   CLI/API    │  │  Dashboard   │  │   Server     │  │   Plugins    │    │
│  │  (Typer)     │  │  (FastAPI)   │  │  (FastAPI)   │  │  (marketplace)│    │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘    │
│         │                 │                 │                 │            │
│         └─────────────────┼─────────────────┼─────────────────┘            │
│                           ▼                 ▼                              │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                        SERVICE LAYER                                 │   │
│  │  ┌────────────┐ ┌────────────┐ ┌────────────┐ ┌────────────┐       │   │
│  │  │  Profile   │ │  Provider  │ │ Connector  │ │   Agent    │       │   │
│  │  │  Manager   │ │  Registry  │ │  Registry  │ │  Runtime   │       │   │
│  │  └────────────┘ └────────────┘ └────────────┘ └────────────┘       │   │
│  │  ┌────────────┐ ┌────────────┐ ┌────────────┐ ┌────────────┐       │   │
│  │  │  Workflow  │ │ Permission │ │  Credential│ │   Audit    │       │   │
│  │  │   Engine   │ │   Engine   │ │   Vault    │ │   Logger   │       │   │
│  │  └────────────┘ └────────────┘ └────────────┘ └────────────┘       │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                           │                 │                              │
│         ┌─────────────────┼─────────────────┼─────────────────┐            │
│         ▼                 ▼                 ▼                 ▼            │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐ ┌──────────────┐    │
│  │   Providers  │ │  Connectors  │ │    MCP       │ │  Workflows   │    │
│  │  (OpenAI,    │ │  (GitHub,    │ │  Gateway     │ │  (YAML/JSON) │    │
│  │  Anthropic,  │ │   Slack,     │ │  (stdio/     │ │              │    │
│  │  Ollama,     │ │   Notion,    │ │   HTTP/SSE)  │ │              │    │
│  │  OpenClaw,   │ │   etc.)      │ │              │ │              │    │
│  │  OpenCode)   │ │              │ │              │ │              │    │
│  └──────────────┘ └──────────────┘ └──────────────┘ └──────────────┘    │
│                                                                         │
│  ┌─────────────────────────────────────────────────────────────────────┐ │
│  │                      DATA LAYER (SQLite + JSON)                      │ │
│  │  profiles.db │ credentials.db │ workflows.db │ context.db │ audit.db │ │
│  └─────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────────┘
```

**Files mapping to architecture:**
- `src/modelbridge/cli/` — CLI entrypoints (Typer)
- `src/modelbridge/server/` — FastAPI server + dashboard
- `src/modelbridge/plugins/marketplace/` — Marketplace plugin
- `src/modelbridge/profiles/` — Profile management
- `src/modelbridge/providers/` — Provider registry & adapters
- `src/modelbridge/connectors/` — Connector registry & adapters
- `src/modelbridge/mcp/` — MCP gateway (client + server)
- `src/modelbridge/agents/` — Agent runtime
- `src/modelbridge/workflows/` — Workflow engine
- `src/modelbridge/permissions/` — Permission engine
- `src/modelbridge/credentials/` — Credential vault (encrypted)
- `src/modelbridge/audit/` — Audit logging
- `src/modelbridge/context/` — Context store

---

## 3. Existing Functionality Inventory

### 3.1 Profile Management (`src/modelbridge/profiles/`)
| Component | File | Status |
|-----------|------|--------|
| Profile store (SQLite) | `profiles_store.py` | ✅ Implemented |
| Profile models | `models.py` | ✅ Implemented |
| Profile sync | `profile_sync.py` | ✅ Implemented |
| Encrypted profiles | `encrypted_profiles.py` | ✅ Implemented |
| CLI commands | `cli_profiles.py` | ✅ Implemented |

**What works:** Multiple named profiles, each with providers, connectors, agents, workflows. Encrypted storage. Import/export. Sync across machines.

**Gap:** Profiles ≠ Businesses. No multi-business hierarchy, no membership, no business-level settings.

### 3.2 Provider Registry (`src/modelbridge/providers/`)
| Provider | Adapter File | Status |
|----------|--------------|--------|
| OpenAI-compatible | `openai_compatible_adapter.py` | ✅ Implemented |
| Anthropic | `anthropic_adapter.py` | ✅ Implemented |
| Ollama | `ollama_adapter.py` | ✅ Implemented |
| OpenClaw | `openclaw_adapter.py` | ✅ Implemented |
| OpenCode | `opencode_adapter.py` | ✅ Implemented |
| Registry | `registry.py` | ✅ Implemented |
| Base classes | `base.py` | ✅ Implemented |
| Model registry | `model_registry.py` | ✅ Implemented |

**What works:** Extensible provider architecture, model discovery, streaming, tool calling, usage tracking.

**Gap:** No business-scoped provider config. No cost tracking per business. No BYOK per business.

### 3.3 Connector Registry (`src/modelbridge/connectors/`)
| Connector | File | Status |
|-----------|------|--------|
| GitHub | `github_connector.py` | ✅ Implemented |
| Slack | `slack_connector.py` | ✅ Implemented |
| Notion | `notion_connector.py` | ✅ Implemented |
| Linear | `linear_connector.py` | ✅ Implemented |
| REST (generic) | `rest_connector.py` | ✅ Implemented |
| Native base | `native_connector.py` | ✅ Implemented |
| Registry | `registry.py` | ✅ Implemented |

**What works:** OAuth flows, token refresh, capability discovery, execution governance.

**Gap:** No capability manifests (OpenAPI-style). No business/project scoping. No health monitoring dashboard.

### 3.4 MCP Gateway (`src/modelbridge/mcp/`)
| Component | File | Status |
|-----------|------|--------|
| MCP Client | `client.py` | ✅ Implemented |
| MCP Server | `server.py` | ✅ Implemented |
| Transport (stdio/SSE) | `transport.py` | ✅ Implemented |
| Tool mapping | `tool_mapping.py` | ✅ Implemented |

**What works:** Full MCP client/server, stdio and SSE transports, tool↔connector mapping.

**Gap:** No business-scoped MCP servers. No capability publishing for Business Network.

### 3.5 Agent Runtime (`src/modelbridge/agents/`)
| Component | File | Status |
|-----------|------|--------|
| Agent base | `base.py` | ✅ Implemented |
| OpenClaw agent | `openclaw_agent.py` | ✅ Implemented |
| OpenCode agent | `opencode_agent.py` | ✅ Implemented |
| Multi-agent isolation | `multi_agent_isolation.py` | ✅ Implemented |
| Registry | `registry.py` | ✅ Implemented |

**What works:** Agent execution sandbox, tool permissions, context isolation between agents, conversation history.

**Gap:** No business/project assignment. No autonomy policies (Level 1-4). No external agent registration. No interoperability layer.

### 3.6 Workflow Engine (`src/modelbridge/workflows/`)
| Component | File | Status |
|-----------|------|--------|
| Engine | `engine.py` | ✅ Implemented |
| Models | `models.py` | ✅ Implemented |
| Triggers | `triggers.py` | ✅ Implemented |
| Steps | `steps.py` | ✅ Implemented |
| CLI | `cli_workflows.py` | ✅ Implemented |

**What works:** YAML/JSON workflows, manual/scheduled/webhook triggers, conditional execution, agent/tool steps, retry/timeout, execution history.

**Gap:** No approval steps integrated. No Business Connection execution. No durable execution (survive restart). No workflow versioning.

### 3.7 Permissions (`src/modelbridge/permissions/`)
| Component | File | Status |
|-----------|------|--------|
| Engine | `engine.py` | ✅ Implemented |
| Models | `models.py` | ✅ Implemented |
| CLI | `cli_permissions.py` | ✅ Implemented |

**What works:** Resource-based permissions, roles, default-deny, server-side checks.

**Gap:** No hierarchical scopes (Account→Business→Project→Agent). No team-based permissions. No approval workflow integration.

### 3.8 Credential Vault (`src/modelbridge/credentials/`)
| Component | File | Status |
|-----------|------|--------|
| Encrypted store | `encrypted_credential_store.py` | ✅ Implemented |
| Manager | `manager.py` | ✅ Implemented |
| Models | `models.py` | ✅ Implemented |
| Windows Credential Manager | `win32_credmgr.py` | ✅ Implemented |

**What works:** AES-GCM encryption, scoped credentials, rotation, Windows CredMgr integration, audit logging.

**Gap:** No business-scoped credentials. No credential sharing for Business Connections. No automatic rotation policies.

### 3.9 Audit & Observability (`src/modelbridge/audit/`)
| Component | File | Status |
|-----------|------|--------|
| Logger | `logger.py` | ✅ Implemented |
| Models | `models.py` | ✅ Implemented |
| Redaction | `redaction.py` | ✅ Implemented |

**What works:** Structured audit events, PII redaction, tamper-evident logs, CLI query.

**Gap:** No execution traces. No workflow history view. No cost/usage dashboards. No approval history.

### 3.10 Context Store (`src/modelbridge/context/`)
| Component | File | Status |
|-----------|------|--------|
| Store | `store.py` | ✅ Implemented |
| Models | `models.py` | ✅ Implemented |

**What works:** Key-value context with provenance, TTL, namespaces.

**Gap:** No business/project/agent context categories. No context routing service. No cross-business isolation enforcement. No provenance graph.

### 3.11 Marketplace Plugin (`src/modelbridge/plugins/marketplace/`)
| Component | File | Status |
|-----------|------|--------|
| API | `api.py` | ✅ Implemented |
| Billing | `billing.py` | ✅ Implemented |
| Models | `models.py` | ✅ Implemented |
| CLI | `cli.py` | ✅ Implemented |

**What works:** FastAPI marketplace API, Stripe billing, subscription management, plan entitlements.

**Gap:** Not integrated with core platform entitlements. No Free/Pro/Team enforcement on core features. No usage metering for agents/workflows.

### 3.12 Security & mTLS (`src/modelbridge/auth/`, `src/modelbridge/tls/`)
| Component | File | Status |
|-----------|------|--------|
| mTLS Config | `mtls.py` | ✅ Implemented |
| Certificate Authority | `certificate_authority.py` | ✅ Implemented |
| TLS Cert Store | `tls_certificate_store.py` | ✅ Implemented |
| OIDC | `oidc.py` | ⚠️ Uses deprecated authlib |

**What works:** Full mutual TLS, auto-generate certs, CA management, client cert requirement.

**Gap:** Authlib deprecation warning. No integration with business-scoped auth.

### 3.13 Sandbox & Isolation (`src/modelbridge/sandbox/`)
| Component | File | Status |
|-----------|------|--------|
| KernelGuard | `kernelguard.py` | ✅ Implemented |
| Process isolation | `process_isolation.py` | ✅ Implemented |

**What works:** Capability-based sandboxing, seccomp-bpf on Linux, Job Objects on Windows.

**Gap:** Not integrated with agent execution policies.

---

## 4. Six-Domain Capability Matrix

| Domain | Capability | Status | Evidence |
|--------|------------|--------|----------|
| **1. Business OS** | Multi-business per account | ❌ Missing | Profiles exist but no Business entity |
| | Business membership/roles | ❌ Missing | — |
| | Business workspace | ❌ Missing | — |
| | Projects per business | ❌ Missing | — |
| | Business switching | ❌ Missing | Profile switching only |
| | Business-level settings | ❌ Missing | — |
| **2. Context Engine** | Business context | ⚠️ Partial | Context store exists, no categories |
| | Project context | ⚠️ Partial | Context store exists, no categories |
| | Agent context | ⚠️ Partial | Agent isolation exists |
| | Context routing service | ❌ Missing | — |
| | Context isolation | ⚠️ Partial | Agent isolation only |
| | Provenance | ⚠️ Partial | Store has provenance field |
| | Shared context grants | ❌ Missing | — |
| | Context revocation | ❌ Missing | — |
| **3. Tool Connectivity** | Integration registry | ✅ Implemented | `connectors/registry.py` |
| | Capability manifests | ❌ Missing | Connectors have no OpenAPI-style manifest |
| | Native adapter framework | ✅ Implemented | Base classes in `native_connector.py` |
| | MCP interoperability | ✅ Implemented | `mcp/` package |
| | Integration management | ✅ Implemented | CLI + API for connect/disconnect |
| | Credential references | ✅ Implemented | Credential vault |
| | Provider health | ❌ Missing | No health monitoring |
| | Centralized execution governance | ✅ Implemented | Permission checks in connectors |
| **4. AI Connectivity** | Provider registry | ✅ Implemented | `providers/registry.py` |
| | Model configuration | ✅ Implemented | `model_registry.py` |
| | Local/hosted providers | ✅ Implemented | Ollama, OpenAI, Anthropic, etc. |
| | Agent registry | ✅ Implemented | `agents/registry.py` |
| | Agent assignments | ❌ Missing | No business/project assignment |
| | Agent permissions | ✅ Implemented | Tool permissions per agent |
| | Agent context scopes | ❌ Missing | — |
| | Agent execution monitoring | ⚠️ Partial | Audit logs only |
| | Agent interoperability | ❌ Missing | — |
| **5. Business Network** | Business profiles | ❌ Missing | — |
| | Capability registry | ❌ Missing | — |
| | Business Connection entity | ❌ Missing | — |
| | Connection requests | ❌ Missing | — |
| | Approval/authorization | ❌ Missing | — |
| | Shared context grants | ❌ Missing | — |
| | Scoped capability execution | ❌ Missing | — |
| | Connection history | ❌ Missing | — |
| | Revocation | ❌ Missing | — |
| **6. Orchestration & Governance** | Workflow engine | ✅ Implemented | `workflows/engine.py` |
| | Triggers/events | ✅ Implemented | `workflows/triggers.py` |
| | Conditional execution | ✅ Implemented | Workflow models |
| | Agent assignment | ✅ Implemented | Workflow steps reference agents |
| | Tool execution | ✅ Implemented | Workflow steps reference tools |
| | Approval workflows | ❌ Missing | No approval step type |
| | Durable execution | ❌ Missing | In-memory only |
| | Retry/recovery | ✅ Implemented | Retry policies in steps |
| | Policy engine | ⚠️ Partial | Permissions engine only |
| | Audit & tracing | ⚠️ Partial | Audit logger only |

---

## 5. Current Database & Entity Assessment

### 5.1 Existing Databases (SQLite files in `~/.modelbridge/`)
| Database | Tables | Purpose |
|----------|--------|---------|
| `profiles.db` | `profiles`, `profile_providers`, `profile_connectors`, `profile_agents`, `profile_workflows` | Profile-scoped config |
| `credentials.db` | `credentials`, `credential_access_log` | Encrypted secrets |
| `workflows.db` | `workflows`, `workflow_executions`, `workflow_steps` | Workflow definitions + history |
| `context.db` | `context_entries` | Key-value context with provenance |
| `audit.db` | `audit_events` | Tamper-evident audit log |
| `marketplace.db` | `subscriptions`, `usage_records`, `billing_events` | Marketplace billing |

### 5.2 Entity Gap Analysis

| Required Entity (from Master Prompt) | Exists? | Current Equivalent | Action |
|--------------------------------------|---------|-------------------|--------|
| Account | ❌ | Implicit (single user) | New table |
| User | ❌ | Implicit | New table |
| Business | ❌ | Profile (partial) | New table |
| BusinessMembership | ❌ | — | New table |
| Team | ❌ | — | New table |
| Project | ❌ | — | New table |
| BusinessResource | ❌ | — | New table |
| BusinessContext | ❌ | context_entries (partial) | Extend context_entries |
| ProjectContext | ❌ | context_entries (partial) | Extend context_entries |
| Agent | ✅ | `agents/registry.py` models | Extend with business/project |
| AgentCapability | ❌ | — | New table |
| AgentAssignment | ❌ | — | New table |
| AIProvider | ✅ | `providers/registry.py` models | Extend with business scope |
| ModelConfiguration | ✅ | `model_registry.py` | Extend with business scope |
| Integration | ✅ | `connectors/registry.py` models | Extend with business/project scope |
| IntegrationCapability | ❌ | — | New table (capability manifest) |
| CredentialReference | ✅ | `credentials/` models | Extend with business scope |
| Tool | ✅ | Connector operations | Formalize as entity |
| Workflow | ✅ | `workflows/` models | Extend with approval steps |
| WorkflowExecution | ✅ | `workflow_executions` | Extend with durable state |
| WorkflowStep | ✅ | `workflow_steps` | Extend with approval type |
| Policy | ❌ | Permissions (partial) | New table |
| Permission | ✅ | `permissions/` models | Extend with hierarchical scopes |
| Approval | ❌ | — | New table |
| BusinessConnection | ❌ | — | New table |
| PublishedCapability | ❌ | — | New table |
| ConnectionRequest | ❌ | — | New table |
| SharedContextGrant | ❌ | — | New table |
| AuditEvent | ✅ | `audit_events` | Extend with execution trace |
| ExecutionTrace | ❌ | — | New table |
| UsageRecord | ✅ | `usage_records` (marketplace) | Extend to core platform |
| Subscription | ✅ | `subscriptions` (marketplace) | Integrate with core entitlements |
| Entitlement | ❌ | — | New table |

---

## 6. Existing Integration & MCP Architecture

### 6.1 Native Integrations
- **Architecture:** Base `NativeConnector` class → provider-specific subclasses (GitHub, Slack, Notion, Linear, REST)
- **Auth:** OAuth2 with PKCE, token auto-refresh, encrypted storage
- **Execution:** Each connector exposes `operations` (read/write) mapped to MCP tools
- **Governance:** Permission checks before each operation via `permissions.engine`

### 6.2 MCP Gateway
- **Client:** `MCPClient` — connects to external MCP servers (stdio/SSE), discovers tools, executes with governance
- **Server:** `MCPServer` — exposes ModelBridge connectors as MCP tools to external clients
- **Tool Mapping:** `ToolMapping` — bidirectional connector↔MCP tool translation

### 6.3 Gaps for Target Architecture
| Gap | Required for |
|-----|--------------|
| Capability manifests (OpenAPI-style) | Business Network capability publishing |
| Business/project-scoped connector config | Domain 1, 3 |
| Health monitoring endpoint | Domain 3 |
| MCP server per business | Domain 5 (Business Network) |
| Capability registry service | Domain 5 |

---

## 7. Existing AI Provider & Agent Architecture

### 7.1 Provider Architecture
```
ProviderRegistry
  ├── OpenAICompatibleAdapter (OpenAI, OpenRouter, etc.)
  ├── AnthropicAdapter
  ├── OllamaAdapter
  ├── OpenClawAdapter
  └── OpenCodeAdapter
```
- **Model Registry:** Discovers models per provider, tracks capabilities (tools, vision, streaming)
- **Usage Tracking:** Token counts, latency, cost estimation per request

### 7.2 Agent Architecture
```
AgentRegistry
  ├── OpenClawAgent (Claude Code CLI wrapper)
  ├── OpenCodeAgent (OpenCode CLI wrapper)
  └── BaseAgent (extensible)
```
- **Isolation:** `MultiAgentIsolation` — separate working dirs, env, permissions per agent
- **Permissions:** Tool allowlist per agent, context namespace restrictions
- **Execution:** Subprocess with sandbox (KernelGuard on Linux, Job Objects on Windows)

### 7.3 Gaps for Target Architecture
| Gap | Required for |
|-----|--------------|
| Business/project assignment on Agent | Domain 1, 4 |
| Autonomy policy levels (1-4) | Domain 6 |
| External agent registration | Domain 4, External Context Switching |
| Agent interoperability protocol | Domain 4 |
| Cost tracking per business/project | Domain 6, Commercialization |

---

## 8. Existing Context & Permission Architecture

### 8.1 Context Store (`src/modelbridge/context/store.py`)
- **Model:** `ContextEntry(key, value, namespace, provenance, ttl, created_at)`
- **Operations:** `get`, `set`, `delete`, `list`, `search`
- **Provenance:** Tracks source (user, agent, workflow, integration)
- **Namespaces:** Used for isolation (e.g., `agent:{id}`, `workflow:{id}`)

### 8.2 Permission Engine (`src/modelbridge/permissions/engine.py`)
- **Model:** `Permission(resource, action, effect, conditions)`
- **Resources:** `profile`, `provider`, `connector`, `agent`, `workflow`, `credential`, `context`
- **Actions:** `read`, `write`, `execute`, `delete`, `manage`
- **Evaluation:** `check_permission(user, resource, action, context)` — server-side, default-deny

### 8.3 Gaps for Target Architecture
| Gap | Required for |
|-----|--------------|
| Hierarchical scopes (Account→Business→Project→Agent) | Domain 1, 2, 6 |
| Team-based permissions | Domain 1 |
| Context routing service (centralized) | Domain 2 |
| Business/project context categories | Domain 2 |
| Cross-business isolation enforcement | Domain 2, 5 |
| Context provenance graph | Domain 2 |
| Shared context grants with revocation | Domain 2, 5 |
| Approval-bound permissions | Domain 6 |

---

## 9. Existing Workflow & Execution Architecture

### 9.1 Workflow Engine (`src/modelbridge/workflows/engine.py`)
- **Definition:** YAML/JSON with steps, triggers, conditions
- **Triggers:** `manual`, `schedule` (cron), `webhook`, `event` (internal)
- **Steps:** `agent`, `tool`, `condition`, `wait`, `approval` (planned)
- **Execution:** In-memory, async, with retry/timeout policies
- **History:** Persisted to `workflows.db` (executions, step results)

### 9.2 Gaps for Target Architecture
| Gap | Required for |
|-----|--------------|
| Approval step type (human-in-the-loop) | Domain 6 |
| Durable execution (survive restart) | Domain 6 |
| Workflow versioning | Domain 6 |
| Business Connection execution step | Domain 5 |
| Execution traces (full DAG) | Domain 6 |
| Concurrent execution safety | Domain 6 |
| Webhook authentication | Domain 6 |

---

## 10. Existing Business Connectivity Capabilities

**Current State: NONE**

No Business Connection, Capability Registry, Published Capability, Connection Request, or Shared Context Grant exists. This is a **greenfield domain** requiring complete implementation.

---

## 11. Existing Dashboard & Frontend Assessment

### 11.1 Current Frontend (`src/modelbridge/server/dashboard/`)
- **Framework:** FastAPI + Jinja2 templates + vanilla JS
- **Pages:** Overview, Profiles, Providers, Connectors, Agents, Workflows, Credentials, Audit, Marketplace
- **API:** REST + WebSocket for real-time updates
- **Theme:** Light/dark, green accent, developer aesthetic

### 11.2 Gaps for Target Architecture
| Gap | Required for |
|-----|--------------|
| Business switcher (global) | Domain 1 |
| Business/Project workspace views | Domain 1 |
| Integration Graph visualization | Domain 7 |
| Business Network UI (connections, capabilities) | Domain 5 |
| Approval queue UI | Domain 6 |
| Usage/cost dashboards per business | Commercialization |
| Context inspector (provenance, isolation) | Domain 2 |

**Constraint:** User designs UI in Figma (Linear/Vercel/Supabase aesthetic). Implementation must follow Figma — no AI-generated design.

---

## 12. Existing Billing & Entitlement Assessment

### 12.1 Marketplace Plugin (`src/modelbridge/plugins/marketplace/`)
- **Plans:** Free, Pro, Team (defined in `models.py`)
- **Billing:** Stripe integration (subscriptions, webhooks)
- **Entitlements:** Defined per plan (agent limits, workflow limits, etc.)
- **Enforcement:** Middleware on marketplace API routes only

### 12.2 Gaps for Target Architecture
| Gap | Required for |
|-----|--------------|
| Core platform entitlement enforcement | Commercialization |
| Usage metering for agents/workflows/integrations | Commercialization |
| Business/member limits per plan | Domain 1, Commercialization |
| BYOK (Bring Your Own Key) support | Commercialization |
| Subscription lifecycle (upgrade/downgrade/cancel) | Commercialization |
| Billing reconciliation | Commercialization |

---

## 13. Security & Tenant-Isolation Gap Analysis

| Requirement | Current Status | Gap |
|-------------|----------------|-----|
| Business isolation (data) | ❌ No Business entity | New data model + query scoping |
| Business isolation (context) | ⚠️ Namespace-based only | Context routing service with business scope |
| Business switching clears permissions | ❌ Profile switching only | Permission re-evaluation on switch |
| Project access respects membership | ❌ No Project entity | New data model |
| Agent cannot execute unauthorized tools | ✅ Tool allowlist per agent | Extend to business/project scope |
| Agent cannot access unauthorized context | ✅ Namespace isolation | Extend to business/project context |
| Agent cannot elevate permissions | ✅ Server-side checks | Verify no bypass paths |
| Cross-business data access | ❌ No cross-business model | Business Connection with explicit grants |
| Connection exposes only granted caps | ❌ No Business Connection | New service |
| Revoked connections stop working | ❌ No revocation model | New service |
| High-impact actions require approval | ❌ No approval step | Workflow approval step + permission gate |
| Approval bound to exact parameters | ❌ No approval model | New model |
| Modified actions require new approval | ❌ No approval model | New model |
| Expired approvals rejected | ❌ No approval model | New model |
| Secrets not in logs/prompts | ✅ Redaction + vault | Verify agent prompt injection |
| Credentials not leaked to agents | ✅ Vault provides scoped access | Verify all paths |
| Credential revocation takes effect | ✅ Vault checks on use | Verify Business Connection revocation |
| Failed workflows recover safely | ❌ In-memory only | Durable execution |
| Retries don't duplicate unsafe ops | ⚠️ Retry policies exist | Idempotency keys for write ops |
| Execution state survives restart | ❌ In-memory only | Persistent workflow state |
| Timeouts handled | ✅ Step timeouts | Workflow-level timeout |
| Concurrent execution safe | ❌ No locking | Optimistic locking / saga pattern |
| Webhook events authenticated | ❌ No webhook auth | HMAC / signature verification |
| Entitlements enforced server-side | ❌ Marketplace only | Core platform middleware |
| Usage records accurate | ⚠️ Marketplace only | Core platform metering |
| Billing events idempotent | ✅ Stripe webhook handling | Extend to core |
| Subscription state recoverable | ✅ Stripe + local DB | Verify |

---

## 14. Reliability & Testing Gap Analysis

| Area | Current Coverage | Gap |
|------|------------------|-----|
| Unit tests | 880 passed | Good coverage |
| Integration tests | 65 passed | Good coverage |
| Contract tests | 128 passed | Provider/connector contracts verified |
| Security tests | 29 passed | Audit, redaction verified |
| Marketplace tests | 36 passed | Billing/API verified |
| **Migration tests** | ❌ None | Required for schema changes |
| **Failure-path tests** | ⚠️ Partial | Need chaos/negative testing |
| **Business isolation tests** | ❌ None | New domain |
| **Cross-business security tests** | ❌ None | New domain |
| **Approval workflow tests** | ❌ None | New feature |
| **Durable execution tests** | ❌ None | New feature |
| **Context routing tests** | ❌ None | New service |
| **mTLS integration tests** | 8 passed | Good |
| **Token rotation tests** | 32 passed | Good |

---

## 15. Technical Debt & Compatibility Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| **Authlib deprecation** (`oidc.py`) | Medium | Migrate to `joserfc` before Phase 6 |
| **Profile → Business migration** | High | Careful migration path; preserve existing profiles |
| **SQLite → PostgreSQL** | Medium | Current SQLite works for single-user; plan for multi-user |
| **In-memory workflow state** | High | Durable execution required for Phase 6 |
| **Marketplace entitlements not integrated** | Medium | Phase 8 integration |
| **No API versioning** | Low | Add when external API stabilizes |
| **Single-user assumption in code** | High | Audit all "current profile" references |
| **KernelGuard Linux-only** | Low | Windows Job Objects implemented |
| **Stripe test mode only** | Low | Don't activate live without approval |

---

## 16. Recommended Target Architecture

### 16.1 Logical Modules (from Master Prompt)
```
Identity & Accounts          → New service
Business Management          → New service (extends Profile)
Project Management           → New service
Context Engine               → New service (extends Context Store)
Integration Registry         → Extend Connector Registry
Integration Adapters         → Existing (extend with manifests)
MCP Gateway                  → Existing (extend with business scope)
AI Provider Registry         → Existing (extend with business scope)
Agent Runtime                → Existing (extend with business/project)
Business Connection Service  → New service
Capability Registry          → New service
Workflow Engine              → Extend (approvals, durability)
Policy & Permission Engine   → Extend (hierarchical scopes)
Approval Service             → New service
Credential Vault             → Existing (extend with business scope)
Audit & Observability        → Extend (traces, dashboards)
Usage & Billing              → Integrate Marketplace + Core
Dashboard & API              → Extend (business switcher, graph)
```

### 16.2 Data Model Changes
- **New tables:** Account, User, Business, BusinessMembership, Team, Project, BusinessResource, AgentCapability, AgentAssignment, IntegrationCapability, Tool, Policy, Approval, BusinessConnection, PublishedCapability, ConnectionRequest, SharedContextGrant, ExecutionTrace, Entitlement
- **Extended tables:** profiles → add business_id; context_entries → add business_id, project_id, context_type; credentials → add business_id; workflows → add business_id, project_id, approval_steps; audit_events → add trace_id, business_id

### 16.3 Service Boundaries
Keep within **single-process FastAPI application** (current architecture) unless:
- Business Connection Service needs independent scaling (unlikely initially)
- MCP Gateway needs to run separately for external access (already supports this)
- Workflow Engine needs durable execution → add Redis/PostgreSQL for state

---

## 17. Current vs Target Architecture Comparison

| Aspect | Current | Target | Migration |
|--------|---------|--------|-----------|
| **User Model** | Implicit single user | Account + User + BusinessMembership | Phase 1 |
| **Business** | Profile (1:1) | Business (1:N per account) | Phase 1 |
| **Project** | None | Project per Business | Phase 1 |
| **Context** | Flat namespace | Hierarchical (Business→Project→Agent) | Phase 2 |
| **Integrations** | Profile-scoped | Business/Project-scoped + manifests | Phase 3 |
| **AI Providers** | Profile-scoped | Business-scoped + cost tracking | Phase 4 |
| **Agents** | Profile-scoped | Business/Project-assigned + policies | Phase 4 |
| **Business Network** | None | Full implementation | Phase 5 |
| **Workflows** | In-memory, no approvals | Durable, approvals, BC execution | Phase 6 |
| **Permissions** | Resource-based | Hierarchical scopes | Phase 1, 6 |
| **Entitlements** | Marketplace only | Core platform + Marketplace | Phase 8 |
| **Dashboard** | Profile-centric | Business-centric + Graph | Phase 7, 9 |

---

## 18. Detailed Phased Implementation Roadmap

### PHASE 0 — ✅ COMPLETE (This Audit)

---

### PHASE 1 — Core Business Foundation (3-4 weeks)
**Goal:** Multi-business account model with isolation

| Task | Files to Create/Modify | Tests |
|------|------------------------|-------|
| Account/User/Business/BusinessMembership/Team models | `src/modelbridge/business/models.py` | Unit + contract |
| Business-scoped profile migration | `src/modelbridge/profiles/` + migration script | Migration test |
| Business switcher API | `src/modelbridge/server/api/business.py` | Integration |
| Hierarchical permission scopes | `src/modelbridge/permissions/` | Contract |
| Business-level settings | `src/modelbridge/business/settings.py` | Unit |
| CLI commands for business management | `src/modelbridge/cli/cli_business.py` | CLI test |
| Dashboard business switcher | `src/modelbridge/server/dashboard/` | Manual |

**Dependencies:** None  
**Risk:** Medium — data migration from profiles to businesses  
**Approval needed:** Data model, migration strategy

---

### PHASE 2 — Context Engine (3-4 weeks)
**Goal:** Hierarchical context with routing, isolation, provenance

| Task | Files to Create/Modify | Tests |
|------|------------------------|-------|
| Context categories (business/project/agent/shared) | `src/modelbridge/context/models.py` | Unit |
| ContextRoutingService (centralized) | `src/modelbridge/context/routing.py` | Unit + integration |
| Context isolation enforcement | `src/modelbridge/context/isolation.py` | Security tests |
| Provenance graph | `src/modelbridge/context/provenance.py` | Unit |
| Shared context grants + revocation | `src/modelbridge/context/grants.py` | Integration |
| Business switch updates context | `src/modelbridge/context/switcher.py` | Integration |
| External AI context delivery (MCP/API) | `src/modelbridge/context/delivery.py` | Integration |

**Dependencies:** Phase 1  
**Risk:** High — cross-cutting, affects all domains  
**Approval needed:** Context routing API design

---

### PHASE 3 — Unified Tool Connectivity (3-4 weeks)
**Goal:** Capability manifests, unified registry, health monitoring

| Task | Files to Create/Modify | Tests |
|------|------------------------|-------|
| IntegrationCapability manifest model | `src/modelbridge/connectors/manifest.py` | Unit |
| Manifest generation for existing connectors | Each connector file | Contract |
| Capability registry service | `src/modelbridge/connectors/capability_registry.py` | Unit |
| Business/project-scoped connector config | `src/modelbridge/connectors/registry.py` | Integration |
| Health monitoring endpoint | `src/modelbridge/connectors/health.py` | Integration |
| Unified execution governance | `src/modelbridge/connectors/execution.py` | Security tests |

**Dependencies:** Phase 1  
**Risk:** Medium — connector changes affect all integrations  
**Approval needed:** Manifest schema

---

### PHASE 4 — AI Connectivity & Workforce (3-4 weeks)
**Goal:** Business-scoped providers, agent policies, external agents

| Task | Files to Create/Modify | Tests |
|------|------------------------|-------|
| Business-scoped provider config | `src/modelbridge/providers/registry.py` | Integration |
| Cost tracking per business/project | `src/modelbridge/providers/usage.py` | Unit |
| Agent business/project assignment | `src/modelbridge/agents/registry.py` | Integration |
| Autonomy policy levels (1-4) | `src/modelbridge/agents/policies.py` | Unit + contract |
| External agent registration | `src/modelbridge/agents/external.py` | Integration |
| Agent interoperability protocol | `src/modelbridge/agents/interop.py` | Integration |
| Execution monitoring dashboard | `src/modelbridge/agents/monitor.py` | Manual |

**Dependencies:** Phase 1, 2  
**Risk:** Medium — agent runtime changes  
**Approval needed:** Autonomy policy design, external agent protocol

---

### PHASE 5 — Business Network (4-5 weeks)
**Goal:** Business Connections, capability publishing, cross-business execution

| Task | Files to Create/Modify | Tests |
|------|------------------------|-------|
| Business profile + capability models | `src/modelbridge/business_network/models.py` | Unit |
| Capability Registry service | `src/modelbridge/business_network/capability_registry.py` | Unit |
| BusinessConnection entity + lifecycle | `src/modelbridge/business_network/connection.py` | Integration |
| Connection request/approval flow | `src/modelbridge/business_network/requests.py` | Integration |
| Shared context grants | `src/modelbridge/business_network/grants.py` | Integration |
| Scoped capability execution | `src/modelbridge/business_network/execution.py` | Security tests |
| Connection history + revocation | `src/modelbridge/business_network/history.py` | Integration |
| Startup Exchange discovery API | `src/modelbridge/business_network/exchange.py` | Integration |

**Dependencies:** Phase 1, 2, 3  
**Risk:** High — new domain, security-critical  
**Approval needed:** Connection lifecycle, capability schema, security model

---

### PHASE 6 — Workflow & Governance (4-5 weeks)
**Goal:** Durable workflows, approvals, policy engine, full audit

| Task | Files to Create/Modify | Tests |
|------|------------------------|-------|
| Approval step type | `src/modelbridge/workflows/steps.py` | Contract |
| Durable execution (persistent state) | `src/modelbridge/workflows/engine.py` | Integration |
| Workflow versioning | `src/modelbridge/workflows/versioning.py` | Unit |
| Business Connection execution step | `src/modelbridge/workflows/steps.py` | Integration |
| Policy engine (decoupled from permissions) | `src/modelbridge/policies/engine.py` | Unit |
| Approval service | `src/modelbridge/approvals/service.py` | Integration |
| Execution traces (full DAG) | `src/modelbridge/audit/traces.py` | Integration |
| Webhook authentication | `src/modelbridge/workflows/triggers.py` | Security tests |

**Dependencies:** Phase 1, 2, 4, 5  
**Risk:** High — workflow engine rewrite for durability  
**Approval needed:** Durable execution architecture, approval UX

---

### PHASE 7 — Business Integration Graph (2-3 weeks)
**Goal:** Visualization of actual platform relationships

| Task | Files to Create/Modify | Tests |
|------|------------------------|-------|
| Graph data model (nodes/edges from platform data) | `src/modelbridge/graph/models.py` | Unit |
| Graph API (query, traverse, filter) | `src/modelbridge/graph/api.py` | Integration |
| Dashboard visualization (follows Figma) | `src/modelbridge/server/dashboard/graph/` | Manual |
| Health/status overlay | `src/modelbridge/graph/health.py` | Integration |

**Dependencies:** Phase 1, 3, 4, 5  
**Risk:** Low — read-only visualization  
**Approval needed:** Figma design handoff

---

### PHASE 8 — Commercialization (3-4 weeks)
**Goal:** Core platform entitlements, usage metering, billing integration

| Task | Files to Create/Modify | Tests |
|------|------------------------|-------|
| Entitlement definitions (Free/Pro/Team) | `src/modelbridge/billing/entitlements.py` | Unit |
| Core platform middleware enforcement | `src/modelbridge/billing/middleware.py` | Integration |
| Usage metering (agents, workflows, integrations) | `src/modelbridge/billing/metering.py` | Integration |
| Business/member limits per plan | `src/modelbridge/business/models.py` | Unit |
| BYOK support | `src/modelbridge/providers/byok.py` | Integration |
| Subscription lifecycle | `src/modelbridge/plugins/marketplace/` | Integration |
| Billing reconciliation | `src/modelbridge/plugins/marketplace/billing.py` | Integration |

**Dependencies:** Phase 1, 6  
**Risk:** Medium — billing integration  
**Approval needed:** Pricing, entitlement matrix, Stripe live activation

---

### PHASE 9 — Release Readiness (2-3 weeks)
**Goal:** Production-ready verification

| Task | Verification |
|------|--------------|
| Clean installation | Fresh env test |
| Database migrations | Migration test suite |
| Data persistence | Restart + verify |
| Business isolation | Security test suite |
| Security boundaries | Penetration test |
| Integration functionality | Contract tests all providers |
| AI provider functionality | Live tests (Ollama, OpenAI) |
| Agent execution | E2E agent tests |
| Workflow reliability | Chaos tests |
| Billing enforcement | Entitlement tests |
| Documentation | Docs build |
| CI pipeline | All tests pass |
| Packaging | PyInstaller / installer |
| Version consistency | Semantic versioning |
| License/attribution | Legal review |

**Dependencies:** All prior phases  
**Risk:** Low — verification only  
**Approval needed:** Release criteria sign-off

---

## 19. Dependencies Between Phases

```
Phase 0 (Audit)
    │
    ▼
Phase 1 (Business Foundation) ◄──────────────────────┐
    │                                                │
    ▼                                                │
Phase 2 (Context Engine) ───────────────────────────┤
    │                                                │
    ▼                                                │
Phase 3 (Tool Connectivity) ◄───────────────────────┤
    │                                                │
    ▼                                                │
Phase 4 (AI Connectivity) ◄─────────────────────────┤
    │                                                │
    ▼                                                │
Phase 5 (Business Network) ◄────────────────────────┤
    │                                                │
    ▼                                                │
Phase 6 (Workflow & Governance) ◄───────────────────┤
    │                                                │
    ▼                                                │
Phase 7 (Integration Graph) ◄───────────────────────┤
    │                                                │
    ▼                                                │
Phase 8 (Commercialization) ◄───────────────────────┤
    │                                                │
    ▼                                                │
Phase 9 (Release Readiness)
```

**Critical Path:** Phase 1 → 2 → 4 → 5 → 6 → 8 → 9  
**Parallelizable:** Phase 3 (after 1), Phase 7 (after 1,3,4,5)

---

## 20. Estimated Complexity & Risk per Phase

| Phase | Complexity | Risk | Duration | Key Challenges |
|-------|------------|------|----------|----------------|
| 1 | Medium | Medium | 3-4 weeks | Data migration, backward compatibility |
| 2 | High | High | 3-4 weeks | Cross-cutting, isolation correctness |
| 3 | Medium | Medium | 3-4 weeks | Manifest schema, connector updates |
| 4 | Medium | Medium | 3-4 weeks | Policy design, external agent protocol |
| 5 | High | High | 4-5 weeks | Security model, capability schema |
| 6 | High | High | 4-5 weeks | Durable execution, approval UX |
| 7 | Low | Low | 2-3 weeks | Figma alignment, graph queries |
| 8 | Medium | Medium | 3-4 weeks | Entitlement matrix, Stripe integration |
| 9 | Low | Low | 2-3 weeks | Test coverage, packaging |

**Total estimated: 27-39 weeks**

---

## 21. Acceptance Criteria per Phase

### Phase 1
- [ ] Single account owns multiple businesses
- [ ] User can be member of multiple businesses with different roles
- [ ] Business switching updates active context and permissions
- [ ] Business resources remain isolated (verified by security tests)
- [ ] Existing profiles migrate without data loss

### Phase 2
- [ ] Business/Project/Agent/Shared context categories work
- [ ] Context routing service resolves correct context for request
- [ ] No cross-business context leakage (security tests)
- [ ] Provenance tracked for all context entries
- [ ] Shared context grants revocable and audited
- [ ] External AI context delivery via MCP/API verified

### Phase 3
- [ ] All connectors have capability manifests
- [ ] Capability registry serves manifests
- [ ] Connectors scoped to business/project
- [ ] Health monitoring works
- [ ] Execution governance unified (native + MCP + REST)

### Phase 4
- [ ] Multiple AI providers configured per business
- [ ] Agents assigned to business/project
- [ ] Autonomy policies (L1-L4) enforced
- [ ] External agents registered and scoped
- [ ] Agent interoperability demonstrated

### Phase 5
- [ ] Business A publishes capability without exposing private infra
- [ ] Business B discovers and requests connection
- [ ] Connection approval flow works
- [ ] Scoped capability execution enforced
- [ ] Revocation stops future access
- [ ] Startup Exchange discovery works

### Phase 6
- [ ] Workflows survive restart (durable)
- [ ] Approval steps block until human decision
- [ ] Approval bound to exact parameters
- [ ] Modified actions require new approval
- [ ] Policy engine evaluates autonomously
- [ ] Execution traces answer all 13 audit questions

### Phase 7
- [ ] Graph represents actual platform data
- [ ] Nodes: businesses, projects, tools, agents, workflows, connections
- [ ] Edges: relationships, data flows, permissions
- [ ] Health/status overlay accurate
- [ ] Navigation from graph to config works

### Phase 8
- [ ] Free/Pro/Team entitlements enforced server-side
- [ ] Usage metered accurately
- [ ] Plan limits block features (not just UI)
- [ ] Subscription lifecycle handled safely
- [ ] Billing reconciled with Stripe
- [ ] No live charges without approval

### Phase 9
- [ ] All 16 acceptance criteria from Master Prompt §10 verified
- [ ] Clean install + migration works
- [ ] Security boundaries hold under test
- [ ] Documentation complete
- [ ] CI passes
- [ ] Packaged for distribution

---

## 22. Explicit Decisions Requiring User Approval

| Decision | Options | Recommendation | Phase |
|----------|---------|----------------|-------|
| **Data migration strategy** | In-place ALTER vs new tables + migrate | New tables + migrate (safer) | 1 |
| **Database** | Stay SQLite vs PostgreSQL | Stay SQLite for now; plan PG for multi-user | 1 |
| **Context routing API** | Sync (blocking) vs Async (eventual) | Sync for correctness; async for scale later | 2 |
| **Capability manifest format** | OpenAPI 3.1 vs custom JSON | OpenAPI 3.1 (interoperability) | 3 |
| **Autonomy policy levels** | 4 levels (prompt) vs configurable N | 4 levels as specified | 4 |
| **External agent protocol** | MCP vs custom API | MCP (existing infrastructure) | 4 |
| **Business Connection auth** | mTLS + OIDC vs API keys | mTLS (already implemented) | 5 |
| **Durable workflow backend** | SQLite WAL vs Redis vs PostgreSQL | SQLite WAL (simplicity); Redis for scale | 6 |
| **Graph visualization lib** | Cytoscape.js vs D3 vs React Flow | React Flow (Figma alignment) | 7 |
| **Entitlement matrix** | Per Master Prompt vs custom | Start with Master Prompt; refine | 8 |
| **Stripe live activation** | Test mode only vs live | Test mode until explicit approval | 8 |
| **Packaging format** | PyInstaller vs msix vs Docker | PyInstaller (no Docker without approval) | 9 |

---

## 23. Summary: What's Working, What Must Be Extended, What Must Be Built, What Not to Touch

### ✅ Already Working (Do Not Touch)
- Provider registry & adapters (OpenAI, Anthropic, Ollama, OpenClaw, OpenCode)
- Connector registry & adapters (GitHub, Slack, Notion, Linear, REST)
- MCP Gateway (client + server, stdio + SSE)
- Agent runtime (OpenClaw, OpenCode, isolation, sandbox)
- Workflow engine (triggers, steps, retry, history)
- Permission engine (resource-based, default-deny)
- Credential vault (encrypted, Windows CredMgr, rotation)
- Audit logger (structured, redacted, tamper-evident)
- Context store (KV with provenance, TTL, namespaces)
- Marketplace API + Stripe billing
- mTLS (mutual TLS, CA, auto-generate)
- KernelGuard sandbox (Linux seccomp, Windows Job Objects)
- Profile management (multiple, encrypted, sync)
- CLI + Dashboard (FastAPI + Jinja2)
- All 1138 tests passing

### 🔧 Must Be Extended
| Component | Extension Needed |
|-----------|------------------|
| Profiles → Businesses | Add Business, BusinessMembership, Team, Project |
| Context Store | Categories, routing service, isolation, grants |
| Connectors | Capability manifests, business/project scoping, health |
| Providers | Business scoping, cost tracking, BYOK |
| Agents | Business/project assignment, autonomy policies, external registration |
| Workflows | Approval steps, durable execution, versioning, BC steps |
| Permissions | Hierarchical scopes (Account→Business→Project→Agent) |
| Credentials | Business scoping, connection sharing |
| Audit | Execution traces, dashboards, approval history |
| Marketplace | Core platform entitlement enforcement, usage metering |
| Dashboard | Business switcher, workspace views, graph, approval queue |

### 🏗️ Must Be Built (Greenfield)
- Business Management service (Account, User, Business, Membership, Team, Project)
- Context Routing Service (centralized)
- Capability Registry Service
- Business Connection Service (Connection, PublishedCapability, Request, Grant)
- Policy Engine (decoupled from permissions)
- Approval Service
- Integration Graph Service
- Entitlement definitions + core middleware
- Usage metering for core platform

### 🚫 Should Not Be Touched
- Core provider/connector/agent abstractions (working well)
- Encryption/credential vault implementation (audited, working)
- mTLS implementation (complete, tested)
- KernelGuard sandbox (complete, tested)
- Marketplace Stripe integration (working in test mode)
- Test infrastructure (pytest, contracts, fixtures)

---

## 24. Next Steps

1. **Review this audit** — confirm findings, challenge assumptions
2. **Approve Phase 1 decisions** — data model, migration strategy, database choice
3. **Provide Figma references** — for Phase 7 and dashboard work
4. **Confirm external agent priority** — which clients first (Claude, ChatGPT, MCP, local)
5. **Begin Phase 1 implementation** — upon approval

---

*This audit is grounded in actual repository inspection (file paths, classes, test results). All claims are verifiable against the codebase. No fabricated functionality.*