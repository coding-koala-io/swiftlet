# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""The site panel (change "sitepanel"), headless, in new temporary profiles, with local sites only.

  python -B test_sitepanel.py FIREFOX_EXE [facts|look|all]     (default all)
  SITEPANEL_SHOTS=DIR adds pictures of every case (light and dark, details opened)

a.sitepanel.facts: what the panel says equals what really happened, case by case:
  https with a test certificate (made here with openssl, its own test authority trusted in the
  temporary profile only), plain http, a secure page with a plain picture (mixed content), a page
  whose tracker hosts are blocked (by tracking protection and by the ad list), one whose tracker
  host is seen but allowed, AI marks off and on, a page contacting an AI service (its host mapped
  to this computer), a clean page, a built-in page, a file. The names and numbers are those of
  the test server's own count; the panel asks no site for anything; nothing of it is loaded at
  start, or while it is closed.
a.sitepanel.look: the address bar's icon per state, text contrast at least 4.5:1 and icons at
  least 3:1 in light and dark, no corner over 4 px, keyboard order top to bottom, Enter opens
  the details; right to left, high contrast and a narrow window.
"""
import base64
import json
import os
import pathlib
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "lib" / "harness"))
import ffbench_browser as fb  # noqa: E402

EXE = pathlib.Path(sys.argv[1]).resolve()
PART = sys.argv[2] if len(sys.argv) > 2 else "all"
SHOTS = os.environ.get("SITEPANEL_SHOTS")
NAMES = ["shop.test", "tracker.test", "ads.test", "seen.test", "api.openai.com", "api.anthropic.com"]
asked = []   # (host, path) of every request the test sites answered
bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail not in ('', None) and not ok else ''}", flush=True)


def openssl():
    found = shutil.which("openssl")
    git = shutil.which("git")
    for c in ([found] if found else []) + ([str(pathlib.Path(git).parents[1] / p) for p in ("usr/bin/openssl.exe", "mingw64/bin/openssl.exe")] if git else []):
        if c and pathlib.Path(c).exists():
            return c
    raise SystemExit("openssl is needed to make the test certificate")


def certificates(d):
    """A test authority and one certificate for every test host, valid 20 days."""
    o = openssl()
    run = lambda *a: subprocess.run([o, *a], cwd=d, check=True, capture_output=True)
    run("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", "ca.key", "-out", "ca.pem", "-days", "30",
        "-subj", "/CN=Sitepanel Test Authority/O=Sitepanel Test Authority", "-addext", "basicConstraints=critical,CA:TRUE",
        "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    run("req", "-newkey", "rsa:2048", "-nodes", "-keyout", "site.key", "-out", "site.csr", "-subj", "/CN=shop.test")
    (d / "ext.cnf").write_text("subjectAltName=" + ",".join("DNS:" + n for n in NAMES) + "\nextendedKeyUsage=serverAuth\n")
    run("x509", "-req", "-in", "site.csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-CAcreateserial", "-out", "site.pem",
        "-days", "20", "-extfile", "ext.cnf")
    end = run("x509", "-in", "site.pem", "-noout", "-enddate").stdout.decode().split("=", 1)[1].strip()
    der = run("x509", "-in", "ca.pem", "-outform", "DER").stdout
    return base64.b64encode(der).decode(), time.strptime(end, "%b %d %H:%M:%S %Y %Z")


PIC = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")
HTML = "<!doctype html><html lang=en><meta charset=utf-8><title>{}</title><style>body{{font:16px sans-serif;margin:40px}}</style><h1>{}</h1>"


def pages(https, http):
    S = lambda host, path: f"https://{host}:{https}{path}"
    return {
        "/clean": HTML.format("Fernleaf Tea", "Loose-leaf teas") + "<p>Six teas from small gardens.</p>",
        "/plain": HTML.format("Plain news", "A plain page") + "<p>Nothing secure here.</p>",
        "/mixed": HTML.format("Garden photos", "Photos") + f"<img src='http://shop.test:{http}/pic.gif' width=20 height=20>",
        "/trackers": HTML.format("Daily news", "News of the day") +
            f"<script src='{S('tracker.test', '/t.js')}'></script><script src='{S('ads.test', '/banner_ads/x.js')}'></script>"
            f"<img src='{S('seen.test', '/pixel.gif')}' width=1 height=1>",
        "/ai": HTML.format("Help desk", "Ask our helper") +
            f"<script>fetch('{S('api.openai.com', '/v1/models')}').catch(() => {{}}); fetch('{S('api.anthropic.com', '/v1/messages')}').catch(() => {{}});</script>",
        "/marks": HTML.format("Pictures", "Pictures") + "<p ai-disclosure=ai-generated>Written with AI.</p><p>Written by a person.</p>",
    }


class Site(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    PAGES = {}

    def log_message(self, *a):
        pass

    def do_GET(self):
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        path = self.path.split("?")[0]
        asked.append((host, path))
        headers = {"Access-Control-Allow-Origin": "*"}
        if host == "shop.test" and path in self.PAGES:
            body, kind = self.PAGES[path].encode(), "text/html; charset=utf-8"
            if path == "/clean":
                headers["Set-Cookie"] = "basket=2; Path=/; Max-Age=3600"
        elif path.endswith(".gif"):
            body, kind = PIC, "image/gif"
        elif path.endswith(".js"):
            body, kind = b"window.loaded = (window.loaded || 0) + 1;", "text/javascript"
        else:
            body, kind = b"{}", "application/json"
        self.send_response(200)
        for k, v in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store", **headers}.items():
            self.send_header(k, v)
        if host == "shop.test" and path == "/clean":
            self.send_header("Set-Cookie", "seen=yes; Path=/; Max-Age=3600")
        self.end_headers()
        self.wfile.write(body)


LIB = r"""
const sleep = t => new Promise(r => setTimeout(r, t));
const until = async (f, ms = 10000) => { const end = Date.now() + ms; for (;;) { let v; try { v = await f(); } catch (e) {} if (v || Date.now() > end) return v; await sleep(100); } };
const SP = Services.scriptSecurityManager.getSystemPrincipal();
const MODULE = "moz-src:///browser/components/sitepanel/SitePanel.sys.mjs";
const $ = id => document.getElementById(id);
const shown = e => !!e && e.checkVisibility() && e.getBoundingClientRect().height > 0;
const text = e => shown(e) ? (e.textContent || e.label || "").replace(/\s+/g, " ").trim() : null;
const go = async url => { gBrowser.selectedBrowser.fixupAndLoadURIString(url, { triggeringPrincipal: SP });
  await until(() => gBrowser.currentURI.spec == url && !gBrowser.selectedBrowser.webProgress.isLoadingDocument, 20000); await sleep(1200); };
const popup = () => $("trustpanel-popup");
const open = async () => { await gTrustPanelHandler.showPopup(); await until(() => popup()?.state == "open"); await sleep(500);
  await until(() => $("sitepanel-connection")?.querySelector(".sitepanel-title")?.textContent); };
const close = async () => { if (popup()?.state == "open") { const h = new Promise(r => popup().addEventListener("popuphidden", r, { once: true })); popup().hidePopup(); await h; } };
const pairs = dl => shown(dl) ? [...dl.children].reduce((o, e, i, a) => (e.localName == "dt" && (o[e.textContent] = a[i + 1]?.textContent), o), {}) : null;
const read = () => ({
  title: text($("sitepanel-connection")?.querySelector(".sitepanel-title")),
  sentence: text($("sitepanel-connection")?.querySelector(".sitepanel-line")),
  trackers: shown($("sitepanel-trackers")) ? { summary: text($("sitepanel-trackers-summary").querySelector(".sitepanel-title")),
    note: text($("sitepanel-trackers-summary").querySelector(".sitepanel-line")), kinds: pairs($("sitepanel-trackers-kinds")),
    opens: !$("sitepanel-trackers-summary").disabled, toggle: shown($("trustpanel-toggle")) } : null,
  ai: shown($("sitepanel-ai")) ? { services: text($("sitepanel-ai-services")), marks: text($("sitepanel-ai-marks")),
    markSwitch: shown($("sitepanel-ai-markswitch")), control: text($("sitepanel-ai-control")) } : null,
  keeps: text($("sitepanel-keeps-text")), clear: shown($("trustpanel-clear-cookies-button")),
  check: shown($("sitepanel-check")), privacy: shown($("trustpanel-privacy-link")),
  icon: (getComputedStyle($("trust-icon")).listStyleImage.match(/([\w-]+)\.svg/) || [])[1] || null,
  label: shown($("trust-label")) ? ($("trust-label").value || $("trust-label").textContent) : null,
  chicklet: shown($("identity-icon-box")),
});
// Every request the browser starts while the panel opens, reads and closes (not the blocking lists a new profile gets).
const watching = { list: null, observe(s) { try { const u = s.QueryInterface(Ci.nsIChannel).URI.spec; if (!u.includes("/tracking-protection-lists/")) this.list?.push(u); } catch (e) {} } };
Services.obs.addObserver(watching, "http-on-opening-request");
const quietly = async f => { watching.list = []; const r = await f(); const list = watching.list; watching.list = null; return [r, list]; };
"""


def js(f, body, timeout=90):
    r = f.chrome("const done = arguments[arguments.length - 1];" + LIB + "(async () => {" + body +
                 "})().then(done, e => done({error: String(e) + ' ' + e.stack}));", asynchronous=True, timeout=timeout)
    if isinstance(r, dict) and "error" in r:
        print("  browser error:", r["error"][:1500], flush=True)
    return r


# Pictures: a headless screenshot has no pop-ups, so for the picture the panel's open view itself
# (with its own styles, which belong to the pop-up's id) is moved into the window at the place
# where the pop-up is open, and moved back after.
SHOT = r"""
const p = popup(), view = [...p.querySelectorAll("panelview")].find(v => v.getBoundingClientRect().height > 0 && getComputedStyle(v).visibility == "visible");
const r = p.getBoundingClientRect(), part = p.shadowRoot?.querySelector('[part~="content"]') ?? p, cs = getComputedStyle(part);
const width = view.getBoundingClientRect().width;
window.shotBack = { view, parent: view.parentNode, next: view.nextSibling, p };
p.id = "trustpanel-popup-shot";
const box = document.createXULElement("vbox"); box.id = "trustpanel-popup";
for (const a of p.attributes) if (!["id", "style"].includes(a.name)) box.setAttribute(a.name, a.value);
box.style.cssText = `position:fixed;top:${r.top}px;left:${r.left}px;width:${width}px;z-index:99999;` +
  `background:${cs.backgroundColor};color:${cs.color};border:1px solid ${cs.borderTopColor};border-radius:${cs.borderTopLeftRadius};font:menu;`;
view.style.display = "flex"; box.append(view); document.documentElement.append(box); await sleep(500);
"""
BACK = r"""
const b = window.shotBack; if (b) { b.view.style.display = ""; b.parent.insertBefore(b.view, b.next); document.getElementById("trustpanel-popup").remove(); b.p.id = "trustpanel-popup"; window.shotBack = null; }
"""


def shot(f, name):
    if not SHOTS:
        return
    js(f, SHOT + "return 1;")
    f.protocol.call("Marionette:SetContext", {"value": "chrome"})
    try:
        r = f.protocol.call("WebDriver:TakeScreenshot", {"full": False})
    finally:
        f.protocol.call("Marionette:SetContext", {"value": "content"})
        js(f, BACK + "return 1;")
    pathlib.Path(SHOTS).mkdir(parents=True, exist_ok=True)
    (pathlib.Path(SHOTS) / f"{name}.png").write_bytes(base64.b64decode(r["value"]))


def start(t, https, http, ca, extra=None, size=(1280, 800)):
    os.environ["MOZ_HEADLESS_WIDTH"], os.environ["MOZ_HEADLESS_HEIGHT"] = map(str, size)
    prefs = {"browser.shell.checkDefaultBrowser": False, "termsofuse.bypassNotification": True,
             "browser.aboutwelcome.enabled": False, "datareporting.policy.dataSubmissionEnabled": False,
             "network.dns.localDomains": ",".join(NAMES), "network.stricttransportsecurity.preloadlist": False,
             "dom.security.https_first": False, "dom.security.https_first_schemeless": False,
             "security.mixed_content.upgrade_display_content": False, "ui.prefersReducedMotion": 1,
             # Swiftlet's own default (change speed); Marionette alone switches it off.
             "privacy.trackingprotection.enabled": True,
             "urlclassifier.trackingTable.testEntries": "tracker.test",
             "urlclassifier.trackingAnnotationTable.testEntries": "tracker.test,seen.test",
             **(extra or {})}
    f = fb.Firefox(EXE, t, prefs, True)
    f.start()
    f.wait_for_idle_startup()
    f.chrome(f"window.resizeTo({size[0]}, {size[1]})")
    r = js(f, f"""const db = Cc["@mozilla.org/security/x509certdb;1"].getService(Ci.nsIX509CertDB); db.addCertFromBase64("{ca}", "C,,");
await sleep(300); return [Cu.isESModuleLoaded(MODULE), !!$("sitepanel")];""")
    return f, r


def facts(f, https, http, until_date, tmp):
    base = f"https://shop.test:{https}"
    r = js(f, f'await go("{base}/clean"); return [Cu.isESModuleLoaded(MODULE), !!$("sitepanel")];')
    check("nothing of the panel is loaded at start or by opening pages", r == [False, False], r)
    cases = {
        "clean": f"{base}/clean", "http": f"http://shop.test:{http}/plain", "mixed": f"{base}/mixed",
        "trackers": f"{base}/trackers", "ai": f"{base}/ai", "marks": f"{base}/marks",
        "builtin": "about:preferences", "file": (tmp / "note.html").as_uri(),
    }
    (tmp / "note.html").write_text(HTML.format("Note", "A note on this computer"), encoding="utf-8")
    seen = {}
    for name, url in cases.items():
        before = len(asked)
        r = js(f, f'await go("{url}"); const [facts, requests] = await quietly(async () => {{ await open(); const r = read(); await close(); return r; }}); return {{ facts, requests }};')
        seen[name] = r.get("facts") or {}
        loaded = len(asked) - before
        check(f"{name}: the panel asked for nothing (browser requests while open: {len(r.get('requests') or [])})", r.get("requests") == [], r.get("requests"))
        seen[name]["_asked"] = asked[before:before + loaded]
    s = seen
    check("private connection said plainly, with its sentence",
          s["clean"].get("title") == "Private connection" and "can’t read what you send" in (s["clean"].get("sentence") or ""), s["clean"])
    check("clean page: no trackers, said plainly, the switch for the site stays",
          (s["clean"].get("trackers") or {}).get("summary") == "No trackers or ads found here" and s["clean"]["trackers"].get("toggle"), s["clean"].get("trackers"))
    check("clean page: its 2 cookies (the server set 2), with Clear", s["clean"].get("keeps") == "2 cookies on this computer." and s["clean"].get("clear"), s["clean"])
    check("clean page: AI part only offers Mark AI content (no claim), Check this site and Privacy settings there",
          s["clean"].get("ai") == {"services": None, "marks": None, "markSwitch": True, "control": None} and s["clean"].get("check") and s["clean"].get("privacy"), s["clean"])
    check("plain http: said plainly, open lock and 'Not secure' in the address bar",
          s["http"].get("title") == "This site doesn’t use a secure connection" and s["http"].get("icon") == "insecure" and s["http"].get("label") == "Not secure", s["http"])
    check("mixed content: parts not private, warned in the address bar as before",
          s["mixed"].get("title") == "Parts of this page are not private" and s["mixed"].get("icon") == "insecure" and s["mixed"].get("label") == "Not secure"
          and ("shop.test", "/pic.gif") in s["mixed"]["_asked"], s["mixed"])
    tr = s["trackers"]
    hits = {h: sum(1 for x, _ in tr["_asked"] if x == h) for h in ("tracker.test", "ads.test", "seen.test")}
    check("trackers: the server got nothing from the 2 blocked hosts and 1 request from the allowed one", hits == {"tracker.test": 0, "ads.test": 0, "seen.test": 1}, hits)
    k = (tr.get("trackers") or {}).get("kinds") or {}
    check("trackers: 2 blocked, by name and kind (tracking protection and the ad list), the allowed one named",
          (tr.get("trackers") or {}).get("summary") == "Blocked 2 trackers on this site" and
          sorted((k.get("Ads and tracking content") or "").split(", ")) == ["ads.test", "tracker.test"] and k.get("Seen but allowed") == "seen.test"
          and tr["trackers"].get("opens"), tr.get("trackers"))
    ai = s["ai"]
    hosts = sorted({h for h, _ in ai["_asked"] if h.startswith("api.")})
    check("AI services: the page contacted OpenAI and Anthropic (server count), the panel says exactly that",
          hosts == ["api.anthropic.com", "api.openai.com"] and (ai.get("ai") or {}).get("services") == "This page uses: Anthropic, OpenAI.", [hosts, ai.get("ai")])
    check("no AI service named on pages that contacted none",
          all((s[n].get("ai") or {}).get("services") is None for n in ("clean", "trackers", "marks", "mixed")), [s[n].get("ai") for n in s])
    check("Swiftlet's own page: said so, its name label in the address bar, no tracker or cookie part",
          s["builtin"].get("title") == "Swiftlet’s own page" and s["builtin"].get("chicklet") and s["builtin"].get("trackers") is None and s["builtin"].get("keeps") is None, s["builtin"])
    check("a file: said so, a page in the address bar", s["file"].get("title") == "File on this computer" and s["file"].get("icon") == "file", s["file"])
    check("https: a closed lock in the address bar", s["clean"].get("icon") == "lock" and s["clean"].get("label") is None, s["clean"])

    # Details one click deeper: the certificate as the server has it.
    want_until = {time.strftime("%d %B %Y", until_date).lstrip("0"), time.strftime("%B ", until_date) + str(until_date.tm_mday) + time.strftime(", %Y", until_date)}   # by the computer's language
    r = js(f, f"""await go("{base}/clean"); await open(); $("sitepanel-connection").click();
const v = $("trustpanel-securityInformationView"); await until(() => v.hasAttribute("current")); await sleep(600);
const d = pairs($("sitepanel-cert")), honest = text($("sitepanel-honest")), more = shown($("trustpanel-siteinformation-morelink"));
await close(); return {{ d, honest, more }};""")
    d = r.get("d") or {}
    check("details: issued to, issued by, valid until, protocol, as the test certificate says",
          d.get("Issued to") == "shop.test" and d.get("Issued by") == "Sitepanel Test Authority" and d.get("Valid until") in want_until and d.get("Protocol") == "TLS 1.3", [d, sorted(want_until)])
    check("details: a private connection does not mean an honest site; More site information stays",
          "doesn’t show that the site itself is honest" in (r.get("honest") or "") and r.get("more"), r)

    # Mark AI content: off, the quiet row switches it on; then the panel counts the marks.
    r = js(f, f"""await go("{base}/marks"); await open(); const sw = $("sitepanel-ai-markswitch"); await sw.updateComplete;
sw.buttonEl.click(); await sleep(300); const on = Services.prefs.getBoolPref("swiftlet.aimarks.enabled", false); await close(); await sleep(2500);
await open(); const after = read().ai; await close(); return {{ on, after }};""")
    check("Mark AI content switched on from the panel, then the site's AI label counted",
          r.get("on") is True and (r.get("after") or {}).get("marks") == "Marked: 1 item the site labels as AI." and not r["after"].get("markSwitch"), r)
    r = js(f, f"""await go("{base}/clean"); await open(); const a = read().ai; await close(); Services.prefs.setBoolPref("swiftlet.aimarks.enabled", false); return a;""")
    check("marks on but none on the page: nothing to say, no AI part", r is None, r)

    # AI control on: whether an AI app can use this tab.
    r = js(f, f"""Services.prefs.setBoolPref("browser.aicontrol.enabled", true); await sleep(800); await open(); const a = read().ai; await close();
Services.prefs.setBoolPref("browser.aicontrol.enabled", false); return a;""")
    check("AI control on: says AI apps work only in their own tabs, not this one",
          (r or {}).get("control") == "AI control is on. AI apps work only in their own tabs, not in this one.", r)

    # Closed costs nothing: the panel is not redrawn while closed.
    r = js(f, f"""await go("{base}/trackers"); await open(); await close(); const before = $("sitepanel-trackers-kinds").textContent;
await go("{base}/clean"); await sleep(1500); return [before, $("sitepanel-trackers-kinds").textContent];""")
    check("a closed panel is not redrawn when the page changes", isinstance(r, list) and r[0] == r[1] and "tracker.test" in r[0], r)

    # Tracking protection off for the site: as visible as before.
    r = js(f, f"""await go("{base}/trackers"); await open(); $("trustpanel-toggle").click();
await until(() => !gBrowser.selectedBrowser.webProgress.isLoadingDocument && popup().state != "open", 15000); await sleep(1500);
const icon = read().icon, cls = [...$("trust-icon-container").classList]; await open(); const t = read().trackers; $("trustpanel-toggle").click();
await sleep(2500); await close(); return {{ icon, cls, t }};""")
    check("protection off for a site: the struck-through shield in the address bar, said in the panel",
          (r or {}).get("icon") == "trust-icon-disabled" and "inactive" in r.get("cls", []) and (r.get("t") or {}).get("summary") == "Tracking protection is off on this site", r)


LOOK = r"""
const rgba = s => { let m = s.match(/rgba?\(([^)]+)\)/); if (m) { const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p[3] ?? 1]; }
  m = s.match(/color\(srgb ([^)]+)\)/); if (m) { const p = m[1].split(/[ /]+/).filter(Boolean).map(Number); return [p[0] * 255, p[1] * 255, p[2] * 255, p[3] ?? 1]; } return [0, 0, 0, 0]; };
const parentOf = e => e.assignedSlot ?? e.parentElement ?? e.getRootNode()?.host ?? null;
const over = (top, under) => [0, 1, 2].map(i => top[i] * top[3] + under[i] * (1 - top[3])).concat(1);
const dark = matchMedia("(prefers-color-scheme: dark)").matches;
function background(e) { const layers = []; for (let n = e; n; n = parentOf(n)) { if (n.nodeType != 1) continue; const c = rgba(getComputedStyle(n).backgroundColor);
  if (c[3] > 0) layers.push(c); if (c[3] >= 1) break; }
  const part = popup().shadowRoot?.querySelector('[part~="content"]'); let bg = part && e.closest("#trustpanel-popup") ? rgba(getComputedStyle(part).backgroundColor) : (dark ? [28, 27, 34, 1] : [255, 255, 255, 1]);
  if (bg[3] < 1) bg = over(bg, dark ? [28, 27, 34, 1] : [255, 255, 255, 1]); for (const l of layers.reverse()) bg = over(l, bg); return bg; }
const lum = c => { const f = v => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
const ratio = (a, b) => { const x = lum(a), y = lum(b); return Math.round((Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05) * 100) / 100; };
function inspect(root) {
  const out = { low: [], icons: [], corners: [], overflow: [] };
  const all = [root, ...root.querySelectorAll("*")].filter(e => shown(e));
  for (const e of all) {
    const s = getComputedStyle(e);
    const own = [...e.childNodes].some(n => n.nodeType == 3 && n.textContent.trim());
    if (own && !e.closest("[disabled]")) { const c = ratio(rgba(s.color), background(e)); if (c < 4.5) out.low.push(`${e.id || e.className || e.localName} ${c}`); }
    if (e.classList.contains("sitepanel-icon")) out.icons.push(ratio(rgba(s.fill), background(e)));
    const rad = Math.max(...["borderTopLeftRadius", "borderBottomRightRadius"].map(k => parseFloat(s[k]) || 0));
    if (rad > 4 && Math.min(e.getBoundingClientRect().width, e.getBoundingClientRect().height) > 8) out.corners.push(`${e.id || e.localName} ${rad}`);
    if (e.scrollWidth > e.clientWidth + 1 && s.overflowX != "visible" && e.clientWidth) out.overflow.push(e.id || e.localName);
  }
  return out;
}
"""


def look(f, https, http, mode, tmp):
    base = f"https://shop.test:{https}"
    out = {}
    for name, url in (("trackers", f"{base}/trackers"), ("http", f"http://shop.test:{http}/plain"), ("ai", f"{base}/ai")):
        r = js(f, LOOK + f"""await go("{url}"); await open(); const main = inspect($("trustpanel-popup-mainView"));
const bar = $("trust-icon"), barRatio = ratio(rgba(getComputedStyle(bar).fill), background(bar));
const items = [...$("trustpanel-popup-mainView").querySelectorAll("button, toolbarbutton, moz-toggle")].filter(shown);
const tops = items.map(e => Math.round(e.getBoundingClientRect().top)); const ids = items.map(e => e.id);
const cs = getComputedStyle($("sitepanel-connection")), rtl = cs.direction, arrow = cs.backgroundPositionX + " " + cs.backgroundImage;
const pr = popup().getBoundingClientRect();
return {{ main, barRatio, tops, ids, rtl, arrow, fits: pr.left >= 0 && pr.right <= innerWidth + 1, width: Math.round(pr.width) }};""")
        out[name] = r
        shot(f, f"{name}-{mode}")
        js(f, "await close(); return 1;")
    for name, r in out.items():
        m = r.get("main") or {}
        check(f"{mode} {name}: text contrast at least 4.5:1", not m.get("low"), m.get("low"))
        check(f"{mode} {name}: icons at least 3:1 (panel and address bar)", all(x >= 3 for x in m.get("icons", [0])) and m.get("icons") and r.get("barRatio", 0) >= 3, [m.get("icons"), r.get("barRatio")])
        check(f"{mode} {name}: no corner over 4 px, nothing cut off", not m.get("corners") and not m.get("overflow"), [m.get("corners"), m.get("overflow")])
        check(f"{mode} {name}: keyboard order is top to bottom", r.get("tops") == sorted(r.get("tops") or [1, 0]) and r.get("ids") and r["ids"][0] == "sitepanel-connection", r.get("ids"))
        check(f"{mode} {name}: the panel fits in the window", r.get("fits"), r.get("width"))
    return out


def keyboard(f, https):
    # Real Tab presses, sent to whatever has the focus (as a keyboard does). Enter itself is
    # PanelMultiView's: it clicks the selected row at its place on screen, which a headless
    # pop-up does not receive, so the test checks that the panel selects the row for it.
    r = js(f, f"""await go("https://shop.test:{https}/trackers"); await open();
const tip = Cc["@mozilla.org/text-input-processor;1"].createInstance(Ci.nsITextInputProcessor); tip.beginInputTransactionForTests(window);
const press = key => {{ const e = new KeyboardEvent("", {{ key, code: key, keyCode: 9 }}); tip.keydown(e); tip.keyup(e); }};
const order = []; for (let i = 0; i < 9 && order.length < 7; i++) {{ press("Tab"); await sleep(120); const a = document.activeElement; if (a && popup().contains(a)) order.push(a.id); }}
const {{ PanelView }} = ChromeUtils.importESModule("moz-src:///browser/components/customizableui/PanelMultiView.sys.mjs");
while (document.activeElement?.id != "sitepanel-connection" && order.length < 30) {{ press("Tab"); await sleep(120); order.push(document.activeElement?.id); }}
const selected = PanelView.forNode($("trustpanel-popup-mainView")).selectedElement?.id;
const want = [...$("trustpanel-popup-mainView").querySelectorAll("button, toolbarbutton, moz-toggle")].filter(e => shown(e) && !e.disabled).map(e => e.id);
await close(); return {{ order: order.slice(0, want.length + 1), selected, want }};""")
    order = (r or {}).get("order") or []
    want = (r or {}).get("want") or []
    check("keyboard: Tab goes through every control of the panel once, top to bottom, then starts again",
          want[:3] == ["sitepanel-connection", "sitepanel-trackers-summary", "trustpanel-toggle"] and order == want + want[:1], [order, want])
    check("keyboard: the focused row is the one Enter activates", (r or {}).get("selected") == "sitepanel-connection", r)


def serve(port, tls=None):
    s = ThreadingHTTPServer(("127.0.0.1", port), Site)
    s.daemon_threads = True
    if tls:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(tls / "site.pem", tls / "site.key")
        s.socket = ctx.wrap_socket(s.socket, server_side=True)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


with tempfile.TemporaryDirectory(prefix="sitepanel-", ignore_cleanup_errors=True) as tmp:
    tmp = pathlib.Path(tmp).resolve()
    ca, until_date = certificates(tmp)
    plain = serve(int(os.environ.get("FFP_PORT_SERVER", "0")))
    secure = serve(int(os.environ.get("FFP_PORT_AUX", "0")), tmp)
    http, https = plain.server_address[1], secure.server_address[1]
    Site.PAGES = pages(https, http)
    runs = [("light", {"ui.systemUsesDarkTheme": 0}, (1280, 800)), ("dark", {"ui.systemUsesDarkTheme": 1}, (1280, 800))]
    if PART in ("look", "all"):
        runs.append(("rtl-contrast-narrow", {"ui.systemUsesDarkTheme": 0, "intl.l10n.pseudo": "bidi", "ui.useAccessibilityTheme": 1}, (520, 700)))
    for i, (mode, extra, size) in enumerate(runs):
        prof = tmp / f"p{i}"
        prof.mkdir()
        f, r = start(prof, https, http, ca, extra, size)
        try:
            check(f"{mode}: started, nothing of the panel loaded", r == [False, False], r)
            if i == 0 and PART == "debug":
                print(json.dumps(js(f, os.environ["DEBUG_JS"].replace("BASE", f"https://shop.test:{https}")), indent=1))
                break
            if i == 0 and PART in ("facts", "all"):
                facts(f, https, http, until_date, tmp)
            if PART in ("look", "all") or SHOTS:
                out = look(f, https, http, mode, tmp)
                if mode.startswith("rtl"):
                    t = out.get("trackers") or {}
                    check("right to left: the panel and its arrows follow the direction", t.get("rtl") == "rtl" and "arrow-left" in str(t.get("arrow")) and not str(t.get("arrow")).startswith("right"), t)
                if i == 0:
                    keyboard(f, https)
            if SHOTS:
                base = f"https://shop.test:{https}"
                for name, url in (("clean", f"{base}/clean"), ("mixed", f"{base}/mixed"), ("marks", f"{base}/marks"), ("builtin", "about:preferences")):
                    js(f, f'await go("{url}"); await open(); return 1;')
                    shot(f, f"{name}-{mode}")
                    js(f, "await close(); return 1;")
                js(f, f'await go("{base}/clean"); await open(); $("sitepanel-connection").click(); await until(() => $("trustpanel-securityInformationView").hasAttribute("current")); await sleep(500); return 1;')
                shot(f, f"details-{mode}")
                js(f, f'await close(); await go("{base}/trackers"); await open(); $("sitepanel-trackers-summary").click(); await until(() => $("trustpanel-blockerView").hasAttribute("current")); await sleep(500); return 1;')
                shot(f, f"trackers-details-{mode}")
                js(f, "await close(); return 1;")
        finally:
            f.close()
    plain.shutdown()
    secure.shutdown()
print(f"\n{'all passed' if not bad else f'{bad} failed'}")
sys.exit(1 if bad else 0)
