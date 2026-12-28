# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""The start command does no needless work before the browser starts (28 Dec 2026).

  python -B test_startfile.py [PACK_DIR]      exit = number of failed checks

PACK_DIR is the folder with win/ and linux/ (default: this project's tools/pack); give a
folder with older start files to see what this test catches. No browser is started: the
start file's own start line is replaced by a line that prints what it would start.

Windows (Swiftlet.cmd, laid out in a temporary folder as install.ps1 lays it out: the
marker with this user's id, profile-folder.txt, firefox-folder.txt, a folder this user may
write to by its own permission entry):
  - a normal start runs no program but cmd itself: counted with a Windows job object, which
    counts every process ever started inside it (before 28 Dec 2026: icacls on every start,
    about 0.5 s on 4,500 files, and two findstr runs, each in a second cmd: 6 processes);
  - a normal start leaves the folder's permissions alone (before: closed write access on
    every start);
  - write-open.txt (left by an install or update that was cut off) makes the start close
    write access, with icacls, as before;
  - the version check still reads both application.ini files itself and says when the
    installed Firefox is newer (and starts anyway); a missing copy is still reported;
  - -profile and main.txt still pick the profile; arguments are passed on;
  - the update script and install.ps1 write write-open.txt after opening write access and
    remove it before closing it (order of the lines).
Linux (the swiftlet start command of install.sh): with an empty PATH (no program can be
found by name) the main copy of main.txt is still opened, so the command needs no other
program (before: head).
"""
import ctypes, os, pathlib, re, shutil, subprocess, sys, tempfile, time

ROOT = pathlib.Path(os.environ.get("FFP_PROJECT", pathlib.Path(__file__).resolve().parents[3]))
PACK = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "tools/pack"
WIN = os.name == "nt"
res = []


def check(name, ok, info=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok or not info else f"  [{str(info)[:400]}]"))


OWN = 'start "" "%HERE%firefox\\swiftlet.exe" -profile "%PROFILE_DIR%"%ARGS% && exit /b 0'
START = 'start "" "%HERE%firefox\\firefox.exe" -profile "%PROFILE_DIR%"%ARGS%'
INI = "[App]\r\nVendor=Mozilla\r\nName=Firefox\r\nVersion={v}\r\nBuildID=20261218144139\r\n[Gecko]\r\nMinVersion={v}\r\nMaxVersion={v}\r\n"


def run_counted(cmdline, cwd):
    """Runs cmdline in a new job object; returns (exit code, processes started in it, seconds)."""
    from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32", use_last_error=True)

    class SI(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("r", w.LPWSTR), ("desk", w.LPWSTR), ("title", w.LPWSTR)] + \
                   [(f"a{i}", w.DWORD) for i in range(8)] + \
                   [("show", w.WORD), ("cb2", w.WORD), ("r2", ctypes.c_void_p), ("i", w.HANDLE), ("o", w.HANDLE), ("e", w.HANDLE)]

    class PI(ctypes.Structure):
        _fields_ = [("p", w.HANDLE), ("t", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]

    class ACC(ctypes.Structure):
        _fields_ = [("tu", ctypes.c_int64), ("tk", ctypes.c_int64), ("pu", ctypes.c_int64), ("pk", ctypes.c_int64),
                    ("faults", w.DWORD), ("total", w.DWORD), ("active", w.DWORD), ("ended", w.DWORD)]
    k.CreateJobObjectW.restype = w.HANDLE
    job = k.CreateJobObjectW(None, None)
    si = SI(); si.cb = ctypes.sizeof(SI); pi = PI()
    buf = ctypes.create_unicode_buffer(cmdline)
    # No console of its own (DETACHED_PROCESS): no console host process is counted for it.
    CREATE_SUSPENDED, DETACHED_PROCESS = 0x4, 0x8
    t0 = time.perf_counter()
    if not k.CreateProcessW(None, buf, None, None, False, CREATE_SUSPENDED | DETACHED_PROCESS, None, str(cwd),
                            ctypes.byref(si), ctypes.byref(pi)):
        raise OSError(ctypes.get_last_error())
    k.AssignProcessToJobObject(w.HANDLE(job), pi.p)
    k.ResumeThread(pi.t)
    k.WaitForSingleObject(pi.p, 120000)
    secs = time.perf_counter() - t0
    code = w.DWORD(); k.GetExitCodeProcess(pi.p, ctypes.byref(code))
    a = ACC()
    k.QueryInformationJobObject(w.HANDLE(job), 1, ctypes.byref(a), ctypes.sizeof(a), None)
    for h in (pi.p, pi.t, job):
        k.CloseHandle(w.HANDLE(h))
    return code.value, a.total, secs


def windows():
    sid = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True).stdout.strip().split(",")[-1].strip('"')
    icacls = pathlib.Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/icacls.exe"
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="faststart-"))
    try:
        target, official, prof = tmp / "Swiftlet", tmp / "official", tmp / "Swiftlet profile"
        (target / "firefox").mkdir(parents=True); official.mkdir(); prof.mkdir()
        text = (PACK / "win/Swiftlet.cmd").read_bytes().decode()
        check("(the start file has the lines the probe replaces)", OWN in text and START in text)
        cmd = target / "Swiftlet.cmd"
        show = "echo PROFILE=%PROFILE_DIR%& echo ARGS=%ARGS%"
        cmd.write_bytes(text.replace(OWN, show + "& exit /b 0").replace(START, "echo MOZILLA& " + show).encode())
        (target / "firefox/swiftlet.exe").write_bytes(b"")
        (target / "firefox/application.ini").write_bytes(INI.format(v="162.0.2").encode())
        (official / "application.ini").write_bytes(INI.format(v="162.0.2").encode())
        (target / "profile-folder.txt").write_text(str(prof), encoding="ascii")
        (target / "firefox-folder.txt").write_text(str(official), encoding="ascii")
        (target / "installed-by-install.ps1.txt").write_text(sid + "\n", encoding="ascii")
        # This user's own entry (full control) and nothing inherited, as in an installed folder.
        subprocess.run([str(icacls), str(target), "/inheritance:r", "/grant:r", f"*{sid}:(OI)(CI)F",
                        "*S-1-5-18:(OI)(CI)F", "/Q"], check=True, capture_output=True)

        def start(*args, reopen=True):
            out = tmp / "out.txt"
            line = f'cmd /d /s /c ""{cmd}"{"".join(f" {a}" for a in args)} > "{out}" 2>&1 < nul"'
            code, n, secs = run_counted(line, tmp)
            text = out.read_text(errors="replace") if out.exists() else ""
            if reopen:   # an older start file closes write access on every start: open it again
                subprocess.run([str(icacls), str(target), "/grant:r", f"*{sid}:(OI)(CI)F", "/Q"], capture_output=True)
            return code, n, secs, text

        def writable():
            try:
                (target / "probe-write.txt").write_text("x"); (target / "probe-write.txt").unlink(); return True
            except OSError:
                return False

        code, n, secs, out = start(reopen=False)
        check("a normal start leaves write access as it was (no icacls)", writable())
        check("a normal start opens the profile of profile-folder.txt", f"PROFILE={prof}" in out and code == 0, out)
        check("a normal start runs no program but cmd itself (1 process)", n == 1, f"{n} processes")
        times = [start()[2] for _ in range(5)]
        print(f"     (start file alone: {min(times) * 1000:.0f} ms fastest of 5, {sorted(times)[2] * 1000:.0f} ms median; icacls on a real install adds about 500 ms)")
        code, n, secs, out = start('"https://a.example/?q=1"', "second")
        check("addresses are passed on", 'ARGS= "https://a.example/?q=1" second' in out, out)
        other = tmp / "other profile"; other.mkdir()
        code, n, secs, out = start("-profile", f'"{other}"')
        check("-profile picks that profile (the copies' shortcuts)", f"PROFILE={other}" in out and n == 1, (out, n))
        store = tmp / "Swiftlet profile from Firefox"
        (store / "Work").mkdir(parents=True); (store / "Work/prefs.js").write_text("")
        (store / "main.txt").write_text("Work", encoding="ascii")
        code, n, secs, out = start()
        check("main.txt picks the main copy", f"PROFILE={store / 'Work'}" in out and n == 1, (out, n))
        (store / "main.txt").unlink()

        (target / "write-open.txt").write_text("open")
        code, n, secs, out = start(reopen=False)
        closed = not writable()
        subprocess.run([str(icacls), str(target), "/grant:r", f"*{sid}:(OI)(CI)F", "/Q"], capture_output=True)
        (target / "write-open.txt").unlink()
        check("write-open.txt (a cut-off update): the start closes write access", closed and n >= 2 and f"PROFILE={prof}" in out,
              (closed, n, out))

        (official / "application.ini").write_bytes(INI.format(v="999.0").encode())
        code, n, secs, out = start()
        check("an installed Firefox of another version is named, and the browser still starts",
              "The installed Firefox is version 999.0, but Swiftlet is still 162.0.2." in out and f"PROFILE={prof}" in out, out)
        (official / "application.ini").write_bytes(INI.format(v="162.0.2").encode())
        (target / "firefox/application.ini").unlink()
        code, n, secs, out = start()
        check("a missing copy is reported and nothing starts", "is missing or broken" in out and "PROFILE=" not in out and code == 1, out)
    finally:
        subprocess.run([str(icacls), str(tmp), "/grant", f"*{sid}:(OI)(CI)F", "/T", "/C", "/Q"], capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)

    def order(text, *needles):
        at = [text.find(x) for x in needles]
        return all(a >= 0 for a in at) and at == sorted(at)
    upd = (PACK / "win/Swiftlet update.cmd").read_bytes().decode()
    check("the update writes write-open.txt after opening write access and removes it before closing it",
          order(upd, '(OI)(CI)M" >nul', 'echo open>"%HERE%write-open.txt"', 'del "%HERE%write-open.txt"', '(OI)(CI)RX" >nul'))
    ins = (PACK / "win/install.ps1").read_bytes().decode()
    check("install.ps1 writes write-open.txt while write access is open and removes it before closing it",
          ins.count("Set-Content -LiteralPath (Join-Path $Target $OPEN_MARK)") >= 2
          and order(ins, "Remove-Item -LiteralPath (Join-Path $Target $OPEN_MARK)", '/grant:r "*$($me.Value):(OI)(CI)RX"'))


def linux():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="faststart-"))
    try:
        prog, prof = tmp / "prog", tmp / "profile"
        (prog / "firefox").mkdir(parents=True); prof.mkdir()
        sh = shutil.which("sh")
        (prog / "firefox/firefox").write_text(f'#!{sh}\necho "ARGS $*"\n'); (prog / "firefox/firefox").chmod(0o755)
        launcher = tmp / "swiftlet"
        launcher.write_text((PACK / "linux/swiftlet").read_text().replace("@PROGRAM@", str(prog)).replace("@PROFILE@", str(prof)))
        store = pathlib.Path(f"{prof} from Firefox")
        (store / "Work").mkdir(parents=True); (store / "Work/prefs.js").write_text("")
        (store / "main.txt").write_text("Work\n")
        r = subprocess.run([sh, str(launcher), "https://x.example/"], capture_output=True, text=True, env={"PATH": ""}, timeout=30)
        check("with no program found by name the main copy still opens (no head or other program)",
              f"--profile {store / 'Work'} https://x.example/" in r.stdout, (r.stdout, r.stderr))
        (store / "main.txt").write_text("../x\n")
        r = subprocess.run([sh, str(launcher)], capture_output=True, text=True, env={"PATH": ""}, timeout=30)
        check("a main.txt naming another folder is ignored", f"--profile {prof}" in r.stdout and "../x" not in r.stdout, r.stdout)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


(windows if WIN else linux)()
print("TOTAL", "pass" if all(res) else "fail", sum(res), "of", len(res))
sys.exit(len(res) - sum(res))
