# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""The pages Swiftlet shows when a page cannot open (change "errorpages"), headless, light and dark.

  python -B test_errorpages.py FIREFOX_EXE [PICTURES_DIR]

Every case is made for real with local servers and ports (nothing leaves this computer): server
not found, no internet, can't connect, timeout, connection reset, proxy, a self-signed certificate,
an unknown kind of address, a missing file, a restricted port, a page blocked by policy, offline
mode, a redirect loop, corrupted and wrongly packed content, the deceptive and harmful site pages
(Firefox's own local test entries), a crashed tab, and an empty 404 and 500 answer. On each:
the plain title expected for the case, one sentence why, at most three things to try, one main
button first (Try again where trying again can help) and at most one more, one small line
picture, the technical code small, selectable and below the buttons, the main button has the
keyboard focus, all text at least 4.5:1, nothing wider than a narrow window, no error in the
console. Try again really loads the page once the server is there. A site's own 404 page stays
the site's. Certificate and blocked-site pages keep their steps (Advanced, the delayed exception
button; "Go back" first). A PICTURES_DIR gets a picture of each page, light and dark.
"""
import base64
import json
import os
import pathlib
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "lib" / "harness"))
import ffbench_browser as fb  # noqa: E402

READ = (HERE / "read.js").read_text(encoding="utf-8")
PICTURES = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else None
if PICTURES:
    PICTURES.mkdir(parents=True, exist_ok=True)
OK_PAGE = b"<!doctype html><meta charset=utf-8><title>It works</title><p>It works."
SITE_404 = b"<!doctype html><meta charset=utf-8><title>Our own 404</title><h1>Nothing here, says the site</h1>"


class Site(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def reply(self, code, body=b"", headers=()):
        self.send_response(code)
        for k, v in headers:
            self.send_header(k, v)
        if not any(k.lower() == "content-length" for k, _ in headers):
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path.split("?")[0]
        # asked as a proxy (the deceptive site test): the path is the whole address
        if p.startswith("http://"):
            p = "/" + p.split("/", 3)[3] if p.count("/") >= 3 else "/"
        if p == "/loop":
            return self.reply(302, headers=[("Location", "/loop")])
        if p == "/empty404":
            return self.reply(404)
        if p == "/empty500":
            return self.reply(500)
        if p == "/site404":
            return self.reply(404, SITE_404, [("Content-Type", "text/html; charset=utf-8")])
        if p == "/badgzip":
            return self.reply(200, b"this is not gzip at all" * 4, [("Content-Type", "text/html"), ("Content-Encoding", "gzip")])
        if p == "/twolength":
            return self.reply(200, OK_PAGE, [("Content-Type", "text/html"), ("Content-Length", str(len(OK_PAGE))),
                                             ("Content-Length", str(len(OK_PAGE) + 5))])
        if p == "/reset":
            # a hard close (RST) before any answer
            self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            self.close_connection = True
            return
        if p == "/hang":
            time.sleep(30)
            return
        return self.reply(200, OK_PAGE, [("Content-Type", "text/html; charset=utf-8")])

    def log_message(self, *a):
        pass


class Once(Site):
    """One answer per connection, so that nothing stays open once the server is gone."""
    protocol_version = "HTTP/1.0"


def serve(port, handler=Site, context=None):
    s = ThreadingHTTPServer(("127.0.0.1", port), handler)
    s.daemon_threads = True
    if context:
        s.socket = context.wrap_socket(s.socket, server_side=True)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


env = os.environ
site = serve(int(env.get("FFP_PORT_SERVER", "0")))
SITE = f"http://127.0.0.1:{site.server_address[1]}"
CLOSED = int(env.get("FFP_PORT_PAGE", "0")) or free_port()   # nothing listens there until Try again
# a self-signed certificate for the certificate page (openssl of Git for Windows or the system)
tmp = pathlib.Path(tempfile.mkdtemp(prefix="errorpages-cert-"))
openssl = shutil.which("openssl") or next((str(p) for p in [pathlib.Path(shutil.which("git") or "").parents[1] / "mingw64/bin/openssl.exe"] if p.exists()), None)
https = None
if openssl:
    subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(tmp / "k.pem"), "-out", str(tmp / "c.pem"),
                    "-days", "2", "-subj", "/CN=127.0.0.1"], capture_output=True, check=False)
    if (tmp / "c.pem").exists():
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(tmp / "c.pem", tmp / "k.pem")
        https = serve(int(env.get("FFP_PORT_AUX", "0")), context=ctx)
MISSING = (tmp / "no such file.html").as_uri()

# id: (what to load, how to prepare, the page expected, title, try again expected)
# title: the exact words of the plain title Swiftlet shows for the case
CASES = [
    ("dns", "http://nothing-here.onion/", "direct", "dnsNotFound", "Can’t find this site", True),
    ("nointernet", "http://nothing-here.onion/", "connectivity", "dnsNotFound", "You’re not connected to the internet", True),
    ("refused", f"http://127.0.0.1:{CLOSED}/", None, "connectionFailure", "Can’t connect to this site", True),
    ("timeout", f"{SITE}/hang", None, "netTimeout", "This site is taking too long", True),
    ("reset", f"{SITE}/reset", None, "netReset", "The connection was cut off", True),
    ("proxy", "http://somewhere.test/", "proxy", "proxyConnectFailure", "Can’t reach the proxy server", True),
    ("certificate", f"https://127.0.0.1:{https.server_address[1] if https else 9}/", None, "certerror", "Swiftlet can’t confirm this is the real site", False),
    ("unknownkind", "swiftlet-nothing:here", None, "unknownProtocolFound", "Swiftlet can’t open this kind of address", False),
    ("nofile", MISSING, None, "fileNotFound", "This file isn’t there", True),
    ("port", "http://127.0.0.1:25/", None, "deniedPortAccess", "This address is blocked for safety", False),
    ("policy", "about:telemetry", None, "blockedByPolicy", "This page is blocked", False),
    ("offline", "http://offline.test/", "offline", "netOffline", "Swiftlet is in offline mode", True),
    ("loop", f"{SITE}/loop", None, "redirectLoop", "This page is stuck in a loop", True),
    ("corrupted", f"{SITE}/twolength", None, "corruptedContentErrorv2", "This page arrived damaged", True),
    ("encoding", f"{SITE}/badgzip", None, "contentEncodingError", "This page arrived damaged", True),
    ("phishing", "http://itisatrap.org/firefox/its-a-trap.html", None, "deceptiveBlocked", "This site may trick you", False),
    ("malware", "http://itisatrap.org/firefox/its-an-attack.html", None, "malwareBlocked", "This site may harm your computer", False),
    ("crash", "about:crashcontent", None, "tabcrashed", "This tab stopped working", False),
    ("http404", f"{SITE}/empty404", None, "httpErrorPage", "This page isn’t there", True),
    ("http500", f"{SITE}/empty500", None, "serverError", "The site had a problem", True),
]
# SWIFTLET_ERRORPAGES_ONLY=id,id runs only those cases (while working on one page)
ONLY = set(filter(None, os.environ.get("SWIFTLET_ERRORPAGES_ONLY", "").split(",")))
CASES = [c for c in CASES if not ONLY or c[0] in ONLY]
bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail not in ('', [], None) else ''}", flush=True)


LOAD = r"""const done = arguments[arguments.length - 1]; (async () => {
const sleep = t => new Promise(r => setTimeout(r, t));
const b = gBrowser.selectedBrowser, URL = URLX, PREP = PREPX;
if (PREP == "direct" || PREP == "connectivity") Services.prefs.setIntPref("network.proxy.type", 0);
if (PREP == "connectivity") { Services.io.manageOfflineStatus = false; Services.io.setConnectivityForTesting(false); }
if (PREP == "offline") { Services.prefs.setIntPref("network.proxy.type", 0); Services.io.manageOfflineStatus = false; Services.io.offline = true; }
if (PREP == "proxy") Services.prefs.setIntPref("network.proxy.http_port", CLOSEDX);
if (URL != "about:crashcontent") {
  b.loadURI(Services.io.newURI("about:blank"), { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
  for (let i = 0; i < 50 && (b.documentURI?.spec != "about:blank" || b.webProgress?.isLoadingDocument); i++) await sleep(100);
}
const start = Date.now(), before = b.documentURI?.spec;
b.fixupAndLoadURIString(URL, { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
let doc = "";
while (Date.now() - start < 25000) {
  await sleep(200);
  doc = b.documentURI?.spec || "";
  if (!b.webProgress?.isLoadingDocument && doc && doc != "about:blank" && Date.now() - start > 600) break;
}
await sleep(1500);
done({ doc, remote: b.isRemoteBrowser, ms: Date.now() - start });
})().catch(e => done({ error: String(e) }));"""

RESET = r"""Services.io.offline = false; Services.io.setConnectivityForTesting(true); Services.io.manageOfflineStatus = true;
Services.prefs.setIntPref("network.proxy.type", 1); Services.prefs.setIntPref("network.proxy.http_port", SITEPORTX);
return 1;""".replace("SITEPORTX", str(site.server_address[1]))

CONSOLE = r"""
if (!window.__errs) {
  window.__errs = [];
  Services.console.registerListener({ observe(m) {
    if (m instanceof Ci.nsIScriptError && !(m.flags & Ci.nsIScriptError.warningFlag) && !(m.flags & Ci.nsIScriptError.infoFlag)
        && /aboutNetError|net-error|neterror|certerror|blockedSite|about:blocked|TabCrashed|tabcrashed|errors\/|moz-button|lit\./i.test((m.sourceName || "") + " " + m.errorMessage))
      window.__errs.push((m.sourceName || "").split("/").pop() + ": " + m.errorMessage);
  } });
}
const e = window.__errs.splice(0); return e;"""


def read(f, remote):
    if remote:
        return f.script("return (function () {" + READ + "})();", timeout=20)
    return f.chrome("return (function () {" + READ + "})(gBrowser.selectedBrowser.contentDocument);", timeout=20)


def shot(f, remote, path):
    if remote:
        png = f.protocol.call("WebDriver:TakeScreenshot", {"full": False, "hash": False}, timeout=30)["value"]
    else:
        png = f.chrome("""const w = gBrowser.selectedBrowser.contentWindow, c = document.createElementNS("http://www.w3.org/1999/xhtml", "canvas");
            c.width = w.innerWidth; c.height = w.innerHeight; c.getContext("2d").drawWindow(w, 0, 0, c.width, c.height, "white");
            return c.toDataURL("image/png").split(",")[1];""")
    path.write_bytes(base64.b64decode(png))


def click_try_again(f, remote):
    js = """const find = (root) => { for (const e of root.querySelectorAll('*')) { if ((e.id == 'tryAgainButton' || e.id == 'neterrorTryAgainButton' || e.id == 'reloadButton') && e.checkVisibility()) return e; if (e.shadowRoot) { const x = find(e.shadowRoot); if (x) return x; } } return null; };
        const b = find(DOC); if (!b) return false; (b.buttonEl || b.shadowRoot?.querySelector('button') || b).click(); return true;"""
    if remote:
        return f.script(js.replace("DOC", "document"))
    return f.chrome(js.replace("DOC", "gBrowser.selectedBrowser.contentDocument"))


for dark in (0, 1):
    mode = "dark" if dark else "light"
    with tempfile.TemporaryDirectory(prefix="errorpages-", ignore_cleanup_errors=True) as t:
        prefs = {"browser.shell.checkDefaultBrowser": False, "termsofuse.bypassNotification": True,
                 "browser.aboutwelcome.enabled": False, "datareporting.policy.dataSubmissionEnabled": False,
                 "ui.systemUsesDarkTheme": dark, "network.dns.disablePrefetch": True,
                 "browser.fixup.alternate.enabled": False, "browser.tabs.crashReporting.sendReport": False,
                 # as without automation: Firefox's own page for an empty error answer, and the safe
                 # browsing check on (with only its local test entries: no list update, no hash lookups)
                 "browser.http.blank_page_with_error_response.enabled": False,
                 "browser.safebrowsing.malware.enabled": True, "browser.safebrowsing.phishing.enabled": True,
                 "browser.safebrowsing.provider.google4.updateURL": "", "browser.safebrowsing.provider.google4.gethashURL": "",
                 "browser.safebrowsing.provider.google.updateURL": "", "browser.safebrowsing.provider.google.gethashURL": "",
                 "browser.safebrowsing.provider.mozilla.updateURL": "", "browser.safebrowsing.provider.mozilla.gethashURL": "",
                 "dom.ipc.processPrelaunch.enabled": False,
                 # a server that answers nothing times out after 3 s (Firefox times out only without TCP keepalive, and tries once)
                 "network.http.response.timeout": 3, "network.http.tcp_keepalive.short_lived_connections": False,
                 "network.http.tcp_keepalive.long_lived_connections": False, "network.http.request.max-attempts": 1,
                 "dom.security.https_first": False, "dom.security.https_first_schemeless": False,
                 # nothing leaves this computer: every http address goes to the local server (as a
                 # proxy), every https address to a closed port; 127.0.0.1 itself is reached directly
                 "network.proxy.type": 1, "network.proxy.http": "127.0.0.1", "network.proxy.http_port": site.server_address[1],
                 "network.proxy.ssl": "127.0.0.1", "network.proxy.ssl_port": CLOSED}
        f = fb.Firefox(pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(t).resolve(), prefs, True)
        try:
            f.start()
            f.wait_for_idle_startup()
            f.chrome(CONSOLE)
            for cid, url, prep, page, title, retry in CASES:
                name = f"{mode} {cid}"
                if cid == "certificate" and not https:
                    check(f"{name}: a local https server (openssl)", False, "openssl not found")
                    continue
                if cid == "crash":
                    # a fresh tab of its own: the crash takes the whole content process
                    f.chrome("gBrowser.selectedTab = gBrowser.addTab('about:blank', {triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal()}); return 1;")
                    time.sleep(1)
                src = LOAD.replace("URLX", json.dumps(url)).replace("PREPX", json.dumps(prep)).replace("CLOSEDX", str(CLOSED)) \
                    .replace("SITEPORTX", str(site.server_address[1]))
                lr = f.chrome(src, asynchronous=True, timeout=40)
                if "error" in lr:
                    check(f"{name}: page opened", False, lr["error"])
                    f.chrome(RESET)
                    continue
                if prep in ("connectivity", "offline", "proxy", "timeout"):
                    pass
                r = read(f, lr["remote"])
                errs = f.chrome(CONSOLE)
                check(f"{name}: Swiftlet's page for it ({page})", page in lr["doc"], lr["doc"][:120])
                check(f"{name}: title \"{title}\"", r["h1"][:1] == [title], r["h1"])
                intro = r["intro"] or ""
                check(f"{name}: one sentence why", 10 < len(intro) <= 200 and intro.count(". ") == 0, intro)
                check(f"{name}: at most three things to try", len(r["items"]) <= 3, r["items"])
                labels = [b["label"] for b in r["buttons"]]
                check(f"{name}: one main button, at most one more", 1 <= len(labels) <= 2 + (cid == "certificate") and
                      sum(b["primary"] for b in r["buttons"]) == 1, r["buttons"])
                main = next((b["label"] for b in r["buttons"] if b["primary"]), None)   # first on Windows, last on Linux
                if retry:
                    check(f"{name}: Try again is the main button", main == "Try again", labels)
                check(f"{name}: the main button has the keyboard focus", main and r["focused"] == main, [r["focused"], r["focusHost"]])
                if cid not in ("crash",):
                    check(f"{name}: the technical code small, selectable, below the buttons",
                          bool(r["code"]) and (r["codeSize"] or 99) <= 13 and r["codeSelectable"] and r["codeLast"], [r["code"], r["codeSize"], r["codeSelectable"], r["codeLast"]])
                check(f"{name}: one small line picture", len(r["pictures"]) == 1 and all(p["w"] <= 64 for p in r["pictures"]), r["pictures"])
                check(f"{name}: all text at least 4.5:1", not r["lowContrast"], r["lowContrast"][:5])
                check(f"{name}: no error in the console", not errs, errs[:4])
                # the safety steps stay: Advanced (with the exception button behind it) and See details
                if cid == "certificate":
                    check(f"{name}: Advanced is there", any(b["id"] == "advanced-button" for b in r["buttons"]), labels)
                if cid in ("phishing", "malware"):
                    check(f"{name}: See details is there", any(b["id"] == "seeDetailsButton" for b in r["buttons"]), labels)
                if PICTURES:
                    shot(f, lr["remote"], PICTURES / f"errorpage-{cid}-{mode}.png")
                if cid == "refused" and not dark:
                    # Try again really tries again: the server is there now
                    later = serve(CLOSED, Once)
                    try:
                        clicked = click_try_again(f, lr["remote"])
                        ok = False
                        for _ in range(40):
                            time.sleep(0.25)
                            d = f.chrome("return gBrowser.selectedBrowser.documentURI.spec + ' ' + gBrowser.selectedBrowser.contentTitle;")
                            if d.endswith("It works"):
                                ok = True
                                break
                        check(f"{name}: Try again loads the page once the server is there", clicked and ok, d)
                    finally:
                        later.shutdown()
                        later.server_close()
                    # narrow window: nothing wider than the window
                    f.chrome("window.resizeTo(420, 760); return 1;")
                    f.chrome(LOAD.replace("URLX", json.dumps(f"http://127.0.0.1:{CLOSED}/")).replace("PREPX", "null"), asynchronous=True, timeout=40)
                    rn = read(f, lr["remote"])
                    check(f"{name}: narrow window, nothing wider than it", rn["overflow"] <= 0 and rn["h1"], rn["overflow"])
                    if PICTURES:
                        shot(f, lr["remote"], PICTURES / f"errorpage-{cid}-narrow-{mode}.png")
                    f.chrome("window.resizeTo(1280, 900); return 1;")
                f.chrome(RESET)
                if cid == "crash":
                    f.chrome("gBrowser.removeTab(gBrowser.selectedTab); return 1;")
            # a site's own 404 page stays the site's
            f.chrome(LOAD.replace("URLX", json.dumps(f"{SITE}/site404")).replace("PREPX", "null"), asynchronous=True, timeout=40)
            t404 = f.chrome("return [gBrowser.selectedBrowser.documentURI.spec, gBrowser.selectedBrowser.contentTitle];")
            check(f"{mode}: a site's own 404 page is shown as the site sent it", t404[1] == "Our own 404" and t404[0].startswith("http"), t404)
        finally:
            f.close()
site.shutdown()
if https:
    https.shutdown()
shutil.rmtree(tmp, ignore_errors=True)
print("error pages:", "FAILED" if bad else "ok", f"({bad} failed)" if bad else "")
sys.exit(1 if bad else 0)
