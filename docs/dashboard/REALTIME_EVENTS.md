# Real-Time Events Contract

The dashboard backend is local-first and request/response driven.  Real-time
updates are delivered through a **polling-based durable event log**, not
WebSockets or Server-Sent Events.  This keeps the architecture simple,
replayable, and compatible with any standard HTTP client.

## Endpoint

`GET /api/v1/events` — list durable dashboard events for the caller's tenant.

Supports the standard collection parameters:

- `limit` (1–200, default 50), `offset` (≥ 0), `cursor`.
- `sort`, `order` (default `-created_at`).
- `filter[type]=<event_type>`, `filter[resource_type]=...`, `filter[resource_id]=...`.
- `q` — case-insensitive search over type, resource type/id, actor.

Response:

```json
{
  "data": [
    {
      "id": "evt_...",
      "tenant_id": "tenant-...",
      "type": "business.created",
      "resource_type": "business",
      "resource_id": "biz_...",
      "actor": "local",
      "payload": { ... },
      "created_at": "2026-12-20T17:39:25Z"
    }
  ],
  "pagination": {
    "limit": 50,
    "offset": 0,
    "total": 7,
    "has_more": true,
    "next_cursor": "ey..."
  },
  "request_id": "req_..."
}
```

Single event: `GET /api/v1/events/{id}`.

## When events are emitted

Every mutating service operation writes an audit record and a dashboard event.
Event types include:

| Domain | Event types |
|---|---|
| Businesses | `business.created`, `business.updated`, `business.deleted` |
| Workspaces | `workspace.created`, `workspace.updated`, `workspace.deleted` |
| Members | `member.created`, `member.updated`, `member.deleted` |
| Projects | `project.created`, `project.updated`, `project.deleted` |
| Integrations | `integration.registered`, `integration.updated`, `integration.deleted` |
| Agents | `agent.created`, `agent.updated`, `agent.deleted`, `agent.heartbeat` |
| Context | `context.created`, `context.deleted` |
| Workflows | `workflow.created`, `workflow.updated`, `workflow.deleted` |
| Executions | `execution.created`, `execution.running`, `execution.completed`, `execution.failed`, `execution.paused`, `execution.cancelled` |
| Approvals | `approval.requested`, `approval.approved`, `approval.denied`, `approval.revoked` |
| Connections | `connection.created`, `connection.updated`, `connection.deleted`, `connection.tested` |
| Settings | `settings.updated` |

Event payloads are content-free: identifiers, actions, and outcomes only.  No
credentials or secret material.

## Client integration pattern

1. On dashboard load, fetch an initial snapshot from the section endpoints
   (`/overview`, `/businesses`, …).
2. Poll `GET /api/v1/events?filter[type]=...&cursor=<last>` on a cadence
   appropriate to the domain (e.g. every 5–30 seconds for approvals and
   executions; longer for health).
3. Use `pagination.next_cursor` as the resume point.  Because events are
   durable and cursor-stable, a client that reconnects after being offline
   resumes at the last seen cursor and misses nothing.
4. Apply events optimistically or reload the affected resource via its GET
   endpoint.

## Missed-event recovery

Events are never deleted through ordinary operations, so polling with a
cursor recovers all events emitted while the client was disconnected.  There
is no server push to miss; the client controls the cadence and can increase it
when the user is active.

## What is NOT provided

- WebSocket or Server-Sent Events push.
- Guaranteed delivery to offline clients beyond the durable log (the client
  must poll to drain it).
- Ordering guarantees across tenants (events are per-timestamp within a
  tenant).
