# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Mozilla's ad, promotion and counting parts are gone for real (change "noads"), in a new
temporary profile, headless, with a dead proxy.

  python -B test_noads.py FIREFOX_EXE

Archives: no entry of patches/25-noads/leave-out-entries.txt is packed; last_modified.json
lists none of the left-out settings dumps; the search-ad counting and the usage counting are
the do-nothing stand-ins; the start-up list has no AI window and no message-system lines.

In use: none of the removed or no longer started modules is loaded (main process and every
content process) 10 s after start, nor after the start page (new tab and home, a search from
its box), a private window, a search from the address bar to a local search result page,
Settings (general, home, search, privacy), Add-ons, the Bookmarks library and opening and
closing the main menu; each of these works; there is no error message in the console;
about:glean and about:asrouter are blocked and not listed in about:about.
"""
import json
import os
import pathlib
import re
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests/lib/harness"))
sys.path.insert(0, str(ROOT / "upstream/source/python/mozbuild"))
import ffbench_browser as fb  # noqa: E402
from mozpack.mozjar import JarReader  # noqa: E402

exe = pathlib.Path(sys.argv[1]).resolve()
bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail != '' else ''}")


AIWINDOW = "moz-src:///browser/components/aiwindow/"
# Started at every start before this change (AI window start-up, address-bar actions from
# the message system); none may be loaded 10 s after an idle start.
NOT_AT_START = [
    AIWINDOW + "models/Utils.sys.mjs",
    AIWINDOW + "models/AuthProvider.sys.mjs",
    AIWINDOW + "models/openAIEngine.sys.mjs",
    AIWINDOW + "models/auth/FxaSignedInWatcher.sys.mjs",
    AIWINDOW + "models/agents/MonitorAgent.sys.mjs",
    AIWINDOW + "ui/modules/SmartActionsToolbar.sys.mjs",
    AIWINDOW + "ui/modules/SmartWindowTelemetry.sys.mjs",
    "chrome://browser/content/aiwindow/modules/ClientErrorTelemetry.mjs",
    "chrome://global/content/ml/EngineProcess.sys.mjs",
    "moz-src:///browser/components/urlbar/QuickActionsLoaderMessaging.sys.mjs",
]
# Never loaded in the whole walk: the AI window's agents, the message system once started
# (its actors, targeting, storage, badges, ids), search-ad counting, ad attribution (DAP).
NOT_AFTER_USE = [
    AIWINDOW + "models/agents/MonitorAgent.sys.mjs",
    AIWINDOW + "models/agents/Monitor.sys.mjs",
    AIWINDOW + "models/agents/Schedule.sys.mjs",
    AIWINDOW + "ui/modules/SmartActionsToolbar.sys.mjs",
    AIWINDOW + "ui/modules/SmartWindowTelemetry.sys.mjs",
    "chrome://browser/content/aiwindow/modules/ClientErrorTelemetry.mjs",
    "moz-src:///browser/components/urlbar/QuickActionsLoaderMessaging.sys.mjs",
    "resource:///actors/ASRouterParent.sys.mjs",
    "resource:///actors/ASRouterChild.sys.mjs",
    "resource:///modules/asrouter/ASRouterDefaultConfig.sys.mjs",
    "resource:///modules/asrouter/ASRouterNewTabHook.sys.mjs",
    "resource:///modules/asrouter/ASRouterParentProcessMessageHandler.sys.mjs",
    "resource:///modules/asrouter/ASRouterStorage.sys.mjs",
    "resource:///modules/asrouter/ASRouterTargeting.sys.mjs",
    "resource:///modules/asrouter/ASRouterTelemetry.sys.mjs",
    "resource:///modules/asrouter/ToolbarBadgeHub.sys.mjs",
    "resource:///modules/asrouter/MomentsPageHub.sys.mjs",
    "resource:///modules/asrouter/PanelTestProvider.sys.mjs",
    "resource://gre/modules/ClientID.sys.mjs",
    "resource:///actors/SearchSERPTelemetryChild.sys.mjs",
    "resource:///actors/SearchSERPTelemetryParent.sys.mjs",
    "moz-src:///browser/components/search/SERPCategorization.sys.mjs",
    "resource://gre/modules/DAPIncrementality.sys.mjs",
    "resource://gre/modules/DAPReportController.sys.mjs",
    "resource://gre/modules/DAPSender.sys.mjs",
    "resource://gre/modules/DAPTelemetrySender.sys.mjs",
    "resource://gre/modules/DAPVisitCounter.sys.mjs",
]
# Error messages that this walk causes in every build: there is no taskbar in a headless run,
# and the test opens the blocked about:glean and about:asrouter on purpose.
HARNESS_ERRORS = ["nsIWinTaskbar.getTaskbarProgress", "NS_ERROR_BLOCKED_BY_POLICY"]
STAND_INS = {"browser/omni.ja": "modules/BrowserUsageTelemetry.sys.mjs",
             "omni.ja": "moz-src/browser/components/search/SearchSERPTelemetry.sys.mjs"}

# Modules of the main process and of every content process (a process script answers).
MODULES = """
const done = arguments[arguments.length - 1];
const out = {parent: Cu.loadedESModules, content: {}};
const name = "noads:modules:" + Math.random();
const listen = m => { out.content[m.data.pid] = m.data.modules; };
Services.ppmm.addMessageListener(name, listen);
Services.ppmm.loadProcessScript("data:,sendAsyncMessage(" + JSON.stringify(name) +
  ", {pid: Services.appinfo.processID, modules: Cu.loadedESModules});", false);
setTimeout(() => {
  Services.ppmm.removeMessageListener(name, listen);
  out.processes = Services.ppmm.childCount;
  done(out);
}, 1500);
"""
ERRORS = """
return Services.console.getMessageArray()
  .filter(m => m instanceof Ci.nsIScriptError && !(m.flags & Ci.nsIScriptError.warningFlag)
    && !(m.flags & Ci.nsIScriptError.infoFlag))
  .map(m => `${m.sourceName}:${m.lineNumber}: ${m.errorMessage}`)
  .concat(Cc["@mozilla.org/consoleAPI-storage;1"].getService(Ci.nsIConsoleAPIStorage).getEvents()
    .filter(e => e.level == "error")
    .map(e => `${e.filename}:${e.lineNumber}: console.error ${(e.arguments || []).map(String).join(" ")}`));
"""
ENGINE = """
const done = arguments[arguments.length - 1];
const { SearchService } = ChromeUtils.importESModule("moz-src:///toolkit/components/search/SearchService.sys.mjs");
SearchService.addUserEngine({name: "Local results", url: arguments[0]})
  .then(e => SearchService.setDefault(e, SearchService.CHANGE_REASON.USER))
  .then(() => done(true), e => done("error " + e));
"""


class Page(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        b = (b"<!doctype html><title>results</title><h1>Results</h1><ol><li><a href='/r1'>one</a>"
             b"<li class='ad'><a href='/ad?adclick=1'>Ad</a></ol>")
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


def wait(f, script, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        r = f.chrome(script)
        if r:
            return r
        time.sleep(0.2)
    return None


def open_tab(f, url):
    f.chrome(f"gBrowser.selectedTab = gBrowser.addTrustedTab({url!r}); return true;")
    return wait(f, "const b = gBrowser.selectedBrowser; return !b.webProgress.isLoadingDocument"
                   " && b.currentURI.spec != 'about:blank' && b.currentURI.spec;")


def loaded(snapshot):
    mods = set(snapshot["parent"])
    for m in snapshot["content"].values():
        mods |= set(m)
    return mods


# ------------------------------------------------------------------ archives
lines = []
for line in next((ROOT / "patches").glob("*-noads/leave-out-entries.txt")).read_text(encoding="utf-8").splitlines():
    m = re.match(r"^(omni\.ja|browser/omni\.ja)\s{2,}(\S+)\s{2,}\S", line)
    if m:
        lines.append(m.groups())
jars = {a: JarReader(str(exe.parent / a)) for a in ("omni.ja", "browser/omni.ja")}
left = [f"{a} {p}" for a, p in lines
        if any(n == p or (p.endswith("/") and n.startswith(p)) for n in jars[a].entries)]
check(f"archives: none of the {len(lines)} left-out entries or folders is packed", bool(lines) and not left,
      left[:5] or "")
times = json.loads(jars["browser/omni.ja"]["defaults/settings/last_modified.json"].read())
dumps = ["/".join(re.match(r"defaults/settings/(.+)\.json$", p).groups()) for a, p in lines
         if re.match(r"defaults/settings/[\w-]+/[\w-]+\.json$", p)]
check(f"archives: last_modified.json lists none of the {len(dumps)} left-out settings dumps, keeps the others",
      bool(dumps) and not [d for d in dumps if d in times] and "security-state/onecrl" in times
      and "blocklists/addons-bloomfilters" in times, [d for d in dumps if d in times] or "")
stand = {a: jars[a][n].read().decode() for a, n in STAND_INS.items()}
check("archives: search-ad counting and usage counting are the do-nothing stand-ins",
      all("Swiftlet (noads)" in t and len(t) < 5000 for t in stand.values()),
      {a: len(t) for a, t in stand.items()})
man = jars["browser/omni.ja"]["components/components.manifest"].read().decode()
check("archives: no AI window start-up and no message-system address-bar actions in the start-up list",
      "aiwindow" not in man and "QuickActionsLoaderMessaging" not in man and "SessionStore.init" in man,
      [l for l in man.splitlines() if "aiwindow" in l or "QuickActionsLoader" in l][:3] or "")

# ------------------------------------------------------------------- in use
srv = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("FFP_PORT_SERVER", "0"))), Page)
threading.Thread(target=srv.serve_forever, daemon=True).start()
port = srv.server_address[1]
results = f"http://127.0.0.1:{port}/search?q="
os.environ["MOZ_HEADLESS_WIDTH"], os.environ["MOZ_HEADLESS_HEIGHT"] = "1280", "900"
with tempfile.TemporaryDirectory(prefix="noads-", ignore_cleanup_errors=True) as t:
    t = pathlib.Path(t).resolve()
    prefs = {"browser.shell.checkDefaultBrowser": False, "remote.prefs.recommended": False,
             "network.proxy.type": 1, "network.proxy.no_proxies_on": "localhost, 127.0.0.1",
             # the process script that lists the modules of the content processes is a data:
             # address; privileged processes refuse those without these two (test profile only)
             "security.allow_parent_unrestricted_js_loads": True, "security.allow_unsafe_parent_loads": True}
    for p in ("http", "ssl"):
        prefs.update({f"network.proxy.{p}": "127.0.0.1", f"network.proxy.{p}_port": 9})
    f = fb.Firefox(exe, t, prefs, True)
    try:
        f.start()
        f.wait_for_idle_startup()
        time.sleep(10)
        s = f.chrome(MODULES, asynchronous=True, timeout=10)
        found = sorted(loaded(s) & set(NOT_AT_START))
        check(f"10 s after start: no AI window start-up, no message-system address-bar actions "
              f"({len(NOT_AT_START)} modules, main and {len(s['content'])} content processes)",
              not found and len(s["content"]) >= 2, [u.rsplit("/", 1)[1] for u in found] or "")

        check("local search engine added", f.chrome(ENGINE.replace("arguments[0]", json.dumps(results + "{searchTerms}")),
                                                     asynchronous=True) is True)
        f.chrome("gURLBar.focus(); gURLBar.value = 'from address bar'; gURLBar.handleCommand(); return true;")
        went = wait(f, f"const b = gBrowser.selectedBrowser; return b.currentURI.spec.startsWith({results!r} + 'from')"
                       " && !b.webProgress.isLoadingDocument && b.currentURI.spec;")
        check("address bar: a search opens the local search result page", bool(went) and "address" in went, went)

        page = {}
        for url in ("about:newtab", "about:home"):
            open_tab(f, url)
            # about:newtab is prepared in advance (change polish), so its site list may be
            # older than the visit; about:home is made now and lists the visited site
            visited = "" if url == "about:newtab" else (" && [...d.querySelectorAll('#sites a')]"
                                                        ".some(a => a.href.startsWith('http://127.0.0.1:'))")
            page[url] = wait(f, "const d = gBrowser.selectedBrowser.contentDocument;"
                                " return d && !d.querySelector('input, form') && d.getElementById('sites')"
                                + visited + " ? d.documentURI : null;")
        check("start page: about:newtab and about:home show Swiftlet's own page (sites, no second search box: "
              "the address bar searches, checked above; "
              "about:home lists the visited site)", all(page.values()), page)

        f.chrome("OpenBrowserWindow({private: true}); return true;")
        pb = wait(f, """for (const w of Services.wm.getEnumerator('navigator:browser')) {
              if (!PrivateBrowsingUtils.isWindowPrivate(w) || !w.gBrowser) continue;
              const b = w.gBrowser.selectedBrowser;
              if (b.currentURI.spec != 'about:privatebrowsing' || b.webProgress.isLoadingDocument) continue;
              return b.contentTitle || true; } return null;""", 20)
        time.sleep(2)   # its page script asks for (no) promotion; an error there shows in the last check
        check("private window opens with its private-browsing page", bool(pb), pb)
        f.chrome("""for (const w of Services.wm.getEnumerator('navigator:browser'))
              if (PrivateBrowsingUtils.isWindowPrivate(w)) w.close(); return true;""")
        time.sleep(1)

        prefs_ok = {}
        for url, pane in (("about:preferences", None), ("about:preferences#home", "paneHome"),
                          ("about:preferences#search", "paneSearch"), ("about:preferences#privacy", "panePrivacy")):
            open_tab(f, url)
            prefs_ok[url] = bool(wait(f, "const w = gBrowser.selectedBrowser.contentWindow;"
                                         f" return w && w.document.readyState == 'complete' && " + (f"w.gLastCategory?.category == {pane!r};"
                                         if pane else "!!w.gLastCategory?.category;"),
                                      15))
        check("Settings: general, home, search and privacy open", all(prefs_ok.values()), prefs_ok)
        open_tab(f, "about:addons")
        addons = wait(f, "const d = gBrowser.selectedBrowser.contentDocument;"
                         " return d && d.readyState == 'complete' && !!d.querySelector('categories-box');")
        check("Add-ons page opens", bool(addons))
        f.chrome("PlacesCommandHook.showPlacesOrganizer('AllBookmarks'); return true;")
        lib = wait(f, """for (const w of Services.wm.getEnumerator('Places:Organizer'))
              if (w.document.readyState == 'complete' && w.document.getElementById('placesList')) return true;
              return null;""")
        check("Bookmarks library opens", bool(lib))
        f.chrome("for (const w of Services.wm.getEnumerator('Places:Organizer')) w.close(); return true;")
        time.sleep(1)
        f.chrome("PanelUI.show(); return true;")
        menu = wait(f, "return PanelUI.panel.state == 'open';", 10)
        f.chrome("PanelUI.hide(); return true;")
        closed = wait(f, "return PanelUI.panel.state == 'closed';", 10)
        check("main menu opens and closes", bool(menu) and bool(closed))

        blocked = {}
        for url in ("about:glean", "about:asrouter"):
            doc = open_tab(f, url) and f.chrome("return gBrowser.selectedBrowser.documentURI.spec;")
            blocked[url] = bool(doc) and doc.startswith("about:neterror") and "blockedByPolicy" in doc
        check("about:glean and about:asrouter are blocked", all(blocked.values()), blocked)
        open_tab(f, "about:about")
        time.sleep(0.5)
        listed = f.chrome("return [...gBrowser.selectedBrowser.contentDocument.querySelectorAll('#abouts a')]"
                          ".map(a => a.textContent);")
        gone = [p for p in ("about:glean", "about:asrouter") if p in listed]
        check("about:about does not list them", len(listed) > 20 and not gone, gone or len(listed))

        time.sleep(2)
        s = f.chrome(MODULES, asynchronous=True, timeout=10)
        found = sorted(loaded(s) & set(NOT_AFTER_USE))
        check(f"after all of that: no AI window agents, no message system, no search-ad counting, no ad "
              f"attribution ({len(NOT_AFTER_USE)} modules, main and {len(s['content'])} content processes)",
              not found, [u.rsplit("/", 1)[1] for u in found] or "")
        errors = [e for e in f.chrome(ERRORS) if not any(k in e for k in HARNESS_ERRORS)]
        check("no error message in the console (besides the two this walk causes in every build)",
              not errors, errors[:5] or "")
    finally:
        f.close()
        srv.shutdown()
print("noads:", "FAILED" if bad else "ok")
sys.exit(1 if bad else 0)
