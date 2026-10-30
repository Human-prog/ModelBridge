=== MODELBRIDGE DASHBOARD UI FAILURE SIMULATION ===

SCENARIO: User accesses dashboard through proxy / remote host / Docker.
Reference: dashboard/__init__.py lines 136-148, 327-329.

FAILURE MODE 1: __API_PORT__ placeholder NOT replaced
  Source: HTML served without get_dashboard_html() running
  Trigger: Cached response, file:// open, or misconfigured proxy
  Symptom: JS constructs URL `http://<host>:__API_PORT__/api/status`
           Browser tries to fetch a literal `__API_PORT__` hostname
  User sees: "API unreachable" / empty cards / error in console

FAILURE MODE 2: Remote hostname resolves, but API is loopback-only
  Source: window.location.hostname = proxy/remote hostname
         API_BASE = `http://proxy/:8765`
  Trigger: User accesses `https://proxy/dashboard` but API binds 127.0.0.1
  Symptom: Fetch fails silently (CORS/network error)
  User sees: All cards show "Loading..." forever or empty state

FAILURE MODE 3: CORS blocked (no CORS headers in server response)
  Source: server sends no Access-Control-Allow-Origin header
  Trigger: HTML loaded from file:// or different origin than API
  Symptom: Browser console: "CORS policy blocked"
  User sees: Same empty cards — no visual error message shown

FAILURE MODE 4: Non-loopback bind refused without --allow-remote
  Source: dashboard.start() raises ValueError (line 91-95)
  Trigger: User tries to bind dashboard to 0.0.0.0 without opt-in
  Symptom: Server crashes / service fails to start
  User sees: Nothing — service stops

VERIFICATION COMMANDS (simulated user perspective):

# Test 1: Direct loopback (should work)
curl -s http://127.0.0.1:8766/ | head -n 5
# Expected: <!DOCTYPE html> with <title>ModelBridge Dashboard</title>

# Test 2: Check API port injection
curl -s http://127.0.0.1:8766/ | grep -o 'const API_BASE = .*'
# Expected: const API_BASE = `http://127.0.0.1:8765`;
# If broken: const API_BASE = `http://127.0.0.1:__API_PORT__`;

# Test 3: Remote via nginx proxy (simulates "bloom" / external access)
# If nginx proxies to dashboard at 127.0.0.1:8766,
# and user accesses `http://proxy/`:
# - Dashboard loads (HTML from proxy)
# - API_HOST = proxy hostname
# - API_BASE = `http://proxy:__API_PORT__` or `http://proxy:8765`
# If proxy does NOT expose port 8765, fetch fails.
# User sees: "API unreachable" in status card.

# Test 4: Docker access from different container/network
# If user accesses via `http://localhost:8765/` (API) and
# `http://localhost:8766/` (dashboard) inside same container:
# Works (same loopback, same port).
# If user tries to access from browser on host through Docker port:
# Works if ports mapped correctly (`127.0.0.1:8765:8765` in compose).

WHAT IS WRONG WITH MODELBRIDGE DASHBOARD (current design):
- The JS relies on `window.location.hostname` to find the API.
- If served through nginx/proxy, the hostname is the proxy, not localhost.
- The API binds to loopback by default (`127.0.0.1`), so a proxy
  accessing `proxy:8765` will fail unless the proxy also proxies the
  API endpoint or exposes it.
- There is NO CORS header (`Access-Control-Allow-Origin`), so any
  cross-origin access (even same-host different port through proxy)
  will be blocked by the browser.
- The `__API_PORT__` replacement only works if the HTML is generated
  by `LocalDashboard.get_dashboard_html()` — if the HTML is cached,
  served from file://, or rendered statically, the placeholder stays.

FIX (for remote/proxy use):
1. Serve both API and dashboard through the same nginx proxy,
   or bind both to the same non-loopback interface with --allow-remote.
2. Add CORS to the API server (`Access-Control-Allow-Origin` for
   dashboard origin only).
3. Ensure `get_dashboard_html()` replaces the port (already does).
4. For proxy setups: either proxy `/api/*` to the API port, or
   inject the correct API host/port into the HTML at serve time.

=== SIMULATION CONCLUSION ===
User scenario ("bloom" / incorrect UI) matches Failure Mode 2 or 4:
Remote/proxy access to loopback-only dashboard breaks the JS fetch.
Fix: either bind both services to the same public interface with
--allow-remote + nginx auth, or serve both behind a single nginx
proxy that routes `/` → dashboard and `/api/*` → API server.
=== END ===
