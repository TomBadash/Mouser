"""
memory_monitor.py — periodic process-memory self-reporting.

Long-running memory growth (issues #150, #233, #238, #314) is almost always
*native* memory on macOS (Foundation / Quartz / IOKit), which Python-level
tools cannot see. To make every bug report carry the growth curve, this module
writes one line to the regular Mouser log at startup and then every
``interval`` seconds::

    [Memory] footprint=212.4MB rss=198.0MB py_heap_blocks=412330 threads=14 uptime=3600s

How to read it:

* ``footprint`` — macOS ``phys_footprint`` (what Activity Monitor shows as
  "Memory"); Windows private bytes; elsewhere the resident set size.
* ``rss`` — resident set size.
* ``py_heap_blocks`` — blocks currently allocated by the Python allocator.
  If ``footprint`` climbs while this stays flat, the leak is native, not
  Python objects.

Sampling is read-only and cheap (a syscall plus two counters), and every
failure is swallowed: monitoring must never take the app down.
"""

from __future__ import annotations

import ctypes
import functools
import os
import struct
import sys
import threading
import time

_MB = 1024.0 * 1024.0

# Default sampling period. 10 minutes -> ~144 short lines/day, a few KB.
DEFAULT_INTERVAL_SECONDS = 600.0


# ── Platform samplers ───────────────────────────────────────────────────────
# Each returns ``{"footprint": bytes, "rss": bytes}`` (either key optional) or
# an empty dict when the platform call is unavailable.

# The library handles and struct types below are built once and reused. ctypes
# keeps every type passed to ``POINTER()`` for the life of the process, so
# declaring them per sample would make this monitor a leak of its own.

@functools.lru_cache(maxsize=None)
def _macos_api():
    try:
        libsystem = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
    except OSError:
        libsystem = ctypes.CDLL(None, use_errno=True)  # already-loaded symbols
    libsystem.mach_task_self.restype = ctypes.c_uint32
    libsystem.task_info.argtypes = [
        ctypes.c_uint32,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    libsystem.task_info.restype = ctypes.c_int
    return libsystem


def _sample_macos() -> dict[str, int]:
    libsystem = _macos_api()

    task_vm_info = 22  # TASK_VM_INFO
    # task_vm_info_data_t grows with each OS revision; hand the kernel a buffer
    # larger than any known revision and it fills in what it supports.
    words = 128
    buf = (ctypes.c_uint32 * words)()
    count = ctypes.c_uint32(words)
    kr = libsystem.task_info(
        libsystem.mach_task_self(), task_vm_info, ctypes.byref(buf), ctypes.byref(count)
    )
    if kr != 0:
        return {}
    raw = bytes(buf)
    # Offsets from <mach/task_info.h>: resident_size @16, phys_footprint @144.
    # phys_footprint only exists from REV1 (count >= 38 words -> 152 bytes).
    out = {"rss": struct.unpack_from("<Q", raw, 16)[0]}
    if count.value * 4 >= 152:
        out["footprint"] = struct.unpack_from("<Q", raw, 144)[0]
    return out


def _sample_linux() -> dict[str, int]:
    with open("/proc/self/statm", "rb") as fh:
        fields = fh.read().split()
    rss = int(fields[1]) * os.sysconf("SC_PAGE_SIZE")
    return {"rss": rss}


@functools.lru_cache(maxsize=None)
def _windows_api():
    from ctypes import wintypes

    class _Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
            ("PrivateUsage", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(_Counters), wintypes.DWORD,
    ]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    return _Counters, kernel32, psapi


def _sample_windows() -> dict[str, int]:
    counters_type, kernel32, psapi = _windows_api()
    counters = counters_type()
    counters.cb = ctypes.sizeof(counters_type)
    if not psapi.GetProcessMemoryInfo(
        kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb
    ):
        return {}
    return {
        "rss": int(counters.WorkingSetSize),
        "footprint": int(counters.PrivateUsage),
    }


def sample_process_memory() -> dict[str, int]:
    """Return ``{"footprint": bytes, "rss": bytes}`` for this process.

    Keys the platform cannot provide are omitted; an empty dict means no
    sampler worked. Never raises.
    """
    try:
        if sys.platform == "darwin":
            stats = _sample_macos()
        elif sys.platform.startswith("linux"):
            stats = _sample_linux()
        elif sys.platform == "win32":
            stats = _sample_windows()
        else:
            stats = {}
    except Exception:
        return {}
    if "rss" in stats and "footprint" not in stats:
        stats["footprint"] = stats["rss"]
    return stats


def format_memory_line(stats: dict[str, int], *, uptime: float) -> str:
    """Render one ``[Memory]`` log line from a sample."""
    parts = []
    if "footprint" in stats:
        parts.append(f"footprint={stats['footprint'] / _MB:.1f}MB")
    if "rss" in stats:
        parts.append(f"rss={stats['rss'] / _MB:.1f}MB")
    if not stats:
        # Say so explicitly: a line with no memory figure looks like a bug.
        parts.append("footprint=unavailable")
    getblocks = getattr(sys, "getallocatedblocks", None)
    if getblocks is not None:
        parts.append(f"py_heap_blocks={getblocks()}")
    parts.append(f"threads={threading.active_count()}")
    parts.append(f"uptime={int(uptime)}s")
    return "[Memory] " + " ".join(parts)


class MemoryMonitor:
    """Logs a ``[Memory]`` line at start and then every ``interval`` seconds."""

    def __init__(self, interval: float = DEFAULT_INTERVAL_SECONDS, *, log=print):
        self._interval = max(1.0, float(interval))
        self._log = log
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._started_at = time.monotonic()

    def log_once(self) -> None:
        try:
            line = format_memory_line(
                sample_process_memory(), uptime=time.monotonic() - self._started_at
            )
            self._log(line)
        except Exception:
            pass

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._started_at = time.monotonic()
        self._thread = threading.Thread(
            target=self._run, daemon=True, name="MemoryMonitor"
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    def _run(self) -> None:
        self.log_once()
        while not self._stop.wait(self._interval):
            self.log_once()
