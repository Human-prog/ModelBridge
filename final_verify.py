import re
import subprocess
import sys
from pathlib import Path

from modelbridge.api.server import LocalAPIServer
from modelbridge.dashboard import create_dashboard
from modelbridge.dashboard_api.openapi import build_openapi_schema

ROOT = Path(__file__).resolve().parent

s = LocalAPIServer(port=0, production_mode=False)
r = s.dashboard_router
print(f"Router: {len(r.routes)} routes")
schema = build_openapi_schema(r)
print(f"OpenAPI: {len(schema['paths'])} paths, {len(schema['components']['schemas'])} schemas")
d = create_dashboard(port=0)
html = d.get_dashboard_html()
checks = {
    "Dashboard HTML loads": len(html) > 0,
    "HTML length > 100k": len(html) > 100000,
    "Mouse spotlight element": "mouse-spotlight" in html,
    "Motion bundled inline": 'src="motion.js"' not in html
    and "animateCounter" in html
    and "halftone" in html,
    "Halftone-bg elements": "halftone-bg" in html,
    "Overview page": 'id="route-overview"' in html and "Infrastructure status" in html,
    "Infrastructure status": "Infrastructure status" in html,
    "Press class": "press" in html,
    "Keyframes present": "keyframes" in html,
    "Cubic-bezier transitions": "cubic-bezier" in html,
    "Slide right animation": "slide-right-in" in html,
    "Counter animation": "count-up" in html,
    "Permissions & Policies page": 'id="route-permissions"' in html,
    "Permission metrics": all(
        x in html
        for x in (
            "permissions-count",
            "permissions-loopback",
            "permissions-auth",
            "permissions-mtls",
        )
    ),
}
all_pass = True
for name, result in checks.items():
    status = "PASS" if result else "FAIL"
    if not result:
        all_pass = False
    print(f"[{status}] {name}")
print()


def run_pytest(suite):
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "pytest", *suite, "-q", "-p", "no:warnings", "-o", "addopts="],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    output = (result.stdout or "") + (result.stderr or "")
    summary = ""
    for line in reversed(output.splitlines()):
        stripped = line.strip()
        if not stripped:
            continue
        if re.search(r"\b\d+ (passed|failed|error|skipped|xfailed|xpass)\b", stripped):
            summary = stripped
            break
    if not summary:
        summary = next(
            (line.strip() for line in reversed(output.splitlines()) if line.strip()), "no output"
        )
    passed = result.returncode == 0
    print(f"[{'PASS' if passed else 'FAIL'}] pytest {' '.join(suite)} — {summary or 'no output'}")
    if not passed:
        print(output[-4000:])
    return passed


all_pass &= run_pytest(
    ["tests/unit/test_credentials.py", "tests/unit/test_encrypted_credential_store.py"]
)
all_pass &= run_pytest(["tests/unit/test_dashboard.py"])
all_pass &= run_pytest(["tests/marketplace"])

print()
if all_pass:
    print("ALL CHECKS PASSED")
    sys.exit(0)
print("SOME CHECKS FAILED")
sys.exit(1)
