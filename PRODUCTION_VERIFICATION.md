# ModelBridge — Production Deployment Verification Report

**Status:** COMPLETED (Phase 1 verified)
**Verified against:** running instance on production ports 127.0.0.1:8765 (API) / 127.0.0.1:8766 (Dashboard)
**Date:** 2026-12-03
**Baseline:** `src/modelbridge/dashboard/__init__.py` (frontend overhaul, baseline for this phase — no redesign undertaken)

---

## 1. Port status

| Port | Service | State | Owner (PID) | Notes |
|------|---------|-------|-------------|-------|
| 127.0.0.1:8765 | API (LocalAPIServer) | OCCUPIED — Listen | 19240 | Intended production API port |
| 127.0.0.1:8766 | Dashboard (LocalDashboard) | OCCUPIED — Listen | 19240 | Intended production dashboard port |
| 127.0.0.1:8790 | Alt API (scratch harness) | OCCUPIED — Listen | 35664 | Alternate port used in earlier verification |
| 127.0.0.1:8791 | Alt Dashboard (scratch harness) | OCCUPIED — Listen | 35664 | Alternate port used in earlier verification |

Port checks performed two ways and agreed: `powershell Get-NetTCPConnection -LocalPort` and direct TCP connect probes. `netstat`/`ss` are unavailable in this shell; PowerShell mapping is authoritative on Windows.

**Conclusion:** Production ports 8765 and 8766 are NOT free — both are occupied by a single ModelBridge instance (PID 19240). This contradicts the prior handoff note that the ports were free.

---

## 2. Process identification

### PID 19240 — ModelBridge on production ports
- Executable: `C:\Users\Arega\AppData\Roaming\uv\python\cpython-3.14-windows-x86_64-none\python.exe` (uv-managed CPython 3.14.9)
- Serves: LocalAPIServer on 8765 + LocalDashboard on 8766
- Bound to 127.0.0.1 only (loopback). `/api/status` reports `loopback_only: true`, `auth_required: false`, `auth_mode: loopback`.
- No `server.pid` file exists anywhere under the user profile (`config_dir/server.pid` is the normal halt target; it is absent).
- Not launched via the normal `modelbridge serve` CLI (that path always writes `server.pid` and installs SIGINT/SIGTERM halt handlers — see `src/modelbridge/cli/serve.py`).
- Consistent with the scratch harness `start_servers.py` (binds exactly 8765/8766, no pid file, no signal handlers). Script name could not be confirmed directly because `Get-Process` returned an empty CommandLine for this PID.

### PID 35664 — Alternate-port verification harness
- Executable: same uv CPython 3.14.9
- Serves 8790/8791 = `verify_dash.py` (the harness previously verified on alternate ports).
- Still running — an orphaned verification server.

### Other processes observed (not bound to these ports)
- `start_servers.py` (scratch) — multiple instances seen in the process list
- `dashboard_api.py` — running under the Hermes install environment (unrelated to ModelBridge ports)

**No production `modelbridge serve` process is running.** The environment is served by scratch harnesses, not the normal startup mechanism.

---

## 3. Startup mechanism (intended / normal)

`python -m modelbridge` → `src/modelbridge/__main__.py` → `modelbridge.cli.app()` → `serve` command (`src/modelbridge/cli/serve.py`).

Normal production startup:
- `LocalAPIServer(DEFAULT_HOST="127.0.0.1", DEFAULT_PORT=8765)` + `LocalDashboard(DASHBOARD_HOST="127.0.0.1", DASHBOARD_PORT=8766)` launched together from one process.
- Writes `server.pid` to `config_dir/server.pid` (resolves to `AppData/Local/modelbridge/server.pid` by default).
- Installs SIGINT/SIGTERM handlers that halt both servers.
- Loopback-only by default; non-loopback binding requires explicit `--allow-remote` + bearer token (`_require_loopback_or_opt_in` in `api/server.py`).
- API entry points: `__main__.py` `if __name__ == "__main__"` guard; `api/server.py` `DEFAULT_PORT = 8765`; `dashboard/__init__.py` `DASHBOARD_PORT = 8766`.

**Gap:** The currently running production-port instance is a scratch `start_servers.py`, not `modelbridge serve`. There is no pid file, so there is no clean pid-targeted shutdown path for the running instance.

---

## 4. API health (verified, port 8765)

| Endpoint | HTTP | Result |
|----------|------|--------|
| `GET /health` | 200 | `{"status": "ok"}` |
| `GET /api/status` | 200 | `{host: "127.0.0.1", port: 8765, is_running: true, loopback_only: true, auth_required: false, auth_mode: "loopback", providers: ["ollama","openai-compatible","github"], schema_version: ...}` |
| `GET /api/providers` | 200 | 3 providers: ollama, openai-compatible, github |
| `GET /api/platforms` | 200 | opencode detected (v2.0.30, json_file config), openclaw |
| `GET /api/diagnostics` | 200 | Windows, python 3.14.9, adapter/provider info |
| `GET /api/agents` | 200 | `[]` (no agents registered) |
| `GET /v1/models` | 200 | model list (ollama-backed, e.g. qwen2.5-abliterate:1.5b) |

**API starts successfully: YES.** Responds to health/status requests: YES.

---

## 5. Dashboard health (verified, port 8766)

| Check | Result |
|-------|--------|
| `GET /` | HTTP 200, `text/html` |
| Serves new overhauled HTML | YES (~85.8 KB, `<title>ModelBridge Dashboard</title>`, dark-theme CSS vars `--bg: #090D14`) |
| Dynamic API port injected | YES — HTML references port `8765`; the `__API_PORT__` placeholder is replaced (not present literally) |
| Loopback-only | YES — binds 127.0.0.1; dashboard rejects non-loopback hosts |
| No external requests | YES — CSP `connect-src` header limits to `'self' http://127.0.0.1:* http://localhost:*` |

**Dashboard starts successfully: YES.** Serves the new HTML: YES.

---

## 6. Integration verification (dashboard ↔ API)

The dashboard on 8766 communicates with the API on 8765 using the dynamically injected API port (8765 written into the served HTML). CSP permits only loopback connections, so the dashboard cannot reach external hosts. Provider data and diagnostics are retrievable through the API (verified above). **Integration: WORKING.**

---

## 7. Security checklist

| Check | Result |
|-------|--------|
| No unexpected external network exposure | PASS — both services bind 127.0.0.1 only; non-loopback requires `--allow-remote` + token |
| No credentials in logs | PASS — no log files under the project; `MetricTracker`/audit log are content-free (metadata only) |
| No orphaned verification servers on production ports | FAIL — orphaned verification harness still on 8790/8791 (PID 35664) |
| No unexpected duplicate processes | PARTIAL — one ModelBridge instance on prod ports (PID 19240); scratch harnesses present |
| Loopback-only confirmed | PASS — `/api/status` `loopback_only: true` |

No credentials appear in logs or responses. No router port forwarding used. Nothing exposed publicly.

---

## 9. Milestone 1 — Startup reliability & PID handling (implemented)

Changes made to `src/modelbridge/cli/serve.py` and `src/modelbridge/cli/shared.py`:

**PID handling (`shared.py`):**
- `_write_pid_file()` — writes the current process PID to `config_dir/server.pid` atomically (os.replace for crash safety).
- `_read_pid_file()` — reads and parses the PID file with error handling.
- `_process_alive(pid)` — checks whether a process with the given PID exists (Windows: `OpenProcess` + `GetExitCodeProcess`; Unix: `os.kill(pid, 0)`).
- `_process_cmdline(pid)` — reads the process command line to identify the process (Windows: WMI/WMIC fallback to `tasklist`; Unix: `/proc/PID/cmdline`).
- `_is_modelbridge_process(pid)` — verifies a process is actually ModelBridge by checking its command line for modelbridge/uv/python identifiers; never trusts a PID file alone.
- `_is_stale_pid_file(pid_file)` — detects stale PID files (PID dead, or PID alive but not ModelBridge).
- `_cleanup_stale_pid_file()` — removes a stale PID file and logs the reason.
- `_remove_pid_file_if_owned()` — removes `server.pid` only when the stopping process owns it (PID matches and process is the current ModelBridge instance).
- `_fail(msg)` — consistent `typer.Exit(1)` failure reporting.

**Serve lifecycle (`serve.py`):**
- Before startup: reads existing PID file; if PID alive and is ModelBridge, refuses duplicate startup with `_fail()`; if stale, cleans it up.
- On startup: writes `server.pid` after both servers start successfully.
- `dashboard` command: uses `_remove_pid_file_if_owned()` instead of bare `_remove_pid_file()`.
- `kill` command: verifies `_is_modelbridge_process(pid)` before signaling; refuses to signal unrelated processes; reports stale PID file when process not alive.
- Shutdown: removes PID file only if the current process owns it; stops servers in reverse order; does not touch unrelated processes.
- Partial startup failure: if the API fails to start, the dashboard is never started; no orphaned servers; PID file is not written.

**Windows process behavior:** Investigated — `GetExitCodeProcess` via `ctypes`/`kernel32` is used for liveness checks (avoids `psutil` dependency); command-line inspection uses WMIC/WMI with `tasklist` fallback. A PID file alone never proves a process is ModelBridge; identity is verified via command line before any action.


1. **Production ports occupied by a scratch harness, not `modelbridge serve`.** PID 19240 (start_servers.py-style) holds 8765/8766; no `server.pid` exists, so the normal pid-targeted shutdown cannot be used. To establish a clean production environment, either adopt the running instance as-is or stop the scratch harness and launch via `python -m modelbridge serve` / `modelbridge serve`. Per the execution rules, no process was terminated — ownership was identified and reported.
2. **Orphaned verification harness on 8790/8791** (PID 35664) — the previously tested alternate server is still running and should be stopped to clean the environment.
3. **No PID file** → no clean halt target for the running instance; restart/shutdown must be handled manually until a `modelbridge serve` instance owns the ports.
4. API `/api/agents` returns `[]` — no agents registered yet (a Phase 3 backend gap, not a deployment defect).

---

## What works today vs. what remains

**Works today (verified):**
- API on 127.0.0.1:8765 — health, status, providers, platforms, diagnostics, models.
- Dashboard on 127.0.0.1:8766 — serves the overhauled HTML, API port injected, loopback-only, CSP enforced.
- Dashboard↔API integration using the dynamically injected port.

**Not available / gaps:**
- No clean `modelbridge serve` production instance (scratch harness running instead; no pid file).
- Orphaned alt-port verification harness (8790/8791).
- No agents registered (`/api/agents` empty).
- No workflow execution backend (Phase 3 gap).

**Recommended next step:** Stop the orphaned 8790/8791 harness, then start ModelBridge via the normal `modelbridge serve` mechanism so a `server.pid` exists and the production environment is clean and controllable. Re-run this verification after that change.
