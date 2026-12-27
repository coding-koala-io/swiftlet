# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""No telemetry and no needless Mozilla links (change "clean"), in a new temporary profile,
headless, with a dead proxy.

  python -B test_clean.py FIREFOX_EXE

Telemetry, experiments and the profile/add-on pings are not started: their modules are not
loaded 10 s after an idle start, recording is off, and after a start and a quit the profile has
no datareporting folder and no client, usage or experiment id. The Help menu has no "Report
broken site" or "Report deceptive site", the protections panel no report button, the account
panel no Mozilla offers and no "Get Firefox for mobile", the page menu no "Ask an AI Chatbot"
(and no doubled separator), Customize has no Firefox View button. about:support shows our name,
no Mozilla Location Service key row and no about:studies link; about:telemetry and about:studies
are blocked; about:about does not list them; about:policies has no Documentation tab; the
passwords pages have no support.mozilla.org links. Default prefs of features that are off hold
no ad, partner or telemetry address. Sync's addresses and Safe Browsing stay.
"""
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


# Started only to count, ping, enrol or report; none may be loaded after an idle start.
NOT_LOADED = [
    "resource://gre/modules/TelemetryController.sys.mjs",
    "resource://gre/modules/TelemetryControllerParent.sys.mjs",
    "resource://gre/modules/TelemetrySession.sys.mjs",
    "resource://gre/modules/TelemetrySend.sys.mjs",
    "resource://gre/modules/TelemetryEnvironment.sys.mjs",
    "resource://gre/modules/TelemetryScheduler.sys.mjs",
    "resource://gre/modules/ClientID.sys.mjs",
    "resource://gre/modules/UsageReporting.sys.mjs",
    "moz-src:///browser/modules/UIDensityTelemetry.sys.mjs",
    "resource://normandy/Normandy.sys.mjs",
    "resource://nimbus/lib/RemoteSettingsExperimentLoader.sys.mjs",
    "resource://nimbus/lib/Migrations.sys.mjs",
    "resource://nimbus/lib/Enrollments.sys.mjs",
    "moz-src:///browser/components/nimbus/LegacyHeartbeatFeature.sys.mjs",
    "moz-src:///browser/components/reportbrokensite/ReportBrokenSite.sys.mjs",
    "moz-src:///browser/components/defaultlaunchonlogin/DefaultLaunchOnLogin.sys.mjs",
]
IDS = ["toolkit.telemetry.cachedClientID", "toolkit.telemetry.cachedProfileGroupID",
       "datareporting.dau.cachedUsageProfileID", "datareporting.dau.cachedUsageProfileGroupID",
       "nimbus.profileId"]
# Default prefs that must not hold a Mozilla address any more (each hidden or emptied).
EMPTY = [
    "browser.geolocation.warning.infoURL", "browser.xr.warning.infoURL", "browser.lna.warning.infoURL",
    "pdfjs.altTextLearnMoreUrl", "pdfjs.commentLearnMoreUrl", "app.normandy.shieldLearnMoreUrl",
    "identity.mobilepromo.android", "identity.mobilepromo.ios", "toolkit.datacollection.infoURL",
    "datareporting.healthreport.infoURL", "datareporting.policy.firstRunURL",
    "media.decoder-doctor.new-issue-endpoint", "breakpad.reportURL",
    "browser.safebrowsing.reportPhishURL",
    "browser.safebrowsing.provider.google4.reportPhishMistakeURL",
    "browser.safebrowsing.provider.google4.reportMalwareMistakeURL",
    "browser.newtabpage.activity-stream.unifiedAds.endpoint",
    "browser.newtabpage.activity-stream.discoverystream.merino-provider.endpoint",
    "browser.topsites.contile.endpoint", "browser.newtabpage.trainhopAddon.xpiBaseURL",
    "browser.urlbar.merino.endpointURL", "browser.smartwindow.endpoint",
    "browser.ipProtection.guardian.endpoint", "signon.firefoxRelay.base_url",
    "browser.contentblocking.report.endpoint_url", "app.normandy.api_url",
    "toolkit.telemetry.server", "dap.ohttp.relayURL", "toolkit.telemetry.dap.leader.url",
]
OURS = ["app.releaseNotesURL", "app.releaseNotesURL.aboutDialog", "app.releaseNotesURL.prompt",
        "app.update.url.manual", "app.update.url.details"]
KEPT = ["identity.fxaccounts.remote.root", "identity.sync.tokenserver.uri", "dom.push.serverURL",
        "extensions.update.url", "media.gmp-manager.url",
        "browser.safebrowsing.provider.google4.updateURL"]

STATE = """
const r = {};
r.loaded = arguments[0].filter(u => Cu.isESModuleLoaded(u));
r.canRecordBase = Services.telemetry.canRecordBase;
r.canRecordExtended = Services.telemetry.canRecordExtended;
const d = Services.prefs.getDefaultBranch("");
r.empty = Object.fromEntries(arguments[1].map(p => [p, d.getStringPref(p, "(none)")]));
r.ours = Object.fromEntries(arguments[2].map(p => [p, d.getStringPref(p, "")]));
r.kept = Object.fromEntries(arguments[3].map(p => [p, d.getStringPref(p, "")]));
r.kept["remote settings"] = ChromeUtils.importESModule("resource://services-settings/Utils.sys.mjs").Utils.SERVER_URL;
r.fogShutdown = Services.prefs.getBoolPref("telemetry.fog.init_on_shutdown", true);
return r;"""

UI = """
const r = {};
buildHelpMenu();
const vis = id => { const e = document.getElementById(id); return !!e && !e.hidden && !e.closest("[hidden]"); };
r.help = Object.fromEntries(["help_reportBrokenSite", "menu_HelpPopup_reportPhishingtoolmenu",
  "menu_HelpPopup_reportPhishingErrortoolmenu", "feedbackPage"].map(id => [id, vis(id)]));
gProtectionsHandler._initializePopup();
r.reportCmdHidden = document.getElementById("cmd_reportBrokenSite").hidden;
r.fxaCta = Services.prefs.getBoolPref("identity.fxaccounts.toolbar.pxiToolbarEnabled");
try {
  const { UIState } = ChromeUtils.importESModule("resource://services-sync/UIState.sys.mjs");
  gSync._updateSyncStatusButton({ status: UIState.STATUS_NOT_CONFIGURED });
  const m = PanelMultiView.getViewNode(document, "PanelUI-fxa-menu-get-firefox-mobile");
  r.mobileShown = !!m && !m.hidden;
} catch (e) { r.mobileShown = "error " + e; }
r.fxView = CustomizableUI.getWidget("firefox-view-button")?.provider == CustomizableUI.PROVIDER_API
  || !!document.getElementById("firefox-view-button") || !!gNavToolbox.palette.querySelector("#firefox-view-button");
r.fxViewPlaced = !!CustomizableUI.getPlacementOfWidget("firefox-view-button");
// The chatbot is not in the program at all (change "unused").
try {
  ChromeUtils.importESModule("moz-src:///browser/components/genai/GenAI.sys.mjs");
  r.chatbot = "present";
} catch (e) { r.chatbot = String(e); }
r.chatbotKey = !!document.getElementById("viewGenaiChatSidebarKb");
// The items a person sees in the menu of a tab.
const tabMenu = document.getElementById("tabContextMenu");
const at = gBrowser.selectedTab.getBoundingClientRect();
const shown = new Promise(ok => tabMenu.addEventListener("popupshown", ok, { once: true }));
synthesizeMouseEvent("contextmenu", at.left + at.width / 2, at.top + at.height / 2, { button: 2, clickCount: 1 });
await Promise.race([shown, new Promise(ok => setTimeout(ok, 8000))]);
r.tabMenu = [...tabMenu.children].filter(e => !e.hidden && e.localName != "menuseparator").map(e => e.id || e.label);
tabMenu.hidePopup();
return r;"""

MENU = """
const m = document.getElementById("contentAreaContextMenu");
if (m.state != "open") return null;
const items = [...m.children].filter(c => !c.hidden && c.localName != "html:link")
  .map(c => c.localName == "menuseparator" ? "-" : c.id);
m.hidePopup();
return items;"""


class Page(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        b = b"<!doctype html><title>clean</title><body style='height:2000px'><p>A page.</p>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


def opened(f, url, seconds=15):
    f.chrome(f"gBrowser.selectedTab = gBrowser.addTrustedTab({url!r}); return true;")
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        r = f.chrome("const b = gBrowser.selectedBrowser; return !b.webProgress.isLoadingDocument"
                     " && b.documentURI && b.documentURI.spec;")
        if r and r != "about:blank":
            return r
        time.sleep(0.2)
    return None


# Files of the passwords pages, as packed: no support.mozilla.org link left.
packed = {"browser/omni.ja": ["chrome/browser/content/browser/aboutlogins/aboutLogins.html",
                              "chrome/browser/content/browser/aboutlogins/aboutLoginsImportReport.html",
                              "chrome/browser/content/browser/aboutlogins/components/login-alert.mjs"],
          "omni.ja": ["modules/megalist/aggregator/datasources/LoginDataSource.sys.mjs"]}
left = []
for jar, names in packed.items():
    j = JarReader(str(exe.parent / jar))
    for n in names:
        if n not in j:
            left.append(f"{n} missing")
        elif "support.mozilla.org" in j[n].read().decode("utf-8", "replace"):
            left.append(n)
check("passwords pages have no support.mozilla.org link", not left, left or "")

srv = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("FFP_PORT_SERVER", "0"))), Page)
threading.Thread(target=srv.serve_forever, daemon=True).start()
port = srv.server_address[1]
os.environ["MOZ_HEADLESS_WIDTH"], os.environ["MOZ_HEADLESS_HEIGHT"] = "1280", "900"
with tempfile.TemporaryDirectory(prefix="clean-", ignore_cleanup_errors=True) as t:
    t = pathlib.Path(t).resolve()
    prefs = {"browser.shell.checkDefaultBrowser": False, "remote.prefs.recommended": False,
             "network.proxy.type": 1, "network.proxy.no_proxies_on": "localhost, 127.0.0.1"}
    for p in ("http", "ssl"):
        prefs.update({f"network.proxy.{p}": "127.0.0.1", f"network.proxy.{p}_port": 9})
    f = fb.Firefox(exe, t, prefs, True)
    try:
        f.start()
        f.wait_for_idle_startup()
        time.sleep(10)
        f.protocol.call("Marionette:SetContext", {"value": "chrome"})
        s = f.script(STATE, [NOT_LOADED, EMPTY, OURS, KEPT])
        f.protocol.call("Marionette:SetContext", {"value": "content"})
        check(f"telemetry, experiment and report modules not loaded 10 s after an idle start ({len(NOT_LOADED)})",
              not s["loaded"], [u.rsplit("/", 1)[1] for u in s["loaded"]] or "")
        check("telemetry recording is off", s["canRecordBase"] is False and s["canRecordExtended"] is False,
              (s["canRecordBase"], s["canRecordExtended"]))
        check("Glean does not start at shutdown", s["fogShutdown"] is False, s["fogShutdown"])
        full = {k: v for k, v in s["empty"].items() if v}
        check(f"no Mozilla, ad or partner address in {len(EMPTY)} prefs of links and features that are off",
              not full, " | ".join(f"{k}={v[:50]}" for k, v in list(full.items())[:5]) or "")
        check("release notes and manual update open our project page",
              all(v.startswith("https://github.com/coding-koala-io/swiftlet") for v in s["ours"].values()), s["ours"])
        check("Sync, push, settings, add-on and video plug-in update addresses kept",
              all(v.startswith(("https://", "wss://")) for v in s["kept"].values()), s["kept"])

        u = f.chrome("const done = arguments[arguments.length - 1]; (async () => {" + UI + "})().then(done, e => done({error: String(e)}));",
                     asynchronous=True, timeout=20)
        check("Help menu: no Report broken site, no Report deceptive site; Share ideas kept",
              u["help"] == {"help_reportBrokenSite": False, "menu_HelpPopup_reportPhishingtoolmenu": False,
                            "menu_HelpPopup_reportPhishingErrortoolmenu": False, "feedbackPage": True}, u["help"])
        check("protections panel: no Report broken site button", u["reportCmdHidden"] is True)
        check("account panel: no Monitor/Relay/VPN offers, no Get Firefox for mobile",
              u["fxaCta"] is False and u["mobileShown"] is False, (u["fxaCta"], u["mobileShown"]))
        check("Customize: no Firefox View button, none in the tab strip",
              not u["fxView"] and not u["fxViewPlaced"], (u["fxView"], u["fxViewPlaced"]))
        check("no Ask an AI Chatbot: its code and its key are not in the program, the tab menu has no item for it",
              "Failed to load" in u["chatbot"] and not u["chatbotKey"] and len(u["tabMenu"]) >= 5
              and not {"context_askChat", "context_askChatSummarize", "context_createAITab"} & set(u["tabMenu"]),
              (u["chatbot"], u["chatbotKey"], u["tabMenu"]))

        f.navigate(f"http://127.0.0.1:{port}/")
        f.protocol.call("WebDriver:PerformActions", {"actions": [{
            "type": "pointer", "id": "mouse", "parameters": {"pointerType": "mouse"},
            "actions": [{"type": "pointerMove", "x": 200, "y": 200, "origin": "viewport"},
                        {"type": "pointerDown", "button": 2}, {"type": "pointerUp", "button": 2}]}]})
        items = None
        for _ in range(50):
            items = f.chrome(MENU)
            if items:
                break
            time.sleep(0.2)
        seps = items and ("-" in (items[0], items[-1]) or any(a == b == "-" for a, b in zip(items, items[1:])))
        check("page menu: no Ask an AI Chatbot, no doubled or loose separator",
              bool(items) and "context-ask-chat" not in items and not seps, items)

        doc = opened(f, "about:support")
        for _ in range(50):
            if f.chrome("return !!gBrowser.selectedBrowser.contentDocument.getElementById('useragent-box')?.textContent.trim();"):
                break
            time.sleep(0.2)
        a = f.chrome("const d = gBrowser.selectedBrowser.contentDocument; return {name: d.getElementById('application-box')?.textContent,"
                     " key: !!d.getElementById('key-mozilla-box'), studies: !!d.querySelector('a[href=\"about:studies\"]'),"
                     " text: d.body.innerText};")
        check("about:support names Swiftlet", a["name"] == "Swiftlet", a["name"])
        check("about:support: no Mozilla Location Service key row, no about:studies link",
              not a["key"] and not a["studies"] and "Mozilla Location Service" not in a["text"], (a["key"], a["studies"]))
        for page in ("about:telemetry", "about:studies"):
            doc = opened(f, page)
            check(f"{page} is blocked", bool(doc) and doc.startswith("about:neterror") and "blockedByPolicy" in doc, doc)
        opened(f, "about:about")
        time.sleep(0.5)
        listed = f.chrome("return [...gBrowser.selectedBrowser.contentDocument.querySelectorAll('#abouts a')].map(a => a.textContent);")
        gone = [p for p in ("about:telemetry", "about:studies", "about:credits", "about:mozilla", "about:welcome") if p in listed]
        check("about:about lists no blocked, off or Mozilla-only page", len(listed) > 20 and not gone, gone or len(listed))
        opened(f, "about:policies")
        time.sleep(0.5)
        tab = f.chrome("const d = gBrowser.selectedBrowser.contentDocument; return [!!d.getElementById('category-active'),"
                       " !!d.getElementById('category-documentation')];")
        check("about:policies has no Documentation tab", tab == [True, False], tab)
    finally:
        f.close()
        srv.shutdown()
    files = sorted(p.relative_to(t).as_posix() for p in t.rglob("*"))
    dr = [x for x in files if x.startswith("datareporting")]
    check("after a start and a quit: no datareporting folder (no state.json, session-state.json, glean)",
          not dr, dr[:6] or "")
    pj = (t / "prefs.js").read_text(encoding="utf-8", errors="replace") if (t / "prefs.js").exists() else ""
    ids = [k for k in IDS if f'"{k}"' in pj]
    check("after a start and a quit: no client, usage or experiment id in prefs.js", bool(pj) and not ids, ids or "")
    fog = re.search(r'user_pref\("telemetry\.fog\.init_on_shutdown", true\)', pj)
    check("Glean is not switched on for the next shutdown", not fog)
print("clean:", "FAILED" if bad else "ok")
sys.exit(1 if bad else 0)
