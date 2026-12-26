# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Take turns: at most 6 test browsers at once among the programs that use this folder.

  python -I tools/slot.py [--min-free GB] [--exclusive] -- COMMAND ARGS...

Waits for a free slot and enough free memory, runs COMMAND, frees the slot and returns its
exit code. --exclusive takes all slots (for time and memory measurements). A slot is a lock
on a file slotN.lock beside this program; the system frees it when its process ends, so a
slot whose owner is gone is free again. config.json "slots" may name another folder with
its own slot.py (one shared by several projects on one PC).
"""
import os
import subprocess
import sys
import time

D = os.path.dirname(os.path.abspath(__file__))
N = 6


def free_gb():
    if sys.platform == "win32":
        import ctypes

        class MS(ctypes.Structure):
            _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (n, ctypes.c_ulonglong) for n in "tp ap tf af tv av ae".split()]
        m = MS()
        m.l = ctypes.sizeof(m)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.ap / 2**30
    with open("/proc/meminfo") as f:
        info = dict(l.split(":", 1) for l in f)
    return int(info["MemAvailable"].split()[0]) / 2**20


def lock(f):
    if sys.platform == "win32":
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def take(want):
    got = []
    for i in reversed(range(N)):
        f = open(os.path.join(D, f"slot{i}.lock"), "a+")
        try:
            lock(f)
            got.append(f)
        except OSError:
            f.close()
        if len(got) == want:
            return got
    for f in got:
        f.close()
    return None


def main():
    a = sys.argv[1:]
    if "--" not in a:
        sys.exit(__doc__)
    cut = a.index("--")
    opt, cmd = a[:cut], a[cut + 1:]
    need = float(opt[opt.index("--min-free") + 1]) if "--min-free" in opt else 8
    want = N if "--exclusive" in opt else 1
    t0 = time.time()
    while True:
        held = take(want) if free_gb() >= need else None
        if held:
            break
        time.sleep(3)
    print(f"[slot] waited {time.time() - t0:.0f} s, {free_gb():.1f} GB free", flush=True)
    try:
        sys.exit(subprocess.call(cmd))
    finally:
        for f in held:
            f.close()


if __name__ == "__main__":
    main()
