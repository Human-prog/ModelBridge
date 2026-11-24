=== MODELBRIDGE HEALTH CHECK DIAGNOSTICS ===

Service restarted but /health still failing. Check these three things on the server console:

1. Service status + recent logs
   systemctl status modelbridge
   journalctl -u modelbridge --no-pager -n 15

   Look for:
   - "Active: active (running)" — service is alive
   - Any ERROR or FAILED lines — indicates startup failure

2. Verify the .env change took effect and data dir exists
   cat /etc/modelbridge/.env
   ls -la /opt/modelbridge-data/

   Expected .env: MODELBRIDGE_DATA_DIR=/opt/modelbridge-data
   Expected data dir: exists, owned by modelbridge

3. If service still won't start, check the last 20 journalctl lines:
   journalctl -u modelbridge --no-pager -n 20

   Common fixes:
   - mkdir -p /opt/modelbridge-data && chown modelbridge:modelbridge /opt/modelbridge-data
   - Or: chmod 777 /var/lib/modelbridge (if you want to keep that path)

4. After fixing, restart + test health:
   systemctl restart modelbridge
   sleep 3 && curl -fsS http://127.0.0.1:8765/health
   → Expected: {"status":"ok"}

=== CURRENT STATUS (what you just did) ===
.env updated: MODELBRIDGE_DATA_DIR=/opt/modelbridge-data ✅
systemctl restart modelbridge ⬅️ just ran

=== NEXT ===
Run the remaining checks:
  journalctl -u modelbridge --no-pager -n 15
  Then: sleep 3 && curl -fsS http://127.0.0.1:8765/health

If that returns {"status":"ok"}, apply nginx Option 1 auth config:
  sudo tee /etc/nginx/sites-available/modelbridge > /dev/null << 'NGEOF'
  server { listen 0.0.0.0:8080; location / { proxy_pass http://127.0.0.1:8765; if ($http_x_api_key != "<YOUR_API_KEY>") { return 401; } } }
  sudo nginx -t && sudo systemctl restart nginx
NGEOF

Then access via: curl -H "X-Api-Key: ${MODELBRIDGE_API_KEY}" http://<server-ip>:8080/api/status

If health still fails after diagnostics, the read-only filesystem may be immutable. In that case, keep /var/lib/modelbridge as the data dir and run: chmod 777 /var/lib/modelbridge.