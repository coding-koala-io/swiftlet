# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""speed2 shared helpers: launch the official Firefox copy with a template profile and
real network, load public sites and collect timing, requests, bytes, CPU, memory, errors.

Reuses tests/lib/harness (FFP_HARNESS, read only) for launching, Marionette and process ownership.
"""
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, (__import__("os").environ["FFP_HARNESS"] + r""))

import base64, contextlib, json, os, shutil, tempfile, threading, time
from pathlib import Path
import psutil
import ffbench_browser as fb
import ffbench_quiet as fq

ROOT = Path((__import__("os").environ["FFP_TESTWORK"] + r""))
BIN = Path(__import__("os").environ["FFP_FIREFOX"]) / ("firefox.exe" if __import__("os").name == "nt" else "firefox")  # the browser under test
TMP = ROOT / "tmp"
TEMPLATE = ROOT / "template"
RAW = ROOT / "raw"

_base = json.loads(Path(__import__("os").environ["FFP_HARNESS"], "ffbench_prefs.json").read_text(encoding="utf-8"))
# Real network for public sites: drop the harness's closed-port proxy and local names.
PREFS = {k: v for k, v in _base.items()
         if not k.startswith("network.proxy.") and k != "network.dns.localDomains"}

XULSTORE = json.dumps({"chrome://browser/content/browser.xhtml": {"main-window": {
    "screenX": "40", "screenY": "40", "width": "1280", "height": "900", "sizemode": "normal"}}})


def free_gb():
    return psutil.virtual_memory().available / 2**30


def wait_mem(log=print):
    t = time.monotonic()
    while free_gb() < float(__import__("os").environ.get("FFP_MIN_FREE_GB") or 8):
        if time.monotonic() - t > 600:
            raise fb.BenchmarkError("less than 8 GB free for 10 minutes")
        time.sleep(5)
    return round(free_gb(), 1)


def new_profile(from_template=True):
    TMP.mkdir(parents=True, exist_ok=True)
    path = Path(tempfile.mkdtemp(prefix="p-", dir=TMP))
    if from_template and TEMPLATE.exists():  # no template in the project: new empty profile
        shutil.rmtree(path)
        shutil.copytree(TEMPLATE, path, ignore=shutil.ignore_patterns(
            "lock", "parent.lock", ".parentlock", "user.js", "cache2", "startupCache"))
    return path


def launch(extra_prefs=None, headless=True, from_template=True, binary=BIN, url=None):
    wait_mem()
    profile = new_profile(from_template)
    prefs = dict(PREFS)
    prefs.update(extra_prefs or {})
    ff = fb.Firefox(Path(binary), profile, prefs, headless, startup_url=url,
                    profile_files={"xulstore.json": XULSTORE})
    try:
        ff.start()
    except Exception:
        with contextlib.suppress(Exception):
            ff.close()
        shutil.rmtree(profile, ignore_errors=True)
        raise
    return ff


def own_leftovers(ff):
    """Processes still running from this launch only: started from this agent's own copies
    (its work folder) AND (its profile path is on the command line, or it was
    started by this launch's main process: '-parentPid N'). Other browsers of this agent
    running at the same time are left alone."""
    out = []
    main = ff.process.pid if ff.process else -1
    prof = str(ff.profile).lower()
    for p in psutil.process_iter(["exe", "cmdline"]):
        e = (p.info["exe"] or "").lower()
        if not (e.startswith(str(BIN.parent).lower() + __import__("os").sep) and e.endswith(BIN.name)):
            continue
        cl = [c.lower() for c in (p.info["cmdline"] or [])]
        mine = any(prof in c for c in cl) or p.pid == main
        if "-parentpid" in cl:
            i = cl.index("-parentpid")
            mine = mine or (i + 1 < len(cl) and cl[i + 1] == str(main))
        if mine:
            out.append(p)
    return out


def finish(ff):
    try:
        ff.close()
    except fb.BenchmarkError as e:
        # the harness refuses to touch processes whose parent exited first; they are
        # ours (started from our own copy), so stop them by pid and start time here.
        print("cleanup note:", str(e)[:200], flush=True)
    finally:
        time.sleep(1)
        left = own_leftovers(ff)
        for p in left:
            with contextlib.suppress(psutil.Error):
                p.terminate()
        psutil.wait_procs(left, timeout=5)
        shutil.rmtree(ff.profile, ignore_errors=True)


class CpuTracker:
    """Samples CPU time of every process of the launch every 0.25 s so that processes
    that exit inside a window still count (last sample kept)."""

    def __init__(self, ff):
        self.ff = ff
        self.last = {}
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.t = threading.Thread(target=self.run, daemon=True)
        self.t.start()

    def sample(self):
        for p in self.ff.tree.collect():
            try:
                ct = p.cpu_times()
                with self.lock:
                    self.last[(p.pid, p.create_time())] = ct.user + ct.system
            except (psutil.Error, OSError):
                pass

    def run(self):
        while not self.stop.is_set():
            self.sample()
            self.stop.wait(0.25)

    def total(self):
        self.sample()
        with self.lock:
            return sum(self.last.values())

    def close(self):
        self.stop.set()


SETUP = r"""
if (!Services.wm.getMostRecentWindow("navigator:browser").__s2) {
  const s = Services.wm.getMostRecentWindow("navigator:browser").__s2 = {on: false, browserId: 0, reqs: [], errs: []};
  s.obs = { observe(subject, topic) {
    if (!s.on) return;
    let ch; try { ch = subject.QueryInterface(Ci.nsIHttpChannel); } catch (e) { return; }
    let bc = null;
    try { const li = ch.loadInfo; bc = li.browsingContext || li.workerAssociatedBrowsingContext; } catch (e) {}
    if (!bc || !bc.top || bc.top.browserId !== s.browserId) return;
    let ts = 0, enc = 0, fromCache = false;
    try { ts = ch.transferSize; } catch (e) {}
    try { enc = ch.encodedBodySize; } catch (e) {}
    try { fromCache = ch.QueryInterface(Ci.nsICacheInfoChannel).isFromCache(); } catch (e) {}
    s.reqs.push([ch.URI.host, ch.status >>> 0, ts, enc, fromCache ? 1 : 0, topic === "http-on-failed-opening-request" ? 1 : 0]);
  }};
  Services.obs.addObserver(s.obs, "http-on-stop-request");
  Services.obs.addObserver(s.obs, "http-on-failed-opening-request");
  s.cons = { observe(m) {
    if (!s.on) return;
    try {
      m.QueryInterface(Ci.nsIScriptError);
      if (m.isFromChromeContext) return;
      if (!(m.flags === Ci.nsIScriptError.errorFlag || m.flags === 0)) return;
      if (!/javascript/i.test(m.category)) return;
      s.errs.push(String(m.errorMessage).slice(0, 160));
    } catch (e) {}
  }};
  Services.console.registerListener(s.cons);
}
const b = Services.wm.getMostRecentWindow("navigator:browser").gBrowser.selectedBrowser;
Services.wm.getMostRecentWindow("navigator:browser").__s2.browserId = b.browserId;
return b.browserId;
"""

START = 'const s = Services.wm.getMostRecentWindow("navigator:browser").__s2; s.reqs = []; s.errs = []; s.on = true; return true;'

STOP = r"""
const done = arguments[arguments.length - 1];
const s = Services.wm.getMostRecentWindow("navigator:browser").__s2; s.on = false;
const b = Services.wm.getMostRecentWindow("navigator:browser").gBrowser.selectedBrowser;
let blocked = {};
Promise.resolve(b.browsingContext.currentWindowGlobal ? b.browsingContext.currentWindowGlobal.contentBlockingLog : "{}").then(j => {
  try {
    const log = JSON.parse(j);
    for (const origin in log) for (const e of log[origin]) {
      if (e[1]) { const k = "0x" + (e[0] >>> 0).toString(16); blocked[k] = (blocked[k] || 0) + 1; }
    }
  } catch (e) { blocked.error = String(e); }
  done({reqs: s.reqs, errs: s.errs, blocked,
        procs: b.browsingContext.currentWindowGlobal ? b.browsingContext.currentWindowGlobal.osPid : null});
}, e => done({reqs: s.reqs, errs: s.errs, blocked: {error: String(e)}}));
"""

TIMING = r"""
const done = arguments[arguments.length - 1];
const n = performance.getEntriesByType('navigation')[0] || {};
const paints = {};
for (const p of performance.getEntriesByType('paint')) paints[p.name] = p.startTime;
let lcp = null;
try {
  new PerformanceObserver(l => { const e = l.getEntries(); if (e.length) lcp = e[e.length - 1].startTime; })
    .observe({type: 'largest-contentful-paint', buffered: true});
} catch (e) {}
setTimeout(() => done({url: location.href, title: document.title.slice(0, 80),
  load: n.loadEventEnd || null, dcl: n.domContentLoadedEventEnd || null, ttfb: n.responseStart || null,
  proto: n.nextHopProtocol || null, fcp: paints['first-contentful-paint'] ?? null, lcp,
  nodes: document.getElementsByTagName('*').length,
  frames: document.querySelectorAll('iframe').length,
  text: (document.body ? document.body.innerText.length : 0)}), 150);
"""


def setup(ff):
    ff.protocol.call("WebDriver:SetTimeouts", {"pageLoad": 25_000, "script": 15_000})
    return ff.chrome(SETUP)


def tree_mem(ff):
    """Private bytes of every confirmed process of the launch. A process whose parent
    exited before it could be checked stays 'uncertain' in the harness; it is left out
    and counted, instead of failing the load."""
    procs = ff.tree.collect()
    tot = {"private_bytes": 0, "private_working_set_bytes": 0, "process_count": 0,
           "uncertain": len(ff.tree.uncertain)}
    for p in procs:
        try:
            m = fb.process_memory(p)
        except (psutil.Error, OSError):
            continue
        tot["private_bytes"] += m["private_bytes"] or 0
        tot["private_working_set_bytes"] += m.get("private_working_set_bytes") or 0
        tot["process_count"] += 1
    return tot


def measure(ff, cpu, url, window_s=7.0, shot=None):
    """Navigate the current tab to url; collect over a window of max(window_s, load + 1 s)."""
    ff.chrome(START)
    c0 = cpu.total()
    t0 = time.monotonic()
    timed_out = False
    try:
        ff.navigate(url)
    except fb.BenchmarkError as e:
        timed_out = "Timeout" in str(e) or "timeout" in str(e)
        if not timed_out:
            raise
    t_nav = time.monotonic() - t0
    end = t0 + max(window_s, t_nav + 1.0)
    while time.monotonic() < end:
        time.sleep(0.05)
    c1 = cpu.total()
    try:
        timing = ff.protocol.call("WebDriver:ExecuteAsyncScript", {"script": TIMING, "args": []},
                                  timeout=20)["value"]
    except fb.BenchmarkError as e:
        timing = {"error": str(e)[:200]}
    net = ff.chrome(STOP, asynchronous=True, timeout=15)
    ff.protocol.call("WebDriver:SetTimeouts", {"pageLoad": 25_000, "script": 15_000})
    mem = tree_mem(ff)
    reqs = net["reqs"]
    ok = [r for r in reqs if r[1] == 0]
    out = {"url": url, "timed_out": timed_out, "nav_s": round(t_nav, 3),
           "window_s": round(time.monotonic() - t0, 2), "cpu_s": round(c1 - c0, 3),
           **timing,
           "requests": len(ok), "requests_failed": len(reqs) - len(ok),
           "bytes": sum(r[2] for r in ok), "body_bytes": sum(r[3] for r in ok),
           "from_cache": sum(r[4] for r in ok),
           "hosts": len({r[0] for r in ok}),
           "fail_status": _count(hex(r[1]) for r in reqs if r[1] != 0),
           "host_counts": dict(sorted(_count(r[0] for r in ok).items(), key=lambda kv: -kv[1])[:80]),
           "blocked": net["blocked"], "errors": len(net["errs"]), "error_msgs": net["errs"][:12],
           "mem_private": mem and mem.get("private_bytes"),
           "mem_pws": mem and mem.get("private_working_set_bytes"),
           "processes": mem and mem.get("process_count"), "uncertain": mem and mem.get("uncertain")}
    if shot:
        try:
            png = ff.protocol.call("WebDriver:TakeScreenshot", {"full": False, "hash": False},
                                   timeout=20)["value"]
            Path(shot).parent.mkdir(parents=True, exist_ok=True)
            Path(shot).write_bytes(base64.b64decode(png))
            out["shot"] = str(shot)
        except Exception as e:  # noqa: BLE001
            out["shot_error"] = str(e)[:200]
    return out


def _count(it):
    d = {}
    for k in it:
        d[k] = d.get(k, 0) + 1
    return d


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=1), encoding="utf-8")
    os.replace(tmp, path)


TABLES = r"""
const done = arguments[arguments.length - 1];
const db = Cc["@mozilla.org/url-classifier/dbservice;1"].getService(Ci.nsIUrlClassifierDBService);
db.getTables({handleEvent(t) { done(t); }});
"""


def tables(ff):
    """Names of url-classifier tables that hold data (one line per table, 'name;a:...')."""
    t = ff.chrome(TABLES, asynchronous=True, timeout=20)
    return sorted(line.split(";")[0] for line in t.splitlines() if line.strip())


MEMREP = r"""
const done = arguments[arguments.length - 1];
const mgr = Cc["@mozilla.org/memory-reporter-manager;1"].getService(Ci.nsIMemoryReporterManager);
const out = {};
mgr.getReports((proc, path, kind, units, amount) => {
  if (proc) return;  // parent process only (its name is empty)
  if (path.startsWith("explicit/content-classifier") || path.startsWith("explicit/url-classifier") || path == "resident-unique" || path == "explicit")
    out[path] = (out[path] || 0) + amount;
}, null, () => done(out), null, false);
"""


def reporter(ff):
    """Parent-process memory reports for the two classifiers (bytes)."""
    return ff.chrome(MEMREP, asynchronous=True, timeout=60)


STARTLISTS = r"""
const done = arguments[arguments.length - 1];
const t0 = ChromeUtils.now();
const topic = "test-content-classifier-filter-lists-loaded";
let finished = false;
const obs = { observe() { if (finished) return; finished = true; Services.obs.removeObserver(obs, topic); done({ms: ChromeUtils.now() - t0}); } };
Services.obs.addObserver(obs, topic);
const svc = Cc["@mozilla.org/content-classifier-service;1"].getService(Ci.nsIContentClassifierService);
svc.onListsChanged(["test_block"], []);
setTimeout(() => { if (!finished) { finished = true; done({ms: null, timeout: true}); } }, 30000);
"""


def start_lists(ff):
    """Start Firefox's built-in filter engine: the service is created lazily and only
    builds the list-file engine when told the list changed (it does not at start-up)."""
    return ff.chrome(STARTLISTS, asynchronous=True, timeout=40)
