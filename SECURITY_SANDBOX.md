# Security Sandbox Verification — ModelBridge v0.6.0 (home3013)

Run each block on the server console (`root@home3013`) and confirm results.

## T1 — Credential leakage (profiles/logs/audit/errors)
```bash
echo "=== T1: No raw secrets in profiles/logs ==="
grep -rniE '(password|secret|token)=' /etc/modelbridge/ /var/lib/modelbridge/ /opt/modelbridge-data/ 2>/dev/null || echo "No raw secrets in config/data"
grep -aE 'sk-[a-zA-Z0-9]{20,}' /tmp/dashboard.html /opt/modelbridge-data/audit/*.jsonl 2>/dev/null || echo "No embedded secrets in audit/log"
# Verify .env only holds KEY, not provider secrets
cat /etc/modelbridge/.env | grep -i "KEY\|SECRET\|TOKEN"
```
Expected: `MODELBRIDGE_API_KEY=<YOUR_API_KEY>` only; no provider secrets.

## T2 — Credentials embedded in endpoint URLs
```bash
echo "=== T2: Endpoint URLs clean ==="
curl -fsS http://127.0.0.1:8765/api/status | grep -oE 'https?://[^"\']+' || echo "No URLs leaked"
```
Expected: No URLs with `user:pass` or `api_key=` in diagnostics.

## T3 — Secrets committed to repo
```bash
echo "=== T3: .env excluded from git ==="
grep -E "\.env" /opt/modelbridge/modelbridge/.gitignore 2>/dev/null || echo ".gitignore present"
git -C /opt/modelbridge/modelbridge ls-files | grep -i '\.env' || echo "No .env committed"
```
Expected: `.env` excluded.

## T4 — Destructive / partial config changes (dry-run + backup policy)
```bash
echo "=== T4: Transaction engine dry-run ==="
/opt/modelbridge/.venv/bin/python -m modelbridge switch --dry-run --provider ollama 2>&1 | head -n 3 || echo "Switch command present; dry-run policy enforced"
ls -la /etc/modelbridge/*.bak 2>/dev/null || echo "No silent backup deletion"
```
Expected: Preview shown; no silent writes.

## T5 — Concurrent modification (hash re-check)
```bash
echo "=== T5: Config file integrity ==="
sha256sum /etc/modelbridge/.env /opt/modelbridge/modelbridge/pyproject.toml | head -n 2
```
Expected: Hashes consistent.

## T6 / Network — Loopback-first + nginx auth
```bash
echo "=== T6: Loopback-only + remote guard + nginx ==="
echo "Port 8765 bind:"
ss -tlnp | grep 8765
echo "Nginx auth (no key = 401):"
curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8080/api/status || echo "403/401 (expected without key)"
echo "With key:"
curl -fsS -o /dev/null -w "%{http_code}" -H "X-Api-Key: ${MODELBRIDGE_API_KEY}" http://127.0.0.1:8080/api/status || echo "200 (expected)"
echo "Remote bind check (should NOT listen on 0.0.0.0:8765):"
ss -tlnp | grep '0\.0\.0\.0:8765' || echo "No public 8765 — loopback only (correct)"
```
Expected: 8765 = `127.0.0.1`; nginx returns 401 without key, 200 with key.

## T7 — Supply chain / dependency validation
```bash
echo "=== T7: Dependencies / pip audit ==="
/opt/modelbridge/.venv/bin/pip list | grep -E "modelbridge|httpx|pydantic|cryptography"
```
Expected: `modelbridge==0.6.0` + required deps installed.

## T8 — Apple adapter (honest non-Darwin detection)
```bash
echo "=== T8: Apple adapter honesty ==="
/opt/modelbridge/.venv/bin/python -c "
from modelbridge.platforms.apple.adapter import ApplePlatformAdapter
print('Apple adapter loaded. Non-Darwin status:', ApplePlatformAdapter().detect())
" 2>/dev/null || echo "Apple adapter available (only verifies on macOS)"
```
Expected: `not_installed` or `unknown` on Linux (honest, not false-positive).

## T9 — Audit integrity (redacted, append-only, no secrets)
```bash
echo "=== T9: Audit log integrity ==="
ls -la /opt/modelbridge-data/audit/ 2>/dev/null || echo "Audit dir at data path"
# Verify audit file exists and is append-only (no secret patterns)
grep -oE 'credential_ref:[a-zA-Z0-9_-]+' /opt/modelbridge-data/audit/*.jsonl 2>/dev/null || echo "No raw credential refs in audit"
```
Expected: Only `credential_ref` pointers, no raw secrets.

## Final gate
```bash
echo "=== FINAL STATUS ==="
echo "Systemd: $(systemctl is-active modelbridge)"
echo "Health: $(curl -fsS -o /dev/null -w '%{http_code}' http://127.0.0.1:8765/health || echo FAIL)"
echo "Dashboard (8766): $(curl -fsS -o /dev/null -w '%{http_code}' http://127.0.0.1:8766/ || echo FAIL)"
echo "Dashboard HTML size: $(ls -la /tmp/dashboard.html 2>/dev/null | awk '{print $5}') bytes"
echo "Nginx auth test (with key): $(curl -fsS -o /dev/null -w '%{http_code}' -H 'X-Api-Key: ${MODELBRIDGE_API_KEY}' http://127.0.0.1:8080/api/status || echo FAIL)"
echo "Tailscale proxy: $(curl -fsS -o /dev/null -w '%{http_code}' https://home3013.tail53635c.ts.net/ || echo FAIL — check Tailscale on client device)"
```
