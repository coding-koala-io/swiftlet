# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""The last Mozilla and partner leftovers are gone (change "leftovers"), and what replaces
them works; in a new temporary profile, headless, with a dead proxy.

  python -B test_leftovers.py FIREFOX_EXE

Archives: the default permissions give Mozilla's sites no tour or troubleshooting rights
(the add-on store keeps its install right); the changed modules hold no address of Mozilla's
help or developer site; the default theme names no author.

In use: the prefs (no Google Lens, no language list from the add-ons site, Sync help on the
project page, promotion addresses of features that are off empty); no remote-troubleshooting
channel; the tour and troubleshooting permissions are not set for Mozilla's sites; no help
quick action; the image menu has no Google Lens item; the translations menus have no "About
translations"; the Reset dialog has no "Learn more"; the sub-frame crash bar has no buttons;
about:mozilla is blocked and moz:// leads to no Mozilla page; opening
Settings and its Languages pane asks no add-ons site, there is no "Download more
dictionaries" link and "Add Dictionaries" stays in the text field menu; a signed-in account
menu shows no Monitor, Relay, VPN or phone promotion and its help links open the project page;
the default theme names no author; no console error. Then a restart with Perplexity as the
default engine (as a profile of an older build has it): Google is the default, no error.
"""
import json
import os
import pathlib
import re
import struct
import sys
import tempfile
import threading
import time
import zlib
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


SUPPORT = "https://github.com/coding-koala-io/swiftlet#"
BLANK = ["browser.contentblocking.report.monitor.url", "browser.contentblocking.report.monitor.how_it_works.url",
         "browser.contentblocking.report.monitor.sign_in_url", "browser.contentblocking.report.monitor.preferences_url",
         "browser.contentblocking.report.monitor.home_page_url", "browser.contentblocking.report.vpn.url",
         "browser.contentblocking.report.vpn-promo.url", "browser.contentblocking.report.vpn-android.url",
         "browser.contentblocking.report.vpn-ios.url", "browser.contentblocking.report.mobile-ios.url",
         "browser.contentblocking.report.mobile-android.url", "browser.urlbar.merino.weather.reportEndpointURL",
         "browser.urlbar.merino.weather.hourlyEndpointURL", "browser.uitour.url",
         "browser.smartwindow.firstrun.explainerURL", "signon.firefoxRelay.learn_more_url",
         "signon.firefoxRelay.manage_url", "signon.firefoxRelay.privacy_policy_url",
         "signon.firefoxRelay.terms_of_service_url"]
# archive, entry, a pattern that must not be in it
NO_LINK = [
    ("omni.ja", "moz-src/browser/components/urlbar/QuickActionsLoaderDefault.sys.mjs", r"support\.mozilla\.org"),
    ("omni.ja", "modules/ResetProfile.sys.mjs", r"support\.mozilla\.org"),
    ("omni.ja", "chrome/toolkit/content/global/resetProfile.xhtml", r"refreshProfileLearnMore"),
    ("browser/omni.ja", "modules/ContentCrashHandlers.sys.mjs", r"support\.mozilla\.org|crashed-subframe-submit"),
    ("omni.ja", "chrome/toolkit/content/global/megalist/MegalistAlpha.mjs", r"support\.mozilla\.org"),
    ("omni.ja", "chrome/pdfjs/content/web/viewer.html", r"support\.mozilla\.org"),
    ("omni.ja", "chrome/toolkit/content/global/errors/net-errors.mjs", r"(developer|support)\.mozilla\.org"),
    ("omni.ja", "modules/MozProtocolHandler.sys.mjs", r"www\.mozilla\.org|community\.mozilla\.org"),
    ("browser/omni.ja", "chrome/browser/content/browser/browser-sync.js", r"support\.mozilla\.org|www\.firefox\.com"),
    ("omni.ja", "moz-src/browser/components/BrowserGlue.sys.mjs", r"remote-troubleshooting"),
]
HARNESS_ERRORS = ["nsIWinTaskbar.getTaskbarProgress", "NS_ERROR_BLOCKED_BY_POLICY", "NS_ERROR_PROXY",
                  "NetworkError", "NS_ERROR_NET", "NS_ERROR_UNKNOWN_HOST", "NS_ERROR_CONNECTION_REFUSED",
                  # the test opens moz://a on purpose; the address leads nowhere now
                  "NS_ERROR_UNKNOWN_PROTOCOL",
                  # Mozilla's own code, in the build before this change too (see a.unused.check)
                  "AboutReaderChild.sys.mjs:54: Content-Security-Policy"]

ERRORS = """
return Services.console.getMessageArray()
  .filter(m => m instanceof Ci.nsIScriptError && !(m.flags & Ci.nsIScriptError.warningFlag)
    && !(m.flags & Ci.nsIScriptError.infoFlag))
  .map(m => `${m.sourceName}:${m.lineNumber}: ${m.errorMessage}`)
  .concat(Cc["@mozilla.org/consoleAPI-storage;1"].getService(Ci.nsIConsoleAPIStorage).getEvents()
    .filter(e => e.level == "error")
    .map(e => `${e.filename}:${e.lineNumber}: console.error ${(e.arguments || []).map(String).join(" ")}`));
"""
STEP = """const done = arguments[arguments.length - 1];
const SITE = %s;
const sleep = t => new Promise(res => setTimeout(res, t));
const until = async (f, n = 100) => { for (let i = 0; i < n; i++) { try { const v = await f(); if (v) return v; } catch (e) {} await sleep(100); } return null; };
const sys = Services.scriptSecurityManager.getSystemPrincipal();
const open = async url => { const t = gBrowser.addTab(url, {triggeringPrincipal: sys}); gBrowser.selectedTab = t;
  await until(() => t.linkedBrowser.currentURI.spec != "about:blank" && !t.linkedBrowser.webProgress?.isLoadingDocument);
  await sleep(300); return t; };
const shut = () => { for (const t of [...gBrowser.tabs].slice(1)) gBrowser.removeTab(t, {animate: false}); };
const popup = async (el, show, onShown) => { let seen = null;
  const shown = new Promise(res => el.addEventListener("popupshown", () => { seen = onShown?.(); res(); }, {once: true}));
  await show(); await Promise.race([shown, sleep(5000)]); const st = el.state;
  const hidden = new Promise(res => el.addEventListener("popuphidden", res, {once: true}));
  el.hidePopup(); await Promise.race([hidden, sleep(3000)]); return [st, seen]; };
// every address the browser asks for (the proxy is dead, so nothing leaves the PC)
if (!window.__leftNet) { window.__leftNet = [];
  Services.obs.addObserver({ observe(s) { try { window.__leftNet.push(s.QueryInterface(Ci.nsIChannel).URI.spec); } catch (e) {} } },
    "http-on-modify-request"); }
const net = () => window.__leftNet.slice();
const r = {};
(async () => { %s })().then(() => done(r), e => done({error: String(e) + " " + e.stack, partial: r}));
"""

PREFS = """
const d = Services.prefs.getDefaultBranch("");
const support = Services.urlFormatter.formatURLPref("app.support.baseURL");
r.lens = d.getBoolPref("browser.search.visualSearch.featureGate");
r.langDownload = d.getBoolPref("intl.multilingual.downloadEnabled");
r.support = support;
r.sendtab = ["identity.sendtab.deviceissues.url", "identity.sendtabpromo.url"].map(p => Services.urlFormatter.formatURLPref(p));
r.notBlank = %s.filter(p => d.getStringPref(p, "x") !== "");
const wc = "resource://gre/modules/WebChannel.sys.mjs";
r.channels = Cu.isESModuleLoaded(wc) ? [...ChromeUtils.importESModule(wc).WebChannelBroker._channelMap.keys()].map(c => c.id) : [];
const P = Ci.nsIPermissionManager;
const perm = (o, t) => Services.perms.testPermissionFromPrincipal(
  Services.scriptSecurityManager.createContentPrincipalFromOrigin(o), t);
r.perms = {};
for (const o of ["https://www.mozilla.org", "https://support.mozilla.org", "https://www.firefox.com"]) r.perms[o] = perm(o, "uitour");
r.perms.troubleshooting = perm("https://support.mozilla.org", "remote-troubleshooting");
r.perms.install = perm("https://addons.mozilla.org", "install") == P.ALLOW_ACTION;
const { QuickActionsLoaderDefault } = ChromeUtils.importESModule("moz-src:///browser/components/urlbar/QuickActionsLoaderDefault.sys.mjs");
const { ActionsProviderQuickActions } = ChromeUtils.importESModule("moz-src:///browser/components/urlbar/ActionsProviderQuickActions.sys.mjs");
await QuickActionsLoaderDefault.ensureLoaded();
r.quickHelp = !!ActionsProviderQuickActions.getAction("help");
r.quickDownloads = !!ActionsProviderQuickActions.getAction("downloads");
const { AddonManager } = ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
const theme = await AddonManager.getAddonByID("default-theme@mozilla.org");
r.theme = theme ? {name: theme.name, creator: theme.creator?.name ?? null} : null;
"""

MENUS = """
// image menu: a PNG (a type Google Lens takes)
const t = await open(SITE + "/img"); await sleep(500);
const ctx = document.getElementById("contentAreaContextMenu");
const b = gBrowser.selectedBrowser.getBoundingClientRect();
const [st, seen] = await popup(ctx, () => synthesizeMouseEvent("contextmenu", b.left + 70, b.top + 70, {button: 2, clickCount: 1}),
  () => ({image: !!gContextMenu?.onImage, lens: !document.getElementById("context-visual-search")?.hidden,
          copy: !document.getElementById("context-copyimage-contents")?.hidden}));
r.imageMenu = [st, seen];
shut();
// translations menus
r.translations = {about: !!document.getElementById("translations-panel-about"),
  selectAbout: !!document.getElementById("select-translations-panel-about-translations-menuitem"),
  manage: !!document.getElementById("translations-panel-manage-languages"),
  selectSettings: !!document.getElementById("select-translations-panel-open-settings-page-menuitem")};
r.addDictionaries = !!document.getElementById("spell-add-dictionaries-main");
// Reset dialog (opened as a window, closed without an answer)
const dlg = Services.ww.openWindow(window, "chrome://global/content/resetProfile.xhtml", "_blank", "chrome,dialog=no",
  {wrappedJSObject: {reset: false}});
await until(() => dlg.document.readyState == "complete" && dlg.document.getElementById("infoTitle"));
await sleep(300);
r.reset = {title: !!dlg.document.getElementById("infoTitle"), learnMore: !!dlg.document.getElementById("refreshProfileLearnMore")};
dlg.close();
// sub-frame crash bar
const { TabCrashHandler } = ChromeUtils.importESModule("resource:///modules/ContentCrashHandlers.sys.mjs");
const t2 = await open(SITE + "/");
await TabCrashHandler.showSubFrameNotification(t2.linkedBrowser, 987654321, "");
const box = gBrowser.getNotificationBox(t2.linkedBrowser);
const n = await until(() => box.getNotificationWithValue("subframe-crashed"));
await sleep(500);
r.crashBar = n ? {shown: true, buttons: n.querySelectorAll(".notification-button").length,
  links: n.querySelectorAll("[href*='mozilla']").length,
  text: n.shadowRoot?.querySelector("#message")?.textContent ?? null} : {shown: false};
if (n) box.removeNotification(n);
shut();
"""

PAGES = """
r.blocked = {};
for (const u of ["about:mozilla"]) {
  const t = await open(u); await sleep(500);
  r.blocked[u] = t.linkedBrowser.documentURI?.spec || t.linkedBrowser.currentURI.spec;
}
shut();
const before = net().length;
const t = await open("moz://a"); await sleep(1500);
r.moz = {at: t.linkedBrowser.currentURI.spec, doc: t.linkedBrowser.documentURI?.spec || "",
  asked: net().slice(before).filter(u => /\\/\\/(www|community)\\.mozilla\\.org|firefox\\.com/.test(u))};
shut();
"""

SETTINGS = """
const start = net().length;
const t = await open("about:preferences"); const w = t.linkedBrowser.contentWindow;
await until(() => w.document.readyState == "complete" && w.gLastCategory?.category);
await sleep(3000);
r.first = w.gLastCategory?.category;
await w.gotoPref("paneLanguages"); await sleep(4000);
r.lang = w.gLastCategory?.category;
const find = (root, sel) => { const e = root.querySelector(sel); if (e) return e;
  for (const x of root.querySelectorAll("*")) if (x.shadowRoot) { const y = find(x.shadowRoot, sel); if (y) return y; } return null; };
r.dictLink = !!find(w.document, "#downloadDictionaries");
r.spell = !!find(w.document, "#checkSpelling");
r.langSelect = !!find(w.document, "#browserLanguagePreferred");
r.asked = net().slice(start).filter(u => /addons\\.mozilla\\.org|language-tools/.test(u));
shut();
"""

ACCOUNT = """
const { UIState } = ChromeUtils.importESModule("resource://services-sync/UIState.sys.mjs");
const realGet = UIState.get;
const state = {status: UIState.STATUS_SIGNED_IN, syncEnabled: true, email: "someone@swiftlet.test",
  displayName: "Someone", avatarURL: null, avatarIsDefault: true, lastSync: new Date()};
UIState.get = () => state;
const opened = [];
const realSwitch = window.switchToTabHavingURI;
window.switchToTabHavingURI = url => { opened.push(String(url)); };
try {
  gSync.updateAllUI(state);
  // From the menu button, not from the item inside the open menu: on Linux without a desktop the
  // second view of the menu never reports "shown", in Mozilla's Firefox too.
  const shown = new Promise(res => { const v = PanelMultiView.getViewNode(document, "PanelUI-fxa");
    v.addEventListener("ViewShown", res, {once: true}); });
  gSync.toggleAccountPanel(document.getElementById("PanelUI-menu-button"), new MouseEvent("command"));
  r.viewShown = await Promise.race([shown.then(() => true), sleep(5000).then(() => false)]);
  const vis = id => { const e = PanelMultiView.getViewNode(document, id); if (!e) return "absent";
    return e.checkVisibility?.() ? "visible" : "hidden"; };
  r.promos = Object.fromEntries(["PanelUI-fxa-cta-menu", "PanelUI-fxa-menu-monitor-button", "PanelUI-fxa-menu-relay-button",
    "PanelUI-fxa-menu-vpn-button", "PanelUI-fxa-menu-get-firefox-mobile"].map(id => [id, vis(id)]));
  r.signedIn = vis("PanelUI-signedin-panel");
  PanelUI.hide(); await until(() => PanelUI.panel.state == "closed");
  gSync.openDeviceMissingHelp(); gSync.openSendTabHelp(); gSync.openSendToDevicePromo();
  r.help = opened.slice();
} finally {
  UIState.get = realGet;
  window.switchToTabHavingURI = realSwitch;
  gSync.updateAllUI(UIState.get());
}
"""

# Before the restart: the search settings name Perplexity as the default (as a profile of an
# older build that had it) and are not written again by this session.
SET_PERPLEXITY = """
const { SearchService } = ChromeUtils.importESModule("moz-src:///toolkit/components/search/SearchService.sys.mjs");
const { SearchUtils } = ChromeUtils.importESModule("moz-src:///toolkit/components/search/SearchUtils.sys.mjs");
await SearchService.init();
r.before = (await SearchService.getDefault()).id;
r.perplexityBuiltIn = !!SearchService.getEngineById("perplexity");
await SearchService._settings._ensurePendingWritesCompleted();
const path = PathUtils.join(PathUtils.profileDir, "search.json.mozlz4");
const s = await IOUtils.readJSON(path, {decompress: true});
s.metaData.defaultEngineId = "perplexity";
s.metaData.defaultEngineIdHash = SearchUtils.getVerificationHash("perplexity");
if (!s.engines.some(e => e.id == "perplexity")) s.engines.push({id: "perplexity", _name: "Perplexity", _isConfigEngine: true, _metaData: {}});
await IOUtils.writeJSON(path, s, {compress: true});
SearchService._settings._ensurePendingWritesCompleted("test");
r.written = (await IOUtils.readJSON(path, {decompress: true})).metaData.defaultEngineId;
"""
AFTER_RESTART = """
const { SearchService } = ChromeUtils.importESModule("moz-src:///toolkit/components/search/SearchService.sys.mjs");
await SearchService.init();
r.default = (await SearchService.getDefault()).id;
r.perplexity = !!SearchService.getEngineById("perplexity");
r.engines = (await SearchService.getVisibleEngines()).map(e => e.id);
"""


def png():
    raw = b"".join(b"\x00" + b"\x00\x80\x80" * 100 for _ in range(100))
    def chunk(k, d):
        return struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 100, 100, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


PNG = png()


class Page(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        ctype, body = "text/html; charset=utf-8", b"<!doctype html><title>x</title>x"
        if self.path == "/img":
            body = (b"<!doctype html><title>image</title><body style='margin:0'>"
                    b"<img src='/a.png' style='position:absolute;left:20px;top:20px;width:100px;height:100px'>")
        elif self.path == "/a.png":
            ctype, body = "image/png", PNG
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def step(f, body, *extra, timeout=90):
    r = f.chrome(STEP % (json.dumps(site), body % extra if extra else body), asynchronous=True, timeout=timeout)
    if isinstance(r, dict) and "error" in r:
        print("  step error:", r["error"][:600])
        return {**r.get("partial", {}), "error": r["error"]}
    return r


DEFAULT_ROW = r"""const cb = arguments[arguments.length - 1]; (async () => {
  const { ShellService } = ChromeUtils.importESModule("moz-src:///browser/components/shell/ShellService.sys.mjs");
  if (Services.appinfo.OS != "WINNT") return {};
  const tab = gBrowser.addTrustedTab("about:preferences", { inBackground: false });
  const until = async f => { for (let i = 0; i < 100 && !f(); i++) await new Promise(r => setTimeout(r, 100)); return f(); };
  const d = () => tab.linkedBrowser.contentDocument;
  const out = { row: !!await until(() => d()?.getElementById("isNotDefaultPane")?.checkVisibility()) };
  out.button = !!await until(() => d().getElementById("setDefaultButton")?.checkVisibility());
  out.opened = []; out.wrote = 0;
  const address = ShellService.defaultAppsAddress, user = ShellService.setAsDefaultUserChoice;
  ShellService.setAsDefaultUserChoice = async () => { out.wrote++; };
  // the address is noted, and Windows' page is not opened on this PC
  ShellService.defaultAppsAddress = async () => { out.opened.push(await address.call(ShellService)); return new Promise(() => {}); };
  d().getElementById("setDefaultButton").click();
  await until(() => out.opened.length);
  ShellService.defaultAppsAddress = address; ShellService.setAsDefaultUserChoice = user;
  out.box = !!d().getElementById("alwaysCheckDefault");
  gBrowser.removeTab(tab);
  // Windows' answer replaced: links open with an entry of this install, then of another one
  const real = ShellService.shellService, read = ShellService._readUserKey;
  const set = v => Object.defineProperty(ShellService, "shellService", { value: v, configurable: true, writable: true });
  const ask = async () => [ShellService.isDefaultBrowser(false, false), await ShellService.isDefaultBrowserAsync(false, false)];
  const own = Services.dirsvc.get("XREExeF", Ci.nsIFile).parent.parent.path;
  set({ queryCurrentDefaultHandlerFor: () => "SwiftletURL-0123456789ABCDEF", isDefaultBrowser: () => false, isDefaultBrowserAsync: async () => false });
  ShellService._readUserKey = () => `"${own}\\python\\pythonw.exe" -I "%1"`; out.known = await ask();
  ShellService._readUserKey = () => `"C:\\Other\\python\\pythonw.exe" -I "%1"`; out.other = await ask();
  ShellService._readUserKey = read; set(real); out.after = ShellService.shellService === real;
  return out;
})().then(cb, e => cb("ERR " + e + e.stack));"""

# ------------------------------------------------------------------ archives
jars = {a: JarReader(str(exe.parent / a)) for a in ("omni.ja", "browser/omni.ja")}
perms = jars["browser/omni.ja"]["defaults/permissions"].read().decode()
check("archives: default permissions give Mozilla's sites no tour or troubleshooting right; the add-on store keeps "
      "its install right", not re.search(r"\tuitour\t|\tremote-troubleshooting\t", perms)
      and "install\t1\thttps://addons.mozilla.org" in perms,
      [l for l in perms.splitlines() if "uitour" in l or "troubleshooting" in l][:4] or "")
found = []
for a, e, pat in NO_LINK:
    text = jars[a][e].read().decode("utf-8", "replace")
    found += [f"{e}: {m}" for m in sorted(set(re.findall(pat, text)))]
check(f"archives: none of {len(NO_LINK)} changed parts holds an address of Mozilla's help or developer site, "
      f"the crash report button or the troubleshooting channel", not found, found[:6] or "")
theme = json.loads(jars["omni.ja"]["chrome/toolkit/content/mozapps/extensions/default-theme/manifest.json"].read())
check("archives: the default theme names no author", "author" not in theme, theme.get("author", ""))
dl = jars["browser/omni.ja"]["chrome/browser/content/browser/preferences/config/downloads.mjs"].read().decode()
check("archives: Settings > Downloads does not show the OS's name of this browser (\"Firefox\") for its default",
      "isCurrentAppOSDefault()" in dl)

# ------------------------------------------------------------------- in use
srv = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("FFP_PORT_SERVER", "0"))), Page)
threading.Thread(target=srv.serve_forever, daemon=True).start()
site = f"http://127.0.0.1:{srv.server_address[1]}"
os.environ["MOZ_HEADLESS_WIDTH"], os.environ["MOZ_HEADLESS_HEIGHT"] = "1280", "900"
with tempfile.TemporaryDirectory(prefix="leftovers-", ignore_cleanup_errors=True) as t:
    profile = pathlib.Path(t).resolve() / "profile"
    profile.mkdir()
    prefs = {"browser.shell.checkDefaultBrowser": False, "remote.prefs.recommended": False,
             "termsofuse.bypassNotification": True, "browser.aboutwelcome.enabled": False,
             "network.proxy.type": 1, "network.proxy.no_proxies_on": "localhost, 127.0.0.1",
             # Marionette's recommended preferences switch translations off; Swiftlet keeps them on
             "browser.translations.enable": True}
    for p in ("http", "ssl"):
        prefs.update({f"network.proxy.{p}": "127.0.0.1", f"network.proxy.{p}_port": 9})
    f = fb.Firefox(exe, profile, prefs, True)
    try:
        f.start()
        f.wait_for_idle_startup()
        time.sleep(3)
        r = step(f, PREFS, json.dumps(BLANK))
        check("no \"Search Image with Google Lens\" (its switch is off)", r.get("lens") is False, r.get("lens"))
        check("Settings does not download a language list from the add-ons site (its switch is off)",
              r.get("langDownload") is False, r.get("langDownload"))
        check("Sync's help links (send tab, device missing) open the project page",
              r.get("support") == SUPPORT and r.get("sendtab") == [SUPPORT, SUPPORT], [r.get("support"), r.get("sendtab")])
        check(f"{len(BLANK)} promotion addresses of features that are off are empty", r.get("notBlank") == [],
              r.get("notBlank"))
        check("no remote-troubleshooting channel", "remote-troubleshooting" not in (r.get("channels") or []),
              r.get("channels"))
        pm = r.get("perms") or {}
        check("Mozilla's sites have no tour or troubleshooting permission; the add-on store can still install",
              pm and all(v == 0 for k, v in pm.items() if k != "install") and pm.get("install") is True, pm)
        check("address bar: no help quick action (Mozilla's help site); the others stay",
              r.get("quickHelp") is False and r.get("quickDownloads") is True, [r.get("quickHelp"), r.get("quickDownloads")])
        check("the default theme names no author", (r.get("theme") or {}).get("creator") in (None, ""), r.get("theme"))
        if "error" in r:
            check("prefs step", False, r["error"][:300])

        r = step(f, MENUS)
        im = r.get("imageMenu") or [None, {}]
        check("image menu opens on a PNG, without a Google Lens item; copy image stays",
              im[0] == "open" and (im[1] or {}).get("image") and not im[1].get("lens") and im[1].get("copy"), im)
        tr = r.get("translations") or {}
        check("translations menus: no \"About translations\"; Manage languages and Settings stay",
              tr == {"about": False, "selectAbout": False, "manage": True, "selectSettings": True}, tr)
        check("Reset dialog opens without \"Learn more\"", r.get("reset") == {"title": True, "learnMore": False},
              r.get("reset"))
        cb = r.get("crashBar") or {}
        check("sub-frame crash bar shows, without \"Learn more\", \"Submit report\" or a request to submit one",
              cb.get("shown") and cb.get("buttons") == 0 and cb.get("links") == 0
              and cb.get("text") == "Part of this page crashed.", cb)
        check("text field menu keeps \"Add Dictionaries\"", r.get("addDictionaries") is True, r.get("addDictionaries"))
        if "error" in r:
            check("menus step", False, r["error"][:300])

        r = step(f, PAGES)
        bl = r.get("blocked") or {}
        check("about:mozilla is blocked", len(bl) == 1 and all("blockedByPolicy" in v for v in bl.values()), bl)
        mz = r.get("moz") or {}
        check("moz:// leads to no Mozilla page and asks no Mozilla site",
              "error" not in r and not mz.get("asked") and "mozilla" not in mz.get("at", "") + mz.get("doc", "x"), mz)

        r = step(f, SETTINGS)
        check("Settings and its Languages pane open, ask no add-ons site and have no \"Download more dictionaries\"",
              "error" not in r and r.get("lang") == "paneLanguages" and r.get("spell") and r.get("asked") == []
              and r.get("dictLink") is False, {k: r.get(k) for k in ("first", "lang", "spell", "langSelect", "dictLink", "asked", "error")})

        r = step(f, ACCOUNT)
        pr = r.get("promos") or {}
        row = f.chrome(DEFAULT_ROW, asynchronous=True, timeout=40)
        # an installed copy that Windows lists opens its own page there, any other copy the general one
        listed = ""
        if os.name == "nt" and (exe.parent.parent / "windows-id.txt").is_file():
            import winreg
            name = "Swiftlet-" + (exe.parent.parent / "windows-id.txt").read_text(encoding="utf-8").strip()
            try:
                winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software\\Clients\\StartMenuInternet\\" + name))
                listed = "?registeredAppUser=" + name
            except OSError:
                pass
        check("Settings: one plain row \"not your default browser\" with a button that opens Windows' own page and sets "
              "nothing itself; no \"always check\" box; Swiftlet as Windows' default is recognised, another install is not",
              os.name != "nt" or row == {"row": True, "button": True, "opened": ["ms-settings:defaultapps" + listed], "wrote": 0, "box": False,
                                       "known": [True, True], "other": [False, False], "after": True}, row)
        check("signed-in account menu: no Monitor, Relay, VPN or phone promotion",
              r.get("viewShown") and pr and all(v != "visible" for v in pr.values()), {"view": r.get("viewShown"), **pr})
        check("account menu help (device missing, send tab help and promotion) opens the project page",
              r.get("help") == [SUPPORT] * 3, r.get("help"))
        if "error" in r:
            check("account step", False, r["error"][:300])

        errors = [e for e in f.chrome(ERRORS) if not any(k in e for k in HARNESS_ERRORS)]
        check("no error message in the console (besides those this walk causes in every build)", not errors, errors[:6] or "")
        r = step(f, SET_PERPLEXITY)
        print("  before restart:", r)
    finally:
        f.close()
    # restart with the same profile
    f = fb.Firefox(exe, profile, prefs, True)
    try:
        f.start()
        f.wait_for_idle_startup()
        time.sleep(2)
        r = step(f, AFTER_RESTART)
        check("a profile with Perplexity as its default starts with Google, and Perplexity is not built in",
              r.get("default") == "google" and r.get("perplexity") is False and "perplexity" not in (r.get("engines") or []),
              r)
        errors = [e for e in f.chrome(ERRORS) if not any(k in e for k in HARNESS_ERRORS)]
        check("no error message in the console after that start", not errors, errors[:6] or "")
    finally:
        f.close()
        srv.shutdown()
print("leftovers:", "FAILED" if bad else "ok")
sys.exit(1 if bad else 0)
