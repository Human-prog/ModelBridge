# External AI Agent Context Switching — Mandatory Requirement

**Status:** Mandatory addition — must be included in Phase 0 audit, target architecture, implementation roadmap, and testing plan  
**Added:** 2026-12-09  
**Product:** ModelBridge Business OS  

---

## 1. Core Requirement

AI agent context switching is a foundational ModelBridge feature.

It must work across:
- ModelBridge-native agents.
- External AI agents (Claude, ChatGPT, Gemini, etc.).
- Other compatible AI platforms.
- Local AI agents.
- MCP-connected agents.
- API-connected AI tools.
- Third-party agent frameworks.

**ModelBridge must not require users to replace their existing AI tools or move all their AI activity into ModelBridge.**

The goal is to let businesses continue using their preferred AI platforms while ModelBridge provides the business-aware context, permissions, connectivity, and orchestration layer.

---

## 2. External AI Context Management

Create an architecture that allows ModelBridge to associate external AI clients and agents with:

- ✅ A user account.
- ✅ An active business.
- ✅ An active project.
- ✅ Business-specific instructions.
- ✅ Project-specific context.
- ✅ Authorized integrations.
- ✅ Available tools.
- ✅ Permission policies.
- ✅ Approved shared resources.

**The active context must be switchable independently of which AI provider or external AI client the user uses.**

---

## 3. Context Switching Behavior

### Example: Switching Between Two Businesses

A user owns two businesses:

**Business A**
- Project A1.
- Claude coding workflow.
- GitHub integration.
- Cloudflare integration.
- Business A instructions and documentation.

**Business B**
- Project B1.
- ChatGPT research workflow.
- Stripe integration.
- Notion integration.
- Business B instructions and documentation.

When the user switches from Business A to Business B, ModelBridge must:

1. ✅ Change the active business context.
2. ✅ Change the available project context.
3. ✅ Load the correct business instructions.
4. ✅ Apply the correct context retrieval boundaries.
5. ✅ Update authorized integration access.
6. ✅ Apply the correct agent and tool permissions.
7. ✅ Ensure subsequent supported external AI requests use the selected context.
8. ✅ Record the context transition where appropriate.

**The system must never accidentally provide Business A information to an agent operating in Business B.**

---

## 4. Context Switching Interfaces

Investigate multiple ways to expose this functionality:

- 🖥️ ModelBridge dashboard.
- 🔌 MCP server.
- 🌐 API.
- 🤖 External agent integrations.
- 🔗 Compatible AI client connectors.
- 🌐 Browser-based workflows.
- 🤡 Local agent integrations.

**The objective is to make switching businesses straightforward without requiring users to manually copy and paste business documentation into every AI conversation.**

Where a client cannot support automatic context switching, provide an explicit and transparent fallback, such as selecting an active business through a supported connector or API.

**Do not claim native support for a client until it has been implemented and verified.**

---

## 5. External Agent Registration

Allow users to register and manage external AI agents.

Each registered agent should have:

- 📝 Agent name.
- 🏷️ Provider (Claude, ChatGPT, Gemini, etc.).
- 🔗 Connection type (MCP, API, local, hybrid).
- 👤 Associated account.
- 🏢 **Permitted businesses** (explicitly granted, not automatic).
- 📁 **Permitted projects** (within permitted businesses).
- 📋 **Context access policies** (what context the agent can retrieve).
- 🔧 **Integration access policies** (which integrations the agent can use).
- ⚙️ **Available capabilities** (declared by the agent).
- ✍️ **Execution permissions** (what the agent is allowed to do).
-�b Usage information (call counts, last activity, etc.).
- 🔍 Connection health status.

**An external agent must not automatically gain access to every business owned by the user.**

**Access must be explicitly granted** through the registration or policy update process.

---

## 6. Context Delivery and Synchronization

Investigate a unified context delivery layer that can:

- 🎯 Resolve the active business.
- 📁 Resolve the active project.
- 📂 Retrieve authorized context (within permission boundaries).
- 📜 Apply business-specific instructions.
- 🚫 Filter context according to permissions (prevent cross-business leakage).
- 🛠️ Provide authorized tool and integration capabilities.
- 📡 Track context provenance (where context came from, when it was set).
- 🛡️ Prevent cross-business leakage (critical isolation requirement).

**Where supported, provide context dynamically at request time rather than permanently copying all business information into external AI platforms.**

**Avoid unnecessary duplication of sensitive business data.**

---

## 7. Architecture and Acceptance Criteria

This capability **must be integrated into the existing Context Engine**, not implemented as a separate disconnected feature.

### Acceptance Criteria (all mandatory):

1. ✅ **Users can switch between multiple businesses** — context changes persist and affect subsequent requests.
2. ✅ **External AI agents can be associated with specific businesses** — registration includes business/project scoping.
3. ✅ **Supported external AI clients receive the correct selected context** — when a client supports automatic switching, the active context is delivered.
4. ✅ **Project context remains isolated** — Project A's context never leaks to Project B's agents.
5. ✅ **External agents cannot access unauthorized businesses** — explicit access granting required; default deny.
6. ✅ **Context changes are reflected in subsequent supported requests** — the system remembers the active business/project.
7. ✅ **Tool permissions change according to the active business** — integration access is scoped to the current business.
8. ✅ **Context provenance can be inspected** — audit records show when/why context switched and what was loaded.
9. ✅ **Revoking an agent's access prevents future unauthorized context retrieval** — revocation removes business/project associations.
10. ✅ **The system provides a clear fallback when an external client cannot support automatic switching** — explicit business selection through connector/API with transparent user acknowledgment.

---

## 8. Integration with Existing Context Engine

**This requirement is mandatory and must be included in Phase 0's audit, target architecture, implementation roadmap, and testing plan.**

### Integration Points with Existing ModelBridge Architecture:

| Existing Component | Integration Required |
|-------------------|---------------------|
| `context/ingestion.py` | Extend to include business/project scoping and provenance tracking |
| `context/normalization.py` | Add business context fields and permission-aware filtering |
| `context/delivery.py` | Implement dynamic context resolution at request time with business scoping |
| `context/access.py` | Enforce cross-business isolation (core: never leak A→B) |
| `context/transfer.py` | Add agent-to-business/project mapping and revocation |
| `agents/registry.py` | External agent registration with business/project permissions |
| `agents/adapters/` | Context switching hooks for each agent framework (Claude, OpenCode, Generic HTTP, MCP) |
| `permissions/hierarchical.py` | Extend evaluation to include business/project scope alongside workspace/project/agent/task |
| `integrations/registry.py` | Integration access policies scoped to active business |
| `api/server.py` | New endpoints for context switching, agent registration, business/project selection |
| `execution/gateway.py` | Validate context before capability execution; enforce business/project boundaries |
| `audit/log` | Record all context switches, agent registrations, access grants/revocations with provenance |

### Data Model Extensions Required:

| Entity | Required Fields |
|--------|----------------|
| **Agent** (existing) | `permitted_businesses: set[str]`, `permitted_projects: set[str]`, `context_access_policy: str`, `integration_access: set[str]` |
| **ContextRecord** (existing) | `business_id: str | None`, `project_id: str | None`, `source: "external_agent" | "native" | "mcp" | "api"`, `provenance: dict`, `is_authoritative: bool` |
| **IntegrationConnection** (existing) | `authorized_businesses: set[str]`, `authorized_projects: set[str] | None` |
| **User/Account** (existing) | Minimal — add `current_business_id: str | None`, `current_project_id: str | None` (session-scoped, not stored permanently) |
| **Policy** (existing) | New rule type: `BUSINESS_CONTEXT`, `PROJECT_CONTEXT`, `AGENT_CONTEXT_ACCESS` |

### Context Switching Flow (Updated):

```
User initiates switch → API endpoint → Validate permission → 
Update session-scoped current_business/current_project → 
Resolve authorized context (business instructions + project context + integration access) →
Load into execution pipeline →
Subsequent requests use active context →
Audit log records transition →
If client doesn't support auto-switch: present explicit business selection UI
```

### Fallback Strategy (for clients without auto-switch support):

1. **Explicit business selection**: Client calls `/api/business/select` or equivalent
2. **Transparent notation**: Every AI conversation includes "Active business: [name]" or equivalent
3. **Context snapshot**: User can export/import business context as needed
4. **API-first approach**: All context management through ModelBridge API, regardless of client capabilities

### Non-Negotiable Security Rules (from this requirement):

1. **Default deny**: External agents gain NO business access until explicitly granted.
2. **Cross-business isolation**: Zero tolerance for leaking Business A context to Business B agents.
3. **Provenance tracking**: Every context element must trace to its source business/project.
4. **Revocation enforcement**: Removing agent access must immediately prevent context retrieval.
5. **No permanent data duplication**: Context is resolved dynamically; business data stays in ModelBridge.
6. **Session-scoped active context**: The "active business/project" is per-session/request, not permanently stored on the agent.

---

## 9. Implementation Phasing (Integrated with Business OS Roadmap)

This mandatory requirement integrates with the previously defined phases:

### Phase 0 — enhanced with External AI Context Switching

**Audit items (new, mandatory):**
- [ ] External agent registration schema and API endpoints
- [ ] Cross-business isolation enforcement mechanisms
- [ ] Context switching behavior across provider types
- [ ] Fallback mechanisms for unsupported clients
- [ ] Context provenance tracking design
- [ ] Integration access policies scoped to business
- [ ] Revocation enforcement against context retrieval

**Target architecture (enhanced):**
- Unified context delivery layer with business/project scoping
- External agent registration and permission model
- Context switching interfaces (dashboard, API, MCP, clients)
- Dynamic context resolution at request time
- Cross-business leakage prevention

**Implementation roadmap (enhanced):**
- Phase 0 now includes external agent context switching design and initial implementation
- Prerequisite for all subsequent phases (business isolation, agent permissions, workflow integration)

**Testing plan (enhanced):**
- Unit tests for context isolation (business A → business B leakage prevented)
- Integration tests for context switching across agent types (Claude, ChatGPT, local, MCP)
- Fallback tests for clients without auto-switch support
- Revocation tests (remove agent access, verify context blocked)
- Provenance tests (inspect context source and history)

---

## 10. Priority and Dependencies

### High Priority (must be implemented before or alongside Business OS core):

| Dependency | Reason |
|-----------|--------|
| Organization/workspace hierarchy (Phase 1) | Context switching requires org/hierarchy foundation |
| Permission engine extension (Section 6 of Bus. OS) | Agent business permissions integrate with hierarchical engine |
| Credential scoping by business (Section 8.4 of Bus. OS) | Agent integrations must be business-scoped |
| Context engine integration points | This requirement directly targets the context engine |

### Medium Priority (can parallelize):

| Component | Integration Path |
|-----------|-----------------|
| Dashboard context switching UI | After Phase 1 org hierarchy |
| API endpoints for business selection | After Phase 1 data model |
| MCP server context switching | After Phase 3 integration framework |
| External agent registration UI | After Phase 1 org foundation |
| Fallback mechanism documentation | Early (Phase 0) |

### Low Priority (after core Business OS functional):

| Component | Note |
|-----------|------|
| Advanced context analytics | After acceptance criteria met |
| Cross-platform AI routing optimizations | After basic switching works |
| Machine-learned context preferences | Future enhancement |

---

## 11. Summary — Why This Is Mandatory

This requirement transforms ModelBridge from a **tool-specific AI orchestration platform** into a **business-aware AI operating environment** that:

1. **Respects user choice** — No vendor lock-in; works with Claude, ChatGPT, Gemini, local models, MCP, API tools, any framework.
2. **Enables multi-business operation** — Users can own and switch between businesses without context confusion.
3. **Provides governance** — Permissions, approvals, and isolation apply across all connected AI platforms.
4. **Reduces context-switching friction** — One active context serves all connected agents and tools.
5. **Preserves data sovereignty** — Business data stays in ModelBridge; external agents get only what's authorized dynamically.
6. **Future-proof** — New AI platforms can be registered without redesign; the context layer is provider-agnostic.

**Failure to implement this requirement means ModelBridge cannot support the "Business OS" vision of coordinating multiple businesses, projects, and AI agents under a single governed environment.**

This is not optional — it is a **mandatory foundation** for the entire Business OS architecture. All Phase 0 audit, target architecture, implementation roadmap, and testing plan entries must include this requirement.

---
*Mandatory addition per product specification, added 2026-12-09. Must be integrated into Phase 0 deliverables and all subsequent development.*