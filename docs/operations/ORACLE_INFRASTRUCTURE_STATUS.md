# Oracle Infrastructure Status

**Date:** 2024-12-18  
**Inspector:** Local verification (no remote SSH executed – credentials not configured in current environment)

---

## 1. Configuration Availability

| Variable | User Registry | Machine Registry | Process Env | Status |
|----------|---------------|------------------|-------------|--------|
| ORACLE_HOST | absent | absent | unset | **MISSING** |
| ORACLE_SSH_USER | absent | absent | unset | **MISSING** |
| ORACLE_SSH_KEY | absent | absent | unset | **MISSING** |

**Result:** All three required Oracle connection variables are absent from both Windows registry locations and the current process environment. Remote verification cannot proceed without them.

---

## 2. Local Tailscale Status

```
Backend state: Running
Self online:   true
Peer count:    2
```

**Interpretation:** Tailscale daemon is running and this machine is online with two peers. One peer is expected to be the Oracle VM (100.117.65.18 per prior memory). No active SSH connection tested.

---

## 3. Remote Oracle VM (Not Verified)

Because `ORACLE_HOST` / credentials are unavailable, the following checks were **not executed**:

| Check | Expected Method | Status |
|-------|----------------|--------|
| Host reachability (ICMP/TCP) | `ping` / `nc -z` | NOT VERIFIED |
| Tailscale connectivity to VM | `tailscale ping <vm>` | NOT VERIFIED |
| SSH authentication | `ssh -i $ORACLE_SSH_KEY $ORACLE_SSH_USER@$ORACLE_HOST` | NOT VERIFIED |
| OS / kernel version | `ssh ... uname -a` | NOT VERIFIED |
| CPU / memory / disk | `ssh ... cat /proc/...; df -h` | NOT VERIFIED |
| System clock sync | `ssh ... timedatectl` | NOT VERIFIED |
| Port availability (8765, 8766, 11434) | `ssh ... ss -ltn` | NOT VERIFIED |
| Docker / Compose services | `ssh ... docker compose ps` | NOT VERIFIED |
| Cloudflare Tunnel process | `ssh ... systemctl status cloudflared` or `docker ps` | NOT VERIFIED |
| ModelBridge API health endpoint | `curl http://<vm>:8765/api/status` | NOT VERIFIED |
| Dashboard reachability | `curl http://<vm>:8766` | NOT VERIFIED |

---

## 4. Local Docker / Compose Readiness

- `docker` CLI: **available** (Docker Engine 29.4.2)
- `docker compose` plugin: **available** (v5.1.3)
- Compose files present:
  - `docker-compose.yml` (local loopback-only deployment)
  - `docker-compose.tunnel.yml` (Oracle Cloud deployment with Cloudflare Tunnel sidecar)
- Images referenced: `ghcr.io/Human-prog/modelbridge:latest`, `cloudflare/cloudflared:latest`, `ollama/ollama:latest`
- Healthcheck defined for `modelbridge` service (`GET /api/status`)

---

## 5. Cloudflare Tunnel (Local Config Only)

`docker-compose.tunnel.yml` defines a `cloudflared` sidecar that runs `tunnel --no-autoupdate --url http://modelbridge:8765`.  
No tunnel credentials (`TUNNEL_TOKEN` or `cloudflared` config) are present in the repository. Tunnel creation/management is expected to be done out-of-band on the Oracle VM.

**Local verification:** Not possible without tunnel token.

---

## 6. Summary Status

| Component | State |
|-----------|-------|
| Oracle credentials | **BLOCKED** (missing) |
| Tailscale local daemon | **HEALTHY** |
| Oracle VM reachability | **NOT VERIFIED** |
| SSH access | **NOT VERIFIED** |
| Remote system resources | **NOT VERIFIED** |
| Deployment services (Docker) | **NOT VERIFIED** |
| Cloudflare Tunnel | **NOT VERIFIED** |
| ModelBridge API (remote) | **NOT VERIFIED** |

---

## 7. Recommendations

1. **Populate Oracle secrets** in GitHub repository settings (or local environment for manual testing):
   - `ORACLE_HOST` – Tailscale IP or hostname of the Ubuntu VM (e.g. `100.117.65.18`)
   - `ORACLE_SSH_USER` – SSH username (e.g. `root`)
   - `ORACLE_SSH_KEY` – **private key content** (Ed25519) or path to key file; store as secret, never in code.
2. Add `GHCR_PAT` secret with `write:packages` scope (required by Deploy workflow).
3. Run a one-off `modelbridge doctor oracle` (to be implemented) after secrets are configured.
4. Consider storing `ORACLE_SSH_KEY` as a file path on the runner and using `ssh-add` rather than echoing the key into `~/.ssh/`.