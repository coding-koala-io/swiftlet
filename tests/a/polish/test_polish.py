# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Small tests for the polish changes, one browser start per exe (used profile, headless).

  python -I test_polish.py EXE [pref=jsonvalue ...]
Checks
  builtins  : no Extension.sys.mjs error for the removed built-in add-ons at start, and
              the add-on manager no longer lists them (XPIProvider change)
  page      : the new tab page has a filled site list, without images, and no search box of its
              own: the address bar has the focus (change pagetidy)
              (leannewtab.js/.css change), and Mozilla's custom elements script is not
              loaded into it (leannewtab.html + CustomElementsListener change)
  preload   : browser.newtab.preload is on by default, a preloaded new tab page exists
              after the first new tab and is used by the next one (firefox.js change)
  again     : after a new tab that is closed at once, a preloaded page is ready again
              within 3 s (NewTabPagePreloading change; Mozilla only preloads again
              when a new tab has finished opening)
  switch    : the tab-switch and sleeping-tab checks are in nt.py (timings, not pass/fail)
Exit code 0 = all pass.
"""
import sys
sys.dont_write_bytecode = True
import json, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pcmp as C  # noqa: E402

IDS = ["ipp-activator@mozilla.com", "addons-search-detection@mozilla.com"]

ADDONS = """
const done = arguments[arguments.length - 1];
const { AddonManager } = ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
Promise.all(%s.map(id => AddonManager.getAddonByID(id))).then(r => done(r.map(a => a ? a.id : null)));
""" % json.dumps(IDS)

PAGE = """
const done = arguments[arguments.length - 1];
const win = %s; const g = win.gBrowser;
win.BrowserCommands.openTab();
const tab = g.selectedTab; const t0 = ChromeUtils.now();
const poll = () => {
  const doc = tab.linkedBrowser.contentDocument;
  const n = doc && doc.querySelectorAll("#sites li").length;
  if ((n && doc.readyState == "complete") || ChromeUtils.now() - t0 > 8000) {
    const r = {url: tab.linkedBrowser.currentURI.spec, remote: tab.linkedBrowser.isRemoteBrowser,
               search: Boolean(doc && doc.querySelector("input, form")), sites: n || 0,
               urlbar: win.document.activeElement == win.gURLBar.inputField,
               imgs: doc ? doc.querySelectorAll("img").length : -1,
               letters: doc ? doc.querySelectorAll("#sites b").length : -1,
               customElementsLoaded: Boolean(doc && doc.defaultView && doc.defaultView.MozXULElement)};
    g.removeTab(tab, {animate: false}); done(r);
  } else win.setTimeout(poll, 50);
};
poll();
""" % C.WIN

PRELOAD = """
const win = %s; const g = win.gBrowser;
const pre = g.preloadedBrowser;
return {pref: Services.prefs.getDefaultBranch("").getBoolPref("browser.newtab.preload"),
        preloaded: Boolean(pre), url: pre ? pre.currentURI.spec : null};
""" % C.WIN

USE_PRELOAD = """
const win = %s; const g = win.gBrowser;
const pre = g.preloadedBrowser;
win.BrowserCommands.openTab();
const used = pre !== null && g.selectedBrowser === pre;
g.removeTab(g.selectedTab, {animate: false});
return used;
""" % C.WIN


def main():
    exe = sys.argv[1]
    prefs = {a.split("=", 1)[0]: json.loads(a.split("=", 1)[1]) for a in sys.argv[2:] if "=" in a}
    job = {"id": "test", "side": "t", "exe": exe, "headless": True, "prefs": prefs,
           "pids_file": str(Path(__import__("os").environ["FFP_TESTWORK"], "tmp", "test.pids"))}
    httpd = C.make_server()
    # A used profile (config profile_template) is needed for the check that removed built-in
    # add-ons give no errors; without one the test runs on a new empty profile.
    b = C.Browser(job, kind="used" if C.TEMPLATE.exists() else "new", url=C.local("/light", "site001.test"))
    ff = b.start()
    res = {}
    try:
        C.idle_startup(ff, 90)
        time.sleep(3)
        errs = [e for e in ff.chrome(C.ERRORS) if "builtin-addons" in e]
        ids = C.chrome_async(ff, ADDONS, 20)
        res["builtins"] = (not errs and ids == [None, None], {"errors": errs, "still_listed": ids})
        p = C.chrome_async(ff, PAGE, 20)
        res["page"] = (p["url"] == "about:newtab" and not p["search"] and p["urlbar"] and p["sites"] > 0 and p["imgs"] == 0
                       and p["letters"] == p["sites"] and not p["customElementsLoaded"], p)
        time.sleep(3)
        st = ff.chrome(PRELOAD)
        used = ff.chrome(USE_PRELOAD)
        res["preload"] = (st["pref"] and st["preloaded"] and st["url"] == "about:newtab" and used,
                          {**st, "used_by_next_tab": used})
        time.sleep(3)
        again = ff.chrome(PRELOAD)
        res["again"] = (again["preloaded"] and again["url"] == "about:newtab", again)
    finally:
        b.close()
        httpd.shutdown()
    ok = True
    for k, (passed, info) in res.items():
        print(f"{'PASS' if passed else 'FAIL'} {k}: {json.dumps(info)}")
        ok = ok and passed
    print("TOTAL", "pass" if ok else "fail", sum(v[0] for v in res.values()), "of", len(res))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
