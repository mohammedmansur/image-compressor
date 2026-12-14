"""Performance modes: how much CPU / memory the app is allowed to use."""
from __future__ import annotations

import ctypes
import os
import sys
from dataclasses import dataclass

MODES = ("low", "balanced", "max")
CORES = os.cpu_count() or 4
# Measured: the AI models stop getting faster beyond ~10 threads.
USEFUL_THREADS = min(CORES, 10)
# Measured on this PC: 1 thread ≈ 4x slower than 10 threads → time ∝ (10/threads)^0.6
SCALING_EXP = 0.6


@dataclass(frozen=True)
class Profile:
    mode: str
    threads: int          # CPU threads for the AI model
    priority: str         # process priority while working: idle / below_normal / normal
    pause: float          # seconds to rest between images (lets the CPU cool down)
    mem_arena: bool       # onnxruntime memory arena: faster but holds more RAM


def profile(mode: str) -> Profile:
    if mode == "low":
        return Profile("low", 1, "idle", 0.3, False)
    if mode == "max":
        return Profile("max", USEFUL_THREADS, "normal", 0.0, True)
    return Profile("balanced", max(1, min(4, CORES // 2)), "below_normal", 0.0, True)


def ai_time_factor(p: Profile) -> float:
    """How many times slower the AI model runs in this mode than at full speed."""
    return (USEFUL_THREADS / max(1, min(p.threads, USEFUL_THREADS))) ** SCALING_EXP


def encode_time_factor(p: Profile) -> float:
    """Compression is single-threaded; idle priority makes it a little slower when the PC is busy."""
    return {"idle": 1.15, "below_normal": 1.05}.get(p.priority, 1.0)


_PRIORITY_CLASS = {"idle": 0x40, "below_normal": 0x4000, "normal": 0x20}


def set_priority(priority: str) -> None:
    """Set this process's CPU priority (best effort, never raises)."""
    try:
        if sys.platform == "win32":
            k32 = ctypes.windll.kernel32
            k32.SetPriorityClass(k32.GetCurrentProcess(), _PRIORITY_CLASS.get(priority, 0x20))
        elif priority != "normal":
            os.nice(10 if priority == "below_normal" else 19)
    except Exception:  # noqa: BLE001
        pass


def free_memory_mb() -> int | None:
    """Available physical memory in MB (Windows), or None if unknown."""
    if sys.platform != "win32":
        return None

    class MEMSTAT(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    st = MEMSTAT()
    st.dwLength = ctypes.sizeof(MEMSTAT)
    try:
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            return int(min(st.ullAvailPhys, st.ullAvailPageFile) / (1024 * 1024))
    except Exception:  # noqa: BLE001
        pass
    return None
