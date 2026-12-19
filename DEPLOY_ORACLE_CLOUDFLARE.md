# ModelBridge on Oracle Cloud + Docker + Cloudflare Tunnel ($0/month)

Zero-cash deployment of ModelBridge using Oracle Cloud Always Free, Docker,
and Cloudflare Tunnel. Integrates with the existing repo artifacts:
`Dockerfile`, `docker-compose.yml`, `install-ubuntu.sh`, and `deploy/modelbridge.service`.

## Architecture

```
Internet
   |
Cloudflare Tunnel (cloudflared, free subdomain *.trycloudflare.com or your free domain)
   | HTTPS:443
Oracle Cloud Always Free ARM instance (4 OCPUs, 24 GB RAM)
   | Docker
   |-- modelbridge container (API 8765, dashboard 8766 loopback-only)
   |-- cloudflared container (tunnel ingress, public API only)
   |-- ollama container (optional, --profile ollama, local inference)
```

- **API (8765)**: exposed publicly via Cloudflare Tunnel. No built-in auth, so Cloudflare is the access layer.
- **Dashboard (8766)**: stays loopback-only. Remote dashboard access is unsupported by ModelBridge (it rejects non-loopback hosts). Do not tunnel the dashboard.
- **Ollama (11434)**: optional, runs on the same instance or on your Ubuntu machine via Tailscale.

## Prerequisites (all $0)

1. Oracle Cloud account — Always Free ARM instance (Ampere, up to 4 OCPUs, 24 GB RAM, public IP).
2. Docker installed on the instance.
3. Cloudflare account — free tier, one domain or a `*.trycloudflare.com` subdomain.
4. GitHub account — Container Registry for image storage (optional but recommended).
5. Tailscale (optional) — if you also run Ollama on your Ubuntu HP Compaq machine.

## Step 1 — Provision the Oracle instance

1. Create an Always Free ARM instance in your region (capacity varies; retry if unavailable).
   - Shape: VM.Standard.A1.Flex, up to 4 OCPUs, 24 GB RAM.
   - Image: Ubuntu 22.04 or 24.04.
   - Boot volume: 50 GB (within the 200 GB Always Free block storage).
   - Public IP: assigned automatically.
2. Add ingress rules in the VCN security list / network security group:
   - TCP 22 (SSH) from your IP only.
   - TCP 80 and 443 from 0.0.0.0/0 (Cloudflare Tunnel uses outbound only, but keep these for certbot/redirects if you add a domain later).
3. Connect via SSH as `ubuntu` (or `root` if your image allows it).

## Step 2 — Install Docker and clone ModelBridge

```bash
# On the Oracle instance
sudo apt-get update -y
sudo apt-get install -y ca-certificates curl gnupg lsb-release
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
  https://download.docker.com/linux/ubuntu \
  $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | \
  sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update -y
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker $USER
newgrp docker

git clone https://github.com/Human-prog/ModelBridge.git
cd ModelBridge
```

## Step 3 — Build the ModelBridge image

The existing `Dockerfile` is multi-stage (builder + runner), non-root `modelbridge` user, and binds `127.0.0.1` by default. Build it:

```bash
docker build -t ghcr.io/Human-prog/modelbridge:latest .
docker build -t ghcr.io/Human-prog/modelbridge:0.6.0 .
```

Push to GitHub Container Registry (free for public repos):

```bash
echo $GHCR_PAT | docker login ghcr.io -u Human-prog --password-stdin
docker push ghcr.io/Human-prog/modelbridge:latest
docker push ghcr.io/Human-prog/modelbridge:0.6.0
```

## Step 4 — Compose with Cloudflare Tunnel

Create `docker-compose.tunnel.yml` (extends the existing `docker-compose.yml` without modifying it):

```yaml
services:
  modelbridge:
    image: ghcr.io/Human-prog/modelbridge:latest
    environment:
      - MODELBRIDGE_HOST=0.0.0.0
      - MODELBRIDGE_PORT=8765
      - MODELBRIDGE_DASHBOARD_PORT=8766
      # Explicitly allow remote binding for the public API.
      - MODELBRIDGE_ALLOW_REMOTE=1
      - MODELBRIDGE_CONFIG_DIR=/app/config
      - MODELBRIDGE_DATA_DIR=/app/data
      - MODELBRIDGE_CACHE_DIR=/app/cache
      - MODELBRIDGE_OLLAMA_URL=http://ollama:11434
      - PYTHONUNBUFFERED=1
      - PYTHONDONTWRITEBYTECODE=1
    ports:
      # Publish to all interfaces so cloudflared on the same host can reach it.
      - "8765:8765"
    volumes:
      - modelbridge-config:/app/config
      - modelbridge-data:/app/data
      - modelbridge-cache:/app/cache
    networks:
      - modelbridge-net

  cloudflared:
    image: cloudflare/cloudflared:latest
    container_name: modelbridge-cloudflared
    restart: unless-stopped
    command: tunnel --no-autoupdate --url http://modelbridge:8765
    depends_on:
      - modelbridge
    networks:
      - modelbridge-net

  # Optional: local inference alongside ModelBridge.
  ollama:
    image: ollama/ollama:latest
    container_name: modelbridge-ollama
    restart: unless-stopped
    profiles: ["ollama"]
    ports:
      - "127.0.0.1:11434:11434"
    volumes:
      - ollama-data:/root/.ollama
    networks:
      - modelbridge-net

volumes:
  modelbridge-config:
  modelbridge-data:
  modelbridge-cache:
  ollama-data:

networks:
  modelbridge-net:
    driver: bridge
```

Run it:

```bash
docker compose -f docker-compose.yml -f docker-compose.tunnel.yml up -d
docker compose -f docker-compose.yml -f docker-compose.tunnel.yml logs -f cloudflared
```

The cloudflared logs print a public `https://*.trycloudflare.com` URL. That is your public API endpoint.

> **Important**: trycloudflare.com URLs are ephemeral (change on restart). For a stable free endpoint, add a free domain (e.g., from Freenom or a Cloudflare free zone) and create a `cloudflared tunnel` with a routed DNS record instead of `--url`.

## Step 5 — Verify the deployment

```bash
# Public API via Cloudflare Tunnel
curl -fsS https://<your-tunnel-url>/.health
curl -fsS https://<your-tunnel-url>/api/status

# Loopback dashboard (from the instance only, not via tunnel)
curl -fsS http://127.0.0.1:8766/health

# Container health
docker compose -f docker-compose.yml -f docker-compose.tunnel.yml ps
docker compose -f docker-compose.yml -f docker-compose.tunnel.yml logs modelbridge --tail=50
```

Expected: `200 OK` on `/api/status`, cloudflared reporting the tunnel URL.

## Step 6 — Optional: Ollama on your Ubuntu machine via Tailscale

If you prefer to keep inference on your existing HP Compaq Ubuntu (Tailscale IP `100.117.65.18`) and only host the control plane on Oracle:

1. On the Ubuntu machine, run Ollama and expose it on the Tailscale interface:
   ```bash
   sudo systemctl enable --now ollama
   # Ensure Ollama listens on the Tailscale IP, not just loopback.
   ```
2. On the Oracle instance, set:
   ```yaml
   - MODELBRIDGE_OLLAMA_URL=http://100.117.65.18:11434
   ```
3. Run ModelBridge on Oracle without the local ollama profile.

This keeps GPU/CPU inference on your hardware and the API on Oracle's free bandwidth.

## Integration with existing repo artifacts

| Existing artifact | Role in this plan | Changes needed |
|---|---|---|
| `Dockerfile` | Base image (multi-stage, non-root, loopback default) | None — build as-is |
| `docker-compose.yml` | Local reference compose (loopback-only) | None — keep unchanged; override via `docker-compose.tunnel.yml` |
| `install-ubuntu.sh` | Ubuntu installer template | None — use as reference if you ever install bare-metal instead of Docker |
| `deploy/modelbridge.service` | systemd unit template | None — Docker replaces systemd on Oracle; keep for bare-metal Ubuntu installs |
| `DEPLOYMENT.md` | Pre-deployment checklist | Run the checklist (tests, lint, health) before building the image |

## Security reality checks (read before going public)

- **No authentication**: ModelBridge's API and dashboard have no auth. Cloudflare Tunnel exposes the API to the internet. Protect it with Cloudflare Access (free for up to 50 users), an API gateway in front, or at minimum rate limiting. Do not assume the API is private just because it is hard to guess.
- **Dashboard remote access is unsupported**: The dashboard rejects non-loopback binds. Do not tunnel port 8766.
- **Production mode fails closed**: `MODELBRIDGE_ALLOW_REMOTE=1` is required to bind `0.0.0.0`. Credential vault behavior (fails closed when no secure backend) is unchanged.
- **No secrets on free tiers**: Do not store real API keys, credentials, or PII on the Oracle Always Free instance without reviewing Oracle's terms and your own security policy.
- **No SLA**: Oracle Always Free instances can be reclaimed if region capacity is tight. Treat this as experimental, not production.
- **Ephemeral tunnels**: `cloudflared --url` gives a random URL that changes on every restart. Use a real tunnel + DNS record for stability.

## Rollback

```bash
docker compose -f docker-compose.yml -f docker-compose.tunnel.yml down
docker rmi ghcr.io/Human-prog/modelbridge:latest
# Revert to previous image tag if needed
```

## Cost summary

| Component | Cost |
|---|---|
| Oracle Cloud Always Free ARM instance | $0/month |
| Docker | $0 |
| Cloudflare Tunnel (free subdomain) | $0 |
| GitHub Container Registry (public repo) | $0 |
| Domain (optional) | $0–$15/year |
| **Total** | **$0/month** |
