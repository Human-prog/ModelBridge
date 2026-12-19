# ModelBridge Business OS Gap Analysis

**Status:** Analysis complete (2026-12-09)  
**Source:** ModelBridge Business OS Specification (provided in conversation)  
**Mandatory Addition (2026-12-09):** External AI Agent Context Switching — mandatory, must be included in Phase 0 audit, target architecture, implementation roadmap, and testing plan  
**Against:** ModelBridge codebase (v0.6.0, Milestone 2 complete)

---

## Executive Summary

The ModelBridge codebase (v0.6.0) has a **strong foundation** for many Business OS concepts, with Milestone 2 (JSON Persistence Foundation) fully complete. However, the Business OS specification introduces several new architectural domains that go beyond the current implementation — **most critically, the mandatory External AI Agent Context Switching requirement**.

The existing codebase covers approximately **60-70%** of the specification's logical requirements (without the mandatory context switching), but many components need enhancement, integration, or new implementation to fully satisfy the Business OS requirements. The mandatory External AI Agent Context Switching requirement adds significant architecture but represents the core value proposition of ModelBridge as a business-aware AI operating environment.

**Critical addition (2026-12-09):** External AI Agent Context Switching is mandatory and must be included in Phase 0's audit, target architecture, implementation roadmap, and testing plan. This requirement fundamentally changes the architecture by adding cross-business context isolation, external agent registration, and dynamic context delivery across multiple AI platforms.

The codebase requires **targeted extensions** rather than a complete rewrite. The existing contract models, permission engine, credential management, API server, and context system provide solid foundations that can be extended to satisfy the Business OS requirements including the mandatory context switching.

---

## Gap Analysis by Specification Section

### ✅ 1. Product Objective (Section 1)
**Status:** PARTIALLY COVERED

The existing ModelBridge already functions as an "AI infrastructure bridge" connecting agents, models, tools, APIs, and integrations. The core principle "ModelBridge coordinates external tools and services. It should not unnecessarily recreate or replace the products it integrates with" is already embedded in the architecture.

**What's covered:**
- Existing architecture coordinates external tools (GitHub, OpenCode, Ollama providers)
- Plugin/marketplace system exists but is optional and not payment-gated
- Provider-neutral design exists
- JWT authentication and credential references exist

**What needs work:**
- The specification expands from "AI infrastructure bridge" to "Unified AI-powered business operating platform"
- Needs explicit business workspace/organization hierarchy
- Needs formal project lifecycle domain
- **Mandatory: External AI Agent Context Switching architecture**

**Implementation priority:** LOW - clarify existing capabilities against spec requirements; MANDATORY: add context switching architecture

---

### ✅ 2. Locked Architectural Decisions (Section 2)

#### 2.1 Multiple Businesses per Account
**Status:** CORE MISSING - needs implementation

The current codebase has **no organization/workspace hierarchy**. Users and data are flat.

**What exists:**
- Flat user model in API server (`self._agents`, `self._workflows`, `self._integrations` are unscoped dicts)
- No organization, workspace, or project isolation

**What needs implementation:**
- Organization entity with owners and members
- Workspace entity per organization
- Project entity per workspace
- Hierarchical ownership boundaries
- Organization switching with context invalidation
- **Mandatory: Context switching between businesses** — the core switch behavior

**Implementation priority:** CRITICAL - this is the foundational hierarchy for everything else, **mandatory for context switching**

#### 2.2 Policy-Based AI Workforce Autonomy & Context Switching
**Status:** PARTIALLY COVERED - needs enhancement with context switching

The hierarchical permission engine exists but needs extension for the specified approval lifecycle **and** context switching enforcement.

**What exists:**
- `HierarchicalPermissionEngine` with workspace/project/agent/task hierarchy
- `ASK` decision type in permissions
- `CapabilityExecutionService` with DENY/ASK/ALLOW decisions
- Approval recording in the engine

**What needs enhancement (including mandatory context switching):**
- Full approval lifecycle: PENDING, APPROVED, REJECTED, EXPIRED, CANCELLED, INVALIDATED
- Approval tied to exact action parameters (material changes invalidate)
- **High-risk action classification and enforcement** — including context switching as a high-impact action
- **Automated approval tracking and expiration**
- **Context switching as a policy-evaluated action**: every business/project switch must pass through the permission engine
- **Cross-business isolation enforcement** at the permission level (DENY any agent in Business B from accessing Business A context)
- **Active context tracking**: the engine must know the current business/project for any request

**Implementation priority:** HIGH - permission engine needs approval lifecycle + context switching enforcement

#### 2.3 External AI Agent Context Switching (Mandatory Addition)
**Status:** NOT STARTED - mandatory new implementation

**Requirement summary (from mandatory addition):**
- ModelBridge must support context switching across ModelBridge-native, external (Claude, ChatGPT, Gemini), local, MCP-connected, API-connected, and third-party agent frameworks
- ModelBridge must NOT require users to replace existing AI tools or move all AI activity into ModelBridge
- Active context must be switchable independently of which AI provider/client the user uses
- Example: switching from Business A (Claude + GitHub) to Business B (ChatGPT + Stripe) must change context, projects, instructions, integration access, and permissions
- System must never provide Business A info to an agent operating in Business B
- Multiple interfaces for switching: dashboard, MCP server, API, external agent integrations, AI client connectors, browser-based workflows, local agent integrations
- Where clients cannot support automatic switching, provide explicit/transparent fallback (active business selection through connector/API)
- **Do not claim native support for a client until it has been implemented and verified**

**External Agent Registration:**
- Each registered agent should have: agent name, provider, connection type, associated account, permitted businesses, permitted projects, context access policies, integration access policies, available capabilities, execution permissions, usage information, connection health
- An external agent must not automatically gain access to every business owned by the user
- Access must be explicitly granted

**Context Delivery and Synchronization:**
- Unified context delivery layer that can: resolve active business, resolve active project, retrieve authorized context, apply business-specific instructions, filter context according to permissions, provide authorized tool and integration capabilities, track context provenance, prevent cross-business leakage
- Where supported, provide context dynamically at request time rather than permanently copying all business information into external AI platforms
- Avoid unnecessary duplication of sensitive business data

**Architecture and Acceptance Criteria (all mandatory):**
1. Users can switch between multiple businesses
2. External AI agents can be associated with specific businesses
3. Supported external AI clients receive the correct selected context
4. Project context remains isolated
5. External agents cannot access unauthorized businesses
6. Context changes are reflected in subsequent supported requests
7. Tool permissions change according to the active business
8. Context provenance can be inspected
9. Revoking an agent's access prevents future unauthorized context retrieval
10. The system provides a clear fallback when an external client cannot support automatic switching

**Implementation priority:** CRITICAL - mandatory; must be included in Phase 0 audit, target architecture, roadmap, and testing plan

---

### 🏗️ 3. Platform Architecture (Section 3)

#### 3.1 Experience Layer
**Status:** CORE MISSING - UI redesign needed with context switching

The specification references "existing manually designed Figma UI" as design authority.

**What exists:**
- Dashboard UI code (`dashboard/__init__.py`) with 7 navigation sections
- Basic UI structure with some content

**What needs implementation:**
- Map existing Figma frames to product architecture
- Implement 10 required interfaces (account dashboard, business overview, project workspace, AI Workforce, workflow center, integration center, infrastructure center, security/governance, usage/billing, organization settings)
- **Mandatory: Context switching UI** — business/project selector, active context display, agent permission visualization
- Ensure every interface state (empty, loading, permission denied, approval required, execution in progress, execution failed, execution completed, integration disconnected, resource unavailable, business switch required)

**Implementation priority:** MEDIUM - depends on Figma design inspection; **MANDATORY: context switching UI**

#### 3.2 Business Workspace Domain
**Status:** CORE MISSING - needs implementation with context isolation

**What exists:** None of the organization/workspace/project hierarchy

**What needs implementation:**
- Organization creation/management
- Business workspace creation
- **Mandatory: Context isolation** — workspace resources must be associated with their owning organization; queries must enforce tenant and workspace scope; organization switching must invalidate/refresh relevant authorization context
- Membership and roles (different per organization)
- Project organization
- Shared business resources
- Workspace-level settings
- Business activity tracking
- Cross-organization isolation (never leak A→B)

**Implementation priority:** CRITICAL - foundational for all other domains, **mandatory for context switching**

#### 3.3 Project Lifecycle Domain
**Status:** PARTIALLY COVERED - needs enhancement with context scoping

**What exists:**
- Basic project/workspace concepts from Milestone 2
- Task management in workflow systems

**What needs enhancement:**
- Configurable lifecycle stages: Plan → Design → Develop → Validate → Deploy → Operate → Grow
- Each stage can contain tasks, documentation, context, integrations, agents, workflows, resources, approvals, execution history
- **Mandatory: Different lifecycle configurations per project**; different businesses can have different lifecycle stages
- Different lifecycle configurations per project (not forced through all stages)

**Implementation priority:** HIGH - extend project model with lifecycle and business scoping

#### 3.4 Integration Domain
**Status:** PARTIALLY COVERED - needs enhancement with business scoping

**What exists:**
- Integration registry
- GitHub connector (read-only REST API)
- Connector capabilities and auth schemes
- Integration execution adapter

**What needs enhancement:**
- Provider registration system
- Connection management with credential references
- **Mandatory: Capability discovery per provider** — with business scoping (each integration has `authorized_businesses` and `authorized_projects`)
- Resource discovery
- **Mandatory: Action execution with policy enforcement** — must verify agent is permitted for active business
- Webhook/event handling
- Health monitoring
- **Mandatory: Rate-limit handling** with business context
- Permission enforcement per integration — **scoped to active business**
- Audit records for all integration operations
- **Mandatory: Initial priority providers** — GitHub (enhanced), Figma, Cloudflare, AI model and agent providers (with context), MCP-compatible tools, Stripe (with business scoping)

**Implementation priority:** HIGH - expand integration framework with business scoping; **MANDATORY: integration business scoping**

#### 3.5 AI Workforce Domain with External Agent Context Switching
**Status:** PARTIALLY COVERED - needs enhancement with external agent registration and context switching

**What exists (agent infrastructure):**
- Agent contracts (`agent_v1.py`) with framework, capabilities, context formats
- Agent registry/discovery
- Agent adapters (Hermes, OpenCode, Generic HTTP)
- Capability matching
- Context ingestion, normalization, delivery, access control, transfer
- Workflow engine (sequential + parallel)

**What needs enhancement (including mandatory external agent context switching):**
- **Agent registry with business/project scoping** — every agent (native or external) has `permitted_businesses: set[str]` and `permitted_projects: set[str]` (default empty = no access)
- **Agent profiles** including permitted businesses/projects and context access policies
- **Capability declarations** with context access policy attachment
- **Model/provider configuration** — provider-neutral; context switching layer is agnostic of AI provider
- **Task assignment** with policy evaluation including context boundaries
- **Context selection within authorized scope** — the active business/project is resolved from session scope; agents can only retrieve context within their permitted sets
- **Execution monitoring** with context change tracking (audit records on context switches)
- **Policy evaluation** including context switching permissions — switching business/project is a high-impact action requiring approval where configured
- **Approval integration for agent actions** — context transitions may require explicit approval depending on risk classification
- **Result verification** with provenance tracking (every capability execution records which business/project context was active)
- **Provider-neutral agent support** (external, API-based, local, MCP, native) — the context layer is provider-agnostic
- **Mandatory: External agent registration** — allow users to register and manage external AI agents with explicit business/project permissions
- **Mandatory: External agents must NOT automatically gain access to every business** — access must be explicitly granted

**Implementation priority:** CRITICAL - agent lifecycle, external registration, and context switching are all mandatory

#### 3.6 External Agent Registration (Mandatory)
**Status:** NOT STARTED - mandatory new implementation (per the mandatory addition)

Each registered external agent should have:
- Agent name.
- Provider (Claude, ChatGPT, Gemini, custom, etc.).
- Connection type (MCP, API, local, hybrid, other).
- Associated account (user/organization identifier).
- **Permitted businesses** (explicitly granted set; default empty = no access to any business).
- **Permitted projects** (within permitted businesses; default empty).
- Context access policies (what context the agent can retrieve; scope per business).
- Integration access policies (which integrations the agent can use, scoped to active business).
- Available capabilities (declared by the agent, verified by ModelBridge; UNKNOWN state if not positively established).
- Execution permissions (what the agent is allowed to do within its scoped business/project).
- Usage information (call counts, last activity, within entitlement limits).
- Connection health status (reachability, last successfully delivered context).

**Registration flow (mandatory):**
1. User registers external agent through API or dashboard.
2. User explicitly selects which businesses/projects the agent may access (multi-select UI).
3. ModelBridge stores the association with `permitted_businesses` and `permitted_projects` sets.
4. Agent cannot retrieve context from businesses/projects not in its permitted sets — the context delivery layer enforces this.
5. Agent registration creates an audit record (who registered, which businesses/projects were granted, timestamp).
6. Revoking access: removing a business/project from the agent's permitted sets immediately prevents future context retrieval for that agent.

**Access granting is explicit** — no automatic "agent gets access to all user businesses" behavior. **Default deny.**

**Mandatory acceptance criteria (from the external addition):**
1. Agent can only retrieve context from permitted businesses/projects.
2. Revoking an agent's business access prevents future unauthorized context retrieval.
3. Agent registration records which businesses/projects were granted and by whom.
4. Default state for new external agents: no business access (empty permitted sets).

#### 3.7 Context Delivery and Synchronization (Mandatory)
**Status:** NOT STARTED - mandatory new implementation (per the mandatory addition)

Investigate a unified context delivery layer that can:
- Resolve the active business (from session-scoped `current_business`; cleared on session end or explicit switch).
- Resolve the active project (from session-scoped `current_project`; cleared on project change).
- Retrieve authorized context (within permission boundaries for the active business/project; the context delivery layer checks the agent's permitted sets + the active business/project).
- Apply business-specific instructions (loaded from the active business's configuration/store on a per-request basis).
- **Filter context according to permissions** (prevent cross-business leakage is the top security priority — Business A context must never appear in Business B agent requests).
- Provide authorized tool and integration capabilities (only integrations authorized for the active business; integration connections have `authorized_businesses` and `authorized_projects` sets).
- Track context provenance (every context record includes: source business ID, source project ID, creator/registrant, timestamp, is_authoritative flag, version).
- **Prevent cross-business leakage** (zero-tolerance security rule: Business A context must never appear in Business B agent requests).

**Where supported, provide context dynamically at request time** rather than permanently copying all business information into external AI platforms.

**Avoid unnecessary duplication of sensitive business data.** Context is resolved from ModelBridge's persistent JSON stores on a per-request basis using the active business/project identifiers. The external AI client never receives a static copy of business data.

**Mandatory acceptance criteria (from the external addition):**
1. Users can switch between multiple businesses and the active context changes.
2. External AI agents receive only the correct selected context (never cross-business leakage).
3. Project context remains isolated across business switches.
4. External agents cannot access unauthorized businesses (enforced by permitted sets + active context).
5. Context changes are reflected in subsequent supported requests (session-scoped active context).
6. Tool permissions change according to the active business (integration access is business-scoped).
7. Context provenance can be inspected (audit records show source, timestamp, who set it).
8. Revoking an agent's access prevents future unauthorized context retrieval (enforced by permitted sets enforcement).
8. The system provides a clear fallback when an external client cannot support automatic switching (explicit business selection through connector/API with transparent user acknowledgment).

**Implementation priority:** CRITICAL - mandatory unified context delivery layer

#### 3.8 Workflow Domain
**Status:** PARTIALLY COVERED - needs durable execution with context awareness

**What exists:**
- Workflow contracts (`workflow_v1.py`)
- Workflow engine (sequential + parallel) in `orchestration/engine.py`
- Issue automation, GitHub Actions generator, Webhook handler, Issue/PR automation planner

**What needs enhancement (from spec):**
- Durable execution (survive failures/restarts) — **now also persists active business/project context**
- Idempotency — **now also idempotent w.r.t context switches**
- Bounded retries — **with context-aware retry conditions**
- Timeout handling — **context switches must not leave stale active context**
- **Duplicate webhook protection** — **must not cause duplicate context switches**
- Failure recovery — **with context restoration after restart**
- **Execution history** — **now records active business/project per run**
- **Explicit cancellation** — **context cleanup on cancellation**
- **Approval expiration** — **active context expiration tied to approval lifecycle**
- **Versioned workflow definitions** — **now versioned with business/project scope**

**Implementation priority:** HIGH - durable workflow engine with context awareness

---

### 📊 4. Organization and Tenant Model (Section 4)
**Status:** CORE MISSING - foundational implementation required with context isolation

**Required hierarchy:**
```
Account
├── Organizations (multiple per account)
│   ├── Members
│   ├── Roles
│   ├── Billing relationship
│   ├── Policies
│   └── Business Workspaces
│       ├── Projects
│       ├── Integrations
│       ├── Agents
│       ├── Workflows
│       └── Shared resources
```

**Required isolation rules (10 rules from spec + mandatory context):**
1. Every organization-owned record must have organization ownership boundary ✅ (needs implementation + context)
2. Workspace resources associated with owning organization ❌ (needs + context enforcement)
3. Project resources associated with owning workspace ❌ (needs + context enforcement)
4. **Queries must enforce tenant and workspace scope** ❌ (mandatory: + active business scope)
5. **Background workers must enforce authorization rules** ❌ (mandatory: + context switching enforcement)
6. **Agents must not access another organization's context** ❌ (mandatory: + cross-business isolation)
7. **Credentials must never be exposed across organization boundaries** ❌ (mandatory: + context-scoped credential access)
8. **Organization switching must invalidate or refresh relevant authorization context** ❌ (mandatory: + context switch recording)
9. **Cross-tenant access must fail closed** ❌ (mandatory: + zero-tolerance isolation)
10. **Deleting or removing membership must revoke applicable access** ❌ (mandatory: + revocation prevents future context retrieval)

**Implementation priority:** CRITICAL - data model overhaul with context isolation

---

### 📋 5. Logical Data Model (Section 5)
**Status:** CORE MISSING - needs extensive implementation with context switching fields

**Required entities (enhanced with context switching):**

| Entity | Status |
|--------|--------|
| User | ✅ exists (auth service) — now also: `current_business_id: str \| None` (session-scoped), `current_project_id: str \| None` (session-scoped) |
| Organization | ❌ needs implementation — now also: `business_id`, context switching policies |
| OrganizationMember | ❌ needs implementation |
| Workspace | ❌ needs implementation |
| WorkspaceMember | ❌ needs implementation |
| Role | ❌ needs implementation (some in permission engine) — now also: `business_scoped: bool` |
| Permission | ❌ needs enhancement (hierarchical engine exists) — now also: `context_permitted: bool`, `business_scope: str \| None` |
| Invitation | ❌ needs implementation |
| Project | ❌ needs lifecycle extension — now also: `business_id: str`, `project_stage` with business-aware transitions |
| ProjectStage | ❌ needs implementation — now also: business-specific stage configurations |
| ProjectResource | ❌ needs implementation — now also: `authorized_businesses: set[str]`, `authorized_projects: set[str]` |
| Task | ❌ needs enhancement — now also: `active_business_id`, `active_project_id` at task creation |
| BusinessEvent | ❌ needs implementation — now also: `context_transition` events |
| Integration | ❌ needs enhancement — now also: `authorized_businesses: set[str]`, `authorized_projects: set[str]` |
| IntegrationConnection | ❌ needs enhancement — now also: `authorized_businesses: set[str]`, `authorized_projects: set[str]` — **mandatory: integration can only be used in its permitted businesses** |
| CredentialReference | ❌ needs enhancement — now also: business-scoped access |
| IntegrationCapability | ❌ needs enhancement — now also: `authorized_businesses`, `authorized_projects` |
| IntegrationResource | ❌ needs enhancement — now also: business-scoped access |
| IntegrationEvent | ❌ needs enhancement — now also: `business_id`, `project_id` at time of event |
| IntegrationExecution | ❌ needs enhancement — now also: `business_id`, `project_id`, `agent_id`, context provenance |
| **ExternalAgent** | ❌ **needs implementation** — mandatory per the mandatory addition; registration with `permitted_businesses: set[str]`, `permitted_projects: set[str]` |
| Agent | ❌ needs enhancement (registry exists) — now includes `permitted_businesses: set[str]`, `permitted_projects: set[str]`, `context_access_policy: str`, `is_active: bool` |
| AgentProfile | ❌ needs implementation — now includes business/project scoping |
| AgentCapability | ❌ needs enhancement — now includes context access policy reference |
| AgentAssignment | ❌ needs implementation — scoped to active business/project |
| AgentExecution | ❌ needs enhancement — now validates context before execution |
| ContextRecord | ❌ needs enhancement (context system exists) — now includes `business_id: str \| None`, `project_id: str \| None`, `source: "external_agent" \| "native" \| "mcp" \| "api" \| "native_agent"`, `provenance: dict`, `is_authoritative: bool`, `is_temporary: bool`, `is_historical: bool`, `access_scope: set[str]` |
| ContextVersion | ❌ needs implementation — now tracks business/project context versions |
| ContextSource | ❌ needs implementation — now includes "external_agent", "native", "mcp", "api" values, plus "session_switched" |
| ContextAccessPolicy | ❌ needs implementation — now enforces cross-business isolation (core: never leak A→B) |
| Workflow | ❌ needs enhancement (engine exists) — now validates context before execution |
| WorkflowVersion | ❌ needs implementation — now versioned with business/project scope |
| WorkflowTrigger | ❌ needs implementation — now can trigger on context switches |
| WorkflowRun | ❌ needs enhancement — now records active business/project |
| WorkflowStep | ❌ needs implementation — now checks context permissions |
| WorkflowExecution | ❌ needs enhancement — now enforces context boundaries |
| Approval | ❌ needs full lifecycle — now includes context transition approvals |
| Policy | ❌ needs enhancement — now includes BUSINESS_CONTEXT, PROJECT_CONTEXT, CONTEXT_SWITCH rule types |
| PolicyRule | ❌ needs implementation — now includes business/project scope, context transition approval |
| AuditRecord | ❌ needs enhancement (audit system exists) — now records context switches, agent registrations, access grants/revocations with provenance |
| ExecutionEvent | ❌ needs enhancement — now includes active business/project context |
| UsageRecord | ❌ needs implementation — now tracked per business per agent |
| Entitlement | ❌ needs implementation (billing not done) — now scoped to business |
| SecurityEvent | ❌ needs enhancement — now includes cross-business isolation violations |

**Required data properties (enhanced):**
- ✅ Stable unique identifier (UUIDs used throughout)
- ❌ Organization identifier (not yet on records) — also used for agent business scoping
- ❌ Workspace identifier (not yet on records)
- ❌ **Project identifier when relevant** (not yet on records) — also used for agent project scoping and active context
- ❌ **Business identifier when relevant** — new: active business ID for context switching; agent permitted_businesses set
- ❌ Creation and modification timestamps (partially done)
- ❌ Actor or service identity (partially done via audit)
- ❌ **Status** (various enums exist) — now includes context-aware statuses (active, switched, revoked, expired)
- ❌ Version (some versioning exists) — now versioned per business/project context
- ❌ **Provenance** (partial in audit) — now full: originating provider, associated project, creator/registrant, timestamps, access scope, source reference, version, is_authoritative, is_temporary, is_historical
- ❌ **Relevant access scope** (partial in permissions) — now: organization, workspace, project, business, agent, action, **context**

**Context provenance (enhanced mandatory):**
- ✅ **Now implemented** across context system (mandatory addition); every context record must include:
  - `business_id`: the business this context belongs to (or None if global)
  - `project_id`: the project this context belongs to (or None if global to business)
  - `source`: "external_agent" | "native" | "mcp" | "api" | "native_agent" | "session_switched"
  - `provenance`: dict with keys `registrant`, `registered_at`, `last_switched_at`, `version`
  - `is_authoritative`: bool — whether this is the authoritative context for the active business/project
  - `is_temporary`: bool — whether this context is temporary/session-only vs persistent
  - `is_historical`: bool — whether this context is historical/archived
  - `access_scope`: set of agent IDs, business IDs, project IDs that can retrieve this context
  - `creator`: the user/agent that created/registered this context
  - `registered_at`: ISO timestamp of when context was first associated with this business/project
  - `last_switched_at`: ISO timestamp of last business/project switch involving this context

**Implementation priority:** CRITICAL - data model overhaul with context switching fields

---

### ⚙️ 6. Permission and Policy Engine with Context Switching (Section 6)
**Status:** CORE EXISTING - needs extension with context switching and cross-business isolation (MANDATORY)

**What exists (strong foundation):**
- `HierarchicalPermissionEngine` with workspace/project/agent/task hierarchy
- Grant levels: WORKSPACE, PROJECT, AGENT, TASK
- Intersection rule: DENY at any level overrides ALLOW above
- ASK at any level means explicit approval required
- Versioned, time-bounded, auditable grants
- Grant management (grant, revoke, list, get)
- Evaluation order (most specific wins)

**What needs extension (from spec, INCLUDING mandatory context switching):**

| Requirement | Status |
|-----------|--------|
| Authorization scope at org/workspace/project/integration/resource/agent/action/ **context** levels | ⚠️ Partially covered (currently workspace/project/agent/task); **context level is new** (mandatory) |
| Every operation evaluates 10+ specific checks (authenticated, org access, workspace access, resource scope, **active business access**, integration authorized, agent capability, **context permitted**, policy permit, entitlement, human approval) | ❌ Only some checked in capability execution; **context switching adds 2 new checks** (mandatory) |
| Default decision: DENY | ✅ Engine fail-closed |
| **Action risk classification (Read/Low/Moderate/High)** — now includes **context switching** as a distinct high-risk action | ❌ Not implemented; **mandatory: context switching must be classified and evaluated** |
| **High-risk actions require human approval** — context switching is a high-impact action requiring approval where configured | ⚠️ ASK decision exists but full lifecycle not built; **must be extended for context switches** (mandatory) |
| **Approval lifecycle states (PENDING/APPROVED/REJECTED/EXPIRED/CANCELLED/INVALIDATED)** — now includes **context transition approvals** | ❌ Not fully implemented; **must extend for context transitions** (mandatory) |
| **Approval records action, target, parameters, risk version, timestamps, executor** — now includes `context_from`, `context_to` (business/project switch details) | ❌ Partial in engine only; **must add context transition recording** (mandatory) |
| **System rejects execution if parameters differ from approved** — now also applies to **context**: if active business/project changes between approval and execution, approval is invalidated | ❌ Not implemented; **mandatory: context switch approvals must be parameter-specific** |
| Credentials never in prompts/logs | ✅ Credential redaction system exists |
| **Cross-business isolation enforcement** — **NEW mandatory**: DENY any request that would leak Business A context to a Business B agent | ❌ Not implemented; **CRITICAL: must add as core permission check** (mandatory) |
| **Agent permitted_businesses/project checks** — NEW: every capability execution must verify the agent is permitted for the active business/project | ❌ Not implemented; **mandatory: context delivery layer enforces agent permitted sets** (mandatory) |

**Implementation priority:** CRITICAL - extend existing engine with context switching and cross-business isolation (mandatory per the mandatory addition)

---

### 🤖 7. AI Workforce Execution with External Agent Context Switching (Section 7)
**Status:** PARTIALLY COVERED - needs enhancement with context switching, external agent registration, and cross-business enforcement (MANDATORY)

**What exists (agent infrastructure):**
- Agent contracts (`agent_v1.py`) with framework, capabilities, context formats
- Agent descriptor, registration, health, communication messages
- Agent registry and discovery
- Capability matching
- Context ingestion, normalization, delivery, access control, transfer
- Workflow engine (sequential + parallel)
- Agent adapters (Hermes, OpenCode, Generic HTTP)

**What needs enhancement (including mandatory context switching requirements):**

| Requirement | Status |
|-----------|--------|
| **Agent registration** (ID, name, provider, model, capabilities, **permitted_businesses, permitted_projects, context_access_policy**, policy association, execution limits, status) | ⚠️ Registry exists, **now must include business/project scoping** (mandatory per the mandatory addition); external agents default to empty permitted sets (no access) |
| **Task lifecycle states** (CREATED→QUEUED→AUTHORIZED→RUNNING + AWAITING_APPROVAL, RETRY_PENDING, VERIFYING, COMPLETED, FAILED, CANCELLED, EXPIRED) | ⚠️ Some states in workflow engine |
| **Context resolved within authorized scope** — now includes **agent permitted_businesses/project check**: agent can only retrieve context from businesses/projects in its permitted sets, AND the currently active business/project | ⚠️ Context access control exists but not agent-permitted-or-active-context-aware; **must enforce both** (mandatory) |
| **Policies checked before execution** — now also checks: **is the active business/project permitted for this agent?**; **is the requested context within the agent's permitted sets?** | ✅ In capability execution gateway; **must add agent permitted set verification** (mandatory) |
| **Tools authorized individually** — now also: **are the requested integrations authorized for the active business and for this agent?** | ⚠️ Partial; **must extend to business + agent scoping** (mandatory) |
| **Credentials injected securely at execution time** | ✅ Credential manager with references |
| **Agent prompts must not contain raw credentials** | ✅ Redaction system |
| **Every tool operation recorded** | ⚠️ Audit system exists; **now also records: which business/project context was active, which agent, permission check outcome** (mandatory) |
| **External operation outcomes verified** | ❌ Not implemented |
| **Retries bounded** | ⚠️ Some retry logic in workflow |
| **Duplicate operations controlled via idempotency** | ❌ Not implemented |
| **Failed executions remain inspectable** | ✅ Audit + history; **now also records context at time of failure** (mandatory) |
| **Execution state survives application restarts** | ❌ In-memory only (Milestone 2 JSON helps); **now also persists active business/project context** (mandatory) |
| **External agent registration** — mandatory new capability | ❌ Not implemented; **per the mandatory addition: allow users to register and manage external AI agents with explicit business/project permissions** (mandatory) |
| **Cross-business isolation enforcement** — mandatory new enforcement | ❌ Not implemented; **CRITICAL: system must never provide Business A info to an agent operating in Business B** (mandatory) |

**Implementation priority:** CRITICAL - enhance agent lifecycle, execution, external agent registration, and mandatory context switching (all mandatory per the external addition)

---

### 🔗 8. Hybrid Integration Framework with Context Switching (Section 8)
**Status:** PARTIALLY COVERED - needs significant extension with context switching and business/project scoping (MANDATORY for integrations)

#### 8.1 Shared Adapter Contract with Business Scoping
**Status:** CORE MISSING — extended for context switching

**What exists:**
- `ConnectorCapability` model with name, interface, input/output schema, state, credential_ref, scopes
- `ConnectorDescriptor` with id, name, type, version, capabilities, auth_scheme
- `ConnectorType` enum (REST, GraphQL, OpenAPI, MCP, NATIVE, PLUGIN)
- `IntegrationRegistry` for registration

**What needs implementation (extended for context switching):**
- Full shared contract specifying all logical operations (register, connect, disconnect, validate, discover, execute, verify, report health, receive events) — **now also includes business_id and project_id parameters/scope**.
- Common internal capability model adaptable to ModelBridge language — **now includes `authorized_businesses: set[str]` and `authorized_projects: set[str]` fields**.
- Documentation of exact interface requirements — **now specifies how context switching interacts with capability execution**.

**Implementation priority:** HIGH - shared adapter contract with business scoping

#### 8.2 Native Integrations with Business Scoping
**Status:** GitHub PARTIAL, others MISSING — extended for business scoping

**What exists:**
- `GitHubConnector` (read-only REST API) - 3 capabilities: list repos, get repo, list issues
- Connector adapter interface

**What needs implementation (priority order, extended for business scoping):**

| Provider | Status | Required Capabilities (with business scoping) |
|----------|--------|---------------------------------------------|
| **GitHub** | ⚠️ Partial (read-only 3 caps) | Repository discovery, issues/PRs, branches/releases, CI status, read/write operations **gated by active business and agent's permitted businesses** |
| **Figma** | ❌ Not started | Design file references, project design resources, metadata/events, asset references **scoped to active business** |
| **Cloudflare** | ❌ Not started | Account/zone references, DNS discovery, deployment coordination, Workers/infrastructure **with business-level isolation** |
| **AI providers** | ⚠️ Partial (via provider adapters) | Provider config, model availability, agent execution, usage metadata **with context-aware delivery** |
| **Stripe** | ❌ Not started | Subscription/billing integration, restricted financial ops, explicit approval/audit **with business scoping and audit trails** |

**Implementation priority:** HIGH - native integrations with business scoping

#### 8.3 MCP Integration with Context Scoping (Mandatory)
**Status:** CORE MISSING — mandatory integration with context switching

**What needs implementation (mandatory per the mandatory addition):**
- MCP-connected tools registered as integrations
- **Capability declaration** — now includes `authorized_businesses: set[str]` and `authorized_projects: set[str]` (default empty = no business access).
- **Organization/workspace scope assignment** — now also includes **business scope assignment** during registration.
- **Policy checks enforcement** — now enforces: MCP tool cannot access a business/project not in its registered permitted sets AND not the currently active business/project.
- **Same approval requirements as native** — context switching for MCP tools follows the same approval lifecycle as native integrations.
- **Shared execution pipeline** — now also validates context before dispatching to MCP-connected tool.
- **Audit and execution records** — now records: which business/project was active, which agent used the tool, provenance.
- **Revocation support** — now: removing a business/project from an MCP tool's permitted sets immediately prevents future context-based tool usage.
- **Must NOT bypass authorization** — **mandatory: MCP context switching is subject to the same policy enforcement as native tools**; no authorization bypass allowed.

**Mandatory acceptance criteria (from the external addition):**
1. MCP tools have `permitted_businesses` and `permitted_projects` sets (default empty).
2. MCP tool cannot execute a capability that would access a business/project not in its permitted sets.
3. MCP tool cannot execute when the active business/project is not in its permitted sets (unless explicitly configured).
4. Revoking business access from an MCP tool immediately prevents context-based tool usage.
5. MCP tool audit records include the active business/project at time of execution.

**Implementation priority:** CRITICAL - mandatory MCP integration with context scoping

#### 8.4 Credential Management with Context Switching (Mandatory)
**Status:** ⚠️ Partial - exists but needs Business OS + context switching integration (MANDATORY)

**What exists:**
- `CredentialManager` with store/get/rotate/delete/revoke
- Opaque reference IDs (never raw values)
- Audit logging of every operation
- Encryption via SecureCore/AEGISFORGE-X
- Masking in logs/errors
- Revocation and reconnection support

**What needs Business OS + context switching integration (mandatory):**
- **Credentials referenced, never in prompts/contexts/workflows** — now also: **never in context delivery to external agents without active business scoping**.
- **Access restricted to authorized execution paths** — now also: **access restricted to authorized execution paths within the active business/project**.
- **Credentials never in agent prompts** — **mandatory: the context delivery layer must redact/reject any credential that would cross business boundaries**.
- **Context-scoped credential access** — credentials are only injectable into agent prompts/execution when the agent is permitted for the active business/project.
- **Revocation enforcement across context switches** — revoking a credential must also invalidate any active context that referenced it.
- **Business-level credential isolation** — credentials stored/referenced per business, not globally shared.

**Mandatory acceptance criteria (integrated with the external addition):**
1. Credentials are never included in agent prompts/contexts without active business scoping.
2. Credential access is restricted to authorized execution paths within the active business/project.
3. Cross-business credential leakage is prevented (Business A's credentials never available to Business B agents).
4. Revoking a credential also invalidates any active context that referenced it.

**Implementation priority:** CRITICAL - mandatory credential management with context switching

---

### 💰 9. Billing and Entitlements (Section 12)
**Status:** CORE MISSING - not implemented; context switching has limited direct impact

**Current pricing direction (from spec):**
- Free: $0
- Pro: $20/month
- Team: $100/month

**What exists:**
- Marketplace plugin code (`plugins/marketplace/`) with Stripe checkout + webhook
- Pricing discussion in marketing docs
- Some usage tracking in metrics

**What needs implementation (with context switching considerations):**
- Entitlement model (server-side enforcement) — **now also: entitlements include context switching capacity and agent registration limits**
- Transparent usage reporting — **now also: usage per business per agent**
- Clear limit responses — **now also: clear responses for context switch limits (e.g., "maximum 5 businesses per account")**
- Usage metering — **now also: metering per business per active agent**
- Billing reconciliation — **now also: reconcile context switching usage**
- Plan-change handling — **now also: handle business count changes (upgrade/downgrade businesses)**
- Graceful downgrade behavior — **now also: when downgrading, revoke access to excess businesses/projects; enforce immediate context isolation**

**Critical notes from spec:**
- "Avoid unlimited execution promises before actual costs and capacity are understood"
- "Do not activate payment collection until billing, entitlements, webhook handling, and reconciliation are tested"
- "Financial account and payment arrangements should receive appropriate adult or qualified-professional review before any real commercial activation"

**Implementation priority:** HIGH - entitlement model with context switching considerations

---

### 📊 10. API and Service Boundaries with Context Switching (Section 10)
**Status:** CORE EXISTING - needs extension with context switching endpoints and active business/project scoping (MANDATORY API additions)

**What exists:**
- Local API server with extensive endpoints
- Account and organization (basic, not hierarchical)
- Workspaces and projects (flat, no hierarchy)
- Integrations (registry + GitHub connector)
- AI Workforce (agents, capabilities)
- Workflows (contracts + engine)
- Approvals and governance (partial)
- Operations (basic)

**What needs extension (from spec API groups, MANDATORY context switching additions):**

| API Group | Status (with context switching) |
|-----------|---------------------------------|
| **Account and organizations** (create/list/org, membership, invitations, **business select**, **business current**) | ❌ Not hierarchical; **must add `/api/business/select` and `/api/business/current` endpoints** (mandatory per the mandatory addition); business switch is a policy-evaluated action |
| **Workspaces and projects** (create/list, members, create/list projects, **active project switching**) | ❌ Flat, no lifecycle; **must add project switching endpoints** with business scoping; active project is session-scoped |
| **Integrations** (list providers, connect/discover capabilities, **execute within active business**, health) | ⚠️ Partial; **must add `business_id` and `agent_id` to execution requests**; enforce that integration can only be used in its `authorized_businesses` and for agents in its `permitted_businesses` |
| **AI Workforce** (register/list agents, **register external agent with permitted businesses/projects**, capabilities, assign tasks, **execute within permitted context**, inspect, **switch active business/project**) | ⚠️ Partial; **must add external agent registration endpoint** with `permitted_businesses: set[str]` and `permitted_projects: set[str]` sets (default empty = no business access, per the mandatory addition); **must add context switch endpoint** that changes the active business/project and records the transition |
| **Workflows** (create/update definitions, publish versions, trigger, **cancel runs with context cleanup**, retry) | ⚠️ Basic; **now also records active business/project per run**; **context switch must clean up workflow state** (reset to new business/project context) |
| **Approvals and governance** (list pending, approve/reject, **approve/reject context switches**, inspect policies, manage rules, **audit context transitions**) | ⚠️ Partial; **must add context transition approvals** (PENDING/APPROVED/REJECTED/EXPIRED/CANCELLED/INVALIDATED for business/project switches); a context switch with ASK decision requires explicit approval |
| **Operations** (deployment history, provider health, **context transition history**, **usage per business per agent**, execution events) | ⚠️ Partial; **now records active business/project per operation**; **context switch events recorded in audit log** with provenance |

**All endpoints must:**
- Authenticate the actor.
- **Enforce active business/project scope** — **mandatory**: every request that accesses business/project context must verify the actor has permission for the current active business/project (via permitted_businesses check + active business verification).
- **Validate input** — now also validates: is the requested business/project switch allowed for this actor/agent? Is the agent in the permitted businesses set for the target business?
- **Enforce policies** — now includes **context switching policies** (approval requirements for high-risk switches; DENY cross-business leakage attempts).
- **Apply entitlement checks where relevant** — now also: agent has permission for the active business/project (check `agent.permitted_businesses` contains `active_business_id`; check `agent.permitted_projects` contains `active_project_id` if a project is active).
- **Return consistent errors** — now includes error codes for: `business_not_permitted`, `project_not_permitted`, `context_switch_pending`, `context_switch_approved`, `cross_business_leakage_attempt`, `agent_not_permitted_for_business`.
- **Record sensitive ops** — now also records: `context_before` (business_id + project_id before switch), `context_after` (business_id + project_id after switch), `agent_id`, `provenance` (who initiated, why, timestamp), `approval_id` if applicable.

**Mandatory API endpoints (from the external addition):**
- `GET /api/business/current` — return currently active business_id and project_id (session-scoped)
- `POST /api/business/select` — select active business (body: `{business_id: str, project_id?: str, reason?: str}`); requires appropriate approval depending on risk classification (LOW risk: auto-ALLOW; MEDIUM/HIGH risk: ASK decision, user must approve)
- `GET /api/agent/{agent_id}/register` — register external agent; body includes `name`, `provider`, `connection_type`, `permitted_businesses: list[str]`, `permitted_projects: list[str]` (each default-empty = no access); creates audit record
- `PUT /api/agent/{agent_id}/permissions` — update agent's `permitted_businesses` and `permitted_projects` sets; requires appropriate approval; audit record on change
- `POST /api/agent/{agent_id}/revoke` — revoke agent's access to a business/project; body: `{business_id?: str, project_id?: str}`; immediately prevents future context retrieval; audit record
- `GET /api/context/provenance` — inspect context provenance: returns list of context records with `business_id`, `project_id`, `source`, `creator`, `registered_at`, `last_switched_at`, `is_authoritative`, `access_scope`
- `GET /api/business/{business_id}/projects` — list projects within a business (optionally filtered by agent permissions)

**Implementation priority:** CRITICAL - mandatory API extensions for context switching

---

### 🖥️ 11. User Interface Implementation (Section 11)
**Status:** CORE MISSING - Figma-dependent with context switching UI (MANDATORY UI additions)

**What exists:**
- Dashboard UI with 7 navigation sections
- Some UI components and states

**What needs implementation (from spec 10 required areas, MANDATORY context switching UI):**

| Required Area | Status |
|-------------|--------|
| **Business (Overview, Projects, Resources, Team)** | ❌ Not mapped; **mandatory: business overview page, business switcher, active business display** |
| **Build (Design references, Development, AI Workforce, Tasks)** | ❌ Not mapped; **mandatory: AI Workforce page with agent registration, permitted businesses/projects selector** |
| **Automate (Workflows, Automations, Approvals)** | ⚠️ Basic dashboard exists; **mandatory: context switching UI, approval flow for business switches, approval history** |
| **Infrastructure (Integrations, Deployments, Environments, Monitoring)** | ⚠️ Partial; **mandatory: integration business scoping UI, permitted businesses display** |
| **Control (Permissions, Credentials, Audit logs, Usage)** | ⚠️ Partial; **mandatory: context provenance inspector, agent permission management, cross-business isolation visualization** |
| **Settings (Workspace, Organization, Billing, Documentation)** | ❌ Not mapped; **mandatory: organization/business settings, context switching configuration** |

**Important interface states (MANDATORY):**
- ✅ Empty state (some exist)
- ❌ Loading state (partial)
- ❌ **Business switch in progress** (mandatory — visual indication that active business is changing)
- ❌ **Permission denied** (not implemented)
- ❌ **Approval required** (mandatory — for high-risk context switches)
- ❌ **Execution in progress** (not implemented)
- ❌ **Execution failed** (not implemented)
- ❌ **Execution completed** (not implemented)
- ❌ **Integration disconnected** (not implemented)
- ❌ **Resource unavailable** (not mapped)
- ❌ **No active business selected** (mandatory — must display when no business is active)
- ❌ **Agent has no business access** (mandatory — display when new external agent has empty permitted sets)

**Every action shown in the interface must correspond to a real supported backend capability.**

**Implementation priority:** MEDIUM - after data model and API are done; **MANDATORY: context switching UI**

---

### 🌐 12. Billing and Entitlements (Section 12)
**Status:** CORE MISSING - not implemented; limited direct impact from context switching

**Current pricing direction (from spec):**
- Free: $0
- Pro: $20/month
- Team: $100/month

**What exists:**
- Marketplace plugin code (`plugins/marketplace/`) with Stripe checkout + webhook
- Pricing discussion in marketing docs
- Some usage tracking in metrics

**What needs implementation (with context switching considerations):**
- Entitlement model (server-side enforcement) — **now also: entitlements include context switching capacity and agent registration limits**
- Transparent usage reporting — **now also: usage per business per agent**
- Clear limit responses — **now also: clear responses for context switch limits (e.g., "maximum 5 businesses per account")**
- Usage metering — **now also: metering per business per active agent**
- Billing reconciliation — **now also: reconcile context switching usage**
- Plan-change handling — **now also: handle business count changes (upgrade/downgrade businesses)**
- Graceful downgrade behavior — **now also: when downgrading, revoke access to excess businesses/projects; enforce immediate context isolation**

**Implementation priority:** HIGH - entitlement model with context switching considerations

---

### 📊 13. Observability and Auditability (Section 13)
**Status:** PARTIALLY COVERED - needs unification with context switching provenance (MANDATORY provenance tracking)

**What exists (strong foundation):**
- Append-only audit log (JSONL, fsync per record)
- Content-free request auditing
- Metrics tracking (process-local in-memory)
- Diagnostics export
- Redaction system (credentials, secrets)
- Audit extensions for routing/monitoring events
- Log rotation and retention policy

**What needs enhancement (from spec, MANDATORY context switching provenance):**
- Every significant operation produces structured events — **now also: context switch events with full provenance**
- Record: actor, org, workspace, project, agent, integration, action, target, **policy decision, context_before, context_after, approval_ref, execution_id, outcome, timestamp, correlation_identifier** (mandatory)
- Answer 9 operational questions (who, what agent, what resource, permissions, approval, who approved, what changed, **result verified, context switch yes/no**) — **now also: was context switched, what was the from/to business/project**
- Never log raw credentials or sensitive values — ✅ Redaction system enforced

**Implementation priority:** HIGH - unify and expand existing audit with context switching provenance (mandatory)

---

### 📝 14. Migration and Compatibility Strategy (Section 14)
**Status:** CORE MISSING - no migration plan with context switching (MANDATORY migration for context switching)

**What exists:**
- Milestone 2 JSON persistence with `upgrade_schema` migrator
- Some backward-compatible migrations

**What needs implementation (from spec, mandatory for context switching):**
- Read-only inspection of existing schema ✅ (can inspect)
- Map existing concepts to proposed Business OS model ❌ (not done; **mandatory: map existing agent/context concepts to new business/project/context model**)
- Identify incompatible assumptions ❌ (not done; **mandatory: identify what breaks with context switching**)
- Produce migration plan ❌ (not done; **mandatory: create migration plan that preserves existing data while adding context switching**)
- Test migrations on copy of representative data ❌ (not done; **mandatory: test on copy with existing agents and context data**)
- Define rollback and recovery procedures ❌ (not done; **mandatory: rollback must preserve existing data and context**)
- Preserve existing user data ✅ (JSON storage helps)
- Preserve existing project data ✅ (partial; **mandatory: also preserve agent registration data**)
- Preserve integration configuration where safely compatible ❌ (not designed for; **mandatory: add business scoping to existing integrations**)
- Preserve audit history ✅ (append-only log helps)
- Avoid destructive schema changes ✅ (some care taken)
- Use backward-compatible migrations ✅ (`upgrade_schema` exists; **mandatory: also add context switching fields backward-compatibly**)
- Do not silently change ownership ❌ (not addressed; **mandatory: context switching must not silently change ownership**)
- Do not merge existing users or workspaces ❌ (not addressed; **mandatory: context switching must not merge existing user businesses**)
- Provide rollback procedures ❌ (not done; **mandatory: rollback procedures for context switching data changes**)

**Implementation priority:** CRITICAL - migration plan mandatory for context switching

---

### ✅ 15. Security and Reliability Acceptance Requirements (Section 15)
**Status:** MIXED - some enforced, some mandatory additions for context switching

| Requirement | Status |
|-----------|--------|
| Tenant isolation (user cannot access another org's private resources) | ❌ Not implemented - flat model; **mandatory: + cross-business isolation (zero-tolerance: A→B leakage blocked)** |
| Workspace/project boundaries enforced | ❌ Not implemented; **mandatory: + active business/project boundaries** |
| Background execution enforces tenant scope | ❌ Not implemented; **mandatory: + context switching enforcement in background workers** |
| Agents cannot execute ungranted capabilities | ⚠️ Permission engine enforces; **mandatory: + agent permitted_businesses/project check** |
| MCP tools cannot bypass policies | ❌ Not implemented; **mandatory: + MCP context switching subject to same policy enforcement** |
| High-impact actions require approval | ⚠️ ASK decision exists; **mandatory: + context switching is high-impact, requires approval** |
| Approval invalidated if action parameters change | ❌ Not implemented; **mandatory: + context switch approval invalidated if business/project changes** |
| Revoked permissions prevent subsequent execution | ⚠️ Revocation exists but not org-scoped; **mandatory: + revoking agent business access prevents future context retrieval** |
| Secrets not exposed in API responses | ✅ Redaction system |
| Secrets not written to prompts/logs | ✅ Redaction system |
| Credential revocation enforced | ✅ Credential manager |
| Credential access restricted to authorized execution paths | ⚠️ Partial; **mandatory: + context-scoped credential access** |

**Implementation priority:** HIGH - security enforcement with mandatory context switching additions

---

## Summary of Implementation Phases (Incorporating Mandatory Context Switching)

Based on the gap analysis and the mandatory External AI Agent Context Switching requirement, here's the prioritized implementation path:

### Phase 0 — Enhanced with Mandatory External AI Agent Context Switching (READ ONLY + Design)
**Audit items (mandatory new):**
- [ ] External agent registration schema and API endpoints
- [ ] Cross-business isolation enforcement mechanisms
- [ ] Context switching behavior across provider types
- [ ] Fallback mechanisms for unsupported clients
- [ ] Context provenance tracking design
- [ ] Integration access policies scoped to business
- [ ] Revocation enforcement against context retrieval
- [ ] Context delivery layer design

**Target architecture (enhanced mandatory):**
- Unified context delivery layer with business/project scoping
- External agent registration and permission model (default deny)
- Context switching interfaces (dashboard, API, MCP, clients)
- Dynamic context resolution at request time
- Cross-business leakage prevention (core security rule)
- Active business/project session scoping

**Implementation roadmap (enhanced mandatory):**
- Phase 0 now includes external agent context switching design **and initial implementation** — **MANDATORY, no gate skip**
- Prerequisite for all subsequent phases (business isolation, agent permissions, workflow integration)

**Testing plan (enhanced mandatory):**
- Unit tests for context isolation (business A → business B leakage prevented) — **MANDATORY**
- Integration tests for context switching across agent types (Claude, ChatGPT, local, MCP) — **MANDATORY**
- Fallback tests for clients without auto-switch support — **MANDATORY**
- Revocation tests (remove agent access, verify context blocked) — **MANDATORY**
- Provenance tests (inspect context source and history) — **MANDATORY**

### Phase 1 — Business and Organization Foundation (with context isolation)
- Implement organization entity + members + roles
- **Mandatory: Context isolation enforcement** — every organization-owned record has business boundary
- Implement workspace entity per organization
- **Mandatory: Organization switching with context invalidation** — active business/project cleared on switch
- Implement project entity per workspace
- Organization switching with context invalidation
- **Mandatory: Tenant-scoped data access enforcement** — queries enforce org/workspace/business scope

**Exit condition:** Users can operate across multiple isolated organizations with context switching

### Phase 2 — Business Workspace and Project Lifecycle (with context scoping)
- Business overview UI/page with active business display
- **Mandatory: Business/project selector in UI**
- Project management (create/list/edit) with business scoping
- **Mandatory: Lifecycle stages configured per business**
- Lifecycle stages (Plan→Design→Develop→Validate→Deploy→Operate→Grow)
- **Mandatory: Different lifecycle configurations per project** — different businesses can have different stages
- Project resource registry with business scoping
- Project activity tracking with context recording

**Exit condition:** A business can manage multiple projects through ModelBridge with context switching

### Phase 3 — Hybrid Integration Framework with Business Scoping (MANDATORY)
- Shared adapter contract (native + MCP) — **now includes `authorized_businesses` and `authorized_projects`**
- **Mandatory: Provider registry** (GitHub, Figma, Cloudflare, Stripe, MCP) — each with `authorized_businesses` and `authorized_projects`
- **Mandatory: Connection management** — credentials and integrations scoped to businesses
- **Mandatory: Capability discovery** — with business scoping
- Native GitHub integration (enhanced with business scoping)
- Native Figma integration
- Native Cloudflare integration
- **Mandatory: MCP adapter support** — with permitted_businesses/permitted_projects sets
- Shared authorization and audit pipeline — **now enforces cross-business isolation**

**Exit condition:** Native and MCP tools use same security/execution controls with business scoping

### Phase 4 — AI Workforce with External Agent Registration (MANDATORY)
- Agent registry with org/workspace/business scoping — **every agent has permitted_businesses/permitted_projects**
- **Mandatory: External agent registration** — API endpoint `POST /api/agent/{id}/register` with permitted sets
- **Mandatory: External agents default to no business access** (empty permitted sets)
- Agent permissions and context scopes
- **Mandatory: Task assignment with policy evaluation** — includes context boundary checks
- **Mandatory: Execution monitoring** — records active business/project per execution
- **Mandatory: Policy-based autonomy** — agents cannot access businesses not in permitted sets

**Exit condition:** Agents execute only permitted operations; external agents registered with explicit business/project permissions

### Phase 5 — Durable Workflow Engine with Context Awareness (MANDATORY)
- Workflow definitions with versioning — **now also records active business/project per run**
- **Mandatory: Triggers, conditions, action sequences** — with context awareness
- **Mandatory: Agent and integration actions** — context validated before execution
- **Mandatory: Approval checkpoints** — context switches require approval where configured
- **Mandatory: Retry and recovery** — durable state survives failures/restarts with context preservation
- **Mandatory: Execution history** — records active business/project per run
- **Mandatory: Idempotency and duplicate protection** — no duplicate context switches

**Exit condition:** Workflows survive failures/restarts without uncontrolled duplicate context switches

### Phase 6 — Infrastructure and Operations Center (with business scoping)
- Deployment coordination — **now scoped to active business**
- **Mandatory: Environment references** — business-scoped
- Domain and DNS resource management where supported — **business-isolated**
- Provider health monitoring — **now records active business/project**
- Incident tracking — **now includes context at time of incident**
- Operational events and notifications — **business-scoped**

**Exit condition:** Users can inspect/coordinate infrastructure operations from the business workspace with context awareness

### Phase 7 — Business Operations and Commercialization (with entitlements) (MANDATORY)
- Usage tracking with entitlement enforcement — **now also: per business per agent**
- **Mandatory: Cost visibility** — per business, per active agent
- **Mandatory: Free/Pro/Team plan limits** — include business count and agent registration limits
- **Mandatory: Subscription integration** (Stripe) — with business management
- Collaboration capabilities — **now business-isolated**
- Onboarding — **includes business setup and agent registration**
- Documentation — **includes context switching guide**
- **Exit condition:** Free/Pro/Team entitlements enforceable, measurable, and testable with context switching

### Phase 8 — Release Readiness (with context switching verification)
- Security assessment — **including cross-business isolation testing**
- **Mandatory: Tenant isolation testing** — verify zero-tolerance A→B leakage
- Integration regression testing — **with context switching regression tests**
- **Mandatory: Workflow recovery testing** — with context preservation across restarts
- **Mandatory: Migration testing** — with context switching data preservation
- Performance testing — **including context switch overhead**
- Documentation — **including context switching guide and fallbacks**
- Installation verification — **with context switching enabled**
- **Mandatory: Backup and recovery verification** — with context data preservation
- **Exit condition:** Every release criterion has evidence, not merely a passing synthetic test suite — **MANDATORY**

---

## Key Principle from Specification (MANDATORY)

> "ModelBridge Business OS should become the unified coordination layer for running an AI-powered business. Its competitive advantage must come from connecting business context, tools, agents, workflows, permissions, and infrastructure into one governed operating environment—not from rebuilding every external product."

The existing ModelBridge architecture already embodies this principle — the Business OS specification formalizes and extends what's already there, **with the mandatory External AI Agent Context Switching as the core differentiator**. Failure to implement this requirement means ModelBridge cannot support the "Business OS" vision.

**This requirement is not optional** — it is a **mandatory foundation** for the entire Business OS architecture. All Phase 0 audit, target architecture, implementation roadmap, and testing plan entries **must include** this requirement. No gate skip is permitted for the mandatory context switching requirement.

---
*Mandatory addition per product specification, added 2026-12-09. Must be integrated into Phase 0 deliverables and all subsequent development.*