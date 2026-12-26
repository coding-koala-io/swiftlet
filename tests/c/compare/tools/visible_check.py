# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Lists visible top-level windows of firefox.exe processes that are not the user's own
Firefox (C:\\Program Files\\Mozilla Firefox). Exit 0 if none (a visible test may run)."""
import ctypes, ctypes.wintypes as w, sys
import psutil
user32 = ctypes.windll.user32
found = []
def cb(h, _):
    if user32.IsWindowVisible(h):
        pid = w.DWORD(); user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        try:
            exe = psutil.Process(pid.value).exe()
        except psutil.Error:
            return True
        if exe.lower().endswith("firefox.exe") and not exe.lower().startswith(r"c:\program files\mozilla firefox"):
            found.append((pid.value, exe))
    return True
user32.EnumWindows(ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)(cb), 0)
print(sorted(set(found)) or "no other visible test browser window")
sys.exit(1 if found else 0)
