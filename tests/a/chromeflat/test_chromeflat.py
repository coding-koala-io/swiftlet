# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""One calm family for the window's menus and panels (change "chromeflat"), headless, light and dark.

  python -B test_chromeflat.py FIREFOX_EXE

Opens the main menu and its subviews, the page, link, field, tab and toolbar right-click menus,
the File menu, the site information of a plain http page, the AI menu, the extensions panel and
Customize, each in light and in dark, and checks on every surface:
  no corner over 4 px (except site pictures), no multicoloured picture, no shadow, rows of 28 px,
  subviews without empty space over 24 px, no promotion (Sync sign-in, "Stay in sync" boxes,
  Send to Mobile while nobody is signed in, unused container rows, Mozilla feedback), no greyed-out
  rows in right-click menus, text contrast at least 4.5:1. Also: the find bar's and download
  buttons, no glow round the open address list, readable shortcut names in the menu bar.
And: one plain "Sync" row in the main menu; plain http says "doesn't use a secure connection",
not "suspicious"; toggles square (4 px track, 2 px knob); container rows back once a container
tab is open; no flexible spaces beside the address bar; a private window neutral (not purple)
and labelled "Private". The page comes from a local server; https addresses go to a closed port.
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

PAGE = (b"<!doctype html><meta charset=utf-8><title>Plain page</title>"
        b"<style>body{margin:0;font:14px sans-serif}*{position:absolute;left:20px;margin:0}"
        b"h1{top:20px;font-size:20px}a{top:72px}input{top:120px}</style>"
        b"<h1>A plain page</h1><a href=/other>A link</a><input>")


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        # Asked as a proxy: the path is the whole address.
        body = PAGE if self.path.endswith("/page") else b"<!doctype html><title>Other</title>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("FFP_PORT_SERVER", "0"))), Page)
threading.Thread(target=srv.serve_forever, daemon=True).start()
# A plain http site that is not this computer (127.0.0.1 counts as safe): every http address
# goes to the local server through the proxy setting, every https address to a closed port.
site = "http://plain.test"
body = (HERE / "look.js").read_text(encoding="utf-8")
bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail not in ('', [], None) else ''}")


# find bar, address list, a download row and the menu bar's shortcut names
LAST = r"""const done = arguments[arguments.length - 1]; (async () => {
const sleep = t => new Promise(r => setTimeout(r, t)), css = e => getComputedStyle(e), out = {};
await gLazyFindCommand("onFindCommand"); await sleep(500);
const dl = document.createXULElement("hbox"); dl.append(document.createElementNS("http://www.w3.org/1999/xhtml", "button"));
dl.firstChild.className = "downloadButton";
document.getElementById("downloadsListBox").append(dl);
out.round = [...gBrowser.getCachedFindBar().querySelectorAll(".findbar-find-previous, .findbar-find-next, .findbar-closebutton"), dl.firstChild]
  .map(e => [e.className, css(e).borderTopLeftRadius]).filter(([, v]) => parseFloat(v) > 4);
dl.remove(); gFindBar.close();
gURLBar.focus(); gURLBar.search("tea"); await sleep(1500);
const bg = [".urlbar-background", ".urlbarView-background"].map(q => document.querySelector("#urlbar " + q));
out.glow = bg.map(e => e ? css(e).boxShadow : "missing"); out.line = bg[1] && css(bg[1]).outlineStyle; gURLBar.view.close();
const popup = document.getElementById("menu_FilePopup"); popup.openPopup(document.documentElement, "overlap", 50, 50); await sleep(800);
const accel = document.querySelector("#menu_newNavigatorTab .menu-accel"), box = popup.shadowRoot?.querySelector(".menupopup-arrowscrollbox") || popup;
const c = document.createElementNS("http://www.w3.org/1999/xhtml", "canvas").getContext("2d", { willReadFrequently: true });
c.fillStyle = css(box).backgroundColor; c.fillRect(0, 0, 1, 1); const b = [...c.getImageData(0, 0, 1, 1).data];
c.fillStyle = css(accel).color; c.fillRect(0, 0, 1, 1); const t = [...c.getImageData(0, 0, 1, 1).data];
const lum = v => [0.2126, 0.7152, 0.0722].reduce((n, k, i) => { const x = v[i] / 255; return n + k * (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4); }, 0);
const [hi, lo] = [lum(b), lum(t)].sort((x, y) => y - x); out.accel = b[3] == 255 ? Math.round((hi + 0.05) / (lo + 0.05) * 100) / 100 : 0;
popup.hidePopup(); return out; })().then(done, e => done({ error: e + " " + e.stack }));"""


for dark in (0, 1):
    mode = "dark" if dark else "light"
    with tempfile.TemporaryDirectory(prefix="chromeflat-", ignore_cleanup_errors=True) as t:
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
            src = ("const done = arguments[arguments.length - 1]; const SITE = " + json.dumps(site) + ";"
                   "(async () => {" + body + "})().then(v => done(JSON.stringify(v)), e => done(JSON.stringify({error: e + ' ' + e.stack})));")
            r = json.loads(f.chrome(src, asynchronous=True, timeout=240))
            last = f.chrome(LAST, asynchronous=True, timeout=60)
        finally:
            f.close()
    if "error" in r:
        check(f"{mode}: surfaces could be opened", False, r["error"][:400])
        continue
    check(f"{mode}: dark mode really {'on' if dark else 'off'}", r["dark"] == bool(dark))
    names = [s["name"] for s in r["surfaces"]]
    check(f"{mode}: every surface opened", len(names) >= 15, names)
    menus = [s["name"] for s in r["surfaces"] if s["rowCount"]]
    check(f"{mode}: rows found in the menus and subviews", len(menus) >= 10, menus)
    for s in r["surfaces"]:
        n = f"{mode} {s['name']}"
        check(f"{n}: no corner over 4 px", not s["corners"], s["corners"][:6])
        check(f"{n}: no shadow", not s["shadows"], s["shadows"][:4])
        check(f"{n}: no multicoloured picture", not s["colours"], s["colours"][:4])
        check(f"{n}: text contrast at least 4.5:1", not s["contrast"], s["contrast"][:6])
        if s["rowCount"]:
            check(f"{n}: rows 28 px", not s["rows"], s["rows"][:6])
        if s["greyed"]:
            check(f"{n}: no greyed-out rows", False, s["greyed"])
        if s["space"] is not None:
            check(f"{n}: no empty space under the rows (at most 24 px)", 0 <= s["space"] <= 24, s["space"])
    fx = r["facts"]
    check(f"{mode}: no promotion anywhere", not r["promo"], sorted(set(r["promo"])))
    check(f"{mode}: one plain Sync row in the main menu", fx.get("syncRow"))
    tr = fx.get("trust") or {}
    check(f"{mode}: plain http says it plainly, no drawing, no 'suspicious'",
          tr.get("plainhttp") and "doesn’t use a secure connection" in (tr.get("text") or "") and not tr.get("suspicious") and not tr.get("drawing"), tr)
    check(f"{mode}: toggles square (4 px track, 2 px knob)", fx.get("toggle") == ["4px", "2px"], fx.get("toggle"))
    check(f"{mode}: container rows back once a container tab is open", fx.get("containerRowInUse"))
    check(f"{mode}: no flexible spaces beside the address bar", all(w == 0 for w in fx.get("springs", [1])), fx.get("springs"))
    check(f"{mode}: Customize without drawing", fx.get("dragon") == "none", fx.get("dragon"))
    check(f"{mode}: Customize palette without Email link, text encoding, sync buttons (signed out)",
          not {"email-link-button", "characterencoding-button", "sync-button", "send-tab-button"} & set(fx.get("palette", [])))
    check(f"{mode}: find bar and download buttons with 4 px corners", last.get("round") == [], last)
    check(f"{mode}: open address list without a glow, with a thin line round it",
          last.get("glow") == ["none", "none"] and last.get("line") == "solid", last)
    check(f"{mode}: shortcut names in the menu bar at least 4.5:1", (last.get("accel") or 0) >= 4.5, last.get("accel"))
    pv = fx.get("private") or {}
    check(f"{mode}: private window neutral, not purple", pv.get("tint", 99) <= 12, pv)
    check(f"{mode}: private window says Private", pv.get("labelShown") and "Private" in (pv.get("label") or ""), pv)
srv.shutdown()
print("chromeflat look:", "FAILED" if bad else "ok")
sys.exit(1 if bad else 0)
