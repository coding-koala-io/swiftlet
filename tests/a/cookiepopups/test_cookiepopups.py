# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Hide cookie pop-ups (change "cookiepopups"), in a new temporary profile, headless, local pages.

  python -B test_cookiepopups.py FIREFOX_EXE [PICTURE_DIR]

- on by default: pages in the shape of common consent systems show no pop-up and scroll,
  also when the pop-up comes late;
- a site's own dialog, a login and a page about cookies stay as they are;
- nothing is agreed to: no cookie, no storage, no click, no request;
- Quick settings: the switch and "Not on this site" work at once on the open page;
- the site left out is kept over a restart; switched off, nothing of it is loaded at start.
"""
import base64
import os
import pathlib
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests/lib/harness"))
import ffbench_browser as fb  # noqa: E402

exe = pathlib.Path(sys.argv[1]).resolve()
pictures = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else None
bad = 0
asked = []

ASK = ("<div style='position:fixed;inset:20% 20%;background:#fff;border:1px solid #888;z-index:99'><p>We use cookies.</p>"
       "<button onclick=\"document.cookie='consent=yes';fetch('/accept')\">Accept</button></div>")
LOCK = "<style>.lock,html.lock body{overflow:hidden;height:100%}</style>"
# path: (tag of the pop-up, class or style of html, of body)
SYSTEMS = {
    "/onetrust": ("<div id=onetrust-consent-sdk>", "", ""),
    "/cookiebot": ("<div id=CybotCookiebotDialog>", "", ""),
    "/didomi": ("<div id=didomi-host>", "", "class='lock didomi-popup-open'"),
    "/usercentrics": ("<div id=usercentrics-root>", "", ""),
    "/quantcast": ("<div class=qc-cmp2-container>", "", ""),
    "/sourcepoint": ("<div id=sp_message_container_12345>", "class='lock sp-message-open'", ""),
    "/google": ("<div class=fc-consent-root>", "", ""),
    "/appconsent": ("<div id=appconsent>", "", "class=lock"),
}
TEXT = "<h1>Harbour news</h1>" + "<p>The ferry leaves at nine and comes back at noon.</p>" * 80
NORMAL = {
    "/dialog": "<div id=mine role=dialog style='position:fixed;inset:20%;background:#fff'>Choose a size</div>",
    "/login": "<div id=mine class=modal style='position:fixed;inset:20%;background:#fff'><form><input name=u><input type=password></form></div>",
    "/recipe": "<main id=mine class='cookie cookies'><h2>Cookie recipe</h2><p id=cookie-policy>Our cookie policy</p></main>",
}


def page(path):
    if path in SYSTEMS:
        tag, html, body = SYSTEMS[path]
        return f"<!doctype html><html lang=en {html}><meta charset=utf-8><title>{path}</title>{LOCK}<body {body}>{TEXT}{tag.replace('<div ', '<div data-ask ')}{ASK}</div>"
    if path == "/late":
        return (f"<!doctype html><title>late</title>{TEXT}<script>setTimeout(()=>{{const d=document.createElement('div');d.id='onetrust-consent-sdk';"
                f"d.dataset.ask='';d.innerHTML={ASK!r};document.body.append(d)}},600)</script>")
    if path in NORMAL:
        return f"<!doctype html><title>{path}</title>{NORMAL[path]}{TEXT}"
    return ""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        asked.append(self.path)
        body = page(self.path).encode()
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


server = ThreadingHTTPServer(("127.0.0.1", 0), H)
server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()
L = f"http://127.0.0.1:{server.server_port}"
O = f"http://localhost:{server.server_port}"

LIB = r"""
const sleep = t => new Promise(r => setTimeout(r, t));
const until = async (f, ms = 8000) => { const end = Date.now() + ms; for (;;) { let v; try { v = await f(); } catch (e) {} if (v || Date.now() > end) return v; await sleep(50); } };
const MODULE = "moz-src:///browser/components/cookiepopups/CookiePopups.sys.mjs";
const loaded = () => Cu.isESModuleLoaded(MODULE);
const go = async url => { gBrowser.selectedBrowser.fixupAndLoadURIString(url, { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
  await until(() => gBrowser.currentURI.spec == url && !gBrowser.selectedBrowser.webProgress.isLoadingDocument); await sleep(300); };
const view = () => document.getElementById("PanelUI-swiftlet-quick");
const openQuick = async () => { if (view()?.closest("panel")?.state != "open") document.getElementById("swiftlet-quick-button").click(); await until(() => view()?.closest("panel")?.state == "open"); await sleep(400);
  const toggle = [...view().querySelectorAll("moz-toggle")].find(t => t.label == "Hide cookie pop-ups"); return { toggle, site: toggle?.nextElementSibling }; };
const closeQuick = async () => { const p = view().closest("panel"); p.hidePopup(); await until(() => p.state == "closed"); };
"""


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail != '' and not ok else ''}", flush=True)


def js(f, source):
    r = f.chrome("const done=arguments[arguments.length-1];" + LIB + "(async()=>{" + source + "})().then(done,e=>done({error:String(e)+' '+e.stack}));",
                 asynchronous=True, timeout=60)
    if isinstance(r, dict) and "error" in r:
        print("  browser error:", r["error"][:600], flush=True)
    return r


def look(f):
    return f.script("""const d = document.querySelector('[data-ask]'); scrollTo({ top: 500, behavior: 'instant' }); const y = scrollY; scrollTo(0, 0);
return { inPage: !!d, shown: !!d && d.firstElementChild.getClientRects().length > 0, scrolls: y > 400, cookie: document.cookie, stored: localStorage.length }""")


temp = tempfile.TemporaryDirectory(prefix="cookie-", dir=os.environ.get("FFP_TESTWORK"), ignore_cleanup_errors=True)
profile = pathlib.Path(temp.name) / "p"
profile.mkdir()
os.environ["MOZ_HEADLESS_WIDTH"], os.environ["MOZ_HEADLESS_HEIGHT"] = "1280", "800"
PREFS = {"termsofuse.bypassNotification": True, "browser.shell.checkDefaultBrowser": False, "browser.aboutwelcome.enabled": False}


def browser():
    f = fb.Firefox(exe, profile, PREFS, True)
    f.start()
    f.wait_for_idle_startup()
    return f


f = browser()
try:
    for path in SYSTEMS:
        js(f, f"await go('{L}{path}')")
        r = look(f)
        check(f"{path[1:]}: the pop-up is hidden, the page scrolls, nothing is agreed to",
              r == {"inPage": True, "shown": False, "scrolls": True, "cookie": "", "stored": 0}, r)
    js(f, f"await go('{L}/late'); await sleep(900)")
    r = look(f)
    check("a pop-up added late is hidden too", r["inPage"] and not r["shown"] and r["scrolls"], r)
    for path in NORMAL:
        js(f, f"await go('{L}{path}')")
        check(f"{path[1:]}: left as it is", f.script("return document.getElementById('mine').getClientRects().length > 0"))
    check("no request but the pages themselves", not [a for a in asked if a not in {*SYSTEMS, *NORMAL, "/late", "/favicon.ico"}], asked)

    r = js(f, f"""await go("{L}/didomi"); const q = await openQuick();
return [q.toggle?.pressed, q.toggle?.description, q.site?.label, q.site?.checked, view().querySelector("moz-toggle") == q.toggle]""")
    check("Quick settings: Hide cookie pop-ups first, on, with its sentence and Not on this site",
          r == [True, "Hides the question. It does not agree to anything.", "Not on this site (127.0.0.1)", False, True], r)
    js(f, "const q = await openQuick(); q.site.click(); await sleep(400);")
    r = look(f)
    check("Not on this site: the pop-up is back at once on the open page", r["shown"], r)
    js(f, f"await closeQuick(); await go('{O}/didomi')")
    r = look(f)
    check("another site is not left out", r["inPage"] and not r["shown"], r)
finally:
    f.close()

f = browser()
try:
    js(f, f"await go('{L}/didomi')")
    check("after a restart the site is still left out", look(f)["shown"])
    r = js(f, "const q = await openQuick(); const was = q.site.checked; q.site.click(); await sleep(400); return was")
    check("taken back: hidden again at once", r is True and not look(f)["shown"], r)
    js(f, "const q = await openQuick(); q.toggle.click(); await sleep(400); await closeQuick();")
    check("switched off: the pop-up is back at once", look(f)["shown"])
finally:
    f.close()

f = browser()
try:
    r = js(f, "return loaded()")
    js(f, f"await go('{L}/onetrust')")
    check("switched off, a start loads nothing of it", r is False and look(f)["shown"], r)
finally:
    f.close()

print(f"{bad} failed")
sys.exit(1 if bad else 0)
