# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Site check and AI view as two tabs of the developer tools (change "devtools"), headless, light and dark.

  python -B test_devtools.py FIREFOX_EXE

On local pages only (every http address goes to a local server through the proxy setting, every
https address to a closed port). Checks:
  nothing of the two tools is loaded at start, nor when F12 opens with the Console; both tabs come
  right after Network, are shown at a normal window width and have their own 16 px pictures; the
  same two words and one way of opening them from the right-click menu (right after Inspect),
  More tools, the menu bar's Browser Tools and the AI control menu (with the tabs' pictures), each
  in the page's own tab; Site check groups the findings by topic in the order people look for them
  (Search engines (SEO), AI answers (GEO, AEO), Speed, Accessibility, Security, Built with), problems
  first, a count per topic; when the page changes it says so and Check again checks the new page;
  AI view shows the page's text and its size, is made again when the page changes, and asks the
  site without scripts only on a click; a page that is not a web page gets a plain sentence; the old
  ways are gone (about:sitecheck, the kept AI views), about:aiview?tab=N stays; the tools take the
  developer tools' colours in light and dark (the background of Network), with readable level words; no error of their own.
"""
import json
import os
import pathlib
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "lib" / "harness"))
import ffbench_browser as fb  # noqa: E402

PAGES = {
    "/alpha": "<!doctype html><html lang=en><meta charset=utf-8><title>Alpha page</title>"
              "<h1>Alpha</h1><p>Alpha page words for the reader.</p><img src=/pic.png><a href=/beta>Beta</a>",
    "/beta": "<!doctype html><html lang=en><meta charset=utf-8><title>Beta page</title>"
             "<h1>Beta</h1><p>Beta page words for the reader.</p>",
}
seen = []


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        # Asked as a proxy: the path is the whole address.
        path = "/" + self.path.split("://", 1)[-1].split("/", 1)[-1].split("?")[0]
        seen.append(self.path.split("://", 1)[-1].split("/", 1)[0] if "://" in self.path else "?")
        body = PAGES.get(path)
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8" if body else "text/plain")
        data = (body or "").encode()
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("FFP_PORT_SERVER", "0"))), Page)
threading.Thread(target=srv.serve_forever, daemon=True).start()
SITE = "http://devtools.test"
bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if not ok and detail not in ('', [], None) else ''}")


STEPS = r"""
const done = arguments[arguments.length - 1];
(async () => {
const sleep = t => new Promise(r => setTimeout(r, t));
const until = async (f, ms = 20000) => { for (let i = 0; i < ms / 100; i++) { try { const v = await f(); if (v) return v; } catch (e) {} await sleep(100); } return null; };
const SP = { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() };
const out = { errors: [] };
const ours = /aicontrol\/devtools|aboutSiteCheck|aiView|textView|definitions\.js|Panels\.sys/;
Services.console.registerListener({ observe(m) { if (m instanceof Ci.nsIScriptError && !(m.flags & 1) && ours.test(m.sourceName + " " + m.errorMessage)) out.errors.push(m.errorMessage.slice(0, 300)); } });
const PANELS = "moz-src:///browser/components/aicontrol/devtools/Panels.sys.mjs";
const CHECK = "moz-src:///browser/components/aicontrol/sitecheck/SiteCheck.sys.mjs";
const VIEW = "moz-src:///browser/components/aicontrol/tools/pageview.sys.mjs";
const loaded = () => [PANELS, CHECK, VIEW].filter(m => Cu.isESModuleLoaded(m)).map(m => m.split("/").pop());
out.atStart = loaded();
const go = async url => { gBrowser.selectedBrowser.fixupAndLoadURIString(url, SP);
  await until(() => gBrowser.currentURI.spec == url && !gBrowser.selectedBrowser.webProgress.isLoadingDocument); await sleep(400); };
const { DevToolsShim } = ChromeUtils.importESModule("chrome://devtools-startup/content/DevToolsShim.sys.mjs");
const tools = () => { DevToolsShim.initDevTools("SystemMenu"); const { require } = ChromeUtils.importESModule("resource://devtools/shared/loader/Loader.sys.mjs"); return require("devtools/client/framework/devtools").gDevTools; };
const toolbox = () => tools().getToolboxForTab(gBrowser.selectedTab);
const panelDoc = async id => { const tb = await until(() => toolbox()?.currentToolId == id && toolbox().getPanel(id) && toolbox()); return tb?.getPanel(id).panelWin.document; };
const css = (e, p) => e.ownerDocument.defaultView.getComputedStyle(e)[p];
const c = document.createElementNS("http://www.w3.org/1999/xhtml", "canvas").getContext("2d", { willReadFrequently: true });
const rgb = v => { c.clearRect(0, 0, 1, 1); c.fillStyle = v; c.fillRect(0, 0, 1, 1); return [...c.getImageData(0, 0, 1, 1).data]; };
const lum = v => [0.2126, 0.7152, 0.0722].reduce((n, k, i) => { const x = v[i] / 255; return n + k * (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4); }, 0);
const ratio = (a, b) => { const [hi, lo] = [lum(rgb(a)), lum(rgb(b))].sort((x, y) => y - x); return Math.round((hi + 0.05) / (lo + 0.05) * 100) / 100; };
const tab = gBrowser.selectedTab;

// 1. F12 with the Console: both tabs right after Network, shown, own pictures; nothing of them loaded
await go(SITE + "/alpha");
let tb = await tools().showToolboxForTab(tab, { toolId: "webconsole" });
await sleep(1500);
out.tabOrder = [...tb.doc.querySelectorAll(".devtools-tab")].map(t => t.id.replace("toolbox-tab-", ""));
const bar = tb.doc.querySelector(".toolbox-tabs").getBoundingClientRect();
out.tabs = ["sitecheck", "aiview"].map(id => { const t = tb.doc.getElementById("toolbox-tab-" + id); const r = t?.getBoundingClientRect(); const img = t?.querySelector("img");
  return { id, label: t?.textContent.trim(), shown: !!r && r.width > 0 && r.right <= bar.right + 1, icon: img?.getAttribute("src"), size: img ? [img.naturalWidth, img.naturalHeight, img.width] : null, fill: img && css(img, "fill") }; });
out.windowWidth = window.innerWidth;
out.afterConsole = loaded();
await tools().closeToolboxForTab(tab);

// 2. right-click on the page: Site check and AI view right after Inspect; Site check opens its tab here
const cm = document.getElementById("contentAreaContextMenu");
const rightClick = async () => { const shown = new Promise(r => cm.addEventListener("popupshown", r, { once: true }));
  const b = gBrowser.selectedBrowser.getBoundingClientRect();
  for (const t of ["mousedown", "contextmenu", "mouseup"]) window.synthesizeMouseEvent(t, b.left + 200, b.top + 200, { button: 2, clickCount: 1, inputSource: 1 }, { isDOMEventSynthesized: false });
  await Promise.race([shown, sleep(5000)]); await sleep(300); };
await rightClick();
const visible = [...cm.children].filter(e => !e.hidden && e.localName != "menuseparator").map(e => e.id);
const at = visible.indexOf("context-inspect");
out.context = { open: cm.state, after: visible.slice(at, at + 3), labels: ["context-sitecheck", "context-aiview"].map(id => document.getElementById(id)?.label) };
const tabsBefore = gBrowser.tabs.length;
cm.activateItem(document.getElementById("context-sitecheck"));
let doc = await panelDoc("sitecheck");
out.sameTab = gBrowser.tabs.length == tabsBefore && gBrowser.selectedTab == tab;
await until(() => /\d+ (broken|to improve|good to know|fine)/.test(doc.getElementById("state").textContent), 40000);
out.report = { state: doc.getElementById("state").textContent,
  topics: [...doc.querySelectorAll(".topic > summary")].map(s => [s.querySelector(".title").textContent, s.querySelector(".count").textContent, s.parentNode.open]),
  levels: [...doc.querySelectorAll(".topic")].map(b => [...b.querySelectorAll(".finding")].map(f => f.dataset.level)),
  title: doc.title };

// 3. the page changes: Site check says so, Check again checks the new page
await go(SITE + "/beta");
await until(() => !doc.getElementById("changed").hidden, 5000);
out.changed = !doc.getElementById("changed").hidden && doc.getElementById("changed").textContent.replace(/\s+/g, " ").trim();
out.stillOld = doc.getElementById("state").textContent.includes("/alpha");
doc.getElementById("changedAgain").click();
await until(() => doc.getElementById("state").textContent.includes("/beta ·") && /\d+ (broken|to improve|good to know|fine)/.test(doc.getElementById("state").textContent), 40000);
out.again = { state: doc.getElementById("state").textContent, bar: doc.getElementById("changed").hidden };

// 4. AI view from its tab: the page's text and size, made again when the page changes, the site asked only on a click
tb = toolbox();
await tb.selectTool("aiview");
let ai = await panelDoc("aiview");
await until(() => /Beta page words/.test(ai.getElementById("view").textContent));
out.ai = { text: ai.getElementById("view").textContent.slice(0, 300), facts: ai.getElementById("facts").textContent, title: ai.title };
await go(SITE + "/alpha");
await until(() => /Alpha page words/.test(ai.getElementById("view").textContent));
out.aiAfter = ai.getElementById("view").textContent.slice(0, 200);
return JSON.stringify(out);
})().then(done, e => done(JSON.stringify({ error: e + " " + e.stack })));
"""

STEPS2 = r"""
const done = arguments[arguments.length - 1];
(async () => {
const sleep = t => new Promise(r => setTimeout(r, t));
const until = async (f, ms = 20000) => { for (let i = 0; i < ms / 100; i++) { try { const v = await f(); if (v) return v; } catch (e) {} await sleep(100); } return null; };
const SP = { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() };
const out = {};
const go = async url => { gBrowser.selectedBrowser.fixupAndLoadURIString(url, SP);
  await until(() => gBrowser.currentURI.spec == url && !gBrowser.selectedBrowser.webProgress.isLoadingDocument); await sleep(400); };
const { require } = ChromeUtils.importESModule("resource://devtools/shared/loader/Loader.sys.mjs");
const gDT = require("devtools/client/framework/devtools").gDevTools;
const toolbox = () => gDT.getToolboxForTab(gBrowser.selectedTab);
const panelDoc = async id => { const tb = await until(() => toolbox()?.currentToolId == id && toolbox().getPanel(id) && toolbox()); return tb?.getPanel(id).panelWin.document; };
const css = (e, p) => e.ownerDocument.defaultView.getComputedStyle(e)[p];
const c = document.createElementNS("http://www.w3.org/1999/xhtml", "canvas").getContext("2d", { willReadFrequently: true });
const rgb = v => { c.clearRect(0, 0, 1, 1); c.fillStyle = v; c.fillRect(0, 0, 1, 1); return [...c.getImageData(0, 0, 1, 1).data]; };
const lum = v => [0.2126, 0.7152, 0.0722].reduce((n, k, i) => { const x = v[i] / 255; return n + k * (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4); }, 0);
const ratio = (a, b) => { const [hi, lo] = [lum(rgb(a)), lum(rgb(b))].sort((x, y) => y - x); return Math.round((hi + 0.05) / (lo + 0.05) * 100) / 100; };
const tab = gBrowser.selectedTab;

// AI search sites: asked now, on the click
let ai = await panelDoc("aiview");
ai.getElementById("search").click();
await until(() => /They get|did not answer/.test(ai.getElementById("facts").textContent));
out.search = ai.getElementById("facts").textContent;

// colours: the developer tools' own, readable level words (Site check of /alpha has broken or to-improve findings)
const tb = toolbox();
await tb.selectTool("netmonitor"); await sleep(1500);
const consoleBg = css(tb.doc.getElementById("toolbox-panel-iframe-netmonitor").contentDocument.body, "backgroundColor");
await tb.selectTool("sitecheck");
let doc = await panelDoc("sitecheck");
if (!doc.getElementById("changed").hidden) { doc.getElementById("changedAgain").click(); }
await until(() => doc.getElementById("state").textContent.includes("/alpha ·") && doc.querySelector(".finding"), 40000);
const bg = css(doc.body, "backgroundColor");
out.colours = { bg, consoleBg, dark: lum(rgb(bg)) < 0.2, theme: doc.documentElement.className,
  levels: [...new Set([...doc.querySelectorAll(".finding .level")].map(e => e.closest(".finding").dataset.level + " " + ratio(css(e, "color"), bg)))],
  text: ratio(css(doc.querySelector(".finding .name"), "color"), bg), count: ratio(css(doc.querySelector(".topic .count"), "color"), css(doc.querySelector(".topic > summary"), "backgroundColor")),
  corners: [...doc.querySelectorAll("*")].filter(e => parseFloat(css(e, "borderTopLeftRadius")) > 4).map(e => e.localName + "." + e.className).slice(0, 5),
  shadows: [...doc.querySelectorAll("*")].filter(e => css(e, "boxShadow") != "none").map(e => e.localName + "." + e.className).slice(0, 5) };

// a page that is not a web page: a plain sentence in both
await go("about:robots");
await until(() => !doc.getElementById("changed").hidden, 5000);
doc.getElementById("changedAgain").click();
await until(() => /works on web pages/.test(doc.getElementById("empty").textContent));
out.notWebCheck = doc.getElementById("empty").textContent;
await tb.selectTool("aiview");
ai = await panelDoc("aiview");
await until(() => /works on web pages/.test(ai.getElementById("empty").textContent));
out.notWebView = ai.getElementById("empty").textContent;
await gDT.closeToolboxForTab(tab);

// More tools: the two words after the developer tools entry; AI view opens its tab here
await go(SITE + "/beta");
PanelUI.show(); await until(() => PanelUI.panel.state == "open");
document.getElementById("appMenu-more-button2").click();
const more = await until(() => { const v = document.getElementById("appmenu-moreTools"); return v?.getAttribute("visible") == "true" && v.querySelector("#appmenu-developer-tools-view toolbarbutton") && v; });
const rows = [...more.querySelectorAll("#appmenu-developer-tools-view toolbarbutton")].filter(b => !b.hidden && b.getBoundingClientRect().height > 0);
out.more = rows.map(b => b.label);
rows.find(b => b.label == "AI view")?.click();
ai = await panelDoc("aiview");
out.moreOpens = !!ai && gBrowser.selectedTab == tab;
await until(() => /Beta page words/.test(ai?.getElementById("view").textContent ?? ""));
out.moreText = /Beta page words/.test(ai?.getElementById("view").textContent ?? "");
await gDT.closeToolboxForTab(tab);
PanelUI.hide();

// menu bar: Tools > Browser Tools has both
out.menubar = [...document.getElementById("menuWebDeveloperPopup").children].map(e => e.label).filter(Boolean);

// AI control menu: This page with the same words and the tabs' pictures; Site check opens its tab here
const { AIControlUI } = ChromeUtils.importESModule("moz-src:///browser/components/aicontrol/ui/AIControlUI.sys.mjs");
const { CustomizableUI } = ChromeUtils.importESModule("moz-src:///browser/components/customizableui/CustomizableUI.sys.mjs");
if (!CustomizableUI.getPlacementOfWidget("ai-control-button")) CustomizableUI.addWidgetToArea("ai-control-button", CustomizableUI.AREA_NAVBAR);
Object.assign(AIControlUI.connector, { installed: async () => [], profileOf: async () => null });
AIControlUI.showPanel(null, document.getElementById("ai-control-button"));
const view = await until(() => { const v = document.getElementById("ai-control-panel"); return v?.closest("panel")?.state == "open" && v.querySelector('moz-button[data-action="check-page"]') && v; });
await sleep(400);
const pageButtons = [...view.querySelectorAll('moz-button[data-action$="-page"]')];
out.aiMenu = pageButtons.map(b => [b.getAttribute("label") ?? b.label, b.getAttribute("iconsrc"), b.disabled]);
const press = async b => { await b.updateComplete; const r = b.getBoundingClientRect();
  for (const t of ["mousedown", "mouseup"]) window.synthesizeMouseEvent(t, r.left + r.width / 2, r.top + r.height / 2, { button: 0, clickCount: 1 }, { isDOMEventSynthesized: false }); };
const aiPanel = view.closest("panel");
await press(pageButtons.find(b => b.dataset.action == "check-page"));
doc = await panelDoc("sitecheck");
out.aiMenuOpens = !!doc && aiPanel.state != "open" && gBrowser.selectedTab == tab;
await until(() => doc.getElementById("state").textContent.includes("/beta ·"), 40000);
out.aiMenuState = doc?.getElementById("state").textContent;
await gDT.closeToolboxForTab(tab);

// the old ways are gone, the AI's own tab view stays
out.aboutSiteCheck = "@mozilla.org/network/protocol/about;1?what=sitecheck" in Cc;
const PV = ChromeUtils.importESModule("moz-src:///browser/components/aicontrol/tools/pageview.sys.mjs");
const SC = ChromeUtils.importESModule("moz-src:///browser/components/aicontrol/sitecheck/SiteCheck.sys.mjs");
out.oldExports = ["showPersonView", "personView", "remakePersonView"].filter(n => n in PV).concat(["checkFromMenu", "reportOf", "again"].filter(n => n in SC));
await go("about:aiview?tab=t1");
await until(() => /\S/.test(gBrowser.selectedBrowser.contentDocument?.getElementById("head")?.textContent ?? ""));
out.aiTabs = [gBrowser.selectedBrowser.contentDocument?.title, gBrowser.selectedBrowser.contentDocument?.getElementById("head")?.textContent];
return JSON.stringify(out);
})().then(done, e => done(JSON.stringify({ error: e + " " + e.stack })));
"""

TOPICS = ["Search engines (SEO)", "AI answers (GEO, AEO)", "Speed", "Accessibility", "Security (headers, known holes)", "Built with"]
RANK = {"broken": 0, "fix": 1, "info": 2, "fine": 3}

for dark in (0, 1):
    mode = "dark" if dark else "light"
    os.environ["MOZ_HEADLESS_WIDTH"], os.environ["MOZ_HEADLESS_HEIGHT"] = "1280", "800"
    with tempfile.TemporaryDirectory(prefix="devtools-", ignore_cleanup_errors=True) as t:
        prefs = {"browser.shell.checkDefaultBrowser": False, "termsofuse.bypassNotification": True,
                 "browser.aboutwelcome.enabled": False, "datareporting.policy.dataSubmissionEnabled": False,
                 "ui.systemUsesDarkTheme": dark, "ui.prefersReducedMotion": 1,
                 "network.proxy.type": 1, "network.proxy.no_proxies_on": "",
                 "network.proxy.http": "127.0.0.1", "network.proxy.http_port": srv.server_address[1],
                 "network.proxy.ssl": "127.0.0.1", "network.proxy.ssl_port": 9}
        f = fb.Firefox(pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(t).resolve(), prefs, True)
        try:
            f.start()
            f.wait_for_idle_startup()
            f.chrome("window.resizeTo(1280, 800)")
            seen.clear()
            r = json.loads(f.chrome("const SITE = " + json.dumps(SITE) + ";" + STEPS, asynchronous=True, timeout=240))
            first = list(seen)
            seen.clear()
            r2 = json.loads(f.chrome("const SITE = " + json.dumps(SITE) + ";" + STEPS2, asynchronous=True, timeout=240)) if "error" not in r else {}
            second = list(seen)
        finally:
            f.close()
    if "error" in r or "error" in r2:
        check(f"{mode}: the steps ran to their end", False, (r.get("error") or r2.get("error"))[:600])
        continue
    check(f"{mode}: nothing of the two tools is loaded at start", r["atStart"] == [], r["atStart"])
    order = r["tabOrder"]
    net = order.index("netmonitor") if "netmonitor" in order else -9
    check(f"{mode}: F12: Site check and AI view right after Network", order[net + 1:net + 3] == ["sitecheck", "aiview"], order)
    for tb_ in r["tabs"]:
        check(f"{mode}: F12: {tb_['id']} tab shown at a normal window width ({r['windowWidth']} px), with its words",
              tb_["shown"] and tb_["label"] == {"sitecheck": "Site check", "aiview": "AI view"}[tb_["id"]], tb_)
        check(f"{mode}: F12: {tb_['id']} has its own flat 16 px picture in the tabs' colour",
              tb_["icon"] == f"chrome://browser/content/aicontrol/devtools/tool-{tb_['id']}.svg" and tb_["size"] and tb_["size"][2] == 16 and tb_["size"][0] == 16, tb_)
    check(f"{mode}: F12 with the Console loads nothing of the two tools", r["afterConsole"] == [], r["afterConsole"])
    cx = r["context"]
    check(f"{mode}: right-click: Site check and AI view right after Inspect", cx["open"] == "open" and cx["after"] == ["context-inspect", "context-sitecheck", "context-aiview"] and cx["labels"] == ["Site check", "AI view"], cx)
    check(f"{mode}: right-click Site check opens the developer tools' Site check for this tab, no new tab", r["sameTab"] and r["report"]["title"] == "Site check", r["report"])
    titles = [x[0] for x in r["report"]["topics"]]
    check(f"{mode}: Site check by topic, in the order people look for them", titles == [x for x in TOPICS if x in titles] and {"Search engines (SEO)", "AI answers (GEO, AEO)", "Accessibility", "Security (headers, known holes)"} <= set(titles), titles)
    check(f"{mode}: problems first inside each topic", all(all(RANK[l[i - 1]] <= RANK[l[i]] for i in range(1, len(l))) for l in r["report"]["levels"]), r["report"]["levels"])
    import re
    check(f"{mode}: a count per topic, in the level words; topics with something to repair open",
          all(re.fullmatch(r"\d+ (broken|to improve|good to know|fine)( · \d+ (broken|to improve|good to know|fine))*|no findings|\d+ found", x[1]) for x in r["report"]["topics"])
          and all(x[2] == bool(re.search(r"broken|to improve", x[1])) for x in r["report"]["topics"]), r["report"]["topics"])
    check(f"{mode}: only the test site was asked over http, nothing else", set(first + second) <= {"devtools.test"}, sorted(set(first + second)))
    check(f"{mode}: page changed: Site check says so and keeps the old report until asked",
          r["changed"] == "The page changed since this check. Check again" and r["stillOld"], [r["changed"], r["stillOld"]])
    check(f"{mode}: Check again checks the new page", "/beta ·" in r["again"]["state"] and r["again"]["bar"], r["again"])
    check(f"{mode}: AI view shows the page's text and its size", "Beta page words" in r["ai"]["text"] and re.search(r"\d+ words?, \d+ links?, .*; [\d.,]+ (bytes|kB) of text\.", r["ai"]["facts"]) and r["ai"]["title"] == "AI view", r["ai"])
    check(f"{mode}: AI view is made again when the page changes", "Alpha page words" in r["aiAfter"], r["aiAfter"])
    check(f"{mode}: AI search sites: the site is asked on the click", "They get" in r2["search"], r2["search"])
    co = r2["colours"]
    check(f"{mode}: the developer tools' colours ({'dark' if dark else 'light'}), the same background as Network", co["bg"] == co["consoleBg"] and co["dark"] == bool(dark) and ("theme-dark" if dark else "theme-light") in co["theme"], co)
    check(f"{mode}: level words, text and counts readable (at least 4.5:1)", all(float(x.split()[1]) >= 4.5 for x in co["levels"]) and co["text"] >= 4.5 and co["count"] >= 4.5, co)
    check(f"{mode}: flat: no corner over 4 px, no shadow", not co["corners"] and not co["shadows"], co)
    check(f"{mode}: not a web page: Site check says so plainly", r2["notWebCheck"].startswith("Site check works on web pages (http and https). This tab shows about:robots"), r2["notWebCheck"])
    check(f"{mode}: not a web page: AI view says so plainly", r2["notWebView"].startswith("AI view works on web pages (http and https). This tab shows about:robots"), r2["notWebView"])
    more = r2["more"]
    check(f"{mode}: More tools: Site check and AI view among the developer tools rows, after Web Developer Tools",
          "Site check" in more and "AI view" in more and more.index("Web Developer Tools") < more.index("Site check") < more.index("AI view") <= more.index("Site check") + 1, more)
    check(f"{mode}: More tools: AI view opens its tab for this page", r2["moreOpens"] and r2["moreText"], [r2["moreOpens"], r2["moreText"]])
    check(f"{mode}: menu bar Browser Tools has both", "Site check" in r2["menubar"] and "AI view" in r2["menubar"], r2["menubar"])
    check(f"{mode}: AI control menu: the same two words with the tabs' pictures, usable", r2["aiMenu"] == [
        ["Site check", "chrome://browser/content/aicontrol/devtools/tool-sitecheck.svg", False],
        ["AI view", "chrome://browser/content/aicontrol/devtools/tool-aiview.svg", False]], r2["aiMenu"])
    check(f"{mode}: AI control menu: Site check opens its tab for this page and closes the menu", r2["aiMenuOpens"] and "/beta ·" in (r2["aiMenuState"] or ""), [r2["aiMenuOpens"], r2["aiMenuState"]])
    check(f"{mode}: the old ways are gone (about:sitecheck, kept AI views, report tabs)", not r2["aboutSiteCheck"] and r2["oldExports"] == [], [r2["aboutSiteCheck"], r2["oldExports"]])
    check(f"{mode}: about:aiview?tab=N for the AI's own tabs still works", r2["aiTabs"][0] == "AI view: AI tabs" and "AI control is off" in (r2["aiTabs"][1] or ""), r2["aiTabs"])
    check(f"{mode}: no error of the two tools", r["errors"] == [], r["errors"])
srv.shutdown()
print("devtools:", "FAILED" if bad else "ok")
sys.exit(1 if bad else 0)
