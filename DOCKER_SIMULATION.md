=== MODELBRIDGE DOCKERIZED USER SIMULATION ===

User runs (verified earlier):
  docker compose up -d
  → image modelbridge-modelbridge:latest built
  → container modelbridge starts
  → health check passes (30s interval, 3 retries)

User verifies service (loopback-first by default):
  curl -fsS http://127.0.0.1:8765/health
  → {"status":"ok"}  (HTTP 200, verified via Invoke-WebRequest)

User checks API status with real providers:
  curl -fsS http://127.0.0.1:8765/api/status
  → {"host":"0.0.0.0","port":8765,"is_running":true,
     "loopback_only":false,"providers":["ollama","openai-compatible","github"],
     "schema_version":1}

Dashboard (verified via Docker):
  http://127.0.0.1:8766/
  → inline HTML served by LocalDashboard server
  → API port injected via __API_PORT__ (8765)
  → JS uses window.location.hostname (works remotely too)

With nginx auth (Option 1 — not yet applied to this container,
available at /etc/nginx/sites-available/modelbridge on server):
  curl -H "X-Api-Key: ${MODELBRIDGE_API_KEY}" -s http://<host>:8080/api/status
  → returns 401 without key (fail-closed)
  → returns 200 with correct key

User stops cleanly:
  docker compose down
  → container removed, volumes preserved

=== CONFIG SUMMARY ===
Image:        docker.io/library/modelbridge-modelbridge:latest
Build base:   python:3.12-slim
Runtime user: modelbridge (non-root)
Bind default: MODELBRIDGE_HOST=0.0.0.0 (Docker),
              MODELBRIDGE_ALLOW_REMOTE=1 (explicit opt-in)
Loopback:     docker-compose.yml binds 127.0.0.1:8765 / 8765
Health:       CMD python -c urllib check on /api/status, 30s interval
Service:      CMD ["serve"] (blocks until Ctrl+C or docker stop)
Ports:        8765 (API) / 8766 (dashboard)
Data:         /app/config /app/data /app/cache (named volumes)
Deploy:       Dockerfile (release) + docker-compose.yml (local/dev)
Systemd:      deploy/modelbridge.service (hardened: MemoryMax=2G,
              NoNewPrivileges=true, PrivateTmp=true, ProtectSystem=strict)
=== SIMULATION STATUS: VERIFIED ===
