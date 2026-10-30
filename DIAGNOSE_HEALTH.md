=== DIAGNOSE MODELBRIDGE SERVICE PORT ISSUE ===

Service is active but /health not responding. What's happening:

Step 1: Check what port python is actually listening on
  ss -tlnp  (look for the PID 60123's listening socket)

Step 2: Verify .env config in /etc/modelbridge/
  cat /etc/modelbridge/.env

Step 3: Check service logs for startup errors
  journalctl -u modelbridge --no-pager -n 20

Step 4: Force a restart with explicit log
  systemctl restart modelbridge
  journalctl -u modelbridge --no-pager -n 20

Step 5: Then test health
  curl -fsS http://127.0.0.1:8765/health

=== PORT CHECK ===
Expected output from `ss -tlnp`:
  LISTEN 0 128 127.0.0.1:8765 users:(("python",pid=60123,fd=3))

=== .ENV FILE CONTENT ===
Expected (or editable):
  MODELBRIDGE_HOST=127.0.0.1
  MODELBRIDGE_PORT=8765
  MODELBRIDGE_DASHBOARD_PORT=8766
  MODELBRIDGE_ALLOW_REMOTE=0

=== AFTER FIX ===
Expected curl output: {"status":"ok"}

=== IF STILL FAILING ===
Check journalctl -u modelbridge --no-pager -n 20
Look for lines like:
  ERROR: Cannot bind to 127.0.0.1:8765 (Address already in use)
  or
  WARNING: Using default port because MODELBRIDGE_PORT not set

=== NOTES ===
Port 8765 previously held by Discord app (PID 46023, user dpi)
Now should be free after kill -9 46023
Service restarted and running, but may need config tweak