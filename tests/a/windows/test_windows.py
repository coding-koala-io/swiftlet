# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Windows only: Windows knows Swiftlet as a program of its own. A real install of the release
folder into a temporary folder, with its entries under a throw-away registry key.

  python -B test_windows.py [RELEASE-FOLDER]     (default: tools/ff.py package makes dist/...)

  - Installed apps: name, icon, version, publisher, size, folder and Uninstall;
  - Default apps: Swiftlet with http, https, web files and PDF; nothing is made the default;
  - swiftlet.exe: Windows reads the name Swiftlet, and every program of the running browser
    (main, tabs, helpers) runs under that name; firefox.exe is still Mozilla's own file;
  - the registered command opens a link in Swiftlet with its own profile, a second link in the
    same running Swiftlet, a file, and refuses anything that is not one plain address or file;
  - where Windows does not let swiftlet.exe run, both start ways use firefox.exe;
  - Uninstall as Windows starts it asks first; afterwards none of our entries is left, and
    another program's entry beside ours is untouched.
The browser runs on a Windows desktop of its own that nobody sees (a headless browser takes no
second link). Everything is local (the ad lists come from a stand-in server); the only processes
stopped are those that run with this test's own profile.
"""
import ctypes, hashlib, http.server, json, os, pathlib, re, shutil, subprocess, sys, tempfile, threading, time
import uuid, winreg
from urllib.parse import unquote
import psutil

ROOT = pathlib.Path(os.environ.get("FFP_PROJECT", pathlib.Path(__file__).resolve().parents[3]))
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
OFFICIAL = pathlib.Path(CFG["official"])
PORT = int(os.environ.get("FFP_PORT_SERVER", CFG["ports"][0]))
KEY = f"Software\\SwiftletTest-{uuid.uuid4().hex[:12]}"
POWERSHELL = os.path.join(os.environ["SystemRoot"], "System32/WindowsPowerShell/v1.0/powershell.exe")
res, seen = [], []


def check(name, ok, info=""):
    res.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok or info == "" else f"  [{str(info)[:600]}]"), flush=True)


class Server(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        seen.append(unquote(self.path))
        name, kind = self.path[1:], "text/plain; charset=utf-8"
        if name.endswith(".txt"):
            body = LISTS.get(name, "")
        else:
            body, kind = "<!DOCTYPE html><title>made up</title>made up", "text/html"
        body = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def ad_lists():
    """The tested list itself as the first source, the others as good as empty."""
    fill = "! made up for a test\n" * 80
    conf = json.loads((ROOT / "tools/pack/adlist-sources.json").read_text(encoding="utf-8"))["sources"]
    out = {}
    for i, s in enumerate(conf):
        out[s["name"]] = fill + (f"! *** easylist:x/{s['section']} ***\n" if s.get("section") else "")
        if not i:
            out[s["name"]] += (ROOT / "adlist/adfilter-list.txt").read_text(encoding="utf-8")
    return out


def values(path):
    """{name: value} of a key under the test's own registry key, or None."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{KEY}\\{path}" if path else KEY) as k:
            return {n: v for n, v, _ in (winreg.EnumValue(k, i) for i in range(winreg.QueryInfoKey(k)[1]))}
    except FileNotFoundError:
        return None


def subkeys(path=""):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{KEY}\\{path}" if path else KEY) as k:
            return [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
    except FileNotFoundError:
        return []


def delete_tree(path):
    if not path.startswith("Software\\SwiftletTest-"):
        raise SystemExit("not a test key")
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
            subs = [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
    except FileNotFoundError:
        return
    for s in subs:
        delete_tree(f"{path}\\{s}")
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)


def version_text(path, name):
    v = ctypes.WinDLL("version")
    n = v.GetFileVersionInfoSizeW(str(path), None)
    b = ctypes.create_string_buffer(n)
    v.GetFileVersionInfoW(str(path), 0, n, b)
    p, l = ctypes.c_void_p(), ctypes.c_uint()
    v.VerQueryValueW(b, "\\VarFileInfo\\Translation", ctypes.byref(p), ctypes.byref(l))
    lang = "%04x%04x" % tuple(ctypes.cast(p, ctypes.POINTER(ctypes.c_uint16))[0:2])
    ok = v.VerQueryValueW(b, f"\\StringFileInfo\\{lang}\\{name}", ctypes.byref(p), ctypes.byref(l))
    return ctypes.wstring_at(p) if ok else ""


def ours(profile):
    """{pid: (name, kind)} of the browser running with this test's profile, children included."""
    out = {}
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        c = p.info["cmdline"] or []
        if "-profile" in c and str(profile).lower() in [x.lower() for x in c] and p.info["name"] in ("swiftlet.exe", "firefox.exe"):
            out[p.pid] = (p.info["name"], "main")
            try:
                for q in p.children(recursive=True):
                    out.setdefault(q.pid, (q.name(), "child"))
            except psutil.Error:
                pass
    return out


def launch(cmdline, hidden=[]):
    """Runs a command on the test's own desktop, waits for its end and returns the exit code."""
    from ctypes import wintypes as w
    k, u = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("user32", use_last_error=True)

    class SI(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("r", w.LPWSTR), ("desk", w.LPWSTR), ("title", w.LPWSTR)] + \
                   [(f"a{i}", w.DWORD) for i in range(8)] + \
                   [("show", w.WORD), ("cb2", w.WORD), ("r2", ctypes.c_void_p), ("i", w.HANDLE), ("o", w.HANDLE), ("e", w.HANDLE)]

    class PI(ctypes.Structure):
        _fields_ = [("p", w.HANDLE), ("t", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]
    if not hidden:
        u.CreateDesktopW.restype = w.HANDLE
        hidden += [f"SwiftletTest{os.getpid()}", None]
        hidden[1] = u.CreateDesktopW(hidden[0], None, None, 0, 0x10000000, None)
        if not hidden[1]:
            raise ctypes.WinError(ctypes.get_last_error())
    si, pi = SI(), PI()
    si.cb, si.desk = ctypes.sizeof(SI), hidden[0]
    NO_WINDOW = 0x08000000
    if not k.CreateProcessW(None, ctypes.create_unicode_buffer(cmdline), None, None, False, NO_WINDOW, None, None,
                            ctypes.byref(si), ctypes.byref(pi)):
        raise ctypes.WinError(ctypes.get_last_error())
    k.WaitForSingleObject(pi.p, 30000)
    code = w.DWORD()
    k.GetExitCodeProcess(pi.p, ctypes.byref(code))
    k.CloseHandle(pi.p), k.CloseHandle(pi.t)
    return code.value


def until(f, seconds=40):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        r = f()
        if r:
            return r
        time.sleep(0.2)
    return f()


def stop(profile):
    procs = [psutil.Process(p) for p in ours(profile) if psutil.pid_exists(p)]
    for p in procs:
        try:
            p.terminate()
        except psutil.Error:
            pass
    psutil.wait_procs(procs, 15)


def main():
    kit = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if not kit:
        subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/ff.py"), "package"], check=True, stdout=subprocess.DEVNULL)
        kit = ROOT / f"dist/swiftlet-{(ROOT / 'VERSION').read_text().strip()}-windows-x64"
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{PORT}"
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="win ", dir=os.environ.get("FFP_WORK") or ROOT / "work"))
    target, prof = tmp / "Swiftlet", tmp / "Swiftlet profile"
    (tmp / "desk").mkdir(); (tmp / "start").mkdir()
    os.environ.pop("MOZ_HEADLESS", None)
    try:
        # another program's entry, which must survive install and uninstall
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, f"{KEY}\\Classes\\.html\\OpenWithProgids") as k:
            winreg.SetValueEx(k, "OtherBrowserHTML", 0, winreg.REG_SZ, "")
        t0 = time.monotonic()
        r = subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(kit / "install.ps1"),
                            "-Target", str(target), "-ProfileDir", str(prof), "-Firefox", str(OFFICIAL), "-Python", sys.base_prefix,
                            "-AdListFrom", base, "-DesktopDir", str(tmp / "desk"), "-StartMenuDir", str(tmp / "start"),
                            "-RegistryRoot", KEY], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=600)
        check(f"install ends well ({time.monotonic() - t0:.0f} s)", r.returncode == 0 and "WARNING" not in r.stdout, (r.stdout + r.stderr)[-1500:])
        if r.returncode:
            return
        wid = (target / "windows-id.txt").read_text().strip()
        app = values(f"Microsoft\\Windows\\CurrentVersion\\Uninstall\\Swiftlet-{wid}") or {}
        check("Installed apps: Swiftlet with version, publisher, folder, size and an icon that exists",
              app.get("DisplayName") == "Swiftlet" and app.get("DisplayVersion") == (ROOT / "VERSION").read_text().strip()
              and app.get("Publisher") == "Swiftlet project" and app.get("InstallLocation") == str(target)
              and app.get("EstimatedSize", 0) > 200_000 and os.path.isfile(app.get("DisplayIcon", "").rpartition(",")[0]), app)
        reg = values("RegisteredApplications") or {}
        cap = f"Clients\\StartMenuInternet\\Swiftlet-{wid}\\Capabilities"
        links, files = values(cap + "\\URLAssociations") or {}, values(cap + "\\FileAssociations") or {}
        check("Default apps: Swiftlet is listed with http, https, web files and PDF",
              reg == {f"Swiftlet-{wid}": f"{KEY}\\{cap}"} and (values(cap) or {}).get("ApplicationName") == "Swiftlet"
              and set(links) == {"http", "https"} and {".html", ".htm", ".pdf", ".svg"} <= set(files), (reg, links, files))
        ids = set(links.values()) | set(files.values())
        check("each of these names a command and an icon", ids and all(
            (values(f"Classes\\{i}\\shell\\open\\command") or {}).get("", "").endswith('"%1"')
            and values(f"Classes\\{i}\\DefaultIcon") and values(f"Classes\\{i}\\Application") for i in ids), ids)
        check("nothing is made the default: file types only get one more 'Open with' entry",
              all((values(f"Classes\\{e}") or {}) == {} for e in files)
              and set(values("Classes\\.html\\OpenWithProgids")) == {"OtherBrowserHTML", files[".html"]})

        ff = target / "firefox"
        sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
        check("firefox.exe is Mozilla's own file; swiftlet.exe says Swiftlet, and that it is based on Firefox",
              sha(ff / "firefox.exe") == sha(OFFICIAL / "firefox.exe")
              and version_text(ff / "swiftlet.exe", "FileDescription") == "Swiftlet"
              and version_text(ff / "swiftlet.exe", "ProductName") == "Swiftlet"
              and "based on Mozilla Firefox" in version_text(ff / "swiftlet.exe", "Comments"))

        prefs = {"browser.aboutwelcome.enabled": False, "termsofuse.bypassNotification": True, "browser.startup.page": 0,
                 "browser.privateWindowSeparation.enabled": False, "network.proxy.type": 1, "network.proxy.http": "127.0.0.1",
                 "network.proxy.http_port": 9, "network.proxy.ssl": "127.0.0.1", "network.proxy.ssl_port": 9}
        (prof / "user.js").write_text("".join(f"user_pref({json.dumps(a)}, {json.dumps(b)});\n" for a, b in prefs.items()))
        command = values(f"Classes\\{links['http']}\\shell\\open\\command")[""]
        run = lambda what: launch(command.replace("%1", what))
        for bad in (f'{base}/bad" -headless "x', "-ProfileManager", "about:config", "file:///C:/", "javascript:1", r"C:\not\there.html"):
            code = run(bad)
            if code != 2 or ours(prof):
                check(f"refused: {bad}", False, (code, ours(prof)))
        check("refused, and nothing started: more options, internal pages, files that are not there", not ours(prof) and not seen[-1:] == ["/bad"])
        t0 = time.monotonic()
        code = run(f"{base}/one?a=1&b=%20x")
        took = time.monotonic() - t0
        check(f"a link starts Swiftlet with its own profile and opens (the opener itself: {took * 1000:.0f} ms)",
              code == 0 and until(lambda: any(s.startswith("/one?a=1&b=") for s in seen)) and (prof / "prefs.js").exists(), (code, seen[-3:]))
        time.sleep(3)
        now = ours(prof)
        mains = {p for p, (n, k) in now.items() if k == "main"}
        check("every program of the running browser is swiftlet.exe (and Mozilla's crash helper)",
              len(now) > 3 and {n for n, _ in now.values()} <= {"swiftlet.exe", "crashhelper.exe"}, now)
        run(f"{base}/two")
        ok = until(lambda: "/two" in seen)
        time.sleep(2)
        check("a second link opens in the same running Swiftlet", ok and {p for p, (n, k) in ours(prof).items() if k == "main"} == mains, (ours(prof), mains))
        page = tmp / "a page #1.html"
        page.write_text(f"<!DOCTYPE html><img src='{base}/from-file'>")
        run(str(page))
        check("a file with a space and # in its name opens too", until(lambda: "/from-file" in seen), seen[-3:])
        stop(prof)

        # Windows refuses to run the program with our name
        own, user = ff / "swiftlet.exe", os.environ["USERNAME"]
        icacls = os.path.join(os.environ["SystemRoot"], "System32/icacls.exe")
        subprocess.run([icacls, str(own), "/deny", f"{user}:(X)"], capture_output=True, check=True)
        run(f"{base}/three")
        check("links: where Windows does not run swiftlet.exe, firefox.exe opens them",
              until(lambda: "/three" in seen) and "firefox.exe" in {n for n, _ in ours(prof).values()}, (seen[-2:], ours(prof)))
        stop(prof)
        start_file = lambda what: launch(f'cmd /d /s /c ""{target / "Swiftlet.cmd"}" "{what}""')
        code = start_file(f"{base}/four")
        check("the start file does the same", until(lambda: "/four" in seen) and "firefox.exe" in {n for n, _ in ours(prof).values()},
              (code, seen[-2:], ours(prof)))
        stop(prof)
        subprocess.run([icacls, str(own), "/remove:d", user], capture_output=True, check=True)
        start_file(f"{base}/five")
        check("the start file runs swiftlet.exe", until(lambda: "/five" in seen) and "swiftlet.exe" in {n for n, _ in ours(prof).values()}, ours(prof))
        stop(prof)

        remove = app["UninstallString"]
        extra = f' -DesktopDir "{tmp / "desk"}" -StartMenuDir "{tmp / "start"}" -RegistryRoot {KEY}'
        check("Uninstall runs uninstall.ps1 of this install, asking first", str(target / "uninstall.ps1") in remove and remove.endswith(" -Ask"), remove)
        r = subprocess.run(remove + extra, input="\n", capture_output=True, text=True, timeout=60)
        check("Enter alone keeps everything", r.returncode == 0 and "Nothing was changed" in r.stdout and own.exists()
              and values(f"Microsoft\\Windows\\CurrentVersion\\Uninstall\\Swiftlet-{wid}"), r.stdout + r.stderr)
        r = subprocess.run(remove + extra, input="y\n\n", capture_output=True, text=True, timeout=120)
        check("Y removes the program and keeps the profile", r.returncode == 0 and not target.exists() and (prof / "prefs.js").exists(), r.stdout[-900:] + r.stderr[-500:])
        check("none of our entries is left; the other program's entry is untouched",
              not values("RegisteredApplications") and subkeys("Classes") == [".html"] and not subkeys("Clients\\StartMenuInternet")
              and not subkeys("Microsoft\\Windows\\CurrentVersion\\Uninstall")
              and values("Classes\\.html\\OpenWithProgids") == {"OtherBrowserHTML": ""}, (values("RegisteredApplications"), subkeys("Classes")))
    finally:
        stop(prof)
        if (target / "uninstall.ps1").exists():     # a check failed on the way: the folder is closed for writing
            subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(target / "uninstall.ps1"), "-Target",
                            str(target), "-DesktopDir", str(tmp / "desk"), "-StartMenuDir", str(tmp / "start"), "-RegistryRoot", KEY],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
        delete_tree(KEY)
        server.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
        if tmp.exists():
            print(f"(left behind: {tmp})")


if os.name != "nt":
    print("Windows only"); sys.exit(0)
LISTS = ad_lists()
main()
print("TOTAL", "pass" if all(res) else "fail", sum(res), "of", len(res))
sys.exit(len(res) - sum(res))
