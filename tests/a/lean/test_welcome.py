# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""The first-start welcome window leaves usage reports off (lean change, 26 Dec 2026).

  python -B test_welcome.py FIREFOX_DIR [--wait SECONDS]     exit = number of failed checks

A new profile that does NOT skip the welcome window (Mozilla's Terms of Use window, which
Swiftlet no longer shows): termsofuse.bypassNotification false, no browser.preonboarding.enabled,
and remote.prefs.recommended false so that Marionette does not switch the window off either.
Only the proxy prefs (every request goes to a local counting proxy that answers 502 to
everything that is not a local test site) and the Start-menu guard are set.

The test waits for the window, reads what it offers, presses Continue the way a person does
(a click on the button) and then checks:
  - no box in the window is ticked before the person ticks it, and no box sends interaction
    data (Mozilla's window had a hidden, pre-ticked "interaction-data" box that set
    datareporting.healthreport.uploadEnabled to true on Continue);
  - the window does not say that the browser sends data;
  - after Continue: datareporting.healthreport.uploadEnabled and the automatic crash-report
    pref are still false, and the Terms of Use answer is recorded;
  - for SECONDS (default 60) after Continue no request goes to Mozilla's data servers
    (host names only are looked at);
  - no usage report is queued for sending in the profile (datareporting/glean/pending_pings);
  - a new tab still opens and loads a page;
  - a second start of the same profile does not show the window again;
  - (no browser) Mozilla's crash program, which cannot read omni.ja, finds usage reports off
    in the pref files of the Firefox folder it reads (defaults/pref, defaults/preferences);
    with no value there and none in the profile it sends a crash ping to Mozilla after a crash
    (toolkit/crashreporter/client/app/src/glean.rs: upload_enabled ... unwrap_or(true)).
Files in the profile's datareporting folder are listed (names only).
"""
import os
import pathlib
import re
import shutil
import sys
import tempfile
import time

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "b"))
import budgets as B  # noqa: E402  (same local counting proxy as the budget runs)
fb = B.fb

DATA_HOST = re.compile(r"telemetry|glean|incoming\.|ingestion", re.I)

PREFS = {
    "network.proxy.type": 1, "network.proxy.http": "127.0.0.1", "network.proxy.http_port": B.PROXY_PORT,
    "network.proxy.ssl": "127.0.0.1", "network.proxy.ssl_port": B.PROXY_PORT,
    "network.proxy.failover_direct": False, "network.proxy.no_proxies_on": "",
    "network.proxy.allow_hijacking_localhost": True,
    "browser.warnOnQuit": False, "browser.tabs.warnOnClose": False,
    # Marionette's own "recommended" prefs switch the welcome window off; a real user has none.
    "remote.prefs.recommended": False,
    # Swiftlet does not show the window (change "notrace", tested by a.notrace.screens). It is
    # switched on here, so that its usage-report fixes stay proven in case it ever comes back.
    "termsofuse.bypassNotification": False,
}

WINDOW = r"""
const w = Services.wm.getMostRecentWindow("navigator:browser");
const d = w && w.gDialogBox && w.gDialogBox.isOpen && w.gDialogBox.dialog;
const doc = d && d._frame && d._frame.contentDocument;
const btn = doc && doc.querySelector("button.primary");
if (!btn) return null;
const P = Services.prefs;
return {
  url: doc.location.href,
  text: doc.body.innerText,
  button: btn.textContent,
  headers: [...doc.querySelectorAll(".tile-header")].map(h => h.textContent.trim()),
  upload: P.getBoolPref("datareporting.healthreport.uploadEnabled"),
  uploadUser: P.prefHasUserValue("datareporting.healthreport.uploadEnabled"),
};
"""

# The boxes sit behind collapsed headers: open each header, then read every box.
BOXES = r"""
const done = arguments[arguments.length - 1];
(async () => {
  const w = Services.wm.getMostRecentWindow("navigator:browser");
  const doc = w.gDialogBox.dialog._frame.contentDocument;
  for (const h of doc.querySelectorAll(".tile-header[aria-expanded='false']")) h.click();
  await new Promise(r => w.setTimeout(r, 500));
  const boxes = [...doc.querySelectorAll("input[type=checkbox]")].map(c => ({
    id: c.value || c.id, checked: c.checked,
    label: (c.closest("label, .checkbox-container") || c.parentElement).textContent.trim().slice(0, 200),
  }));
  // close them again, so the window is as a person saw it before pressing Continue
  for (const h of doc.querySelectorAll(".tile-header[aria-expanded='true']")) h.click();
  done({ boxes, text: doc.body.innerText });
})().catch(e => done({ error: String(e) }));
"""

PRESS = r"""
const w = Services.wm.getMostRecentWindow("navigator:browser");
w.gDialogBox.dialog._frame.contentDocument.querySelector("button.primary").click();
return true;
"""

AFTER = r"""
const w = Services.wm.getMostRecentWindow("navigator:browser");
const P = Services.prefs;
return {
  open: !!(w.gDialogBox && w.gDialogBox.isOpen),
  upload: P.getBoolPref("datareporting.healthreport.uploadEnabled"),
  crash: P.getBoolPref("browser.crashReports.unsubmittedCheck.autoSubmit2", false),
  usage: P.getBoolPref("datareporting.usage.uploadEnabled", false),
  acceptedVersion: P.getIntPref("termsofuse.acceptedVersion", 0),
};
"""

NEWTAB = r"""
const done = arguments[arguments.length - 1];
(async () => {
  const w = Services.wm.getMostRecentWindow("navigator:browser");
  const g = w.gBrowser;
  w.BrowserCommands.openTab();
  const tab = g.selectedTab;
  const b = tab.linkedBrowser;
  const wait = ms => new Promise(r => w.setTimeout(r, ms));
  for (let i = 0; i < 200 && !(b.currentURI && b.currentURI.spec.startsWith("about:newtab")); i++) await wait(25);
  const newtab = b.currentURI.spec;
  w.gURLBar.value = "http://site01.test/";
  w.openTrustedLinkIn("http://site01.test/", "current");
  let title = "";
  for (let i = 0; i < 400; i++) {
    title = b.contentTitle || "";
    if (title.startsWith("site 1")) break;
    await wait(25);
  }
  done({ newtab, title, tabs: g.tabs.length });
})().catch(e => done({ error: String(e) }));
"""


def crash_program_upload(folder):
    """The value of datareporting.healthreport.uploadEnabled as Mozilla's crash program reads
    it from the Firefox folder (its prefs/mod.rs and prefs/parser.rs, 162.0.2): every *.js in
    defaults/pref, then defaults/preferences, each folder in reverse name order, comments
    removed, the first pref()/user_pref()/sticky_pref()/lockPref() of the name in a file; a
    later file wins. None = no value (the crash program then takes true)."""
    value = None
    comment = re.compile(r"(?:#|//).*(?:$|\n)|/\*(?s:.*?)\*/", re.M)
    pat = re.compile(r'\b(?:user_pref|pref|sticky_pref|lockPref)\s*\(\s*"datareporting\.healthreport\.uploadEnabled"'
                     r'\s*,\s*([^)]+)\s*\)\s*;')
    for sub in ("defaults/pref", "defaults/preferences"):
        d = pathlib.Path(folder) / sub
        files = sorted((f for f in d.glob("*.js") if f.is_file()), key=lambda f: f.name, reverse=True) if d.is_dir() else []
        for f in files:
            m = pat.search(comment.sub(" ", f.read_text(encoding="utf-8", errors="replace")))
            if m and m.group(1).strip() in ("true", "false"):
                value = m.group(1).strip() == "true"
    return value


def link_or_copy(src, dst):
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def with_mozilla_name(folder, parent):
    """Linux: Mozilla shows the window only where its own distribution.ini is, which Swiftlet
    leaves out. A temporary copy of the browser with that file; the tested one stays as it is."""
    copy = pathlib.Path(tempfile.mkdtemp(prefix="welcome-app-", dir=parent)) / "firefox"
    shutil.copytree(folder, copy, copy_function=link_or_copy)
    (copy / "distribution").mkdir(exist_ok=True)
    os.chmod(copy / "distribution", 0o755)
    (copy / "distribution/distribution.ini").write_text(
        "[Global]\nid=mozilla-official\nversion=1.0\nabout=test\n", encoding="utf-8")
    return copy


def queued(profile):
    d = profile / "datareporting"
    if not d.exists():
        return []
    return sorted(p.relative_to(profile).as_posix() for p in d.rglob("*")
                  if p.is_file() and re.search(r"pending|saved|archived|events", p.as_posix()))


def wait_window(ff, seconds):
    end = time.time() + seconds
    while time.time() < end:
        try:
            r = ff.chrome(WINDOW)
        except fb.BenchmarkError:
            r = None
        if r:
            return r
        time.sleep(0.5)
    return None


def main():
    exe = pathlib.Path(sys.argv[1]) / ("firefox.exe" if os.name == "nt" else "firefox")
    wait_s = int(sys.argv[sys.argv.index("--wait") + 1]) if "--wait" in sys.argv else 60
    B.WORK.mkdir(parents=True, exist_ok=True)
    proxy = B.Proxy(B.PROXY_PORT)
    profile = pathlib.Path(tempfile.mkdtemp(prefix="welcome-", dir=B.WORK))
    fails = 0

    def check(name, ok, detail=""):
        nonlocal fails
        fails += not ok
        print(f"{'PASS' if ok else 'FAIL'} {name}" + (f"  ({detail})" if detail and not ok else ""))

    seen = crash_program_upload(exe.parent)
    check("Mozilla's crash program finds usage reports off in the Firefox folder (no crash ping)",
          seen is False, f"it finds {seen!r}")
    app = None
    if sys.platform == "linux":
        app = with_mozilla_name(exe.parent, B.WORK)
        exe = app / exe.name
    try:
        ff = fb.Firefox(exe, profile, PREFS, True)
        t_start = time.time()
        ff.start()
        try:
            win = wait_window(ff, 60)
            check("the welcome window is shown on a first start (profile does not skip it)", win is not None)
            if win is None:
                return fails + 13
            print("window text:", win["text"].replace("\n", " | ")[:600])
            print("window headers:", win["headers"])
            print("before Continue: uploadEnabled", win["upload"], "user value set:", win["uploadUser"])
            bx = ff.chrome(BOXES, asynchronous=True, timeout=20)
            print("boxes:", bx.get("boxes", bx))
            boxes = bx.get("boxes", [])
            check("no box is ticked before the person ticks it",
                  "error" not in bx and not any(b["checked"] for b in boxes),
                  [b["id"] for b in boxes if b["checked"]])
            check("no box sends interaction data",
                  not any("interaction" in (b["id"] + b["label"]).lower() for b in boxes),
                  [b["id"] for b in boxes])
            text = win["text"] + " " + bx.get("text", "")
            m = re.search(r"[^.|\n]*\bsends\b[^.|\n]*\bdata\b[^.|\n]*", text, re.I)
            check("the window does not say that the browser sends data", m is None, m and m.group(0).strip())
            t_press = time.time()
            ff.chrome(PRESS)
            a = None
            for _ in range(40):
                a = ff.chrome(AFTER)
                if not a["open"]:
                    break
                time.sleep(0.25)
            print("after Continue:", a)
            check("Continue closes the window", not a["open"])
            check("usage reports (datareporting.healthreport.uploadEnabled) still off after Continue",
                  a["upload"] is False)
            check("automatic crash reports still off after Continue", a["crash"] is False)
            check("the Terms of Use answer is recorded", a["acceptedVersion"] > 0, a["acceptedVersion"])
            nt = ff.chrome(NEWTAB, asynchronous=True, timeout=30)
            print("new tab:", nt)
            check("a new tab opens and loads a page after Continue",
                  "error" not in nt and nt["newtab"].startswith("about:newtab") and nt["title"].startswith("site 1"))
            while time.time() < t_press + wait_s:
                time.sleep(1)
            a2 = ff.chrome(AFTER)
            rows = proxy.since(t_start)
            hosts = sorted({r["host"] for r in rows})
            data = sorted({r["host"] for r in proxy.since(t_press) if DATA_HOST.search(r["host"])})
            print(f"hosts asked for from start to {wait_s} s after Continue:", hosts)
            check(f"no request to Mozilla's data servers in the {wait_s} s after Continue", not data, data)
            check(f"usage reports still off {wait_s} s after Continue", a2["upload"] is False)
        finally:
            ff.close()
        q = queued(profile)
        print("queued in the profile (names only):", q or "none")
        pend = [n for n in q if "/pending_pings/" in n]
        check("no usage report is queued for sending in the profile", not pend, f"{len(pend)} pending pings")
        ff = fb.Firefox(exe, profile, PREFS, True)
        ff.start()
        try:
            ff.wait_for_idle_startup()
            again = wait_window(ff, 15)
            a3 = ff.chrome(AFTER)
            print("second start:", a3, "window:", bool(again))
            check("a second start does not show the window again", again is None)
            check("usage reports still off on the second start", a3["upload"] is False)
        finally:
            ff.close()
    finally:
        shutil.rmtree(profile, ignore_errors=True)
        if app:
            shutil.rmtree(app.parent, ignore_errors=True)
    print(f"{fails} failed")
    return fails


if __name__ == "__main__":
    sys.exit(main())
