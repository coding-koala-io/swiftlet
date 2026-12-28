# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Quiet-PC checks for unattended runs: build detection, other load, waiting.

Nothing here pauses, signals or changes another process. Processes named
firefox.exe / firefox that the tool did not start are skipped entirely: their
counters are never read, so the user's own Firefox is never measured.
"""

import os
import re
import time

import psutil


# Compilers, linkers and make tools that a Firefox build runs.
BUILD_NAMES = {
    "mozmake.exe", "mozmake", "clang-cl.exe", "clang.exe", "clang++.exe", "clang", "clang++",
    "lld-link.exe", "ld.lld", "rustc.exe", "rustc", "cargo.exe", "cargo", "sccache.exe",
    "sccache", "nasm.exe", "nasm", "cl.exe", "link.exe", "ml64.exe", "cbindgen.exe",
    "cbindgen",
}
# Command lines of the build drivers (mach, the PGO profile server, Mozilla's build
# actions and this project's build scripts).
BUILD_COMMAND = re.compile(
    r"(?:^|[\s/\\])mach(?:\.py)?\s+(?:build|package|configure|install|artifact)\b"
    r"|profileserver\.py|mozbuild\.action\.|scripts-win-[\w-]+[\\/]build[\w-]*\.ps1",
    re.IGNORECASE)
FIREFOX_NAMES = {"firefox.exe", "swiftlet.exe", "firefox"}


def build_processes(own_pids=()):
    """Return [(pid, name, reason)] for processes that look like a Firefox build."""
    found = []
    own = set(own_pids)
    for process in psutil.process_iter(["name"]):
        name = (process.info["name"] or "").lower()
        if process.pid in own or name in FIREFOX_NAMES:
            continue
        if name in BUILD_NAMES:
            found.append((process.pid, name, "compiler or build tool"))
            continue
        if name.startswith(("python", "pwsh", "powershell", "env", "bash", "sh")):
            try:
                command = " ".join(process.cmdline())
            except (psutil.Error, OSError):
                continue
            if BUILD_COMMAND.search(command):
                found.append((process.pid, name, "build driver"))
    return found


def user_idle_seconds():
    """Seconds since the last keyboard or mouse input (Windows), else None."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class LastInput(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    info = LastInput()
    info.cbSize = ctypes.sizeof(info)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return None
    ticks = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
    return ((ticks - info.dwTime) & 0xFFFFFFFF) / 1000


def sample_load(seconds=3.0, own_pids=(), top=5):
    """System CPU over `seconds`, available memory, and the busiest other processes.

    The user's own Firefox (any firefox process not in own_pids) is skipped and never read.
    """
    own = set(own_pids) | {os.getpid()}
    watched = []
    for process in psutil.process_iter(["name"]):
        name = (process.info["name"] or "")
        if process.pid in own or name.lower() in FIREFOX_NAMES or process.pid == 0:
            continue
        try:
            process.cpu_percent(None)
            watched.append((process, name))
        except (psutil.Error, OSError):
            continue
    psutil.cpu_percent(None)
    time.sleep(seconds)
    system_cpu = psutil.cpu_percent(None)
    busy = []
    for process, name in watched:
        try:
            value = process.cpu_percent(None)
        except (psutil.Error, OSError):
            continue
        if value > 0:
            busy.append((value, process.pid, name))
    busy.sort(reverse=True)
    memory = psutil.virtual_memory()
    return {
        "time": time.time(),
        "cpu_percent": system_cpu,
        "cpu_count": psutil.cpu_count(),
        "available_memory_bytes": memory.available,
        "user_idle_s": user_idle_seconds(),
        # Per-process percent is of one core, as in Task Manager's per-core view.
        "top_other_processes": [{"name": name, "pid": pid, "cpu_percent_of_one_core": round(value, 1)}
                                for value, pid, name in busy[:top]],
    }


class BuildRunning(Exception):
    pass


class QuietGate:
    """Waits (without touching any other process) until the PC is quiet."""

    def __init__(self, max_cpu=15.0, min_free_gb=8.0, sample_s=3.0, max_wait_s=None,
                 min_user_idle_s=0, log=print, sleep=time.sleep, sampler=sample_load,
                 builds=build_processes):
        self.max_cpu = max_cpu
        self.min_free = min_free_gb * 1024**3
        self.sample_s = sample_s
        self.max_wait_s = max_wait_s
        self.min_user_idle_s = min_user_idle_s
        self.log = log
        self.sleep = sleep
        self.sampler = sampler
        self.builds = builds

    def problems(self, load):
        reasons = []
        if load["cpu_percent"] > self.max_cpu:
            reasons.append(f"processor load {load['cpu_percent']:.0f}% > {self.max_cpu:g}%")
        if load["available_memory_bytes"] < self.min_free:
            reasons.append(f"free memory {load['available_memory_bytes'] / 1024**3:.1f} GB "
                           f"< {self.min_free / 1024**3:g} GB")
        idle = load.get("user_idle_s")
        if self.min_user_idle_s and idle is not None and idle < self.min_user_idle_s:
            reasons.append(f"keyboard or mouse used {idle:.0f} s ago")
        return reasons

    def wait(self, own_pids=()):
        """Return the load sample of the quiet moment, with how long it waited.

        Raises BuildRunning if a Firefox build appears, so the caller can stop and resume later.
        """
        started = time.monotonic()
        last_log = None
        while True:
            builds = self.builds(own_pids)
            if builds:
                raise BuildRunning("A Firefox build is running: " + ", ".join(
                    f"{name} (pid {pid}, {reason})" for pid, name, reason in builds[:5]))
            load = self.sampler(self.sample_s, own_pids)
            reasons = self.problems(load)
            waited = time.monotonic() - started
            if not reasons:
                load["waited_s"] = round(waited, 1)
                return load
            if self.max_wait_s is not None and waited >= self.max_wait_s:
                raise TimeoutError(f"The PC was not quiet for {waited:.0f} s: " + "; ".join(reasons))
            if last_log is None or time.monotonic() - last_log >= 300:
                others = ", ".join(f"{row['name']} {row['cpu_percent_of_one_core']:.0f}%"
                                   for row in load["top_other_processes"][:3])
                self.log(f"Waiting for a quiet PC: {'; '.join(reasons)}"
                         + (f" (busiest: {others})" if others else ""))
                last_log = time.monotonic()
            self.sleep(20)
