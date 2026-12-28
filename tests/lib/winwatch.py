# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Watch the windows of one test browser while a visible test runs.

  python -I winwatch.py FIREFOX_DIR OUT.jsonl [--front]

Every 0.5 s, for the visible top-level windows of firefox.exe processes whose
program is inside FIREFOX_DIR (only our own test copy), writes one line:
time, whether one of them is the foreground window, which program owns the
foreground window, and how much of our biggest window is covered by other
visible windows above it in the Z order (0.0 = uncovered, 1.0 = fully covered).

--front: when our window is not the foreground window, bring it to the front
(only our own window: SetWindowPos/SetForegroundWindow on our hwnd; no other
program's window is moved, closed or changed). Windows only lets a background
process do this in some cases; the line says whether it worked.
Stops when no process from FIREFOX_DIR has run for 20 s after the first one.
"""
import ctypes
import ctypes.wintypes as W
import json
import os
import sys
import time

import psutil

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
DIR = os.path.normcase(os.path.abspath(sys.argv[1])) + os.sep
OUT = sys.argv[2]
FRONT = "--front" in sys.argv


def ours():
    pids = set()
    for p in psutil.process_iter(["exe", "name"]):
        try:
            if p.info["name"] and p.info["name"].lower() in ("firefox.exe", "swiftlet.exe") and p.info["exe"] \
                    and os.path.normcase(p.info["exe"]).startswith(DIR):
                pids.add(p.pid)
        except (psutil.Error, OSError):
            pass
    return pids


def pid_of(h):
    pid = W.DWORD()
    user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    return pid.value


def rect(h):
    r = W.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


def title(h):
    n = user32.GetWindowTextLengthW(h)
    b = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(h, b, n + 1)
    return b.value


def cloaked(h):
    v = ctypes.c_int(0)
    try:
        ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(v), ctypes.sizeof(v))
    except OSError:
        return False
    return v.value != 0


def top_windows():
    """Visible, not minimized, not cloaked top-level windows, top of Z order first."""
    out = []
    CB = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)

    def cb(h, _):
        if user32.IsWindowVisible(h) and not user32.IsIconic(h) and not cloaked(h):
            r = rect(h)
            if r[2] - r[0] > 0 and r[3] - r[1] > 0:
                out.append((h, pid_of(h), r))
        return True
    user32.EnumWindows(CB(cb), 0)
    return out


def area(r):
    return max(0, r[2] - r[0]) * max(0, r[3] - r[1])


def covered(target, above):
    """Share of target covered by the union of rectangles above (sampled grid)."""
    x0, y0, x1, y1 = target
    if area(target) == 0:
        return 0.0
    n, hit = 0, 0
    for i in range(40):
        for j in range(40):
            x = x0 + (x1 - x0) * (i + 0.5) / 40
            y = y0 + (y1 - y0) * (j + 0.5) / 40
            n += 1
            if any(r[0] <= x < r[2] and r[1] <= y < r[3] for r in above):
                hit += 1
    return hit / n


def bring_front(h):
    # Only our own window. SW_RESTORE if minimized, then put it on top of the
    # Z order and ask for the foreground.
    user32.ShowWindow(h, 9)
    user32.SetWindowPos(h, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)  # HWND_TOP, NOSIZE|NOMOVE|SHOWWINDOW
    ok = bool(user32.SetForegroundWindow(h))
    return ok


def main():
    seen = False
    last_seen = time.time()
    t_start = time.time()
    with open(OUT, "a", encoding="utf-8") as f:
        while True:
            pids = ours()
            now = time.time()
            if pids:
                seen, last_seen = True, now
            elif (seen and now - last_seen > 20) or (not seen and now - t_start > 3600):
                break
            wins = top_windows()
            fg = user32.GetForegroundWindow()
            fg_pid = pid_of(fg) if fg else 0
            try:
                fg_name = psutil.Process(fg_pid).name() if fg_pid else ""
            except psutil.Error:
                fg_name = "?"
            mine = [(i, h, r) for i, (h, p, r) in enumerate(wins) if p in pids]
            rec = {"t": round(now, 1), "ours": len(pids), "windows": len(mine),
                   "foreground_is_ours": fg_pid in pids, "foreground_program": fg_name}
            if mine:
                i, h, r = max(mine, key=lambda m: area(m[2]))
                above = [w[2] for w in wins[:i] if w[1] not in pids]
                rec.update(title=title(h)[:60], rect=r, covered=round(covered(r, above), 3),
                           windows_above=[(psutil.Process(w[1]).name() if psutil.pid_exists(w[1]) else "?")
                                          for w in wins[:i] if w[1] not in pids][:6])
                if FRONT and (fg_pid not in pids or rec["covered"] > 0):
                    rec["brought_to_front"] = bring_front(h)
            f.write(json.dumps(rec) + "\n")
            f.flush()
            time.sleep(0.5)


if __name__ == "__main__":
    main()
