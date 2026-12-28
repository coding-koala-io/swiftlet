# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Close, then open again at once: the new start opens its own browser (faststart, 28 Dec 2026).

  python -B test_reopen.py FIREFOX_DIR [ROUNDS]       exit = number of failed checks

A start hands its command line to a running browser of the same profile (Firefox's remote
service) and ends. Mozilla's browser takes such command lines until quit-application, late in
closing, and drops them then: a person who closes Swiftlet and clicks its icon right away
sometimes gets no window (seen on official 162.0.2 too: 1 of 2 starts at once after closing).
With faststart the closing browser stops taking them as soon as quitting is granted; the new
start then waits for the profile (Firefox retries for 5 s) and opens normally.
Checks (headless, local profile, no internet):
  1. while running, the browser takes a command line sent to it (the check below can fail);
  2. once quitting is granted (when the quit closes the first window, after every observer
     of quit-application-granted), a command line sent to it is refused (NS_ERROR_NOT_AVAILABLE);
  3. ROUNDS times (default 4): quit, and start again at once with the same profile: the new
     start must come up with that profile (before: it ended with exit code 0 when its command
     line went to the closing browser; how often depends on timing).
"""
import json, pathlib, shutil, sys, tempfile, time

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "b"))
import budgets as B  # noqa: E402  (same launcher, prefs and local proxy as the budget runs)

fb = B.fb
ff_dir = pathlib.Path(sys.argv[1])
exe = ff_dir / ("firefox.exe" if (ff_dir / "firefox.exe").exists() else "firefox")
WIN = exe.suffix == ".exe"
rounds = int(sys.argv[2]) if len(sys.argv) > 2 else 4
res = []


def check(name, ok, info=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok or not info else f"  [{str(info)[:300]}]"))


SEND = r"""
const p = arguments[0];
try {
  Cc["@mozilla.org/remote;1"].getService(Ci.nsIRemoteService).sendCommandLine(p, ["-url", "about:blank"], false);
  return "taken";
} catch (e) { return e.result == Cr.NS_ERROR_NOT_AVAILABLE ? "refused" : "error " + e; }
"""
WATCH = r"""
const p = arguments[0];
let granted = false;
Services.obs.addObserver(function g() { granted = true; }, "quit-application-granted");
// The first window closed by the quit: every observer of quit-application-granted has run.
Services.obs.addObserver(function o() {
  if (!granted) return;
  Services.obs.removeObserver(o, "domwindowclosed");
  {
    let r;
    try {
      Cc["@mozilla.org/remote;1"].getService(Ci.nsIRemoteService).sendCommandLine(p, ["-url", "about:blank"], false);
      r = "taken";
    } catch (e) { r = e.result == Cr.NS_ERROR_NOT_AVAILABLE ? "refused" : "error " + e; }
    Services.prefs.setStringPref("swiftlet.test.reopen", r);
    Services.prefs.savePrefFile(null);
  }
}, "domwindowclosed");
return true;
"""

B.WORK.mkdir(parents=True, exist_ok=True)
proxy = B.Proxy(B.PROXY_PORT)
prof = pathlib.Path(tempfile.mkdtemp(prefix="reopen-", dir=B.WORK))
try:
    f = fb.Firefox(exe, prof, B.prefs(), True)
    f.start()
    try:
        f.wait_for_idle_startup()
        f.protocol.call("Marionette:SetContext", {"value": "chrome"})
        call = lambda js: f.protocol.call("WebDriver:ExecuteScript", {"script": js, "args": [str(prof)]})["value"]
        if WIN:
            check("1. while running, a command line sent to the browser is taken", call(SEND) == "taken")
            call(WATCH)
        else:   # Linux: the browser refuses to send a command line to its own profile (nsRemoteService.cpp)
            print("     checks 1 and 2 ask the browser itself, which only Windows allows: not run here")
        f.protocol.call("Marionette:Quit", {"flags": ["eAttemptQuit"]}, timeout=30)
        fb.until(lambda _: not f.tree.collect(), 30, "the browser to end")
    finally:
        f.close()
    m = [l for l in (prof / "prefs.js").read_text(encoding="utf-8").splitlines() if "swiftlet.test.reopen" in l]
    if WIN:
        check("2. once quitting is granted, a command line sent to the closing browser is refused",
              bool(m) and '"refused"' in m[0], m)
    ok = 0
    for i in range(rounds):
        a = fb.Firefox(exe, prof, B.prefs(), True)
        a.start()
        a.wait_for_idle_startup()
        b = fb.Firefox(exe, prof, B.prefs(), True)
        try:
            a.protocol.call("Marionette:Quit", {"flags": ["eAttemptQuit"]}, timeout=30)
            t0 = time.time()
            try:
                b.start()     # at once: the first browser is still closing
                came = b.metadata is not None
                info = f"up after {time.time() - t0:.1f} s"
            except Exception as e:
                came, info = False, repr(e)[:200]
        finally:
            for x in (b, a):
                try:
                    x.close()
                except Exception as e:
                    print("     (cleanup:", repr(e)[:150], ")")
        ok += came
        print(f"     round {i + 1}: {'opened' if came else 'NOT opened'} ({info})")
    check(f"3. closed and started again at once: the new start opens, {rounds} of {rounds}", ok == rounds, f"{ok} of {rounds}")
finally:
    shutil.rmtree(prof, ignore_errors=True)
print("TOTAL", "pass" if all(res) else "fail", sum(res), "of", len(res))
sys.exit(len(res) - sum(res))
