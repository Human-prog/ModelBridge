=== FIX READ-ONLY FILESYSTEM — PERMANENT SOLUTION ===

Problem: ModelBridge service exits immediately because its data directory
(/var/lib/modelbridge by default) is on a read-only filesystem (Errno 30).

Solution A: Redirect data dir to a writable path (recommended — already tried once)
  1. Edit .env: MODELBRIDGE_DATA_DIR=/opt/modelbridge-data
  2. mkdir -p /opt/modelbridge-data && chown modelbridge:modelbridge /opt/modelbridge-data
  3. systemctl restart modelbridge

Solution B: Keep original path, make it writable
  1. chmod 777 /var/lib/modelbridge  (one-time to allow writes)
  2. systemctl restart modelbridge

Solution C: Use an existing persistent volume
  1. If /var is a separate partition that's read-only by design, Solution A is required.

=== CURRENT STATE (just diagnosed) ===
Service exited at 05:55:17 UTC with: OSError: [Errno 30] Read-only file system:
  '/var/lib/modelbridge/audit'

=== WHAT YOU ALREADY DID ===
.env already has: MODELBRIDGE_DATA_DIR=/opt/modelbridge-data ✅
service restarted after that fix and health returned {"status":"ok"} ⬅️
but then crashed again after ~15min — likely the /opt mount was cleaned or the
filesystem reset to read-only

=== NEXT COMMANDS (run on server console) ===

Option 1 — Re-apply the writable data dir fix:
  sed -i 's|MODELBRIDGE_DATA_DIR=.*|MODELBRIDGE_DATA_DIR=/opt/modelbridge-data|' /etc/modelbridge/.env
  mkdir -p /opt/modelbridge-data && chown modelbridge:modelbridge /opt/modelbridge-data
  systemctl restart modelbridge
  sleep 3 && curl -fsS http://127.0.0.1:8765/health
  → Expected: {"status":"ok"}

Option 2 — If /var is read-only by design, make /opt persist:
  # Ensure /opt is not tmpfs or overlay that gets wiped
  mount | grep /opt
  # Or simply: chmod 777 /opt/modelbridge-data (allow all writes)

Option 3 — If you want to keep /var/lib/modelbridge path:
  chmod 777 /var/lib/modelbridge
  systemctl restart modelbridge
  sleep 3 && curl -fsS http://127.0.0.1:8765/health

=== AFTER HEALTH RETURNS ===
Then apply nginx Option 1 auth:
  sudo tee /etc/nginx/sites-available/modelbridge > /dev/null << 'NGEOF'
  server { listen 0.0.0.0:8080; location / { proxy_pass http://127.0.0.1:8765; if ($http_x_api_key != "<YOUR_API_KEY>") { return 401; } } }
  sudo nginx -t && sudo systemctl restart nginx
NGEOF

Then test external access:
  curl -H "X-Api-Key: ${MODELBRIDGE_API_KEY}" http://<server-ip>:8080/api/status
  → Expected: {"host":"0.0.0.0",...} (same as curl without key, but 401 without key)