# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""One calm family of pages, windows and dialogs (change "pagesflat"), light and dark, in a new
temporary profile, headless and without the internet.

  python -B test_pagesflat.py FIREFOX_EXE

For every page (Settings and each of its panes, Add-ons, Passwords, Troubleshooting,
about:config, Copy from Firefox, processes, certificates, licences, session restore, reader
view, Bookmarks, Downloads, an error page, AI control), window (About, Library, Page Info) and
dialog (alert, close tabs, delete browsing data, print), the rules of look.js:
  no drawn box with a corner over 4 px (site pictures, radio buttons and the toggle, whose
  corner is change 37's shared token, excepted); no multicoloured drawing (a picture whose
  coloured pixels spread over more than 40 degrees of hue; site pictures excepted); no
  promotion or marketing words; the current item tinted, never a solid colour fill; text at
  least 12 px with contrast at least 4.5:1 (3:1 large; disabled controls excepted); no link to
  a Mozilla or Firefox site except the add-on store and Sync (about:license excepted: the
  licence texts must name where they come from).
Also: Settings opens on General (Home and startup), Account and sync is not first, the sync
page holds no default-browser box, the fixed-settings note only on About; buttons name their
action (no Yes or No), error page and session restore in sentence case; About window logo
96 px without Submit Feedback; Settings > About Swiftlet shows Swiftlet's own version, no row without
words and no button that is always off; the private window's page is plain dark, no mask picture; Library and Page Info rows and tabs tinted, not filled.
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

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "lib" / "harness"))
import ffbench_browser as fb  # noqa: E402

LOOK = (HERE / "look.js").read_text(encoding="utf-8")
PORT = int(os.environ.get("FFP_PORT_PAGE", "8912"))
BASE = f"http://127.0.0.1:{PORT}"
GUIDE = ("<!doctype html><html lang=en><head><meta charset=utf-8><title>Brewing guide</title>"
         "<meta name=description content='How to brew tea.'></head><body><article><h1>How to brew loose-leaf tea</h1>"
         + "".join(f"<h2>Tea {i}</h2><p>Use water at about 80 degrees. Two grams of leaves for a cup, steeped for two "
                   "minutes. Hotter water makes green tea bitter. The same leaves give four or five cups.</p>" for i in range(8))
         + "</article></body></html>").encode()
bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail != '' else ''}", flush=True)


class Page(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(GUIDE)))
        self.end_headers()
        self.wfile.write(GUIDE)


def wait(fn, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            r = fn()
        except Exception:
            r = None
        if r:
            return r
        time.sleep(0.25)
    return None


LIB = r"""
const sleep = t => new Promise(r => setTimeout(r, t));
const until = async (f, ms = 15000) => { for (let i = 0; i < ms / 100; i++) { try { const v = await f(); if (v) return v; } catch (e) {} await sleep(100); } return null; };
const SP = Services.scriptSecurityManager.getSystemPrincipal();
const dialogDoc = async (re, w = window) => until(() => { for (const b of w.document.querySelectorAll("browser")) {
  const d = b.contentDocument; if (d && re.test(d.documentURI) && d.readyState == "complete") return d; } return null; });
"""


# Settings > About Swiftlet: its version line, rows without words and buttons that are always off
ABOUT = r"""
const d = gBrowser.selectedBrowser.contentDocument, own = Services.prefs.getDefaultBranch("").getStringPref("swiftlet.version", "");
const all = []; const walk = r => { for (const e of r.querySelectorAll("*")) { all.push(e); if (e.openOrClosedShadowRoot) walk(e.openOrClosedShadowRoot); } };
walk(d); const seen = all.filter(e => e.checkVisibility() && e.getBoundingClientRect().width);
const info = seen.find(e => e.localName == "update-information");
done({ own, version: info?.version,
  empty: seen.filter(e => e.localName == "moz-box-link").filter(e => { const a = e.openOrClosedShadowRoot.querySelector("a"); return !a?.textContent.trim() || !a.checkVisibility(); }).map(e => e.id),
  dead: seen.filter(e => ["update-state", "moz-box-button"].includes(e.localName)).filter(e => [e, ...e.openOrClosedShadowRoot.querySelectorAll("moz-button, button")].some(b => b.disabled)).map(e => e.id || e.localName) });
"""


def chrome(f, body, timeout=60):
    src = ("const done = arguments[arguments.length - 1];" + LOOK + LIB +
           "(async () => {" + body + "})().then(done, e => done({error: String(e) + ' ' + e.stack}));")
    return f.chrome(src, asynchronous=True, timeout=timeout)


def content(f):
    """LOOK of the page in the selected tab: from the chrome when the page runs in the main
    process (Marionette's content scripts do not reach every one of those), else in its own."""
    r = chrome(f, "const b = gBrowser.selectedBrowser; done(b.isRemoteBrowser ? null : LOOK(b.contentDocument));")
    return r if r else f.script(LOOK + "return LOOK(document);", timeout=30)


def verdict(mode, name, r, links=True, extra=None):
    """One line per surface: every rule of look.js, with what breaks it."""
    if not isinstance(r, dict) or r.get("error") or not r.get("count"):
        check(f"{mode} {name}: the surface was read", False, str(r)[:300])
        return
    hues = chrome(f, f"done(await HUES(window, {json.dumps([i['url'] for i in r['images']])}));")
    many = [f"{i['where']} {i['url'].rsplit('/', 1)[-1]} {hues[i['url']].get('spread')}deg"
            for i in r["images"] if (hues.get(i["url"]) or {}).get("spread", 0) > 40]
    problems = {"corner over 4 px": r["corners"], "multicoloured drawing": many, "promotion": r["promo"],
                "solid fill on the current item": r["current"], "text size or contrast": r["text"],
                "Mozilla link": r["links"] if links else []}
    problems.update(extra or {})
    left = {k: v for k, v in problems.items() if v}
    check(f"{mode} {name}: {r['count']} texts, {len(r['images'])} pictures; corners, drawings, promotion, "
          f"current item, text size and contrast, links" + (", " + ", ".join(extra) if extra else ""),
          not left, "; ".join(f"{k}: {' | '.join(str(x)[:90] for x in v[:4])}" + (f" (+{len(v) - 4})" if len(v) > 4 else "")
                              for k, v in left.items()))


SENTENCE_OK = {"Swiftlet", "URL", "DNS", "HTTPS", "VPN", "I", "OK", "TLS", "Firefox"}


def title_case(texts):
    out = []
    for t in texts:
        words = re.findall(r"[A-Za-z][\w’']*", t)
        if any(w[0].isupper() and w not in SENTENCE_OK for w in words[1:]):
            out.append(t)
    return out


def run(exe, mode, ffdir):
    global f
    with tempfile.TemporaryDirectory(prefix="pagesflat-", ignore_cleanup_errors=True) as t:
        prefs = {"browser.shell.checkDefaultBrowser": False, "remote.prefs.recommended": False,
                 "ui.systemUsesDarkTheme": int(mode == "dark"), "ui.prefersReducedMotion": 1,
                 "network.proxy.type": 1, "network.proxy.no_proxies_on": "localhost, 127.0.0.1",
                 "browser.warnOnQuit": False, "browser.tabs.warnOnClose": True,
                 "browser.tabs.warnOnCloseOtherTabs": True}
        for p in ("http", "ssl"):
            prefs.update({f"network.proxy.{p}": "127.0.0.1", f"network.proxy.{p}_port": 9})
        f = fb.Firefox(exe, pathlib.Path(t).resolve(), prefs, True)
        try:
            f.start()
            # the dialogs below are looked at, not answered: Marionette must leave them open
            f.protocol.call("WebDriver:DeleteSession")
            f.protocol.call("WebDriver:NewSession", {"unhandledPromptBehavior": "ignore"})
            f.wait_for_idle_startup()
            time.sleep(2)
            # ---- Settings
            f.navigate("about:preferences")
            first = wait(lambda: f.script("return document.readyState == 'complete' && window.gLastCategory?.category;"))
            nav = f.script("return [...document.querySelectorAll('#categories > moz-page-nav-button')]"
                           ".filter(c => c.checkVisibility()).map(c => c.getAttribute('view')).filter(Boolean);")
            check(f"{mode} Settings opens on General (Home and startup), Account and sync is not first",
                  first == "paneHome" and nav and nav[0] == "paneHome" and "paneSync" in nav, f"{first}; {nav}")
            names = f.script("return document.querySelector('#category-home').textContent.trim() || "
                             "document.querySelector('#category-home').getAttribute('label') || "
                             "document.querySelector('#category-home').shadowRoot?.textContent.trim();")
            check(f"{mode} Settings: the first page is named General", "General" in (names or ""), names)
            for v in nav:
                f.script(f"gotoPref('{v}');")
                time.sleep(1.2)
                r = content(f)
                extra = {}
                notice = f.script("const n = document.getElementById('policies-container-content'); return n && n.checkVisibility();")
                if v != "paneAbout" and notice:
                    extra["fixed-settings note outside About"] = ["shown"]
                if v == "paneAbout" and not notice:
                    extra["fixed-settings note on About"] = ["missing"]
                if v == "paneAbout":
                    a = chrome(f, ABOUT)
                    own, ver = a.get("own"), a.get("version") or ""
                    extra["own version"] = [] if own and own in ver and "162" not in ver else [f"{own}: {ver!r}"]
                    extra["row without words"] = a.get("empty", ["not read"])
                    extra["button that does nothing"] = a.get("dead", ["not read"])
                if v == "paneSync":
                    box = f.script("return [...document.querySelectorAll('setting-group[groupid=defaultBrowserSync]')].filter(g => g.checkVisibility()).length;")
                    if box:
                        extra["default-browser box on the sync page"] = [box]
                verdict(mode, f"Settings, {v}", r, extra=extra)
            # ---- Add-ons
            f.navigate("about:addons")
            wait(lambda: f.script("return !!document.querySelector('addon-list, recommended-addon-list');"))
            for v in ("extension", "theme", "plugin"):
                f.script(f"gViewController.loadView('addons://list/{v}');")
                time.sleep(1.5)
                r = content(f)
                heads = [h for h in r.get("headings", []) if re.search(r"Manage Your", h)]
                verdict(mode, f"Add-ons, {v}", r, extra={"Title Case heading": heads})
            # ---- other pages
            pages = [("Passwords", "about:logins", 2.5), ("Troubleshooting", "about:support", 2.5),
                     ("about:config", "about:config", 1.5), ("Copy from Firefox", "about:import", 3),
                     ("Processes", "about:processes", 2.5), ("Certificates", "about:certificate", 2.5),
                     ("Licences", "about:license", 1.5), ("Session restore", "about:sessionrestore", 1.5),
                     ("Reader view", f"about:reader?url={BASE}/guide", 3), ("Bookmarks", "about:bookmarks", 2),
                     ("Downloads", "about:downloads", 2), ("AI control", "about:ai-control", 2)]
            for name, url, pause in pages:
                f.navigate(url)
                time.sleep(pause)
                r = content(f)
                extra = {}
                if name == "Session restore":
                    extra["Title Case"] = title_case(r.get("headings", []) + r.get("buttons", []))
                    extra["apology heading"] = [h for h in r.get("headings", []) if re.search("sorry", h, re.I)]
                if name == "Troubleshooting":
                    rows = f.script("return ['update-dir-row', 'update-history-row', 'app-basics-update-channel']"
                                    ".filter(i => { const e = document.getElementById(i) || document.querySelector(`[data-l10n-id=${i}]`)?.closest('tr');"
                                    " return e && e.checkVisibility(); });")
                    extra["update rows while updates are off"] = rows or []
                verdict(mode, name, r, links=name != "Licences", extra=extra)
            # an error page (dnsNotFound), loaded as the browser loads it after a failed lookup
            r = chrome(f, """gBrowser.selectedBrowser.fixupAndLoadURIString("about:neterror?e=dnsNotFound&u=http%3A//nothing-here.invalid/&c=UTF-8&d=x", {triggeringPrincipal: SP});
                await until(() => gBrowser.currentURI.spec.startsWith("about:neterror") && !gBrowser.selectedBrowser.webProgress.isLoadingDocument);
                await sleep(1500); done(true);""")
            r = content(f)
            verdict(mode, "Error page (server not found)", r,
                    extra={"Title Case": title_case(r.get("headings", []) + r.get("buttons", [])) if isinstance(r, dict) else []})
            # ---- windows
            f.navigate(f"{BASE}/guide")
            time.sleep(1)
            r = chrome(f, """openAboutDialog();
                const w = await until(() => { const w = Services.wm.getMostRecentWindow("Browser:About"); return w?.document.readyState == "complete" && w; });
                await sleep(1500);
                const d = w.document, r = LOOK(d);
                r.logo = w.getComputedStyle(d.getElementById("leftBox")).backgroundSize;
                r.feedback = d.getElementById("submit-feedback")?.checkVisibility() ?? false;
                w.close(); done(r);""")
            verdict(mode, "About window", r, extra={
                "logo not 96 px": [] if str(r.get("logo", "")).startswith("96px") else [r.get("logo")],
                "Submit Feedback": ["shown"] if r.get("feedback") else []})
            r = chrome(f, """PlacesCommandHook.showPlacesOrganizer("AllBookmarks");
                const w = await until(() => { const w = Services.wm.getMostRecentWindow("Places:Organizer"); return w?.document.readyState == "complete" && w.document.getElementById("placeContent")?.view && w; });
                await sleep(1500);
                const d = w.document, tree = d.getElementById("placeContent");
                tree.view.selection.select(0); tree.focus(); await sleep(600);
                const r = LOOK(d);
                // the selected row as drawn: its most common colour
                const c = tree.getCoordsForCellItem(0, tree.columns[0], "cell"), b = tree.getBoundingClientRect();
                const cv = d.createElementNS("http://www.w3.org/1999/xhtml", "canvas"); cv.width = 40; cv.height = 1;
                const x = cv.getContext("2d");
                x.drawWindow(w, b.left + b.width - 60, b.top + c.y + c.height / 2, 40, 1, "white");
                const px = x.getImageData(0, 0, 40, 1).data; r.row = [px[80], px[81], px[82]];
                r.rowHeight = c.height;
                w.close(); done(r);""")
            row = r.get("row") or [0, 0, 0]
            mx, mn = max(row) / 255, min(row) / 255
            sat = 0 if mx == mn else (mx - mn) / (1 - abs(mx + mn - 1))
            verdict(mode, "Library", r, extra={
                "selected row filled": [f"rgb{tuple(row)}"] if sat > 0.35 and mx - mn > 0.3 else [],
                "row height under 24 px": [r.get("rowHeight")] if (r.get("rowHeight") or 0) < 24 else []})
            r = chrome(f, """BrowserCommands.pageInfo();
                const w = await until(() => { const w = Services.wm.getMostRecentWindow("Browser:page-info"); return w?.document.readyState == "complete" && w; });
                await sleep(1500); const r = LOOK(w.document);
                r.help = [...w.document.querySelectorAll("dialog")].map(dl => dl.getButton?.("help")).filter(b => b && b.checkVisibility()).length;
                w.close(); done(r);""")
            verdict(mode, "Page Info", r, extra={"Help button": [r.get("help")] if r.get("help") else []})
            # ---- the first page of a private window
            old = f.protocol.call("WebDriver:GetWindowHandles")
            here = f.protocol.call("WebDriver:GetWindowHandle")["value"]
            chrome(f, """window.pfPriv = OpenBrowserWindow({ private: true });
                await until(() => pfPriv.gBrowser?.currentURI.spec == "about:privatebrowsing" && !pfPriv.gBrowser.selectedBrowser.webProgress.isLoadingDocument);
                await sleep(1500); done(true);""")
            new = [h for h in f.protocol.call("WebDriver:GetWindowHandles") if h not in old]
            r = None
            if new:
                f.protocol.call("WebDriver:SwitchToWindow", {"handle": new[0], "focus": False})
                r = f.script(LOOK + """const r = LOOK(document), q = s => document.querySelector(s);
                    r.pic = [".logo", "#about-private-browsing-mask-intro"].filter(s => q(s)?.checkVisibility());
                    r.radius = getComputedStyle(q("content-search-handoff-ui")).getPropertyValue("--content-search-handoff-ui-border-radius");
                    const probe = document.body.appendChild(document.createElement("i")); probe.style.borderRadius = r.radius;
                    r.radius = parseFloat(getComputedStyle(probe).borderTopLeftRadius); probe.remove();
                    r.back = getComputedStyle(document.documentElement).backgroundColor.match(/\\d+/g).slice(0, 3).map(Number); return r;""")
                f.protocol.call("WebDriver:SwitchToWindow", {"handle": here, "focus": False})
            chrome(f, "pfPriv.close(); await sleep(300); done(true);")
            back = (r or {}).get("back") or [0, 255, 0]
            verdict(mode, "Private window page", r, extra={
                "mask picture": (r or {}).get("pic"),
                "search field corner over 4 px": [r["radius"]] if r and not r["radius"] <= 4 else [],
                "coloured background": [back] if max(back) - min(back) > 12 else []})
            # ---- dialogs
            # Marionette ends a script when a prompt opens in its own window, so the prompts are
            # opened in a second window and read from there
            chrome(f, """window.pfWin = OpenBrowserWindow();
                await until(() => pfWin.gBrowser?.selectedBrowser && pfWin.document.readyState == "complete"); await sleep(800);
                for (let i = 0; i < 4; i++) pfWin.gBrowser.addTab("about:blank", {triggeringPrincipal: SP});
                done(true);""")
            r = chrome(f, """setTimeout(() => Services.prompt.asyncAlert(pfWin.gBrowser.selectedBrowser.browsingContext, Services.prompt.MODAL_TYPE_CONTENT, "", "Your basket is empty.").catch(() => {}), 0);
                const d = await dialogDoc(/commonDialog/, pfWin); await sleep(800); const r = LOOK(d);
                d.querySelector("dialog").cancelDialog(); await sleep(300); done(r);""")
            verdict(mode, "Alert", r)
            r = chrome(f, """const all = pfWin.gBrowser.tabs.length;
                const p = new Promise(res => setTimeout(() => res(pfWin.gBrowser.warnAboutClosingTabs(all, pfWin.gBrowser.constructor.closingTabsEnum.ALL)), 0));
                const d = await dialogDoc(/commonDialog/, pfWin); await sleep(800); const r = LOOK(d);
                r.tabs = all; d.querySelector("dialog").cancelDialog(); await p;
                pfWin.close(); await sleep(300); done(r);""")
            verdict(mode, "Close tabs", r, extra={
                "Yes or No button": [b for b in r.get("buttons", []) if re.fullmatch(r"(?i)\s*(yes|no)\s*", b)]})
            r = chrome(f, """const { Sanitizer } = ChromeUtils.importESModule("resource:///modules/Sanitizer.sys.mjs");
                setTimeout(() => Sanitizer.showUI(window), 0);
                const d = await dialogDoc(/sanitize/); await sleep(1500); const r = LOOK(d);
                d.querySelector("dialog").cancelDialog(); done(r);""")
            verdict(mode, "Delete browsing data", r)
            r = chrome(f, """PrintUtils.startPrintWindow(gBrowser.selectedBrowser.browsingContext);
                const d = await dialogDoc(/print\\.html/); await until(() => d.querySelector("print-form") && !d.body.hasAttribute("loading"), 15000);
                await sleep(1500); const r = LOOK(d);
                gBrowser.getTabDialogBox(gBrowser.selectedBrowser).abortAllDialogs(); done(r);""", timeout=90)
            verdict(mode, "Print", r)
        finally:
            f.close()


def main():
    exe = pathlib.Path(sys.argv[1]).resolve()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Page)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    os.environ["MOZ_HEADLESS_WIDTH"], os.environ["MOZ_HEADLESS_HEIGHT"] = "1280", "900"
    with tempfile.TemporaryDirectory(prefix="pagesflat-ff-", ignore_cleanup_errors=True) as ff:
        # a made-up Firefox folder, so that about:import never reads this PC's own Firefox
        (pathlib.Path(ff) / "Profiles" / "ab12.work").mkdir(parents=True)
        (pathlib.Path(ff) / "profiles.ini").write_text(
            "[General]\nStartWithLastProfile=1\n\n[Profile0]\nName=Work\nIsRelative=1\nPath=Profiles/ab12.work\n\n",
            encoding="utf-8")
        os.environ["SWIFTLET_TEST_FIREFOX_DIR"] = ff
        try:
            for mode in ("light", "dark"):
                run(exe, mode, ff)
        finally:
            srv.shutdown()
    print(f"{'PASS' if not bad else 'FAIL'}: {bad} failed", flush=True)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
