# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Partner/service removal measurements (partner agent). Reuses lm.py from the lean
agent (copied here) for launch, proxy, snapshots. Network is blocked: every
internet request goes to a local proxy that answers 502 and logs the host.

  python -B pm.py inv VARIANT TAG [--cold] [--prefs JSON]   inventory run: all scenarios, network log
  python -B pm.py idle VARIANT MINUTES                      idle run, CPU + requests every 60 s
  python -B pm.py ab ROUNDS SPEC...                         alternating pairs, SPEC = name (see SPECS)
"""
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import json, os, shutil, statistics as st, threading, time, traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from contextlib import contextmanager
from pathlib import Path
import lm

ROOT = Path((__import__("os").environ["FFP_TESTWORK"] + r""))
lm.ROOT = ROOT
lm.TMP = ROOT / "tmp"
lm.RES = ROOT / "results"
lm.VARIANTS = {
    "official": ROOT / "official" / "firefox.exe",
    "lean": ROOT / "lean-ff" / "firefox.exe",
    "partner": ROOT / "firefox" / "firefox.exe",
    "partner0": ROOT / "firefox-p0" / "firefox.exe",  # partner before the remote-settings changes
}
lm.VARIANTS["under-test"] = Path(__import__("os").environ["FFP_FIREFOX"]) / ("firefox.exe" if __import__("os").name == "nt" else "firefox")  # set by tests/runner.py
RES = ROOT / "results"
TRACKER_HOSTS = ["www.google-analytics.com", "www.googletagmanager.com", "securepubads.g.doubleclick.net",
                 "connect.facebook.net", "static.ads-twitter.com"]
lm.LOCAL = lm.LOCAL + "," + ",".join(TRACKER_HOSTS)

# Realistic browser: Marionette's "recommended" test prefs switch off safe browsing,
# push, captive portal, region, Merino, tracking protection... so turn them off.
REAL = {"remote.prefs.recommended": False, "termsofuse.bypassNotification": True,
        "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
        "browser.shell.checkDefaultBrowser": False, "browser.download.panel.shown": True,
        "browser.download.alwaysOpenPanel": False, "browser.download.folderList": 2,
        "browser.download.dir": __import__("os").path.join(__import__("os").environ["FFP_TESTWORK"], "tmp", "dl"), "browser.download.useDownloadDir": True}
_base_prefs = lm.prefs


def prefs(port):
    p = _base_prefs(port)
    p["network.proxy.no_proxies_on"] = "localhost, 127.0.0.1, .test, " + ", ".join(TRACKER_HOSTS)
    p.update(REAL)
    return p


lm.prefs = prefs


def wait_mem12():
    """Brief: 12 GB free memory or more before each run."""
    t = time.monotonic()
    while lm.free_gb() < float(__import__("os").environ.get("FFP_MIN_FREE_GB") or 12) and time.monotonic() - t < 900:
        time.sleep(5)
    return round(lm.free_gb(), 1)


lm.wait_mem = wait_mem12

# ---------------------------------------------------------------- local pages
EXE = b"MZ" + os.urandom(60000)
LOGIN = b"""<!doctype html><meta charset=utf-8><title>Sign in</title><form id=f method=post action=/done>
<input id=u name=username autocomplete=username><input id=p type=password name=password autocomplete=current-password>
<button id=b>Sign in</button></form>"""
DRM = b"""<!doctype html><meta charset=utf-8><title>DRM</title><video id=v></video><script>
window.drm = navigator.requestMediaKeySystemAccess('com.widevine.alpha',[{initDataTypes:['cenc'],
 videoCapabilities:[{contentType:'video/mp4; codecs="avc1.42E01E"'}]}]).then(()=>'ok',e=>String(e));
</script>"""
NOTIFY = b"""<!doctype html><meta charset=utf-8><title>Notify</title><script>
window.np = Notification.permission;
window.sw = navigator.serviceWorker ? 'sw' : 'none';
</script>"""


def tracker_page(port):
    s = "".join(f"<script async src='http://{h}:{port}/t.js?{i}'></script><img src='http://{h}:{port}/p.gif?{i}'>"
                for i, h in enumerate(TRACKER_HOSTS))
    body = "".join(f"<p>Paragraph {k} of readable article text that the person wants to see first.</p>" for k in range(300))
    return (f"<!doctype html><meta charset=utf-8><title>Article</title>{s}<h1>Article</h1>{body}"
            f"<img src='/img.gif'>").encode()


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send(self, ctype, data, extra=()):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        self.send("text/html", b"<!doctype html><title>Done</title><p>Signed in")

    def do_GET(self):
        p = self.path.split("?")[0]
        port = self.server.server_address[1]
        if p == "/login":
            self.send("text/html; charset=utf-8", LOGIN)
        elif p == "/drm":
            self.send("text/html; charset=utf-8", DRM)
        elif p == "/notify":
            self.send("text/html; charset=utf-8", NOTIFY)
        elif p == "/dl/setup.exe":
            self.send("application/octet-stream", EXE, [("Content-Disposition", "attachment; filename=setup.exe")])
        elif p == "/article":
            self.send("text/html; charset=utf-8", tracker_page(port))
        elif p == "/t.js":
            self.send("text/javascript", b"window.t=(window.t||0)+1;" + b"//" + b"x" * 30000)
        elif p in ("/p.gif", "/img.gif"):
            self.send("image/gif", b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;")
        else:
            self.send("text/html; charset=utf-8", b"<!doctype html><title>Page</title><p>Local page")


@contextmanager
def serve():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield srv.server_address[1]
    finally:
        srv.shutdown()


# ---------------------------------------------------------------- network log in chrome
NETLOG = """
const w = Services.wm.getMostRecentWindow("navigator:browser");
if (!w.__netlog) {
  const log = w.__netlog = [];
  const t0 = Date.now();
  const rec = (subject, topic) => {
    try {
      const ch = subject.QueryInterface(Ci.nsIHttpChannel);
      const li = ch.loadInfo;
      const tp = li && li.triggeringPrincipal;
      const sys = !tp || tp.isSystemPrincipal || /^(moz-extension|about|chrome|resource)/.test(tp.originNoSuffix || "") ;
      const u = ch.URI.spec;
      if (/^https?:\\/\\/(127\\.0\\.0\\.1|localhost)/.test(u) && !sys) { if (topic != "s") return; }
      let tim = null;
      if (topic == "s") { try { const tc = ch.QueryInterface(Ci.nsITimedChannel); tim = [tc.asyncOpenTime, tc.responseEnd]; } catch (e) {} }
      log.push({t: Date.now(), k: topic, u: u.slice(0, 300), m: ch.requestMethod, sys,
                tp: tp ? (tp.originNoSuffix || "").slice(0, 80) : "", ct: li ? li.externalContentPolicyType : -1,
                st: topic == "s" ? ch.status : 0, cls: ch.QueryInterface(Ci.nsIClassifiedChannel).classificationFlags || 0,
                tm: tim ? (tim[1] && tim[0] ? Math.round((tim[1] - tim[0]) / 1000) : null) : null});
    } catch (e) {}
  };
  const o = {observe(s, topic) { rec(s, topic == "http-on-modify-request" ? "o" : "s"); }};
  Services.obs.addObserver(o, "http-on-modify-request");
  Services.obs.addObserver(o, "http-on-stop-request");
  w.__netobs = o;
  // websockets (push) do not pass through http observers after upgrade; log push state
}
return true;
"""
NETDUMP = "const w = Services.wm.getMostRecentWindow('navigator:browser'); return (w.__netlog||[]).splice(0);"

URLBAR = """
const done = arguments[arguments.length - 1];
const [text] = arguments;
const w = Services.wm.getMostRecentWindow("navigator:browser");
const out = [];
(async () => {
  w.gURLBar.focus();
  for (let i = 1; i <= text.length; i++) {
    const s = text.slice(0, i);
    const t0 = ChromeUtils.now();
    let first = null;
    const fin = new Promise(res => {
      const l = {onQueryResults(ctx) { if (first === null) first = ChromeUtils.now() - t0; },
                 onQueryFinished(ctx) { w.gURLBar.controller.removeListener(l); res(ctx); }};
      w.gURLBar.controller.addListener(l);
    });
    w.gURLBar.search(s);
    const ctx = await fin;
    out.push({s, first_ms: first, done_ms: ChromeUtils.now() - t0, n: ctx.results.length,
              kinds: ctx.results.map(r => r.providerName).join(",")});
    await new Promise(r => w.setTimeout(r, 120));
  }
  done(out);
})().catch(e => done(String(e)));
"""
URLBAR_ENTER = """
const w = Services.wm.getMostRecentWindow("navigator:browser");
w.gURLBar.value = arguments[0];
w.gURLBar.handleCommand();
return true;
"""
DOWNLOAD = """
const done = arguments[arguments.length - 1];
const [url, dir] = arguments;
const { Downloads } = ChromeUtils.importESModule("resource://gre/modules/Downloads.sys.mjs");
(async () => {
  const list = await Downloads.getList(Downloads.ALL);
  const t0 = ChromeUtils.now();
  const p = new Promise(res => list.addView({onDownloadChanged(d) { if (d.stopped) res(d); }}));
  const w = Services.wm.getMostRecentWindow("navigator:browser");
  w.gBrowser.selectedBrowser.loadURI(Services.io.newURI(url), {triggeringPrincipal: Services.scriptSecurityManager.createNullPrincipal({})});
  const d = await Promise.race([p, new Promise(r => w.setTimeout(() => r(null), 30000))]);
  done(d ? {ms: ChromeUtils.now() - t0, succeeded: d.succeeded, error: d.error ? String(d.error.message || d.error) : null,
            reputation: d.error && d.error.reputationCheckVerdict || null, target: d.target.path} : {ms: null});
})().catch(e => done(String(e)));
"""
PUSHSTATE = """
let out = {};
try { out.push_conn = Services.prefs.getBoolPref("dom.push.connection.enabled"); } catch (e) {}
try { const ws = Cc["@mozilla.org/push/Service;1"]; out.push = !!ws; } catch (e) {}
return out;
"""


def chrome_args(ff, source, args, asynchronous=True, timeout=30):
    ff.protocol.call("Marionette:SetContext", {"value": "chrome"})
    try:
        ff.protocol.call("WebDriver:SetTimeouts", {"script": int(timeout * 1000)})
        name = "WebDriver:ExecuteAsyncScript" if asynchronous else "WebDriver:ExecuteScript"
        return ff.protocol.call(name, {"script": source, "args": list(args)}, timeout=timeout + 5)["value"]
    finally:
        ff.protocol.call("Marionette:SetContext", {"value": "content"})


def summarize_requests(proxy_rows, net):
    hosts = {}
    for t, m, h in proxy_rows:
        hosts.setdefault(h, 0)
        hosts[h] += 1
    return hosts


def inv(variant, tag, cold, extra):
    """Inventory: start, 90 s, then each scenario with its own window of network log."""
    proxy = lm.Proxy()
    out = {"variant": variant, "tag": tag, "cold": cold, "extra": extra, "phases": []}
    with serve() as port:
        prof = None
        if cold:
            lm.TMP.mkdir(parents=True, exist_ok=True)
            prof = lm.TMP / f"cold-{variant}-{int(time.time())}"
            prof.mkdir()
        out["free_gb"] = lm.wait_mem()
        t0 = time.time()
        ff = lm.launch(variant, proxy, f"http://127.0.0.1:{port}/startup", profile=prof, extra_prefs=extra)
        try:
            ff.chrome(NETLOG)
            out["connect_s"] = round(time.time() - t0, 2)
            out["paint_ms"] = round(ff.first_paint())
            ff.wait_for_idle_startup()
            out["ready_ms"] = round(time.time() * 1000 - ff.launch_epoch_ms)

            def phase(name, start):
                time.sleep(0.2)
                rows = [(round(t - t0, 2), m, h) for t, m, h in proxy.take(start)]
                net = ff.chrome(NETDUMP)
                snap = lm.snapshot(ff)
                out["phases"].append({"name": name, "proxy": rows, "net": net, "snap": {k: snap[k] for k in ("n", "private_mb", "ram_mb", "cpu_s")},
                                      "main": lm.main_thread_ms(ff)})
                print(name, len(rows), "proxy", len(net), "net", snap["private_mb"], flush=True)

            while time.time() < t0 + 90:
                time.sleep(0.5)
            phase("start+90s", t0)
            # urlbar search typing
            s = time.time()
            out["urlbar"] = chrome_args(ff, URLBAR, ["weather in paris"], timeout=60)
            ff.chrome(URLBAR_ENTER.replace("arguments[0]", json.dumps("weather in paris")))
            time.sleep(3)
            phase("urlbar-search", s)
            # open a page (news) and an article with tracker scripts
            s = time.time()
            ff.navigate(f"http://127.0.0.1:{port}/article")
            out["article"] = ff.completed_page(f"http://127.0.0.1:{port}/article")
            time.sleep(2)
            phase("page", s)
            # download
            s = time.time()
            out["download"] = chrome_args(ff, DOWNLOAD, [f"http://127.0.0.1:{port}/dl/setup.exe", ""], timeout=40)
            time.sleep(2)
            phase("download", s)
            # sign-in form
            s = time.time()
            ff.navigate(f"http://127.0.0.1:{port}/login")
            ff.script("document.getElementById('u').value='person@example.test';"
                      "document.getElementById('p').value='not-a-real-pass-1';"
                      "document.getElementById('f').requestSubmit(); return 1;")
            time.sleep(4)
            phase("sign-in", s)
            # DRM video
            s = time.time()
            ff.navigate(f"http://127.0.0.1:{port}/drm")
            time.sleep(6)
            try:
                out["drm"] = ff.script("return window.drm && window.drm.then ? 'pending' : String(window.drm);")
            except Exception as e:
                out["drm"] = repr(e)
            phase("drm-video", s)
            # notifications page
            s = time.time()
            ff.navigate(f"http://127.0.0.1:{port}/notify")
            time.sleep(3)
            phase("notifications", s)
            out["errors"] = ff.chrome(lm.ERRORS)[:60]
        finally:
            lm.finish(ff)
            if prof:
                shutil.rmtree(prof, ignore_errors=True)
    lm.write(RES / "inv" / f"{tag}.json", out)


def idle(variant, minutes, extra, tag):
    proxy = lm.Proxy()
    out = {"variant": variant, "extra": extra, "series": []}
    with serve() as port:
        out["free_gb"] = lm.wait_mem()
        t0 = time.time()
        ff = lm.launch(variant, proxy, f"http://127.0.0.1:{port}/startup", extra_prefs=extra)
        try:
            ff.chrome(NETLOG)
            ff.wait_for_idle_startup()
            net = []
            while time.time() < t0 + 60 * minutes + 30:
                time.sleep(60)
                s = lm.snapshot(ff)
                net += ff.chrome(NETDUMP)
                out["series"].append({"t": round(time.time() - t0), "cpu_s": s["cpu_s"], "private_mb": s["private_mb"],
                                      "ram_mb": s["ram_mb"], "n": s["n"], "main": lm.main_thread_ms(ff).get("main_cpu_ms"),
                                      "req": len(proxy.take(t0))})
                lm.write((RES2 if tag.startswith("r2-") else RES) / "idle" / f"{tag}.json", out)
            out["proxy"] = [(round(t - t0, 2), m, h) for t, m, h in proxy.take(t0)]
            out["net"] = net
        finally:
            lm.finish(ff)
    lm.write((RES2 if tag.startswith("r2-") else RES) / "idle" / f"{tag}.json", out)
    print(tag, out["series"][0], out["series"][-1])



GROUPS = {
    "base": ({}, None, None),
    "serp": ({}, None, "serp"),
    "netsvc": ({"network.captive-portal-service.enabled": False, "network.connectivity-service.enabled": False,
                "browser.region.update.enabled": False, "browser.region.network.url": "", "browser.search.region": "US",
                "dom.push.connection.enabled": False, "extensions.getAddons.cache.enabled": False,
                "extensions.systemAddon.update.enabled": False, "media.gmp-manager.updateEnabled": False,
                "ui.new-webcompat-reporter.enabled": False}, None, None),
    "rsoff": ({}, {"MOZ_REMOTE_SETTINGS_DISABLED": "1"}, None),
    "suggestoff": ({"browser.search.suggest.enabled": False}, None, None),
    "sboff": ({"browser.safebrowsing.malware.enabled": False, "browser.safebrowsing.phishing.enabled": False,
               "browser.safebrowsing.blockedURIs.enabled": False, "browser.safebrowsing.downloads.enabled": False,
               "browser.safebrowsing.downloads.remote.enabled": False, "browser.safebrowsing.update.enabled": False}, None, None),
    "etpoff": ({"privacy.trackingprotection.annotate_channels": False, "privacy.trackingprotection.socialtracking.enabled": False,
                "privacy.trackingprotection.cryptomining.enabled": False, "privacy.trackingprotection.fingerprinting.enabled": False,
                "privacy.trackingprotection.emailtracking.enabled": False}, None, None),
    "tailoff": ({"network.http.tailing.enabled": False}, None, None),
}
# Bisect on the partner build: put a group of partner settings back to Mozilla's value.
GROUPS["rv_net"] = ({"network.captive-portal-service.enabled": True, "network.connectivity-service.enabled": True,
                     "browser.region.update.enabled": True,
                     "browser.region.network.url": "https://location.services.mozilla.com/v1/country?key=%MOZILLA_API_KEY%"}, None, None)
GROUPS["rv_push"] = ({"dom.push.connectOnlyWithSubscriptions": False}, None, None)
GROUPS["rv_misc"] = ({"services.settings.partner.skip": "", "browser.search.partnerCodes": True, "media.gmp-manager.onlyWhenUsed": False,
                      "extensions.getAddons.cache.enabled": True, "extensions.systemAddon.update.enabled": True,
                      "ui.new-webcompat-reporter.enabled": True, "browser.uitour.enabled": True,
                      "signon.firefoxRelay.feature": "available", "browser.topsites.contile.enabled": True}, None, None)
GROUPS["remove"] = ({**GROUPS["netsvc"][0]}, None, "serp")

HOOKS = {"serp": """
const { SearchSERPTelemetry } = ChromeUtils.importESModule("moz-src:///browser/components/search/SearchSERPTelemetry.sys.mjs");
try { SearchSERPTelemetry.uninit(); } catch (e) {}
try { ChromeUtils.unregisterWindowActor("SearchSERPTelemetry"); } catch (e) { return String(e); }
return true;"""}

FCP = """const n = performance.getEntriesByType('navigation')[0];
const f = performance.getEntriesByName('first-contentful-paint')[0];
return {load: n.loadEventEnd, dcl: n.domContentLoadedEventEnd, fcp: f ? f.startTime : null};"""


def med(xs):
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 1) if xs else None


def trial(variant, group, port, p11):
    import sites  # noqa
    gprefs, genv, hook = GROUPS[group]
    proxy = lm.Proxy()
    rec = {"variant": variant, "group": group, "free_gb": lm.wait_mem()}
    t0 = time.time()
    url = f"http://127.0.0.1:{port}/startup"
    ff = lm.launch(variant, proxy, url, env=genv, extra_prefs=gprefs)
    try:
        rec["paint_ms"] = round(ff.first_paint())
        rec["page_ms"] = round(ff.completed_page(url)["end_epoch_ms"] - ff.launch_epoch_ms)
        ff.wait_for_idle_startup()
        rec["ready_ms"] = round(time.time() * 1000 - ff.launch_epoch_ms)
        if hook:
            rec["hook"] = ff.chrome(HOOKS[hook])
        while time.time() < t0 + 45:
            time.sleep(0.5)
        rec["main45"] = lm.main_thread_ms(ff).get("main_cpu_ms")
        s45 = lm.snapshot(ff)
        rec["mem45"] = s45["private_mb"]; rec["ram45"] = s45["ram_mb"]; rec["cpu45"] = s45["cpu_s"]; rec["n45"] = s45["n"]
        rec["req45"] = len(proxy.take(t0))
        keys = chrome_args(ff, URLBAR, ["weather in paris"], timeout=60)
        rec["key_first"] = med([k["first_ms"] for k in keys]) if isinstance(keys, list) else None
        rec["key_done"] = med([k["done_ms"] for k in keys]) if isinstance(keys, list) else None
        rec["keys"] = keys
        ff.chrome("const w = Services.wm.getMostRecentWindow('navigator:browser'); w.gURLBar.view.close(); w.gURLBar.blur(); return 1;")
        arts = []
        for i in range(4):
            m0 = lm.main_thread_ms(ff).get("main_cpu_ms", 0)
            ff.navigate(f"http://127.0.0.1:{port}/article?{i}")
            ff.completed_page(f"http://127.0.0.1:{port}/article?{i}")
            time.sleep(0.3)
            a = ff.script(FCP)
            a["parent_main"] = round(lm.main_thread_ms(ff).get("main_cpu_ms", 0) - m0, 1)
            arts.append(a)
        rec["arts"] = arts
        rec["art_load"] = med([a["load"] for a in arts[1:]])
        rec["art_fcp"] = med([a["fcp"] for a in arts[1:]])
        rec["art_parent"] = med([a["parent_main"] for a in arts[1:]])
        c0 = lm.snapshot(ff)["cpu_s"]
        m0 = lm.main_thread_ms(ff).get("main_cpu_ms", 0)
        ff.navigate(f"http://127.0.0.1:{p11}/news/")
        tm = ff.completed_page(f"http://127.0.0.1:{p11}/news/")
        rec["news_load"] = round(tm["duration_ms"])
        rec["news_fcp"] = ff.script(FCP)["fcp"]
        time.sleep(1)
        rec["news_parent"] = round(lm.main_thread_ms(ff).get("main_cpu_ms", 0) - m0, 1)
        rec["news_cpu"] = round((lm.snapshot(ff)["cpu_s"] - c0) * 1000)
        time.sleep(3)
        i0 = lm.snapshot(ff)["cpu_s"]
        time.sleep(30)
        s = lm.snapshot(ff)
        rec["idle30_cpu_ms"] = round((s["cpu_s"] - i0) * 1000)
        rec["mem_end"] = s["private_mb"]; rec["ram_end"] = s["ram_mb"]; rec["n_end"] = s["n"]
        rows = proxy.take(t0)
        rec["req_total"] = len(rows)
        rec["hosts"] = sorted({h for _, _, h in rows})
    finally:
        try:
            lm.finish(ff)
        except Exception as e:  # official: a helper (pingsender) can outlive the browser by a moment
            rec["cleanup_warning"] = repr(e)[:200]
            time.sleep(3)
        proxy.server.shutdown()
    return rec


def ab(n, specs, tag):
    import sites, ffbench_content as fc  # noqa
    out = (RES2 if tag.startswith("r2-") else RES) / "ab" / f"{tag}.json"
    trials = json.loads(out.read_text()) if out.exists() else []
    r0 = 1 + max([t["round"] for t in trials], default=-1)
    with serve() as port:
        with sites.serve11(sites.fixtures(lambda k: f"http://ads{k}.test:{port}")) as p11:
            for r in range(r0, r0 + n):
                order = specs[r % len(specs):] + specs[:r % len(specs)]
                if r % 2:
                    order = order[::-1]
                for spec in order:
                    v, g = spec.split(":") if ":" in spec else (spec, "base")
                    try:
                        rec = trial(v, g, port, p11)
                    except Exception as e:
                        rec = {"variant": v, "group": g, "error": repr(e), "trace": traceback.format_exc()[-1500:]}
                    rec["spec"] = spec; rec["round"] = r; rec["t"] = time.time()
                    trials.append(rec)
                    lm.write(out, trials)
                    print(r, spec, {k: rec.get(k) for k in ("paint_ms", "page_ms", "ready_ms", "mem45", "key_done", "art_load", "news_load", "idle30_cpu_ms", "req_total", "error")}, flush=True)


RES2 = ROOT / "results2"


def qtrial(variant, group, port, p11):
    """Quick trial: start-up times, then the news page and the article, then close."""
    gprefs, genv, hook = GROUPS[group]
    proxy = lm.Proxy()
    rec = {"variant": variant, "group": group, "free_gb": lm.wait_mem(), "pc_cpu": lm.quiet_cpu()}
    t0 = time.time()
    url = f"http://127.0.0.1:{port}/startup"
    ff = lm.launch(variant, proxy, url, env=genv, extra_prefs=gprefs)
    try:
        rec["paint_ms"] = round(ff.first_paint())
        rec["page_ms"] = round(ff.completed_page(url)["end_epoch_ms"] - ff.launch_epoch_ms)
        ff.wait_for_idle_startup()
        rec["ready_ms"] = round(time.time() * 1000 - ff.launch_epoch_ms)
        rec["main_ready"] = lm.main_thread_ms(ff).get("main_cpu_ms")
        rec["info"] = lm.startup_times(ff)
        time.sleep(2)
        news = []
        for i in range(3):
            u = f"http://127.0.0.1:{p11}/news/"
            ff.navigate(u)
            tm = ff.completed_page(u)
            news.append({"load": round(tm["duration_ms"]), "fcp": ff.script(FCP)["fcp"]})
            time.sleep(0.5)
        rec["news"] = news
        rec["news_load"] = med([n["load"] for n in news])
        rec["news_fcp"] = med([n["fcp"] for n in news])
        arts = []
        for i in range(3):
            ff.navigate(f"http://127.0.0.1:{port}/article?{i}")
            ff.completed_page(f"http://127.0.0.1:{port}/article?{i}")
            arts.append(ff.script(FCP))
        rec["art_load"] = med([a["load"] for a in arts])
        rec["main_end"] = lm.main_thread_ms(ff).get("main_cpu_ms")
        rec["req"] = len(proxy.take(t0))
    finally:
        try:
            lm.finish(ff)
        except Exception as e:  # official: a helper (pingsender) can outlive the browser by a moment
            rec["cleanup_warning"] = repr(e)[:200]
            time.sleep(3)
        proxy.server.shutdown()
    return rec


def quick(n, specs, tag):
    import sites  # noqa
    out = RES2 / "ab" / f"{tag}.json"
    trials = json.loads(out.read_text()) if out.exists() else []
    r0 = 1 + max([t["round"] for t in trials], default=-1)
    with serve() as port:
        with sites.serve11(sites.fixtures(lambda k: f"http://ads{k}.test:{port}")) as p11:
            for r in range(r0, r0 + n):
                order = specs[r % len(specs):] + specs[:r % len(specs)]
                if r % 2:
                    order = order[::-1]
                for spec in order:
                    v, g = spec.split(":") if ":" in spec else (spec, "base")
                    try:
                        rec = qtrial(v, g, port, p11)
                    except Exception as e:
                        rec = {"variant": v, "group": g, "error": repr(e), "trace": traceback.format_exc()[-1500:]}
                    rec["spec"] = spec; rec["round"] = r; rec["t"] = time.time()
                    trials.append(rec)
                    lm.write(out, trials)
                    print(r, spec, {k: rec.get(k) for k in ("paint_ms", "page_ms", "ready_ms", "main_ready", "news_load", "art_load", "req", "error")}, flush=True)


if __name__ == "__main__":
    a = [x for x in sys.argv[1:]]
    extra = json.loads(a[a.index("--prefs") + 1]) if "--prefs" in a else None
    if a[0] == "inv":
        inv(a[1], a[2], "--cold" in a, extra)
    elif a[0] == "idle":
        idle(a[1], float(a[2]), extra, a[3])
    elif a[0] == "warm":
        lm.warm(a[1:])
    elif a[0] == "ab":
        ab(int(a[1]), [x for x in a[2:-1]], a[-1])
    elif a[0] == "quick":
        quick(int(a[1]), [x for x in a[2:-1]], a[-1])
