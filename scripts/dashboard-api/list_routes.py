"""Print the dashboard route table for documentation."""

from __future__ import annotations

import re

from modelbridge.api.server import LocalAPIServer


def main() -> None:
    server = LocalAPIServer(port=0, production_mode=False)
    try:
        router = server.dashboard_router
        print(f"{'Method':<7} {'Path':<45} {'Role':<10} {'Name':<30} Status")
        print("-" * 110)
        for route in router.routes:
            path = route.pattern.pattern.removeprefix("^").removesuffix("$")
            path = re.sub(r"\(\?P<([A-Za-z_][A-Za-z0-9_]*)>[^)]+\)", r"{\1}", path)
            print(
                f"{route.method:<7} {path:<45} {route.role:<10} "
                f"{route.name:<30} {route.status_code}"
            )
    finally:
        server.stop()


if __name__ == "__main__":
    main()
