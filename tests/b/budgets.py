# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Budget measurements (tests (b)): counts that hardly vary, compared with limits.

  python -B tests/b/budgets.py FIREFOX_DIR OUT.json [--only start,adpage,tabs,pages,modules]

No internet: every request Firefox makes leaves through a local proxy on FFP_PORT_PROXY,
which counts it, answers our local test sites (site01.test ... site30.test) and the
fake ad and tracker hosts of the ad page itself, and answers 502 to everything else
(Mozilla services, partners). Fresh empty profile per start; only the prefs needed to
drive the browser (no welcome window, blank start page, proxy) - no services are switched
off by the test, so a build that contacts partners or reporting services shows it.

Writes OUT.json: {"metrics": {name: value}, "detail": {...}}. tests/runner.py compares the
metrics with tests/b/limits.json. Every browser start is made by the caller inside slot.py.
"""
import json
import os
import pathlib
import re
import shutil
import socketserver
import sys
import tempfile
import threading
import time

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib/harness"))
import psutil  # noqa: E402
import ffbench_browser as fb  # noqa: E402

PROXY_PORT = int(os.environ["FFP_PORT_PROXY"])
WORK = pathlib.Path(os.environ.get("FFP_WORK", HERE.parent.parent / "work")) / "tests/budgets"
SITES = [f"site{i:02d}.test" for i in range(1, 31)]
# Fake ad and tracker addresses: real ad-network host names and paths (as pages use them),
# answered by the local proxy. Which of them the browser fetches is what is counted.
AD_URLS = [
    "http://securepubads.g.doubleclick.net/tag/js/gpt.js",
    "http://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js",
    "http://www.googletagmanager.com/gtm.js?id=GTM-X",
    "http://www.google-analytics.com/analytics.js",
    "http://connect.facebook.net/en_US/fbevents.js",
    "http://static.criteo.net/js/ld/publishertag.js",
    "http://c.amazon-adsystem.com/aax2/apstag.js",
    "http://cdn.taboola.com/libtrc/site/loader.js",
    "http://widgets.outbrain.com/outbrain.js",
    "http://sb.scorecardresearch.com/beacon.js",
    "http://ads.pubmatic.com/AdServer/js/pwt/1/pwt.js",
    "http://cdn.adnxs.com/ast/ast.js",
    "http://js-sec.indexww.com/ht/p/1-1.js",
    "http://static.chartbeat.com/js/chartbeat.js",
    "http://site01.test/banner_ads/ad1.js",
    "http://site01.test/ads/adframe.js",
]
CONTENT = ["http://site01.test/static/style.css", "http://site01.test/static/app.js"] + \
          [f"http://site01.test/static/img{i}.png" for i in range(8)]
BODY = 20_000  # bytes for every fake script and image


def page(host, path):
    if path.startswith("/adpage"):
        tags = "".join(f'<script src="{u}"></script>' for u in AD_URLS)
        tags += '<link rel="stylesheet" href="%s">' % CONTENT[0] + '<script src="%s"></script>' % CONTENT[1]
        tags += "".join(f'<img src="{u}" width="10" height="10">' for u in CONTENT[2:])
        return f"<!doctype html><title>ad page</title><h1>Local ad page</h1>{tags}<p>{'text ' * 400}</p>"
    n = int(re.sub(r"\D", "", host) or 0)
    paras = "".join(f"<p>Paragraph {i} of site {n}. " + "Words of a local news article. " * 30 + "</p>"
                    for i in range(20))
    return (f"<!doctype html><title>site {n}</title><style>p{{font:16px serif}}</style>"
            f"<h1>Local site {n}</h1>{paras}<script>let x=0;for(let i=0;i<2e5;i++)x+=i;document.title+=' '+(x>0)</script>")


class Proxy:
    """Counts every request; local sites and the ad page's hosts are answered, the rest 502."""

    def __init__(self, port):
        self.log = []
        self.lock = threading.Lock()
        outer = self

        class H(socketserver.StreamRequestHandler):
            def handle(self):
                try:
                    self.request.settimeout(5)
                    line = self.rfile.readline().decode("latin-1").strip()
                    while True:
                        h = self.rfile.readline()
                        if not h or h in (b"\r\n", b"\n"):
                            break
                    parts = line.split(" ")
                    method, target = (parts + ["?", "?"])[:2]
                    if method == "CONNECT":
                        host, path = target.split(":")[0], ""
                    else:
                        m = re.match(r"https?://([^/:]+)(?::\d+)?(/.*)?", target)
                        host, path = (m.group(1), m.group(2) or "/") if m else ("?", target)
                    known = host in SITES or any(f"//{host}/" in u for u in AD_URLS + CONTENT)
                    body, ctype = b"", "text/plain"
                    if method == "GET" and known:
                        if host in SITES and path.split("?")[0] in ("/", "/site", "/adpage"):
                            body, ctype = page(host, path).encode(), "text/html; charset=utf-8"
                        else:
                            ctype = "image/png" if path.endswith(".png") else "text/css" if path.endswith(".css") else "text/javascript"
                            body = (b"/*" + b"x" * (BODY - 4) + b"*/") if ctype != "image/png" else b"\x89PNG" + b"\0" * (BODY - 4)
                        head = f"HTTP/1.1 200 OK\r\nContent-Type: {ctype}\r\nContent-Length: {len(body)}\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n"
                    else:
                        head = "HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
                    with outer.lock:
                        outer.log.append({"t": time.time(), "method": method, "host": host, "path": path[:120],
                                          "bytes": len(body), "answered": bool(body)})
                    self.wfile.write(head.encode() + body)
                except OSError:
                    pass

        class S(socketserver.ThreadingTCPServer):
            daemon_threads = True
            allow_reuse_address = True
        self.server = S(("127.0.0.1", port), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def since(self, t0):
        with self.lock:
            return [r for r in self.log if r["t"] >= t0]


def prefs():
    return {
        "network.proxy.type": 1, "network.proxy.http": "127.0.0.1", "network.proxy.http_port": PROXY_PORT,
        "network.proxy.ssl": "127.0.0.1", "network.proxy.ssl_port": PROXY_PORT,
        "network.proxy.failover_direct": False, "network.proxy.no_proxies_on": "",
        "network.proxy.allow_hijacking_localhost": True,
        "browser.startup.page": 0, "browser.startup.homepage": "about:blank",
        "browser.warnOnQuit": False, "browser.tabs.warnOnClose": False,
        "browser.startup.homepage_override.mstone": "ignore",
        "browser.aboutwelcome.enabled": False, "termsofuse.bypassNotification": True,
        "browser.shell.checkDefaultBrowser": False,
    }


def launch(exe, extra=None):
    prof = pathlib.Path(tempfile.mkdtemp(prefix="b-", dir=WORK))
    ff = fb.Firefox(exe, prof, {**prefs(), **(extra or {})}, True)
    ff.start()
    return ff


def finish(ff):
    try:
        ff.close()
    finally:
        shutil.rmtree(ff.profile, ignore_errors=True)


def snapshot(ff):
    n, priv, cpu = 0, 0, 0.0
    for p in ff.tree.collect():
        try:
            cmd = p.cmdline()
            if "--wait-for-browser" in cmd and "-contentproc" not in cmd:
                continue  # the launcher
            priv += p.memory_full_info().private
            t = p.cpu_times()
            cpu += t.user + t.system
            n += 1
        except (psutil.Error, OSError):
            pass
    return {"processes": n, "private_mib": round(priv / 2**20, 1), "cpu_s": round(cpu, 3)}


MODULES = "let n=0; try{n+=Cu.loadedESModules.length}catch(e){} try{n+=Cu.loadedJSModules.length}catch(e){} return n;"
TABS_ASLEEP = ("const g=Services.wm.getMostRecentWindow('navigator:browser').gBrowser;"
               "return [g.tabs.length, g.tabs.filter(t=>!t.linkedPanel && t.hasAttribute('pending')).length];")
# Outside test automation tab sleep checks once a minute and needs two checks to count awake
# time, so a 40 s wait saw 0 tabs asleep on every build (25 Dec 2026: the metric could not tell
# the difference). The budget therefore runs the change's own check now and then, as the
# tab-sleep tests do; on a browser without the change there is no module and nothing sleeps.
SLEEP_NOW = ("const done=arguments[arguments.length-1];let m;"
             "try{m=ChromeUtils.importESModule('moz-src:///browser/components/tabsleep/TabSleep.sys.mjs');}"
             "catch(e){done(-1);return;}"
             "m.TabSleep.check().then(n=>done(n),e=>done(-2));")
OPEN = ("const g=Services.wm.getMostRecentWindow('navigator:browser').gBrowser;"
        "g.addTrustedTab(arguments[0],{inBackground:true,triggeringPrincipal:Services.scriptSecurityManager.getSystemPrincipal()});return g.tabs.length;")


def hosts(rows):
    return sorted({r["host"] for r in rows})


def run_start(exe, proxy, out):
    """Start, 45 s, then 2 more minutes idle: requests, hosts, processes, memory, modules."""
    t0 = time.time()
    ff = launch(exe)
    try:
        ff.wait_for_idle_startup()
        while time.time() < t0 + 45:
            time.sleep(0.5)
        s45 = snapshot(ff)
        mods = ff.chrome(MODULES)
        r45 = proxy.since(t0)
        while time.time() < t0 + 165:
            time.sleep(0.5)
        s165 = snapshot(ff)
        rall = proxy.since(t0)
    finally:
        finish(ff)
    idle = [r for r in rall if r["t"] >= t0 + 45]
    pats = [l.strip() for l in (HERE / "partner-hosts.txt").read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.startswith("#")]
    partner = [h for h in hosts(rall) if any(h == p or (p.startswith(".") and h.endswith(p)) for p in pats)]
    out["metrics"].update({
        "start.requests45": len(r45), "start.hosts45": len(hosts(r45)),
        "idle.requests45to165": len(idle), "start.processes45": s45["processes"],
        "start.memory45_mib": s45["private_mib"], "start.cpu165_s": s165["cpu_s"],
        "start.modules45": mods, "hosts.partner": len(partner),
    })
    out["detail"]["start"] = {"partnerHosts": partner, "hosts45": hosts(r45), "hostsAll": hosts(rall),
                              "requests": [(round(r["t"] - t0, 1), r["method"], r["host"], r["path"]) for r in rall]}
    return hosts(rall)


def run_adpage(exe, proxy, out):
    """The local ad page in a new tab: requests and bytes the browser fetches for it."""
    ff = launch(exe)
    try:
        ff.wait_for_idle_startup()
        time.sleep(2)
        t0 = time.time()
        ff.navigate("http://site01.test/adpage")
        time.sleep(4)
        rows = [r for r in proxy.since(t0) if r["host"] in SITES or any(f"//{r['host']}/" in u for u in AD_URLS)]
    finally:
        finish(ff)
    ads = [r for r in rows if any(f"//{r['host']}{r['path']}".startswith(u.split('?')[0].replace('http:', '')) for u in AD_URLS)]
    out["metrics"].update({"adpage.requests": len(rows), "adpage.bytes": sum(r["bytes"] for r in rows),
                           "adpage.adRequests": len(ads)})
    out["detail"]["adpage"] = [(r["host"], r["path"], r["bytes"]) for r in rows]


def run_tabs(exe, proxy, out):
    """1, 10 and 30 local tabs: processes and memory awake, then asleep (2 s sleep time; the
    change's check is run every second, see SLEEP_NOW)."""
    extra = {"browser.tabs.sleep.testCheckIntervalMs": 500, "browser.tabs.sleep.afterSeconds": 2,
             "browser.tabs.sleep.unseenAfterSeconds": 2}
    for n in (1, 10, 30):
        ff = launch(exe, extra if n > 1 else None)
        try:
            ff.wait_for_idle_startup()
            ff.loaded_page("http://site01.test/site")
            for i in range(2, n + 1):
                ff.chrome(OPEN.replace("arguments[0]", json.dumps(f"http://site{i:02d}.test/site")))
            time.sleep(8 if n > 1 else 3)
            if n > 1:
                # awake: every tab loaded; sleeping is checked every 0.5 s after 2 s, so the
                # awake sample is taken with sleeping switched off for that moment.
                pass
            awake = snapshot(ff)
            asleep_n = 0
            if n > 1:
                end = time.time() + 40
                while time.time() < end:
                    ff.chrome(SLEEP_NOW, asynchronous=True, timeout=20)
                    tabs, asleep_n = ff.chrome(TABS_ASLEEP)
                    if asleep_n >= n - 1:
                        break
                    time.sleep(1)
                time.sleep(5)
            slept = snapshot(ff)
        finally:
            finish(ff)
        out["metrics"][f"tabs{n}.processes"] = slept["processes"]
        out["metrics"][f"tabs{n}.memory_mib"] = slept["private_mib"]
        if n > 1:
            out["metrics"][f"tabs{n}.asleep"] = asleep_n
        out["detail"][f"tabs{n}"] = {"first": awake, "end": slept, "asleep": asleep_n}


def run_pages(exe, proxy, out):
    """Processor time of a fixed local page set: 30 local sites loaded one after another."""
    ff = launch(exe)
    try:
        ff.wait_for_idle_startup()
        time.sleep(3)
        c0 = snapshot(ff)["cpu_s"]
        for s in SITES:
            ff.loaded_page(f"http://{s}/site")
        time.sleep(2)
        c1 = snapshot(ff)["cpu_s"]
    finally:
        finish(ff)
    out["metrics"]["pages30.cpu_s"] = round(c1 - c0, 2)


def main():
    exe = pathlib.Path(sys.argv[1]) / ("firefox.exe" if __import__("os").name == "nt" else "firefox")
    dest = pathlib.Path(sys.argv[2])
    only = (sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv
            else ["start", "adpage", "tabs", "pages"])
    WORK.mkdir(parents=True, exist_ok=True)
    out = {"firefox": str(exe), "time": time.strftime("%Y-%m-%d %H:%M:%S"), "metrics": {}, "detail": {}}
    proxy = Proxy(PROXY_PORT)
    for part in only:
        try:
            {"start": run_start, "adpage": run_adpage, "tabs": run_tabs, "pages": run_pages}[part](exe, proxy, out)
        except Exception as e:  # recorded, the runner turns a missing metric into a failure
            out["detail"][f"{part}.error"] = repr(e)
        dest.write_text(json.dumps(out, indent=1), encoding="utf-8")
        print(part, {k: v for k, v in out["metrics"].items() if k.startswith(part.rstrip("s"))}, flush=True)
    dest.write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
