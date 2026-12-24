"""ModelBridge resource monitoring.

Phase 12: read-only CPU/RAM metrics via OS interfaces; concurrency and queue
bounds; backpressure and degradation rules for routing.  No kernel driver or
privileged helper is used; limitations are recorded per-OS.
"""

from __future__ import annotations

import os
import platform
from contextlib import suppress
from typing import Any, TypedDict

# Try to import psutil for rich cross-platform readings; fall back gracefully.
HAS_PSUTIL = False
try:  # pragma: no cover - psutil truly unavailable
    import psutil

    HAS_PSUTIL = True
except ImportError:  # pragma: no cover - psutil truly unavailable
    pass


class SystemMetrics(TypedDict, total=False):
    """Read-only system metric snapshot captured at a point in time."""

    cpu_percent: float  # 0.0 - 100.0
    cpu_count: int | None  # logical CPUs, or None if unreadable
    memory_total_bytes: int | None
    memory_available_bytes: int | None
    memory_percent: float | None
    platform: str  # e.g. "Windows", "Linux", "Darwin"


def capture() -> SystemMetrics:
    """Return read-only system metrics (CPU + RAM) at the moment of the call.

    Strategy:
    1. If ``psutil`` is installed: use it for accurate, cross-platform readings.
    2. Otherwise: fall back to stdlib (``os.cpu_count``, platform-specific
       memory info).

    Limitations (recorded per-OS):
    - GPU metrics are *not* included; they require a separate privileged
      integration that is out of scope for Phase 12.
    - Swap details, disk I/O, and per-process metrics are not part of this
      snapshot.
    - If neither psutil nor stdlib can read a value, the key is simply absent
      from the returned ``SystemMetrics`` dict.
    """
    p = platform.system()

    if HAS_PSUTIL:  # pragma: no cover - psutil code path
        with suppress(Exception):
            mem = psutil.virtual_memory()
            cpu = psutil.cpu_percent(interval=0.0)
            count = psutil.cpu_count()
            return {
                "platform": p,
                "cpu_percent": cpu,
                "cpu_count": count,
                "memory_total_bytes": mem.total,
                "memory_available_bytes": mem.available,
                "memory_percent": mem.percent,
            }

    # Stdlib-only fallback
    count = os.cpu_count()
    total_bytes: int | None = None
    available_bytes: int | None = None
    cpu_percent_val: float | None = None

    # --- Linux: read /proc/meminfo ---
    if p == "Linux":
        try:  # pragma: no cover - platform-specific
            with open("/proc/meminfo") as f:
                lines = f.readlines()
            total_line = next((entry for entry in lines if entry.startswith("MemTotal:")), None)
            avail_line = next((entry for entry in lines if entry.startswith("MemAvailable:")), None)
            if total_line:
                total_bytes = int(total_line.split()[1]) * 1024
            if avail_line:
                available_bytes = int(avail_line.split()[1]) * 1024
        except Exception:  # noqa: S110 - fallback when /proc/meminfo unavailable; pragma: no cover  # nosec: B110
            pass

    # --- Darwin/macOS: best-effort approximation ---
    if p == "Darwin":
        try:  # pragma: no cover - platform-specific
            # nosec: S607 - os.sysconf is macOS system utility
            sysconf = getattr(os, "sysconf", None)
            if sysconf is not None:
                total_bytes = sysconf("SC_PHYS_PAGES") * sysconf("SC_PAGE_SIZE")
                available_bytes = total_bytes  # approximation
        except Exception:  # noqa: S110 - fallback when sysconf unavailable; pragma: no cover  # nosec: B110
            pass

    # --- Windows: ctypes GlobalMemoryStatusEx ---
    if p == "Windows":
        try:  # pragma: no cover - platform-specific
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            statex = MEMORYSTATUSEX()
            statex.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            windll = getattr(ctypes, "windll", None)
            if windll is not None:
                windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(statex))
            total_bytes = statex.ullTotalPhys
            available_bytes = statex.ullAvailPhys
            cpu_percent_val = float(statex.dwMemoryLoad)
        except Exception:  # noqa: S110 - fallback when ctypes unavailable; pragma: no cover  # nosec: B110
            pass

    result: SystemMetrics = {
        "platform": p,
        "cpu_count": count,
    }
    if cpu_percent_val is not None:
        result["cpu_percent"] = cpu_percent_val
    if total_bytes is not None:
        result["memory_total_bytes"] = total_bytes
    if available_bytes is not None:
        result["memory_available_bytes"] = available_bytes
    # Compute a rough percentage only when both values are available
    if total_bytes is not None and available_bytes is not None and total_bytes > 0:
        percent = round(100.0 * (1.0 - available_bytes / total_bytes), 1)
        result["memory_percent"] = percent

    return result


def format_metrics(metrics: SystemMetrics) -> str:
    """Return a human-readable summary of system metrics."""
    parts: list[str] = []
    parts.append(f"Platform: {metrics.get('platform', '?')}")

    cpu = metrics.get("cpu_percent")
    cpu_count = metrics.get("cpu_count")
    if cpu is not None and cpu_count is not None:
        parts.append(f"CPU: {cpu:.1f}% (count: {cpu_count})")
    else:
        parts.append("CPU: N/A")

    total_bytes = metrics.get("memory_total_bytes")
    available_bytes = metrics.get("memory_available_bytes")
    pct = metrics.get("memory_percent")
    if total_bytes is not None and available_bytes is not None:
        total_gb = (total_bytes or 0) / (1024**3)
        avail_gb = (available_bytes or 0) / (1024**3)
        mem_parts: list[str] = []
        if pct is not None:
            mem_parts.append(f"{pct:.1f}%")
        if total_gb is not None:
            mem_parts.append(f"{total_gb:.1f} GB total")
        if avail_gb is not None:
            mem_parts.append(f"{avail_gb:.1f} GB available")
        parts.append(f"RAM: {' '.join(mem_parts)}")
    else:
        parts.append("RAM: N/A")

    return " | ".join(parts)


def mem_dict() -> dict[str, Any]:
    """Return memory info as a plain dict (used for diagnostics export)."""
    return {
        "memory_total_bytes": None,
        "memory_available_bytes": None,
        "memory_percent": None,
    }
