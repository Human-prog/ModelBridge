# Oracle Health Monitor — Design & Implementation Plan

## 1. Purpose

Provide a **reusable, read-only** infrastructure health-monitoring subsystem for ModelBridge that:

- Runs locally or in CI.
- Checks Oracle VM reachability, SSH, Tailscale, system resources, deployment services, Cloudflare Tunnel, and ModelBridge endpoints.
- Emits structured JSON and human-readable reports.
- Integrates with ModelBridge's health endpoints (liveness / readiness / dependency health).
- Exposes status via the existing dashboard (Figma design preserved).

**No automatic repairs.** All checks are read-only unless a separate, explicitly authorized repair command is introduced later.

---

## 2. Component Name & Location

- **Crate:** `modelbridge-infrastructure-monitor`
- **Workspace member:** `rust/crates/modelbridge-infrastructure-monitor`
- **CLI entry:** `modelbridge doctor <subcommand>`
  - `modelbridge doctor oracle`
  - `modelbridge doctor infrastructure`
  - `modelbridge doctor deployment`
  - `modelbridge doctor all`

---

## 3. Health-Check Interface

```rust
// Defined in modelbridge-infrastructure-monitor/src/check.rs
pub struct HealthCheck {
    pub id: &'static str,
    pub component: Component,
    pub status: HealthStatus,
    pub timestamp: DateTime<Utc>,
    pub duration: Duration,
    pub summary: String,
    pub diagnostics: serde_json::Value,   // never contains secrets
    pub failure_reason: Option<String>,
    pub remediation: Option<String>,
}

pub enum HealthStatus {
    Healthy,
    Degraded,
    Unavailable,
    Blocked,
    NotVerified,
}

pub enum Component {
    OracleHost,
    Tailscale,
    Ssh,
    SystemResources,
    DeploymentServices,
    CloudflareTunnel,
    ModelBridgeApi,
    Database,
    Connectors,
    GitHubActions,
}
```

Each check implements `async fn run(&self, ctx: &CheckContext) -> HealthCheck`.

---

## 4. Checks to Implement (Phase 1)

| Check ID | Component | Description | Remediation Hint |
|----------|-----------|-------------|------------------|
| `oracle.env` | OracleHost | Required env vars (`ORACLE_HOST`, `ORACLE_SSH_USER`, `ORACLE_SSH_KEY`) present in process env or registry. | Add secrets to GitHub Actions / local env. |
| `oracle.tailscale_ping` | Tailscale | `tailscale ping <host>` succeeds. | Verify Tailscale ACLs / node online. |
| `oracle.ssh_auth` | Ssh | SSH key auth succeeds, no password prompt. | Ensure key deployed, `sshd` allows key auth. |
| `oracle.os_info` | SystemResources | Remote `uname -a`, `/etc/os-release`. | N/A (informational). |
| `oracle.resources` | SystemResources | CPU load, memory %, disk %, inodes. Thresholds configurable. | Alert if > warning thresholds. |
| `oracle.clock_sync` | SystemResources | `timedatectl show -p NTPSynchronized`. | Enable NTP / systemd-timesyncd. |
| `oracle.ports` | SystemResources | Ports 8765, 8766, 11434 listening (or docker proxy). | Check docker compose `ps` / firewall. |
| `oracle.docker_services` | DeploymentServices | `docker compose -f docker-compose.yml -f docker-compose.tunnel.yml ps` → all healthy. | `docker compose up -d` / inspect logs. |
| `oracle.cloudflared` | CloudflareTunnel | `cloudflared` process running, tunnel ID registered. | Check tunnel token, Cloudflare dashboard. |
| `oracle.mb_api` | ModelBridgeApi | `GET http://<host>:8765/api/status` → 200 + JSON. | Check modelbridge container logs. |
| `oracle.mb_dashboard` | ModelBridgeApi | `GET http://<host>:8766` → 200 HTML. | Same as above. |
| `ghcr.auth` | DeploymentServices | `docker login ghcr.io -u <owner> -p $GHCR_PAT` succeeds. | Add `GHCR_PAT` secret with `write:packages`. |
| `github.actions` | GitHubActions | Query latest runs for required workflows (CI, Security, Deploy, Sigstore). | Inspect failures, re-run. |

---

## 5. Configuration

Thresholds **must be configurable**, not hardcoded. Example `InfrastructureMonitorConfig`:

```toml
# modelbridge-infrastructure-monitor/config/default.toml
[thresholds]
disk_warning_pct = 75
disk_critical_pct = 90
memory_warning_pct = 80
memory_critical_pct = 95
cpu_sustained_warning_pct = 80
cpu_sustained_critical_pct = 95

[intervals]
oracle_full_check_secs = 300
tailscale_ping_secs = 60
ssh_auth_secs = 300
resource_check_secs = 60
deployment_services_secs = 120
cloudflare_tunnel_secs = 120
api_health_secs = 30
```

Loaded via `config` crate (already in workspace deps).

---

## 6. CLI Integration

Extend the existing `modelbridge` CLI (Python `typer` or future Rust CLI) with a `doctor` command group.

```bash
# Human-readable report
modelbridge doctor oracle

# Machine-readable JSON
modelbridge doctor oracle --json

# All checks
modelbridge doctor all --json > health-report.json
```

Exit codes:
- `0` = all checks `Healthy` or `Degraded`
- `1` = any `Unavailable` / `Blocked`
- `2` = internal error

---

## 7. Health Endpoints (ModelBridge API)

Add to `LocalAPIServer` (or future Axum router):

| Endpoint | Purpose | Auth |
|----------|---------|------|
| `GET /health/live` | Process alive | none |
| `GET /health/ready` | Can serve traffic (critical deps ok) | none |
| `GET /health/dependencies` | Full dependency health (cached, max 30 s stale) | `api.read` |

Response schema aligns with `HealthCheck` struct.

---

## 8. Dashboard Integration

- Reuse existing Figma design system (Hallmark / Apple UI / Nothing UI per skill).
- Add **Infrastructure Status** section showing:
  - Oracle VM status (badge + last check timestamp)
  - SSH / Tailscale / Tunnel / API badges
  - Resource gauges (disk, memory, CPU) with warning thresholds
  - GitHub Actions status (latest run per workflow)
  - “Last successful full check” timestamp
  - “Most recent failure” with link to log / remediation
  - Historical sparklines (last 24 h) for each metric
- Distinguish **live** (spinner while checking) vs **cached** (timestamp shown).

---

## 9. Continuous Monitoring (Optional Cron)

- `cronjob_manage` can schedule `modelbridge doctor all --json` every 5–15 min.
- Output appended to local SQLite / JSONL file (no secrets).
- Retention: 7 days default, configurable.
- Alerting: log `WARN` when any check transitions to `Unavailable`/`Blocked`; webhook / email later.

---

## 10. Implementation Steps

1. **Create crate** `rust/crates/modelbridge-infrastructure-monitor` with `Cargo.toml` and check modules.
2. **Add to workspace** (`rust/Cargo.toml` members).
3. **Implement check traits** and Phase 1 checks (start with env + tailscale + ssh + docker).
4. **Wire CLI** `doctor` subcommands (Python `typer` now, Rust CLI later).
5. **Add health endpoints** to `LocalAPIServer` (Python) → later migrate to Axum.
6. **Dashboard UI** – new section using existing design tokens.
7. **Cron job** (optional) for periodic checks.
8. **Documentation** – this file + `ORACLE_INFRASTRUCTURE_STATUS.md` for each run.

---

## 11. Security Notes

- **Never** log or serialize secrets (SSH key, GHCR_PAT, tunnel token).
- Diagnostics may include: hostnames, IPs, port numbers, Docker image digests, public key fingerprints.
- All outbound connections (SSH, HTTP) use short timeouts (5–10 s) to avoid hangs.
- After authentication failures, **back off** – do not retry aggressively.

---

## 12. Current Blocker

Rust toolchain on Windows (MSYS2/MinGW) fails to link `libunwind` for `panic_unwind` (see `RUST_ORACLE_COMPATIBILITY.md`).  
Until resolved, the crate can be **developed and unit-tested** with `cargo test --lib` (no linking), but **full `cargo build` requires a working Linux target or MSVC toolchain**.

**Workaround:** Develop inside a Linux container (`docker run --rm -v %cd%:/src -w /src rust:1.99 bash -c "cargo build --target x86_64-unknown-linux-gnu"`), or install MSVC Build Tools and switch to `x86_64-pc-windows-msvc` target.