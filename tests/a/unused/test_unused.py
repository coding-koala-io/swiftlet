# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Functions Swiftlet keeps switched off are taken out for real (change "unused"), and what
Swiftlet keeps still works; in a new temporary profile, headless, with a dead proxy.

  python -B test_unused.py FIREFOX_EXE

Archives: no entry of patches/30-unused/leave-out-entries.txt is packed; the AI window module
is the small do-nothing stand-in; the actors of the AI window, the AI chatbot and link
previews are not registered.

In use: none of the removed modules (Mozilla's AI window, its address bar, the AI chatbot,
link previews, smart tab groups, the AI widget studio) is loaded, in the main process or any
content process, 10 s after start nor after the walk below; each step of the walk works:
every Settings pane (AI links to the AI control page and lists translations, speech recognition and PDF alt text, and
nothing removed), the Add-ons page and a small local add-on with an options page, a private
window, the Library (history, bookmarks, downloads), the sidebar (history, bookmarks) and
vertical tabs, a tab group made, edited and closed, Reader view, a local PDF, the find bar,
the translations panel (no download: the proxy is dead), the developer tools on a page, the
passwords page, about:bookmarks, about:import, about:ai-control, the AI control menu,
Customize toolbar, every entry of the main menu, the context menus of a page, a link, an image
and a tab; the AI window's about: pages are blocked; there is no error message in the console.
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


AIW = "moz-src:///browser/components/aiwindow/"
STAND_IN = AIW + "ui/modules/AIWindow.sys.mjs"
# Every module of the removed functions; only the AI window stand-in may be loaded.
REMOVED = [AIW, "chrome://browser/content/aiwindow/",
           "moz-src:///browser/components/genai/", "chrome://browser/content/genai/",
           "chrome://browser/content/multilineeditor/", "chrome://browser/content/urlbar/Smartbar",
           "moz-src:///browser/components/urlbar/UrlbarProviderAiChat.sys.mjs",
           "moz-src:///browser/components/urlbar/SmartbarMentionsPanelSearch.sys.mjs",
           "moz-src:///browser/components/widgets/", "chrome://browser/content/widgets/",
           "moz-src:///browser/components/tabbrowser/SmartTabGrouping.sys.mjs",
           "chrome://global/content/ml/ClusterAlgos.sys.mjs", "chrome://global/content/ml/ThomSample.mjs",
           "chrome://browser/content/firefoxview/chats", "resource:///modules/ChatsController.sys.mjs"]
BLOCKED = ["about:aichatcontent", "about:smartformfillreview", "about:smartpage", "about:smartwindowtasks"]
# Error messages that this walk causes in every build: there is no taskbar in a headless
# run, the test opens blocked pages on purpose, and the proxy is dead.
# Reader view's page refusing an inline script and the developer tools asking for their process
# helper before it is set up come from Mozilla's own code, in the build before this change too;
# so does the form helper's message when the walk closes a tab while its page is still navigating.
HARNESS_ERRORS = ["nsIWinTaskbar.getTaskbarProgress", "NS_ERROR_BLOCKED_BY_POLICY", "NS_ERROR_PROXY",
                  "NetworkError", "NS_ERROR_NET", "NS_ERROR_UNKNOWN_HOST", "NS_ERROR_CONNECTION_REFUSED",
                  "AboutReaderChild.sys.mjs:54: Content-Security-Policy", "No such JSProcessActor 'DevToolsProcess'",
                  "FormHandlerParent.sys.mjs:36: TypeError: can't access property \"getAllBrowsingContextsInSubtree\", navigatedBrowsingContext is null"]
# A missing file: what kept code gets when it still reaches for something left out.
MISSING = re.compile(r"NS_ERROR_FILE_NOT_FOUND|NS_ERROR_FILE_TARGET_DOES_NOT_EXIST|Failed to load|"
                     r"error loading|not found|Failed to fetch dynamically imported|"
                     r"aiwindow|genai|multilineeditor|Smartbar|SmartTabGrouping|widgets/", re.I)

MODULES = """
const done = arguments[arguments.length - 1];
const out = {parent: Cu.loadedESModules, content: {}};
const name = "unused:modules:" + Math.random();
const listen = m => { out.content[m.data.pid] = m.data.modules; };
Services.ppmm.addMessageListener(name, listen);
Services.ppmm.loadProcessScript("data:,sendAsyncMessage(" + JSON.stringify(name) +
  ", {pid: Services.appinfo.processID, modules: Cu.loadedESModules});", false);
setTimeout(() => { Services.ppmm.removeMessageListener(name, listen); done(out); }, 1500);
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
# The import window of every Firefox looks for the PC's other browsers and reports one that is only
# half there (GitHub's Windows has a Chrome that never ran). The walk sees a PC without others.
LOCAL_DATA = """
const f = Cc["@mozilla.org/file/local;1"].createInstance(Ci.nsIFile);
f.initWithPath(%s);
Services.dirsvc.get("LocalAppData", Ci.nsIFile);
Services.dirsvc.undefine("LocalAppData");
Services.dirsvc.set("LocalAppData", f);
"""
# One step of the walk: an async chrome script with a few helpers; it returns r.
STEP = """const done = arguments[arguments.length - 1];
const SITE = %s, ADDON = %s;
const sleep = t => new Promise(res => setTimeout(res, t));
const until = async (f, n = 100) => { for (let i = 0; i < n; i++) { try { const v = await f(); if (v) return v; } catch (e) {} await sleep(100); } return null; };
const sys = Services.scriptSecurityManager.getSystemPrincipal();
const open = async url => { const t = gBrowser.addTab(url, {triggeringPrincipal: sys}); gBrowser.selectedTab = t;
  await until(() => t.linkedBrowser.currentURI.spec != "about:blank" && !t.linkedBrowser.webProgress?.isLoadingDocument);
  return t; };
const shut = () => { for (const t of [...gBrowser.tabs].slice(1)) gBrowser.removeTab(t, {animate: false}); };
const popup = async (el, show, onShown) => { let seen = null;
  const shown = new Promise(res => el.addEventListener("popupshown", () => { seen = onShown?.(); res(); }, {once: true}));
  await show(); await Promise.race([shown, sleep(5000)]); const st = el.state; if (onShown) r.seen = seen;
  const hidden = new Promise(res => el.addEventListener("popuphidden", res, {once: true}));
  el.hidePopup(); await Promise.race([hidden, sleep(3000)]); return st; };
const r = {};
(async () => { %s })().then(() => done(r), e => done({error: String(e) + " " + e.stack, partial: r}));
"""

SETTINGS = """
const t = await open("about:preferences"); const w = t.linkedBrowser.contentWindow;
r.first = await until(() => w.document.readyState == "complete" && w.gLastCategory?.category);
r.panes = {};
for (const p of [...w.gCategoryInits.keys()]) {
  await w.gotoPref(p); await sleep(300);
  r.panes[p] = w.gLastCategory.category == p ? "shown" : "hidden " + w.gLastCategory.category;
}
await w.gotoPref("paneAi");
r.ai = await until(() => w.document.getElementById("aiControlTranslationsSelect") &&
  [...w.document.querySelectorAll("[id^=aiControl]")].map(e => e.id), 50);
// A choice can still be changed, and the link opens the one AI control page.
const pick = w.document.getElementById("aiControlTranslationsSelect");
const state = () => Services.prefs.getStringPref("browser.ai.control.translations", "none");
r.aiBefore = pick.value;
const change = async v => { pick.value = v;
  pick.dispatchEvent(new w.Event("input", {bubbles: true})); pick.dispatchEvent(new w.Event("change", {bubbles: true}));
  return until(() => state() == v && pick.value); };
const other = {available: "blocked", blocked: "available"}[r.aiBefore];
r.aiChanged = await change(other) == other; r.aiBack = await change(r.aiBefore) == r.aiBefore;
r.aiName = w.document.getElementById("category-ai-features").textContent.trim();
w.document.getElementById("aiAppsLink").click();
r.aiLink = await until(() => gBrowser.currentURI.spec == "about:ai-control" && gBrowser.currentURI.spec);
if (r.aiLink) gBrowser.removeTab(gBrowser.selectedTab);
shut();
"""
ADDONS = """
const {AddonManager} = ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
const dir = Cc["@mozilla.org/file/local;1"].createInstance(Ci.nsIFile); dir.initWithPath(ADDON);
const addon = await AddonManager.installTemporaryAddon(dir);
r.installed = addon.id;
const t = await open("about:addons");
r.page = !!(await until(() => t.linkedBrowser.contentDocument?.querySelector("categories-box")));
BrowserAddonUI.openAddonsMgr("addons://detail/" + encodeURIComponent(addon.id) + "/preferences");
r.options = await until(() => { const b = gBrowser.selectedBrowser.contentDocument?.querySelector("inline-options-browser browser");
  return b && b.currentURI?.spec.endsWith("/options.html") && b.contentTitle == "unused options" && b.currentURI.spec; });
await addon.uninstall(); shut();
"""
WINDOWS = """
OpenBrowserWindow({private: true});
// A private page asks the browser two questions and marks itself when it has the answers; closed
// before that, every Firefox logs an error. Behind the page on show a second one loads, for the next new tab.
const settled = b => b?.currentURI.spec == "about:privatebrowsing" && !b.webProgress.isLoadingDocument && new Promise(res => {
  const mm = b.messageManager, got = m => { mm.removeMessageListener("test:settled", got); res(m.data); };
  mm.addMessageListener("test:settled", got);
  mm.loadFrameScript("data:,sendAsyncMessage('test:settled', ['PrivateBrowsingRenderComplete', 'SearchBannerInitialized']" +
    ".every(a => content.document.documentElement.hasAttribute(a)))", false); });
r.private = await until(async () => { for (const w of Services.wm.getEnumerator("navigator:browser"))
  if (PrivateBrowsingUtils.isWindowPrivate(w) && w.gBrowser &&
      await settled(w.gBrowser.selectedBrowser) && await settled(w.gBrowser.preloadedBrowser)) return true;
  return false; });
for (const w of Services.wm.getEnumerator("navigator:browser")) if (PrivateBrowsingUtils.isWindowPrivate(w)) w.close();
r.library = {};
for (const view of ["History", "AllBookmarks", "Downloads"]) {
  PlacesCommandHook.showPlacesOrganizer(view);
  r.library[view] = await until(() => { for (const w of Services.wm.getEnumerator("Places:Organizer"))
    if (w.document.readyState == "complete" && w.PlacesOrganizer?._places?.selectedNode) return w.PlacesOrganizer._places.selectedNode.title || view; return null; });
  for (const w of Services.wm.getEnumerator("Places:Organizer")) w.close();
  await sleep(300);
}
"""
SIDEBAR = """
r.sidebar = {};
for (const id of ["viewHistorySidebar", "viewBookmarksSidebar"]) {
  await SidebarController.show(id);
  r.sidebar[id] = await until(() => SidebarController.isOpen && SidebarController.currentID == id &&
    SidebarController.browser.contentDocument?.readyState == "complete" && SidebarController.browser.contentDocument.documentURI);
}
SidebarController.hide();
const P = Services.prefs;
P.setBoolPref("sidebar.revamp", true); P.setBoolPref("sidebar.verticalTabs", true);
r.vertical = await until(() => document.getElementById("vertical-tabs")?.contains(gBrowser.tabContainer) &&
  gBrowser.tabContainer.getAttribute("orient") == "vertical");
P.setBoolPref("sidebar.verticalTabs", false);
r.horizontal = await until(() => !document.getElementById("vertical-tabs")?.contains(gBrowser.tabContainer));
const tab = await open(SITE + "/link");
const g = gBrowser.addTabGroup([tab], {label: "unused test"});
r.groupMade = gBrowser.tabGroups.includes(g);
const menu = gBrowser.tabGroupMenu;
const shown = new Promise(res => menu.panel.addEventListener("popupshown", res, {once: true}));
menu.openEditModal(g); await Promise.race([shown, sleep(5000)]);
r.groupMenu = menu.panel.state; menu.close(); await until(() => menu.panel.state == "closed");
await gBrowser.removeTabGroup(g);
r.groupClosed = !!(await until(() => !gBrowser.tabGroups.includes(g) && !g.isConnected));
shut();
"""
PAGES = """
let t = await open("about:reader?url=" + encodeURIComponent(SITE + "/article"));
r.reader = await until(() => t.linkedBrowser.documentURI?.spec.startsWith("about:reader") && t.linkedBrowser.contentTitle == "An article" && t.linkedBrowser.contentTitle);
t = await open(SITE + "/doc.pdf");
r.pdf = await until(() => t.linkedBrowser.contentPrincipal?.origin == "resource://pdf.js" && t.linkedBrowser.contentTitle);
// translations with two local language pairs instead of the remote list, so nothing is
// downloaded (Mozilla's own translations tests do the same)
const {TranslationsParent} = ChromeUtils.importESModule("resource://gre/actors/TranslationsParent.sys.mjs");
const {RemoteSettings} = ChromeUtils.importESModule("resource://services-settings/remote-settings.sys.mjs");
const local = async (name, records) => { const c = RemoteSettings(name); await c.db.clear(); await c.db.importChanges({}, Date.now(), records);
  c.sync = async () => ({ok: true}); c.attachments.isDownloaded = async () => false; return c; };
const v = TranslationsParent.LANGUAGE_MODEL_MAJOR_VERSION_MAX + ".0", recs = [];
for (const [s, d] of [["fr", "en"], ["en", "fr"]]) for (const fileType of ["model", "lex", "vocab"])
  recs.push({id: crypto.randomUUID(), name: fileType + s + d, sourceLanguage: s, targetLanguage: d, fileType, version: v, last_modified: Date.now(),
    attachment: {hash: "0", size: "123", filename: fileType + s + d, location: "x/" + fileType + s + d, mimetype: "application/octet-stream"}});
const models = await local("unused-test-models", recs);
const wasm = await local("unused-test-wasm", [{id: crypto.randomUUID(), name: "bergamot-translator",
  version: TranslationsParent.BERGAMOT_MAJOR_VERSION + ".0", last_modified: Date.now(), attachment: {size: 123}}]);
TranslationsParent.clearCache(); TranslationsPanelShared.clearLanguageListsCache();
TranslationsParent.applyTestingMocks({translationModelsRemoteClient: models, translationsWasmRemoteClient: wasm});
t = await open(SITE + "/fr");
const fb_ = await gBrowser.getFindBar(); fb_.onFindCommand();
r.findbar = await until(() => !fb_.hidden && !!fb_._findField);
fb_.close();
FullPageTranslationsPanel.open(new CustomEvent("TranslationsParent:OfferTranslation"));
r.translations = await until(() => document.getElementById("full-page-translations-panel")?.state == "open" &&
  document.getElementById("full-page-translations-panel-from")?.value);
document.getElementById("full-page-translations-panel")?.hidePopup();
TranslationsParent.removeTestingMocks(); TranslationsParent.clearCache(); await models.db.clear(); await wasm.db.clear();
const {require} = ChromeUtils.importESModule("resource://devtools/shared/loader/Loader.sys.mjs");
const {gDevTools} = require("devtools/client/framework/devtools");
const toolbox = await gDevTools.showToolboxForTab(gBrowser.selectedTab, {toolId: "webconsole"});
r.devtools = await until(() => toolbox.currentToolId == "webconsole" && toolbox.getCurrentPanel() && "webconsole");
await toolbox.destroy();
r.pages = {};
for (const url of ["about:logins", "about:bookmarks", "about:import", "about:ai-control", "about:firefoxview"]) {
  t = await open(url);
  r.pages[url] = await until(() => t.linkedBrowser.documentURI?.spec.startsWith(url) && !t.linkedBrowser.webProgress.isLoadingDocument && t.linkedBrowser.documentURI.spec);
}
r.blocked = {};
for (const url of %s) {
  t = await open(url);
  r.blocked[url] = await until(() => { const d = t.linkedBrowser.documentURI?.spec || "";
    return (d.startsWith("about:neterror") || (d == "about:blank" && !t.linkedBrowser.webProgress.isLoadingDocument)) && d; });
}
shut();
"""
MENUS = """
const {AIControlUI, VIEW_ID, WIDGET_ID} = ChromeUtils.importESModule("moz-src:///browser/components/aicontrol/ui/AIControlUI.sys.mjs");
const CUI = CustomizableUI;
const placed = !!CUI.getPlacementOfWidget(WIDGET_ID);
if (!placed) CUI.addWidgetToArea(WIDGET_ID, CUI.AREA_NAVBAR);
const view = new Promise(res => { const f = e => { if (e.target.id == VIEW_ID) { removeEventListener("ViewShown", f, true); res(true); } };
  addEventListener("ViewShown", f, true); });
AIControlUI.showPanel(null, document.getElementById(WIDGET_ID));
r.aiMenu = await Promise.race([view, sleep(5000)]);
document.getElementById(VIEW_ID)?.closest("panel")?.hidePopup();
if (!placed) CUI.removeWidgetFromArea(WIDGET_ID);
await sleep(300);
gCustomizeMode.enter();
r.customize = await until(() => document.documentElement.hasAttribute("customizing"));
gCustomizeMode.exit();
r.customizeDone = await until(() => !document.documentElement.hasAttribute("customizing"));
// every entry of the main menu (not Quit, Save page and Print, which wait for a person)
const SKIP = /quit|save-page|save-file|print|zoom|edit-controls|cut|copy|paste|fxa|sign-in|profiles|banner|more-tools-button/i;
await new Promise(res => { PanelUI.panel.addEventListener("popupshown", res, {once: true}); PanelUI.show(); });
const main = PanelMultiView.getViewNode(document, "appMenu-mainView");
const ids = [...main.querySelectorAll("toolbarbutton[id]")].filter(b => b.checkVisibility() && !b.disabled && !SKIP.test(b.id)).map(b => b.id);
PanelUI.hide(); await until(() => PanelUI.panel.state == "closed");
r.mainMenu = {};
const wins = () => [...Services.wm.getEnumerator(null)].length;
for (const id of ids) {
  const tabs = gBrowser.tabs.length, w0 = wins(), url0 = gBrowser.selectedBrowser.currentURI.spec, full0 = window.fullScreen;
  await new Promise(res => { PanelUI.panel.addEventListener("popupshown", res, {once: true}); PanelUI.show(); });
  let sub = null;
  const onView = e => { if (e.target.id != "appMenu-mainView") sub = e.target.id; };
  addEventListener("ViewShown", onView, true);
  PanelMultiView.getViewNode(document, id).doCommand();
  const what = await until(() => (sub && "view " + sub) || (gBrowser.tabs.length > tabs && "tab " + gBrowser.selectedBrowser.currentURI.spec)
    || (wins() > w0 && "window") || (gBrowser.getCachedFindBar()?.hidden === false && "find bar")
    || (window.fullScreen != full0 && "full screen") || (gBrowser.selectedBrowser.currentURI.spec != url0 && "page " + gBrowser.selectedBrowser.currentURI.spec)
    || (gBrowser.selectedBrowser.tabDialogBox?.getTabDialogManager()?._dialogs?.length && "dialog"), 50);
  removeEventListener("ViewShown", onView, true);
  r.mainMenu[id] = what || "nothing";
  if (PanelUI.panel.state != "closed") { PanelUI.hide(); await until(() => PanelUI.panel.state == "closed"); }
  for (const w of [...Services.wm.getEnumerator(null)]) if (w != window && w.location.href != "about:blank" && !w.closed) w.close();
  gBrowser.getCachedFindBar()?.close();
  if (window.fullScreen != full0) { window.fullScreen = full0; await sleep(500); }
  shut(); await sleep(300);
}
// context menus of a page, a link, an image (real clicks into the page) and of a tab
const t = await open(SITE + "/link"); await sleep(500);
const ctx = document.getElementById("contentAreaContextMenu");
const at = (x, y) => { const b = gBrowser.selectedBrowser.getBoundingClientRect(); return [b.left + x, b.top + y]; };
const click = (x, y) => { const [a, b] = at(x, y); synthesizeMouseEvent("mousedown", a, b, {button: 0, clickCount: 1}); synthesizeMouseEvent("mouseup", a, b, {button: 0, clickCount: 1}); };
click(600, 500); await sleep(300);
r.context = {};
for (const [name, x, y] of [["page", 600, 500], ["link", 60, 35], ["image", 70, 150]]) {
  r.context[name] = await popup(ctx, () => { const [a, b] = at(x, y); synthesizeMouseEvent("contextmenu", a, b, {button: 2, clickCount: 1}); },
    () => gContextMenu ? (gContextMenu.onLink ? "link" : gContextMenu.onImage ? "image" : "page") : null);
  r.context[name + "Kind"] = r.seen;
}
const tc = document.getElementById("tabContextMenu");
r.context.tab = await popup(tc, () => { const b = gBrowser.selectedTab.getBoundingClientRect();
  synthesizeMouseEvent("contextmenu", b.left + b.width / 2, b.top + b.height / 2, {button: 2, clickCount: 1}); });
shut();
"""


class Page(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        ctype, body = "text/html; charset=utf-8", b"<!doctype html><title>x</title>x"
        if self.path == "/link":
            body = (b"<!doctype html><title>links</title><body style='margin:0;height:900px'>"
                    b"<a id=l href='/article' style='position:absolute;left:20px;top:20px;width:200px;height:30px;display:block'>a link</a>"
                    b"<img src='/img.svg' style='position:absolute;left:20px;top:100px;width:100px;height:100px'>")
        elif self.path == "/img.svg":
            ctype, body = "image/svg+xml", (b"<svg xmlns='http://www.w3.org/2000/svg' width='100' height='100'>"
                                            b"<rect width='100' height='100' fill='teal'/></svg>")
        elif self.path == "/article":
            para = ("<p>" + "The small browser keeps the parts people use and leaves out the rest. " * 6 + "</p>") * 12
            body = f"<!doctype html><html lang=en><title>An article</title><body><article><h1>An article</h1>{para}</article>".encode()
        elif self.path == "/fr":
            para = ("<p>" + "Le petit navigateur garde les parties que les gens utilisent et laisse le reste. " * 6 + "</p>") * 6
            body = f"<!doctype html><html lang=fr><title>Une page</title><body>{para}".encode()
        elif self.path == "/doc.pdf":
            ctype, body = "application/pdf", PDF
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def make_pdf():
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>", None,
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    text = b"BT /F1 18 Tf 30 100 Td (Swiftlet PDF) Tj ET"
    objs[3] = b"<< /Length %d >>\nstream\n%s\nendstream" % (len(text), text)
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, o)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


PDF = make_pdf()


def loaded(snapshot):
    mods = set(snapshot["parent"])
    for m in snapshot["content"].values():
        mods |= set(m)
    return mods


def removed_in(mods):
    return sorted(m for m in mods if m != STAND_IN and any(m.startswith(p) for p in REMOVED))


def step(f, body, *extra, timeout=120):
    r = f.chrome(STEP % (json.dumps(site), json.dumps(str(addon_dir)), body % extra if extra else body),
                 asynchronous=True, timeout=timeout)
    if isinstance(r, dict) and "error" in r:
        print("  step error:", r["error"][:600])
        return {**r.get("partial", {}), "error": r["error"]}
    return r


# ------------------------------------------------------------------ archives
lines = []
for line in next((ROOT / "patches").glob("*-unused/leave-out-entries.txt")).read_text(encoding="utf-8").splitlines():
    m = re.match(r"^(omni\.ja|browser/omni\.ja)\s{2,}(\S+)\s{2,}\S", line)
    if m:
        lines.append(m.groups())
jars = {a: JarReader(str(exe.parent / a)) for a in ("omni.ja", "browser/omni.ja")}
left = [f"{a} {p}" for a, p in lines
        if any(n == p or (p.endswith("/") and n.startswith(p)) for n in jars[a].entries)]
check(f"archives: none of the {len(lines)} left-out entries or folders is packed", bool(lines) and not left,
      left[:5] or "")
stand = jars["omni.ja"][STAND_IN.replace("moz-src:///", "moz-src/")].read().decode()
check("archives: the AI window module is the do-nothing stand-in", "Swiftlet (unused)" in stand and len(stand) < 6000,
      len(stand))
reg = jars["omni.ja"]["moz-src/browser/components/DesktopActorRegistry.sys.mjs"].read().decode()
actors = [a for a in ("aiwindow/ui/actors/", "genai/GenAIChild", "genai/LinkPreviewChild", "genai/PageAssistChild")
          if a in reg]
check("archives: no actor of the AI window, the AI chatbot or link previews is registered", not actors and
      "AboutReaderChild" in reg, actors or "")

# ------------------------------------------------------------------- in use
srv = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("FFP_PORT_SERVER", "0"))), Page)
threading.Thread(target=srv.serve_forever, daemon=True).start()
site = f"http://127.0.0.1:{srv.server_address[1]}"
os.environ["MOZ_HEADLESS_WIDTH"], os.environ["MOZ_HEADLESS_HEIGHT"] = "1280", "900"
with tempfile.TemporaryDirectory(prefix="unused-", ignore_cleanup_errors=True) as t:
    t = pathlib.Path(t).resolve()
    addon_dir = t / "addon"
    addon_dir.mkdir()
    (addon_dir / "manifest.json").write_text(json.dumps({
        "manifest_version": 2, "name": "unused test", "version": "1.0",
        "browser_specific_settings": {"gecko": {"id": "unused-test@swiftlet.test"}},
        "options_ui": {"page": "options.html"}}), encoding="utf-8")
    (addon_dir / "options.html").write_text("<!doctype html><title>unused options</title><p>options",
                                            encoding="utf-8")
    profile = t / "profile"
    profile.mkdir()
    local = t / "local"
    (local / "Packages").mkdir(parents=True)
    prefs = {"browser.shell.checkDefaultBrowser": False, "remote.prefs.recommended": False,
             "termsofuse.bypassNotification": True, "browser.aboutwelcome.enabled": False,
             "network.proxy.type": 1, "network.proxy.no_proxies_on": "localhost, 127.0.0.1",
             "devtools.toolbox.host": "window",
             # Marionette's recommended preferences switch translations off; Swiftlet keeps them on
             "browser.translations.enable": True,
             # the process script that lists the modules of the content processes is a data:
             # address; privileged processes refuse those without these two (test profile only)
             "security.allow_parent_unrestricted_js_loads": True, "security.allow_unsafe_parent_loads": True}
    for p in ("http", "ssl"):
        prefs.update({f"network.proxy.{p}": "127.0.0.1", f"network.proxy.{p}_port": 9})
    f = fb.Firefox(exe, profile, prefs, True)
    try:
        f.start()
        f.wait_for_idle_startup()
        if os.name == "nt":
            f.chrome(LOCAL_DATA % json.dumps(str(local)))
        time.sleep(10)
        s = f.chrome(MODULES, asynchronous=True, timeout=10)
        found = removed_in(loaded(s))
        check(f"10 s after start: no module of the removed functions (main and {len(s['content'])} content "
              f"processes; {len(s['parent'])} modules in the main process)", not found and len(s["content"]) >= 2,
              [u.rsplit("/", 1)[1] for u in found] or "")

        r = step(f, SETTINGS)
        shown = [p for p, v in r.get("panes", {}).items() if v == "shown"]
        need = ["paneHome", "paneSearch", "panePrivacy", "paneSync", "paneAi", "paneTabsBrowsing"]
        check(f"Settings: it opens on {r.get('first')} and every pane opens ({len(shown)} shown, the others hidden "
              f"by their own switch)", "error" not in r and r.get("first")
              and all(p in shown for p in need) and len(shown) >= 8, r.get("panes") or r)
        ai = r.get("ai") or []
        check("Settings, AI: translations, speech recognition and PDF alt text, nothing removed",
              {"aiControlTranslationsSelect", "aiControlSpeechRecognitionSelect", "aiControlPdfjsAltTextSelect"} <= set(ai)
              and not [i for i in ai if re.search("SmartWindow|Chatbot|LinkPreview|SmartTabGroups|GeneratedWidgets", i)], ai)
        check("Settings, AI: named AI, a choice can be changed, the link opens the AI control page",
              (r.get("aiName"), r.get("aiChanged"), r.get("aiBack"), r.get("aiLink")) == ("AI", True, True, "about:ai-control"),
              [r.get(k) for k in ("aiName", "aiBefore", "aiChanged", "aiBack", "aiLink", "error")])

        r = step(f, ADDONS)
        check("Add-ons: the page opens, a local add-on installs and its options page opens",
              r.get("installed") and r.get("page") and r.get("options"), r)
        r = step(f, WINDOWS)
        check("private window opens with its private-browsing page", r.get("private"), r.get("private"))
        lib = r.get("library") or {}
        check("Library: history, bookmarks and downloads", len(lib) == 3 and all(lib.values()), lib)
        r = step(f, SIDEBAR)
        sb = r.get("sidebar") or {}
        check("sidebar: history and bookmarks", len(sb) == 2 and all(sb.values()), sb)
        check("vertical tabs on and off", r.get("vertical") and r.get("horizontal"), r)
        check("tab group: made, its menu opens, closed", r.get("groupMade") and r.get("groupMenu") == "open"
              and r.get("groupClosed"), {k: r.get(k) for k in ("groupMade", "groupMenu", "groupClosed", "error")})
        r = step(f, PAGES, json.dumps(BLOCKED), timeout=180)
        check("Reader view shows the article", r.get("reader") == "An article", r.get("reader"))
        check("a local PDF opens in the PDF viewer", bool(r.get("pdf")), r.get("pdf"))
        check("find bar opens", bool(r.get("findbar")), r.get("findbar"))
        check("translations panel opens on a French page (nothing downloaded)", r.get("translations") == "fr",
              r.get("translations"))
        check("developer tools open on a page", r.get("devtools") == "webconsole", r.get("devtools"))
        pages = r.get("pages") or {}
        check("pages open: passwords, about:bookmarks, about:import, about:ai-control, Firefox View",
              len(pages) == 5 and all(pages.values()), pages)
        bl = r.get("blocked") or {}
        check("the AI window's about: pages do not open (blocked; about:smartpage is not even available)", len(bl) == len(BLOCKED) and all(bl.values())
              and all("blockedByPolicy" in bl[u] for u in BLOCKED if u != "about:smartpage")
              and bl.get("about:smartpage") == "about:blank", bl)
        if "error" in r:
            check("pages step", False, r["error"][:300])
        r = step(f, MENUS, timeout=300)
        check("AI control menu opens", r.get("aiMenu") is True, r.get("aiMenu"))
        check("Customize toolbar opens and closes", r.get("customize") and r.get("customizeDone"))
        mm = r.get("mainMenu") or {}
        check(f"main menu: each of its {len(mm)} entries opens something", len(mm) >= 8 and all(v != "nothing" for v in mm.values()),
              {k: v for k, v in mm.items() if v == "nothing"} or mm)
        cx = r.get("context") or {}
        check("context menus of a page, a link, an image and a tab open", all(cx.get(k) == "open" for k in ("page", "link", "image", "tab"))
              and (cx.get("pageKind"), cx.get("linkKind"), cx.get("imageKind")) == ("page", "link", "image"), cx)
        if "error" in r:
            check("menus step", False, r["error"][:300])

        time.sleep(2)
        s = f.chrome(MODULES, asynchronous=True, timeout=10)
        found = removed_in(loaded(s))
        check(f"after all of that: no module of the removed functions (main and {len(s['content'])} content processes)",
              not found, [u.rsplit("/", 1)[1] for u in found] or "")
        errors = [e for e in f.chrome(ERRORS) if not any(k in e for k in HARNESS_ERRORS)]
        missing = [e for e in errors if MISSING.search(e)]
        check("no console error names a missing file or a removed part", not missing, missing[:5] or "")
        check("no error message in the console (besides those this walk causes in every build)",
              not errors, errors[:6] or "")
    finally:
        f.close()
        srv.shutdown()
print("unused:", "FAILED" if bad else "ok")
sys.exit(1 if bad else 0)
