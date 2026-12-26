# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Lean build measurements. Reuses the harness launcher (tests/lib/harness) and the
profile-speed news page and profile reader (read only, no bytecode written).

  python -B lm.py template                     make base template (default prefs, used profile)
  python -B lm.py warm VARIANT...              per-variant warmed template (2 starts)
  python -B lm.py start ROUNDS VARIANT...      quick start trials, alternating order
  python -B lm.py long ROUNDS VARIANT...       60 s start + idle + 10 tabs + page load + new tab
  python -B lm.py prof VARIANT TAG [secs]      profiled start, dump profile + inventory
  python -B lm.py idle10 VARIANT               one 10-minute idle run (CPU, requests)
Options: --visible (default headless), --out NAME (results subfolder)
"""
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, (__import__("os").environ["FFP_HARNESS"] + r""))
sys.path.insert(0, __import__("os").environ["FFP_LIB_PS"])

import contextlib, json, os, re, shutil, socket, socketserver, tempfile, threading, time, traceback
from pathlib import Path
import psutil
import ffbench_browser as fb
import ffbench_content as fc
import sites

ROOT = Path((__import__("os").environ["FFP_TESTWORK"] + r""))
TMP = ROOT / "tmp"
RES = ROOT / "results"
SRC_TEMPLATE = Path(__import__("os").environ.get("FFP_PROFILE_TEMPLATE", ""))
TEMPLATE = ROOT / "template"
VARIANTS = {
    "official": Path(__import__("os").environ["FFP_OFFICIAL"]) / ("firefox.exe" if __import__("os").name == "nt" else "firefox"),
    "next": ROOT / "firefox" / "firefox.exe",
    "nextnew": ROOT / "firefox" / "firefox.exe",   # same browser, new empty profile (template-nextnew is empty)
    "aibase": ROOT / "firefox-aibase" / "firefox.exe",
    "floor": ROOT / "floor" / "firefox.exe",
    "lean": ROOT / "firefox" / "firefox.exe",
}
VARIANTS["under-test"] = Path(__import__("os").environ["FFP_FIREFOX"]) / ("firefox.exe" if __import__("os").name == "nt" else "firefox")  # set by tests/runner.py
VISIBLE = "--visible" in sys.argv
OUTNAME = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else ("visible" if VISIBLE else "headless")
ARGS = [a for i, a in enumerate(sys.argv) if not a.startswith("--") and (i == 0 or sys.argv[i - 1] != "--out")]

# Prefs that only the earlier test harness set (they switch product parts off);
# removed from the template so that every build runs with its own defaults.
HARNESS_ONLY = ("app.normandy.enabled", "app.update.disabledForTesting", "browser.aboutwelcome.enabled",
                "browser.bypassAutoTriggerActions", "browser.newtabpage.activity-stream.feeds.telemetry",
                "browser.newtabpage.activity-stream.telemetry", "browser.preonboarding.enabled",
                "datareporting.healthreport.uploadEnabled", "datareporting.policy.dataSubmissionEnabled",
                "datareporting.usage.uploadEnabled", "extensions.getAddons.cache.enabled",
                "extensions.update.enabled", "network.captive-portal-service.enabled",
                "network.connectivity-service.enabled", "remote.prefs.recommended",
                "toolkit.telemetry.archive.enabled", "toolkit.telemetry.enabled", "toolkit.telemetry.unified",
                "marionette.port", "browser.search.serpEventTelemetryCategorization.regionEnabled")
LOCAL = ",".join([f"site{i:02d}.test" for i in range(1, 31)] + [f"ads{i}.test" for i in range(3)])


class Proxy:
    """Counts what Firefox tries to fetch from the internet; answers 502 to all."""
    def __init__(self):
        self.log = []
        self.lock = threading.Lock()
        outer = self

        class H(socketserver.BaseRequestHandler):
            def handle(self):
                try:
                    self.request.settimeout(2)
                    data = self.request.recv(4096).decode("latin-1", "replace")
                    line = data.split("\r\n", 1)[0]
                    parts = line.split(" ")
                    host = parts[1] if len(parts) > 1 else "?"
                    if host.startswith("http://"):
                        host = host[7:].split("/", 1)[0]
                    with outer.lock:
                        outer.log.append((time.time(), parts[0] if parts else "?", host))
                    self.request.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                except OSError:
                    pass

        class S(socketserver.ThreadingTCPServer):
            daemon_threads = True
            allow_reuse_address = True
        self.server = S(("127.0.0.1", 0), H)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def take(self, since):
        with self.lock:
            return [r for r in self.log if r[0] >= since]


def prefs(proxy_port):
    return {
        "network.proxy.type": 1, "network.proxy.http": "127.0.0.1", "network.proxy.http_port": proxy_port,
        "network.proxy.ssl": "127.0.0.1", "network.proxy.ssl_port": proxy_port,
        "network.proxy.failover_direct": False, "network.proxy.no_proxies_on": "localhost, 127.0.0.1, .test",
        "network.dns.localDomains": LOCAL,
        "browser.startup.page": 0, "browser.startup.homepage": "about:blank",
        "browser.warnOnQuit": False, "browser.tabs.warnOnClose": False,
        "browser.startup.homepage_override.mstone": "ignore",
    }


def free_gb():
    return psutil.virtual_memory().available / 2**30


def wait_mem():
    t = time.monotonic()
    while free_gb() < float(__import__("os").environ.get("FFP_MIN_FREE_GB") or 12):
        time.sleep(5)
    return round(free_gb(), 1)


def make_template():
    if TEMPLATE.exists():
        shutil.rmtree(TEMPLATE)
    shutil.copytree(SRC_TEMPLATE, TEMPLATE, ignore=shutil.ignore_patterns(
        "lock", "parent.lock", ".parentlock", "user.js", "startupCache", "cache2", "minidumps", "crashes"))
    p = TEMPLATE / "prefs.js"
    keep = []
    for line in p.read_text(encoding="utf-8").splitlines():
        m = re.match(r'user_pref\("([^"]+)"', line)
        if m and (m.group(1) in HARNESS_ONLY or m.group(1).startswith(("network.proxy.", "network.dns.localDomains"))):
            continue
        keep.append(line)
    p.write_text("\n".join(keep) + "\n", encoding="utf-8")
    (TEMPLATE / "compatibility.ini").unlink(missing_ok=True)
    print("template", TEMPLATE)


def vtemplate(variant):
    return ROOT / f"template-{variant}"


def new_profile(variant):
    TMP.mkdir(parents=True, exist_ok=True)
    vtemplate(variant).mkdir(parents=True, exist_ok=True)  # no template made: new empty profile
    path = Path(tempfile.mkdtemp(prefix=f"p-{variant}-", dir=TMP))
    shutil.rmtree(path)
    shutil.copytree(vtemplate(variant), path, ignore=shutil.ignore_patterns("lock", "parent.lock", "user.js"))
    return path


def launch(variant, proxy, url, profile=None, headless=None, env=None, extra_prefs=None):
    wait_mem()  # next: 12 GB or more free before every start
    profile = profile or new_profile(variant)
    saved = {}
    for k, v in (env or {}).items():
        saved[k] = os.environ.get(k)
        os.environ[k] = v
    try:
        ff = fb.Firefox(VARIANTS[variant], profile, {**prefs(proxy.port), **(extra_prefs or {})}, (not VISIBLE) if headless is None else headless,
                        startup_url=url, profile_files={"xulstore.json": XULSTORE})
        ff.start()
    except Exception:
        shutil.rmtree(profile, ignore_errors=True)
        raise
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    ff.variant = variant
    return ff


XULSTORE = json.dumps({"chrome://browser/content/browser.xhtml": {"main-window": {
    "screenX": "60", "screenY": "60", "width": "1000", "height": "720", "sizemode": "normal"}}})


def finish(ff, keep=False):
    try:
        ff.close()
    finally:
        if not keep:
            shutil.rmtree(ff.profile, ignore_errors=True)


STARTUP_INFO = """
const i = Services.startup.getStartupInfo();
const out = {};
for (const k of Object.keys(i)) { if (i[k]) out[k] = i[k].getTime(); }
return out;
"""

PROCINFO = """
const done = arguments[arguments.length - 1];
ChromeUtils.requestProcInfo().then(p => {
  const main = p.threads.filter(t => t.tid == p.pid || /GeckoMain|^Main/.test(t.name || ""));
  done({pid: p.pid, cpu_ms: p.cpuTime / 1e6, main: main.map(t => [t.name, t.tid, t.cpuTime / 1e6]),
        nthreads: p.threads.length,
        children: p.children.map(c => ({pid: c.pid, type: c.type, origin: c.origin, cpu_ms: c.cpuTime / 1e6,
          nthreads: c.threads.length}))});
}, e => done(String(e)));
"""


def main_thread_ms(ff):
    """CPU ms of the parent's first (main) thread, from Windows."""
    try:
        p = psutil.Process(ff.process.pid)
        # firefox.exe with --wait-for-browser is the launcher; the browser is its child
        kids = [k for k in ff.tree.collect() if k.pid != p.pid]
        parent = None
        for k in kids:
            try:
                if "-contentproc" not in k.cmdline():
                    parent = k
                    break
            except psutil.Error:
                pass
        parent = parent or p
        th = parent.threads()
        th0 = min(th, key=lambda t: t.id) if False else th[0]
        return {"pid": parent.pid, "main_cpu_ms": round((th0.user_time + th0.system_time) * 1000, 1),
                "proc_cpu_ms": round(sum(t.user_time + t.system_time for t in th) * 1000, 1)}
    except psutil.Error as e:
        return {"error": repr(e)}


def ptype(p):
    try:
        cmd = p.cmdline()
    except psutil.Error:
        return "?"
    if "-contentproc" not in cmd:
        return "launcher" if "--wait-for-browser" in cmd else "parent"
    return cmd[-1]


def snapshot(ff):
    rows = []
    for p in ff.tree.collect():
        try:
            mi = p.memory_full_info()
            ws = fb.windows_private_working_set(p.pid) if hasattr(fb, "windows_private_working_set") else None
            t = p.cpu_times()
            rows.append({"pid": p.pid, "type": ptype(p), "private_mb": round(mi.private / 2**20, 1),
                         "ram_mb": round((ws or mi.uss) / 2**20, 1), "cpu_s": round(t.user + t.system, 3)})
        except (psutil.Error, OSError):
            pass
    users = [r for r in rows if r["type"] != "launcher"]
    return {"procs": rows, "n": len(users),
            "private_mb": round(sum(r["private_mb"] for r in users), 1),
            "ram_mb": round(sum(r["ram_mb"] for r in users), 1),
            "cpu_s": round(sum(r["cpu_s"] for r in users), 3)}


def startup_times(ff):
    info = ff.chrome(STARTUP_INFO)
    rel = {k: round(v - ff.launch_epoch_ms) for k, v in info.items() if isinstance(v, (int, float))}
    return rel


def quiet_cpu():
    return psutil.cpu_percent(0.5)


def start_trial(variant, proxy, port):
    url = f"http://127.0.0.1:{port}/startup"
    rec = {"variant": variant, "free_gb": wait_mem(), "pc_cpu": quiet_cpu()}
    t0 = time.time()
    ff = launch(variant, proxy, url)
    try:
        rec["paint_ms"] = round(ff.first_paint())
        timing = ff.completed_page(url)
        rec["page_ms"] = round(timing["end_epoch_ms"] - ff.launch_epoch_ms)
        ff.wait_for_idle_startup()
        rec["ready_ms"] = round(time.time() * 1000 - ff.launch_epoch_ms)
        rec["info"] = startup_times(ff)
        rec["main"] = main_thread_ms(ff)
        rec["snap"] = snapshot(ff)
        rec["requests"] = [(round(t - t0, 2), m, h) for t, m, h in proxy.take(t0)]
    finally:
        finish(ff)
    return rec


NEWTAB = """
const done = arguments[arguments.length - 1];
const win = Services.wm.getMostRecentWindow("navigator:browser");
const t0 = ChromeUtils.now();
win.BrowserCommands.openTab();
const b = win.gBrowser.selectedBrowser;
function check() {
  const wg = b.browsingContext && b.browsingContext.currentWindowGlobal;
  const u = wg && wg.documentURI && wg.documentURI.spec;
  if (u && u != "about:blank" && !wg.isInitialDocument) {
    win.requestAnimationFrame(() => done({ms: ChromeUtils.now() - t0, url: u, remote: b.isRemoteBrowser,
                                        type: b.remoteType}));
  } else if (ChromeUtils.now() - t0 > 8000) { done({ms: null, url: u}); }
  else { Services.tm.dispatchToMainThread(check); }
}
check();
"""

CLOSE_TAB = "const w = Services.wm.getMostRecentWindow('navigator:browser'); w.gBrowser.removeTab(w.gBrowser.selectedTab); return true;"
ERRORS = """
const msgs = Services.console.getMessageArray() || [];
const out = [];
for (const m of msgs) {
  if (m instanceof Ci.nsIScriptError && !(m.flags & Ci.nsIScriptError.warningFlag) && !(m.flags & 1)) {
    out.push((m.sourceName || "") + ":" + m.lineNumber + " " + (m.errorMessage || m.message).slice(0, 200));
  } else if (!(m instanceof Ci.nsIScriptError) && /error/i.test(m.message)) {
    out.push(m.message.slice(0, 200));
  }
}
return out;
"""


def long_trial(variant, proxy, port, p11):
    url = f"http://127.0.0.1:{port}/site"
    rec = {"variant": variant, "free_gb": wait_mem(), "pc_cpu": quiet_cpu()}
    t0 = time.time()
    ff = launch(variant, proxy, url)
    try:
        rec["paint_ms"] = round(ff.first_paint())
        ff.wait_for_idle_startup()
        rec["ready_ms"] = round(time.time() * 1000 - ff.launch_epoch_ms)
        while time.time() < t0 + 60:
            time.sleep(0.5)
        rec["main60"] = main_thread_ms(ff)
        rec["snap60"] = snapshot(ff)
        rec["req60"] = len(proxy.take(t0))
        while time.time() < t0 + 180:
            time.sleep(0.5)
        rec["main180"] = main_thread_ms(ff)
        rec["snap180"] = snapshot(ff)
        rec["requests"] = [(round(t - t0, 2), m, h) for t, m, h in proxy.take(t0)]
        # new tab x3 (first one, then two more)
        nt = []
        for _ in range(3):
            nt.append(ff.chrome(NEWTAB, asynchronous=True, timeout=12))
            time.sleep(1.0)
            ff.chrome(CLOSE_TAB)
            time.sleep(1.0)
        rec["newtab"] = nt
        # news page load in a fresh tab
        ff.new_tab()
        m0 = main_thread_ms(ff)
        c0 = snapshot(ff)["cpu_s"]
        ff.navigate(f"http://127.0.0.1:{p11}/news/")
        timing = ff.completed_page(f"http://127.0.0.1:{p11}/news/")
        time.sleep(1.5)
        m1 = main_thread_ms(ff)
        rec["news_load_ms"] = round(timing["duration_ms"])
        rec["news_parent_main_ms"] = round(m1.get("main_cpu_ms", 0) - m0.get("main_cpu_ms", 0), 1)
        rec["news_all_cpu_ms"] = round((snapshot(ff)["cpu_s"] - c0) * 1000)
        # up to 10 tabs (news tab + 9 light sites)
        for i in range(1, 10):
            ff.new_tab()
            ff.loaded_page(f"http://site{i:02d}.test:{port}/site")
        time.sleep(15)
        rec["snap10"] = snapshot(ff)
        rec["errors"] = ff.chrome(ERRORS)
    finally:
        finish(ff)
    return rec


def load_trial(variant, proxy, port, p11):
    """Start, wait until ready + 15 s, then load the news page 4 times, each in a new tab."""
    rec = {"variant": variant, "free_gb": wait_mem(), "pc_cpu": quiet_cpu()}
    t0 = time.time()
    ff = launch(variant, proxy, f"http://127.0.0.1:{port}/site")
    try:
        ff.wait_for_idle_startup()
        while time.time() < t0 + 20:
            time.sleep(0.5)
        loads = []
        for i in range(4):
            ff.new_tab()
            m0 = main_thread_ms(ff)
            c0 = snapshot(ff)["cpu_s"]
            url = f"http://127.0.0.1:{p11}/news/"
            ff.navigate(url)
            timing = ff.completed_page(url)
            time.sleep(1.5)
            m1 = main_thread_ms(ff)
            loads.append({"load_ms": round(timing["duration_ms"]),
                          "parent_main_ms": round(m1.get("main_cpu_ms", 0) - m0.get("main_cpu_ms", 0), 1),
                          "all_cpu_ms": round((snapshot(ff)["cpu_s"] - c0) * 1000)})
        rec["loads"] = loads
        rec["load_ms"] = sorted(l["load_ms"] for l in loads)[1]
        rec["parent_main_ms"] = sorted(l["parent_main_ms"] for l in loads)[1]
        rec["all_cpu_ms"] = sorted(l["all_cpu_ms"] for l in loads)[1]
    finally:
        finish(ff)
    return rec


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def rounds(kind, n, variants):
    out = RES / OUTNAME / f"{kind}.json"
    trials = json.loads(out.read_text()) if out.exists() else []
    proxy = Proxy()
    with fc.serve() as port:
        with sites.serve11(sites.fixtures(lambda k: f"http://ads{k}.test:{port}")) as p11:
            for r in range(n):
                order = variants[r % len(variants):] + variants[:r % len(variants)]
                if r % 2:
                    order = order[::-1]
                for v in order:
                    try:
                        rec = (start_trial(v, proxy, port) if kind == "start" else long_trial(v, proxy, port, p11) if kind == "long" else load_trial(v, proxy, port, p11))
                    except Exception as e:
                        rec = {"variant": v, "error": repr(e), "trace": traceback.format_exc()[-1200:]}
                    rec["round"] = r
                    rec["t"] = time.time()
                    trials.append(rec)
                    write(out, trials)
                    brief = {k: rec.get(k) for k in ("paint_ms", "page_ms", "ready_ms", "news_load_ms", "load_ms", "parent_main_ms", "req60", "error")}
                    if "snap60" in rec:
                        brief["mem1"] = rec["snap60"]["private_mb"]
                        brief["n"] = rec["snap60"]["n"]
                    if "snap10" in rec:
                        brief["mem10"] = rec["snap10"]["private_mb"]
                    print(r, v, brief, flush=True)


def warm(variants):
    proxy = Proxy()
    with fc.serve() as port:
        for v in variants:
            dst = vtemplate(v)
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(TEMPLATE, dst)
            for i in range(2):
                ff = launch(v, proxy, f"http://127.0.0.1:{port}/startup", profile=dst)
                try:
                    ff.wait_for_idle_startup()
                    time.sleep(8)
                finally:
                    ff.close()
            (dst / "user.js").unlink(missing_ok=True)
            print("warmed", v)


PROF_ENV = {
    "MOZ_PROFILER_STARTUP": "1", "MOZ_PROFILER_STARTUP_ENTRIES": str(64 * 1024 * 1024),
    "MOZ_PROFILER_STARTUP_INTERVAL": "1", "MOZ_PROFILER_STARTUP_FEATURES": "js,stackwalk,cpu,processcpu",
    "MOZ_PROFILER_STARTUP_FILTERS": "GeckoMain,DOM Worker,IndexedDB,mozStorage,Socket Thread,BackgroundThreadPool",
}
DUMP = """
const done = arguments[arguments.length - 1];
Services.profiler.dumpProfileToFileAsync(%s).then(() => done(true), e => done(String(e)));
"""
INVENTORY = """
const done = arguments[arguments.length - 1];
(async () => {
const out = {};
try { out.esm = Cu.loadedESModules.slice(); } catch (e) { out.esm = String(e); }
try { out.jsm = Cu.loadedJSModules.slice(); } catch (e) {}
const { AddonManager } = ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
const all = await AddonManager.getAllAddons();
out.addons = all.map(a => [a.id, a.isActive, a.isBuiltin, a.type]);
const tm = Cc["@mozilla.org/updates/timer-manager;1"];
out.timers = [];
for (const {data, value} of Services.catMan.enumerateCategory("update-timer")) out.timers.push(data + " = " + value);
out.idle = [];
for (const {data} of Services.catMan.enumerateCategory("idle-daily")) out.idle.push(data);
const p = await ChromeUtils.requestProcInfo();
out.procs = p.children.map(c => [c.type, c.origin, c.pid, Math.round(c.memory/1048576)]);
out.parentThreads = p.threads.map(t => t.name).filter(Boolean);
const wm = Cc["@mozilla.org/dom/workers/workerdebuggermanager;1"].getService(Ci.nsIWorkerDebuggerManager);
out.workers = [...wm.getWorkerDebuggerEnumerator()].map(w => w.url);
done(out);
})().catch(e => done(String(e)));
"""


RS_LOG = """
const out = [];
for (const m of Services.console.getMessageArray() || []) {
  const t = m.message || "";
  if (/services.settings|RemoteSettings|remote-settings/i.test(t)) out.push(t.slice(0, 240));
}
return out;
"""


def parent_dlls(ff):
    out = {}
    for p in ff.tree.collect():
        try:
            if ptype(p) != "parent" or p.name().lower() not in ("firefox.exe", "firefox", "firefox-bin"):
                continue
            names = sorted({Path(m.path).name.lower() for m in p.memory_maps(grouped=True) if m.path.lower().endswith(".dll")})
            out[p.pid] = names
        except (psutil.Error, OSError) as e:
            out[p.pid] = repr(e)
    return out


def prof(variant, tag, secs):
    proxy = Proxy()
    with fc.serve() as port:
        t0 = time.time()
        ff = launch(variant, proxy, f"http://127.0.0.1:{port}/site", env=PROF_ENV,
                    extra_prefs={"services.settings.loglevel": "debug"})
        try:
            info = {"paint_ms": round(ff.first_paint())}
            ff.wait_for_idle_startup()
            info["ready_ms"] = round(time.time() * 1000 - ff.launch_epoch_ms)
            while time.time() < t0 + secs:
                time.sleep(0.5)
            info["startup"] = startup_times(ff)
            info["inventory"] = ff.chrome(INVENTORY, asynchronous=True, timeout=30)
            info["requests"] = [(round(t - t0, 2), m, h) for t, m, h in proxy.take(t0)]
            info["snap"] = snapshot(ff)
            info["errors"] = ff.chrome(ERRORS)
            info["rs_log"] = ff.chrome(RS_LOG)
            info["dlls"] = parent_dlls(ff)
            path = RES / "prof" / f"{tag}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            r = ff.chrome(DUMP % json.dumps(str(path)), asynchronous=True, timeout=180)
            info["dump"] = r
            info["launch_epoch_ms"] = ff.launch_epoch_ms
            write(RES / "prof" / f"{tag}-info.json", info)
            print(tag, info["paint_ms"], info["ready_ms"], len(info["requests"]), info["snap"]["private_mb"])
        finally:
            finish(ff)


def idle10(variant):
    proxy = Proxy()
    out = RES / OUTNAME / f"idle10-{variant}.json"
    with fc.serve() as port:
        t0 = time.time()
        rec = {"variant": variant, "free_gb": wait_mem()}
        ff = launch(variant, proxy, f"http://127.0.0.1:{port}/site")
        try:
            ff.wait_for_idle_startup()
            series = []
            while time.time() < t0 + 660:
                time.sleep(30)
                s = snapshot(ff)
                series.append({"t": round(time.time() - t0), "cpu_s": s["cpu_s"], "private_mb": s["private_mb"],
                               "ram_mb": s["ram_mb"], "n": s["n"], "main": main_thread_ms(ff).get("main_cpu_ms"),
                               "req": len(proxy.take(t0))})
            rec["series"] = series
            rec["requests"] = [(round(t - t0, 2), m, h) for t, m, h in proxy.take(t0)]
            rec["errors"] = ff.chrome(ERRORS)
        finally:
            finish(ff)
        write(out, rec)
        print(variant, series[0], series[-1])


if __name__ == "__main__":
    cmd = ARGS[1]
    if cmd == "template":
        make_template()
    elif cmd == "warm":
        warm(ARGS[2:])
    elif cmd in ("start", "long", "load"):
        rounds(cmd, int(ARGS[2]), ARGS[3:])
    elif cmd == "prof":
        prof(ARGS[2], ARGS[3], int(ARGS[4]) if len(ARGS) > 4 else 60)
    elif cmd == "idle10":
        idle10(ARGS[2])
