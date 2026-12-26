# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Compare any Firefox copy (B) against official Firefox 162.0.2 (A), in pairs.

  python -I compare.py --a OFFICIAL_EXE --b OUR_EXE [--quick] [--headless|--visible]
                       [--cases start,sites,memory,react,idle,works] [--rounds N]
                       [--out NAME] [--report-only] [--hold-slot] [--sites a,b,..]

What it does
- Plans every single browser run ("job") for the chosen cases. Runs alternate A and B
  (A first in even rounds, B first in odd rounds), so both see the same PC load.
- Every job runs in its own Python process started through the slot program (config.json "slots")
  (takes turns with the other agents and waits for free memory), with its own new
  temporary profile (copy of template-used, or an empty folder for "new profile").
- Resumable: results are kept per job in runs/NAME/jobs/*.json; a job that is done is
  not run again; a failed job is tried once more, and both tries are reported.
- Local test pages on port 8817 (served by this process). Real public sites are visited
  at most a few times per run, one page at a time.
- Stops only processes it started (the harness tracks each launch's own process tree by
  process id and start time); never by name.
- Writes runs/NAME/results.json and runs/NAME/report.md.
- --hold-slot: take one slot for the whole comparison (faster when other agents queue
  long jobs); the free-memory wait then happens before each browser run here.

Full (about 4 to 5 hours): start 10 rounds x used/new profile; 25 sites x 3 rounds;
memory 1/10/30 news tabs, 30 light tabs, 26 real sites (+100 news tabs with 35 GB free)
x 2 rounds, sleep time 60 s; reacting 3 rounds; idle 10 min x 2 rounds; works 1 round.
Quick (about 14 minutes, one merge step): start 6 rounds (used profile); 4 sites
(cnn, guardian, wikipedia, python) x 1 round, 15 s load limit; memory 10 news tabs,
sleep time 30 s, no 3-minute point; reacting and works 1 round; no idle.
--rounds N sets the rounds of every case.

Settings used for both browsers (everything else is each copy's own default):
  no default-browser question, no welcome / what's-new pages, no update download
  (app.update.disabledForTesting, honoured while the browser is remote-controlled),
  telemetry and Glean uploads sent to the local port instead of Mozilla (collection and
  sending still happen and are counted; no data leaves the PC), *.test names local.
  Memory case: unused tabs may sleep after S seconds instead of 10 minutes
  (browser.tabs.sleep.* for copies that have tab sleep; official has no time-based
  sleeping, only low-memory unloading).
"""
import sys
sys.dont_write_bytecode = True
import argparse, contextlib, hashlib, json, math, os, random, re, shutil, subprocess, tempfile, threading, time
from http.server import ThreadingHTTPServer
from pathlib import Path
from statistics import median
from urllib.parse import urlsplit

HERE = Path(__import__("os").environ["FFP_TESTWORK"])  # results, profiles (work folder)
TOOLS = Path(__import__("os").environ["FFP_PROJECT"]) / "tests/c/compare/tools"
sys.path.insert(0, str(TOOLS))
SLOT = Path(__import__("os").environ["FFP_SLOTS"]) / "slot.py"
PORT = 8817
TEMPLATE = HERE / "template-used"
TMP = HERE / "tmp"
GB = 2 ** 30
MiB = 2 ** 20

import psutil  # noqa: E402

LOCAL_NAMES = [f"site{i:03d}.test" for i in range(1, 111)] + ["ads1.test", "ads2.test"]

BASE_PREFS = {
    "browser.shell.checkDefaultBrowser": False,
    "browser.startup.homepage_override.mstone": "ignore",
    "startup.homepage_welcome_url": "",
    "startup.homepage_welcome_url.additional": "",
    "browser.aboutwelcome.enabled": False,
    "browser.startup.page": 0,
    "browser.startup.homepage": "about:blank",
    "browser.warnOnQuit": False,
    "browser.tabs.warnOnClose": False,
    "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
    "termsofuse.bypassNotification": True,
    "app.update.disabledForTesting": True,
    "toolkit.telemetry.server": f"http://127.0.0.1:{PORT}/__sink/telemetry",
    "telemetry.fog.test.localhost_port": PORT,
    "network.dns.localDomains": ",".join(LOCAL_NAMES),
}

XULSTORE = json.dumps({"chrome://browser/content/browser.xhtml": {"main-window": {
    "screenX": "40", "screenY": "40", "width": "1280", "height": "900", "sizemode": "normal"}}})

# ---------------------------------------------------------------- sites
# 25 public sites (from speed2/tools/sites.py, minus the three that showed a robot check
# to both browsers there, plus light ones). heavy = many ads/trackers/scripts.
SITES = [
    ("heavy", "bbc", "https://www.bbc.com/news"),
    ("heavy", "guardian", "https://www.theguardian.com/international"),
    ("heavy", "cnn", "https://edition.cnn.com/"),
    ("heavy", "apnews", "https://apnews.com/"),
    ("heavy", "weather", "https://weather.com/"),
    ("heavy", "espn", "https://www.espn.com/"),
    ("heavy", "cnet", "https://www.cnet.com/"),
    ("heavy", "britannica", "https://www.britannica.com/"),
    ("heavy", "ebay", "https://www.ebay.com/"),
    ("heavy", "twitch", "https://www.twitch.tv/"),
    ("heavy", "reddit", "https://www.reddit.com/r/firefox/"),
    ("heavy", "stackoverflow", "https://stackoverflow.com/questions"),
    ("heavy", "youtube", "https://www.youtube.com/"),
    ("light", "hackernews", "https://news.ycombinator.com/"),
    ("light", "mdn", "https://developer.mozilla.org/en-US/docs/Web/JavaScript"),
    ("light", "python", "https://docs.python.org/3/"),
    ("light", "mslearn", "https://learn.microsoft.com/en-us/windows/"),
    ("light", "osm", "https://www.openstreetmap.org/"),
    ("light", "wikipedia", "https://en.wikipedia.org/wiki/Firefox"),
    ("light", "github", "https://github.com/mozilla/pdf.js"),
    ("light", "w3c", "https://www.w3.org/"),
    ("light", "gnu", "https://www.gnu.org/"),
    ("light", "rustbook", "https://doc.rust-lang.org/book/"),
    ("light", "ikea", "https://www.ikea.com/us/en/"),
    ("light", "vimeo", "https://vimeo.com/"),
]
QUICK_SITES = ["cnn", "guardian", "wikipedia", "python"]


def real_sites_26():
    js = (TOOLS / "browser_realsites.js").read_text(encoding="utf-8")
    return re.findall(r'\["[a-z]+", "(https://[^"]+)"\]', js)


# ---------------------------------------------------------------- local pages
def make_server():
    import pages
    fixtures = pages.build(PORT)
    fixtures["/startup"] = fixtures["/light"]
    fixtures["/back1"] = ("text/html; charset=utf-8", b"<!DOCTYPE html><title>back one</title><h1>Page one</h1>"
                          + b"<p>text</p>" * 200)
    fixtures["/back2"] = ("text/html; charset=utf-8", b"<!DOCTYPE html><title>back two</title><h1>Page two</h1>"
                          + b"<p>more text</p>" * 200)
    fixtures["/dl/file.bin"] = ("application/octet-stream", bytes(range(256)) * 4096)  # 1 MiB
    fixtures["/video"] = ("text/html; charset=utf-8", VIDEO_PAGE.encode())
    sink = {"n": 0, "bytes": 0, "paths": {}}
    lock = threading.Lock()

    class H(pages.Handler):
        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/__sink":
                with lock:
                    data = json.dumps(sink).encode()
                    sink.update(n=0, bytes=0, paths={})
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if path == "/dl/file.bin":
                data = fixtures[path][1]
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", 'attachment; filename="file.bin"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            return super().do_GET()

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n else b""
            key = "/".join(urlsplit(self.path).path.split("/")[:5])
            with lock:
                sink["n"] += 1
                sink["bytes"] += len(body)
                sink["paths"][key] = sink["paths"].get(key, 0) + 1
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_PUT = do_POST

    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    httpd.daemon_threads = True
    httpd.fixtures = fixtures
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def sink_take():
    import urllib.request
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/__sink", timeout=5) as r:
        return json.loads(r.read())


# A page that records 2 s of a canvas animation into a WebM video with the browser's own
# encoder, then plays it muted; the title says whether it played (no download needed).
VIDEO_PAGE = """<!DOCTYPE html><title>video wait</title><canvas id=c width=320 height=180></canvas>
<video id=v muted playsinline></video><script>
const c = document.getElementById('c'), x = c.getContext('2d'); let f = 0;
const draw = () => { x.fillStyle = 'hsl(' + (f++ * 7 % 360) + ',80%,50%)'; x.fillRect(0, 0, 320, 180);
  x.fillStyle = '#fff'; x.fillText('frame ' + f, 20, 90); if (f < 400) requestAnimationFrame(draw); };
draw();
try {
  const rec = new MediaRecorder(c.captureStream(30), {mimeType: 'video/webm'}); const parts = [];
  rec.ondataavailable = e => parts.push(e.data);
  rec.onstop = () => { const v = document.getElementById('v'); v.loop = true;
    v.src = URL.createObjectURL(new Blob(parts, {type: 'video/webm'}));
    v.play().then(() => { const t = setInterval(() => { if (v.currentTime > 0.5) {
      document.title = 'video played ' + v.currentTime.toFixed(2); clearInterval(t); } }, 100); },
      e => document.title = 'video error ' + e); };
  rec.start(); setTimeout(() => rec.stop(), 2000);
} catch (e) { document.title = 'video error ' + e; }
</script>"""

# ---------------------------------------------------------------- chrome scripts
WIN = 'Services.wm.getMostRecentWindow("navigator:browser")'

ERRORS = """
const msgs = Services.console.getMessageArray() || [];
const out = [];
for (const m of msgs) {
  if (m instanceof Ci.nsIScriptError) {
    if (m.flags & Ci.nsIScriptError.warningFlag || m.flags & 1) continue;
    if (!m.isFromChromeContext && !/^(chrome|resource|moz-src|jar):/.test(m.sourceName || "")) continue;
    out.push((m.sourceName || "").replace(/^.*\\//, "") + ": " + (m.errorMessage || m.message).slice(0, 200));
  }
}
return out;
"""

NEWTAB_OPEN = """
const done = arguments[arguments.length - 1];
const win = %s;
const g = win.gBrowser;
let switched = null, basic = null;
const events = [];
const start = ChromeUtils.now();
const h = (ev) => { events.push([ev.detail?.tab, ChromeUtils.now() - start]); };
g.addEventListener("TabSwitched", h);
win.BrowserCommands.openTab();
const tab = g.selectedTab;
const poll = () => {
  const el = ChromeUtils.now() - start;
  if (switched === null) { const e = events.find(x => x[0] === tab); if (e) switched = e[1]; }
  if (basic === null && !tab.hasAttribute("busy") && tab.linkedBrowser.currentURI.spec !== "about:blank") basic = el;
  const ready = switched !== null && basic !== null;
  if (ready || el > 15000) {
    g.removeEventListener("TabSwitched", h);
    const r = {ms: ready ? Math.max(switched, basic) : null, switched_ms: switched, not_busy_ms: basic,
               url: tab.linkedBrowser.currentURI.spec};
    g.removeTab(tab, {animate: false});
    done(r);
  } else win.setTimeout(poll, 5);
};
poll();
""" % WIN

# from harness ffbench_extra.TAB_SWITCH (waits for Firefox's own TabSwitched event)
TAB_SWITCH = """
const done = arguments[arguments.length - 1];
const win = %s;
const g = win.gBrowser;
const tab = g.tabs[%%d];
if (!tab || g.selectedTab === tab) { done({error: "no such tab or already selected"}); return; }
let finished = false;
const timer = win.setTimeout(() => { if (!finished) { finished = true; done({error: "no TabSwitched in 10 s"}); } }, 10000);
const handler = (event) => {
  if (event.detail?.tab !== tab || finished) return;
  finished = true;
  g.removeEventListener("TabSwitched", handler);
  win.clearTimeout(timer);
  done({ms: ChromeUtils.now() - start});
};
g.addEventListener("TabSwitched", handler);
const start = ChromeUtils.now();
g.selectedTab = tab;
""" % WIN

DISCARD = """
const g = %s.gBrowser; const tab = g.tabs[%%d];
g.discardBrowser(tab, true);
return {pending: tab.hasAttribute("pending"), panel: Boolean(tab.linkedPanel)};
""" % WIN

# from profile-memory/tools/run_profile.py RETURN_TO: picture shown and document loaded
RETURN_TO = """
const done = arguments[arguments.length - 1];
const win = %s;
const g = win.gBrowser;
const tab = g.tabs[%%d];
const wasPending = tab.hasAttribute("pending") || !tab.linkedPanel;
let switched = null, loaded = null;
const start = ChromeUtils.now();
const h = (ev) => { if (ev.detail?.tab === tab && switched === null) switched = ChromeUtils.now() - start; };
const listener = { onStateChange(browser, wp, req, flags, status) {
  if (browser === tab.linkedBrowser && wp.isTopLevel && loaded === null &&
      (flags & Ci.nsIWebProgressListener.STATE_STOP) && (flags & Ci.nsIWebProgressListener.STATE_IS_WINDOW))
    loaded = ChromeUtils.now() - start; } };
g.addEventListener("TabSwitched", h);
g.addTabsProgressListener(listener);
g.selectedTab = tab;
const poll = () => {
  const el = ChromeUtils.now() - start;
  const ready = switched !== null && (loaded !== null || !wasPending);
  if (ready || el > 30000) {
    g.removeEventListener("TabSwitched", h); g.removeTabsProgressListener(listener);
    done({was_sleeping: wasPending, switched_ms: switched, loaded_ms: loaded, timeout: !ready,
          ms: loaded !== null ? Math.max(loaded, switched || 0) : switched});
  } else win.setTimeout(poll, 5);
};
poll();
""" % WIN

TYPE = """
const done = arguments[arguments.length - 1];
const win = %s;
const TEXT = %%s;
(async () => {
  const u = win.gURLBar;
  u.focus(); u.select();
  const tip = Cc["@mozilla.org/text-input-processor;1"].createInstance(Ci.nsITextInputProcessor);
  if (!tip.beginInputTransactionForTests(win)) throw new Error("no input transaction");
  const times = [];
  for (const ch of TEXT) {
    const code = ch === " " ? "Space" : "Key" + ch.toUpperCase();
    const ev = new win.KeyboardEvent("", {key: ch, code, keyCode: ch === " " ? 32 : ch.toUpperCase().charCodeAt(0)});
    const t0 = ChromeUtils.now();
    tip.keydown(ev); tip.keyup(ev);
    await new Promise(r => win.setTimeout(r, 0));
    if (u.lastQueryContextPromise) await u.lastQueryContextPromise;
    await new Promise(r => win.requestAnimationFrame(() => win.setTimeout(r, 0)));
    times.push(ChromeUtils.now() - t0);
    await new Promise(r => win.setTimeout(r, 150));
  }
  const value = u.value;
  const rows = u.view?.visibleResults?.length ?? null;
  const esc = new win.KeyboardEvent("", {key: "Escape", code: "Escape", keyCode: 27});
  tip.keydown(esc); tip.keyup(esc); tip.keydown(esc); tip.keyup(esc);
  win.gBrowser.selectedBrowser.focus();
  done({times, value, rows});
})().catch(e => done({error: String(e)}));
""" % WIN

BACK = """
const done = arguments[arguments.length - 1];
const win = %s;
const g = win.gBrowser; const b = g.selectedBrowser;
const target = %%s;
const start = ChromeUtils.now();
g.goBack();
const poll = () => {
  const el = ChromeUtils.now() - start;
  if ((b.currentURI.spec === target && !g.selectedTab.hasAttribute("busy")) || el > 15000) {
    win.requestAnimationFrame(() => win.requestAnimationFrame(() =>
      done({ms: ChromeUtils.now() - start, url: b.currentURI.spec, timeout: el > 15000})));
  } else win.setTimeout(poll, 2);
};
poll();
""" % WIN

TABS = """
const win = %s;
return win.gBrowser.tabs.map(t => ({url: t.linkedBrowser.currentURI.spec,
  asleep: !t.linkedPanel || t.hasAttribute("pending"), selected: t.selected}));
""" % WIN

SELECT = WIN + ".gBrowser.selectedTab = " + WIN + ".gBrowser.tabs[%d]; return true;"

NETLOG_ON = """
const w = %s;
if (!w.__cmpnet) {
  const s = w.__cmpnet = {on: true, reqs: []};
  s.obs = { observe(subject, topic) {
    if (!s.on) return;
    let ch; try { ch = subject.QueryInterface(Ci.nsIHttpChannel); } catch (e) { return; }
    let top = false;
    try { const bc = ch.loadInfo.browsingContext; top = Boolean(bc); } catch (e) {}
    s.reqs.push([ch.URI.host, top ? 1 : 0]);
  }};
  Services.obs.addObserver(s.obs, "http-on-modify-request");
}
w.__cmpnet.reqs = []; w.__cmpnet.on = true;
return true;
""" % WIN
NETLOG_OFF = "const s = %s.__cmpnet; s.on = false; return s.reqs;" % WIN

# ---------------------------------------------------------------- browser helpers


class Browser:
    """One launch: own temporary profile, harness launcher (process tree by id + start time)."""

    def __init__(self, job, kind="used", extra=None, url=None, profile=None):
        import ffbench_browser as fb
        self.fb = fb
        TMP.mkdir(parents=True, exist_ok=True)
        if profile is None:
            profile = Path(tempfile.mkdtemp(prefix=f"p-{job['side']}-", dir=TMP))
            if kind == "used":
                shutil.rmtree(profile)
                shutil.copytree(TEMPLATE, profile, ignore=shutil.ignore_patterns(
                    "lock", "parent.lock", ".parentlock", "user.js", "cache2", "startupCache"))
        self.profile = profile
        prefs = dict(BASE_PREFS)
        prefs.update(job.get("prefs") or {})
        prefs.update(extra or {})
        self.ff = fb.Firefox(Path(job["exe"]), profile, prefs, job["headless"], startup_url=url,
                             profile_files={"xulstore.json": XULSTORE})
        self.job = job

    def start(self):
        try:
            self.ff.start()
        except Exception:
            self.close(keep=False)
            raise
        self.note_pids()
        return self.ff

    def note_pids(self):
        try:
            p = Path(self.job["pids_file"])
            old = json.loads(p.read_text()) if p.exists() else []
            p.write_text(json.dumps(old + self.ff.tree.owned()))
        except Exception:
            pass

    def close(self, keep=False):
        err = None
        try:
            if self.ff.tree is not None:
                self.note_pids()
            self.ff.close()
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__}: {str(e)[:300]}"
        finally:
            if not keep:
                shutil.rmtree(self.profile, ignore_errors=True)
        return err


def tree_totals(ff):
    """Private bytes, private working set, processor seconds of the launch's processes."""
    import ffbench_browser as fb
    out = {"private_mb": 0.0, "ram_mb": 0.0, "cpu_s": 0.0, "processes": 0}
    for p in ff.tree.collect():
        try:
            with p.oneshot():
                mi = p.memory_info()
                ct = p.cpu_times()
            out["private_mb"] += mi.private / MiB
            out["ram_mb"] += (fb.windows_private_working_set(p.pid) or 0) / MiB
            out["cpu_s"] += ct.user + ct.system
            out["processes"] += 1
        except (psutil.Error, OSError):
            continue
    return {k: round(v, 3) for k, v in out.items()}


class Tracker:
    """Samples processor time and disk writes of every process of the launch each 0.5 s,
    so that processes that end inside a window still count (last sample kept)."""

    def __init__(self, ff):
        self.ff = ff
        self.last = {}
        self.lock = threading.Lock()
        self.stop = threading.Event()
        threading.Thread(target=self.run, daemon=True).start()

    def sample(self):
        for p in self.ff.tree.collect():
            try:
                with p.oneshot():
                    ct = p.cpu_times()
                    io = p.io_counters()
                    key = (p.pid, p.create_time())
                with self.lock:
                    self.last[key] = (ct.user + ct.system, io.write_bytes, io.write_count)
            except (psutil.Error, OSError):
                pass

    def run(self):
        while not self.stop.is_set():
            self.sample()
            self.stop.wait(0.5)

    def snap(self):
        self.sample()
        with self.lock:
            return dict(self.last)

    @staticmethod
    def delta(a, b):
        cpu = wb = wc = 0.0
        for k, v in b.items():
            base = a.get(k, (0, 0, 0))
            cpu += v[0] - base[0]
            wb += v[1] - base[1]
            wc += v[2] - base[2]
        return {"cpu_s": round(cpu, 3), "write_mb": round(wb / MiB, 3), "write_ops": int(wc)}

    def close(self):
        self.stop.set()


def settle(ff, min_wait=10, window=5, max_wait=90):
    """Wait until total private memory is steady (5 samples within 1 % or 3 MiB)."""
    time.sleep(min_wait)
    t0 = time.monotonic()
    hist = []
    while True:
        tot = tree_totals(ff)
        hist = (hist + [tot["private_mb"]])[-window:]
        if len(hist) == window and max(hist) - min(hist) <= max(0.01 * hist[-1], 3):
            return round(min_wait + time.monotonic() - t0, 1)
        if time.monotonic() - t0 > max_wait:
            return None
        time.sleep(1)


def chrome_async(ff, script, timeout=30):
    out = ff.chrome(script, asynchronous=True, timeout=timeout)
    ff.protocol.call("WebDriver:SetTimeouts", {"script": 10_000})
    return out


def idle_startup(ff, timeout=90):
    try:
        ff.wait_for_idle_startup(timeout)
        return True
    except Exception:  # noqa: BLE001
        return False


def local(path, host="127.0.0.1"):
    return f"http://{host}:{PORT}{path}"


# ---------------------------------------------------------------- cases (run in the worker)


def case_start(job):
    b = Browser(job, kind=job["kind"], url=local("/startup"))
    t_launch = time.time()
    ff = b.start()
    rec = {}
    try:
        tr = Tracker(ff)
        try:
            rec["paint_ms"] = round(ff.first_paint())
        except Exception as e:  # noqa: BLE001
            rec["paint_ms"] = None
            rec["paint_error"] = str(e)[:200]
        timing = ff.completed_page(local("/startup"))
        rec["page_ms"] = round(timing["end_epoch_ms"] - ff.launch_epoch_ms)
        ok = idle_startup(ff, 90)
        rec["ready_ms"] = round(time.time() * 1000 - ff.launch_epoch_ms) if ok else None
        snap = tr.snap()
        rec["cpu_s"] = round(sum(v[0] for v in snap.values()), 3)
        rec["write_mb"] = round(sum(v[1] for v in snap.values()) / MiB, 2)
        tot = tree_totals(ff)
        rec["private_mb"] = tot["private_mb"]
        rec["processes"] = tot["processes"]
        tr.close()
        rec["version"] = ff.metadata["version"]
    finally:
        rec["close_error"] = b.close()
    rec["wall_s"] = round(time.time() - t_launch, 1)
    return rec


ROBOT_TITLES = ("just a moment", "attention required", "access denied", "are you a robot",
                "verify you are human", "verification required", "pardon our interruption")


def case_sites(job):
    import s2
    names = job["sites"]
    b = Browser(job, kind="used")
    ff = b.start()
    out = {"sites": {}}
    try:
        idle_startup(ff, 90)
        time.sleep(5)
        s2.PAGELOAD_MS = job.get("pageload_ms", 25_000)
        out["pageload_ms"] = s2.PAGELOAD_MS
        cpu = s2.CpuTracker(ff)
        s2.setup(ff)
        for cat, name, url in [s for s in SITES if s[1] in names]:
            r = {"group": cat}
            for visit in ("first", "repeat"):
                try:
                    m = s2.measure(ff, cpu, url, window_s=job["window_s"])
                    m.pop("error_msgs", None)
                    title = str(m.get("title") or "").lower()
                    if any(x in title for x in ROBOT_TITLES):
                        r[visit] = {"error": f"robot check shown instead of the page ({title[:60]})"}
                    else:
                        r[visit] = m
                except Exception as e:  # noqa: BLE001
                    r[visit] = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
                with contextlib.suppress(Exception):
                    ff.navigate("about:blank")
                time.sleep(1)
            out["sites"][name] = r
            print(f"   {name}: load {r['first'].get('load')} / {r['repeat'].get('load')}", flush=True)
        cpu.close()
        out["version"] = ff.metadata["version"]
    finally:
        out["close_error"] = b.close()
    return out


def checkpoint(ff, name, t_ref, min_wait=10):
    # Tabs may fall asleep while this measures (their processes end a few seconds
    # later): measure again, 10 s later, until the number asleep did not change.
    for again in range(5):
        before = sum(1 for t in ff.chrome(TABS) if t["asleep"])
        st = settle(ff, min_wait=min_wait)
        tot = tree_totals(ff)
        tabs = ff.chrome(TABS)
        if sum(1 for t in tabs if t["asleep"]) == before:
            break
        time.sleep(10)
    cp = {"name": name, "t": round(time.time() - t_ref, 1), "settle_s": st, **tot,
          "tabs": len(tabs), "asleep": sum(1 for t in tabs if t["asleep"])}
    print(f"   {name}: {cp['private_mb']:.0f} MiB private, {cp['ram_mb']:.0f} MiB RAM, "
          f"{cp['asleep']}/{cp['tabs']} asleep", flush=True)
    return cp


def case_memory(job):
    sc = job["scenario"]
    S = job["sleep_s"]
    need = job.get("need_gb", 8)
    if psutil.virtual_memory().available / GB < need:
        return {"skipped": f"only {psutil.virtual_memory().available / GB:.1f} GB free, {need} GB needed"}
    kind, n = sc.split("-")[0], int(sc.split("-")[1]) if "-" in sc else 26
    if kind == "news":
        urls = [local("/news", LOCAL_NAMES[i % 110]) for i in range(n)]
    elif kind == "light":
        urls = [local("/light", LOCAL_NAMES[i % 110]) for i in range(n)]
    else:
        urls = real_sites_26()
    extra = {"browser.tabs.sleep.afterSeconds": S, "browser.tabs.sleep.unseenAfterSeconds": S,
             "browser.tabs.sleep.manyTabsAfterSeconds": S, "browser.tabs.sleep.lowMemoryAfterSeconds": S}
    b = Browser(job, kind="used", extra=extra)
    ff = b.start()
    out = {"scenario": sc, "sleep_s": S, "load_errors": []}
    try:
        idle_startup(ff, 90)
        ff.protocol.call("WebDriver:SetTimeouts", {"pageLoad": 30_000, "script": 10_000})
        t_open = time.time()
        for i, url in enumerate(urls):
            if i:
                ff.new_tab()
            try:
                ff.navigate(url)
            except Exception as e:  # noqa: BLE001
                out["load_errors"].append(f"{url}: {str(e)[:120]}")
            time.sleep(2 if kind == "real" else 1)  # looked at
            if psutil.virtual_memory().available / GB < 6:
                raise RuntimeError("free memory fell below 6 GB while opening tabs")
        out["open_s"] = round(time.time() - t_open, 1)
        if len(urls) > 1:
            ff.chrome(SELECT % 0)
        t0 = time.time()  # every tab was looked at; now the user stays on the first tab
        cps = [checkpoint(ff, "looked_at", t0)]
        wait_until = t0 + S + job["check_s"]
        time.sleep(max(0, wait_until - time.time()))
        cps.append(checkpoint(ff, "sleep_time", t0, min_wait=5))
        if job["plus3"]:
            time.sleep(max(0, wait_until + 180 - time.time()))
            cps.append(checkpoint(ff, "plus3min", t0, min_wait=0))
        out["checkpoints"] = cps
        out["version"] = ff.metadata["version"]
    finally:
        out["close_error"] = b.close()
    return out


def med(xs):
    xs = [x for x in xs if isinstance(x, (int, float))]
    return round(median(xs), 2) if xs else None


def case_react(job):
    b = Browser(job, kind="used", url=local("/light", "site001.test"))
    ff = b.start()
    out = {}
    try:
        idle_startup(ff, 90)
        for i, path in enumerate(["/light", "/news", "/light", "/light"], start=2):
            ff.new_tab()
            ff.navigate(local(path, f"site{i:03d}.test"))
        ff.chrome(SELECT % 0)
        time.sleep(5)
        nt = []
        for _ in range(job["count"]):
            time.sleep(2)
            nt.append(chrome_async(ff, NEWTAB_OPEN, 20))
        out["newtab"] = nt
        sw = []
        target = 1
        for _ in range(job["count"] + 1):
            time.sleep(3)
            sw.append(chrome_async(ff, TAB_SWITCH % target, 15))
            target = 2 if target == 1 else 1
        out["switch"] = sw
        ff.chrome(SELECT % 0)
        ret = []
        for idx in (2, 3, 4)[:max(1, job["count"] // 2)]:
            time.sleep(2)
            d = ff.chrome(DISCARD % idx)
            time.sleep(1)
            r = chrome_async(ff, RETURN_TO % idx, 40)
            r["discard"] = d
            ret.append(r)
            ff.chrome(SELECT % 0)
        out["return_sleeping"] = ret
        ff.chrome(SELECT % 0)
        time.sleep(2)
        out["typing"] = chrome_async(ff, TYPE % json.dumps(job["text"]), 60)
        time.sleep(1)
        bk = []
        handles = ff.protocol.call("WebDriver:GetWindowHandles")
        handles = handles.get("value", handles) if isinstance(handles, dict) else handles
        ff.protocol.call("WebDriver:SwitchToWindow", {"handle": handles[0], "focus": True})
        ff.chrome(SELECT % 0)
        ff.navigate(local("/back1", "site001.test"))
        for _ in range(job["count"]):
            ff.navigate(local("/back2", "site001.test"))
            time.sleep(1)
            bk.append(chrome_async(ff, BACK % json.dumps(local("/back1", "site001.test")), 20))
            time.sleep(1)
        out["back"] = bk
        out["errors"] = ff.chrome(ERRORS)
        out["summary"] = {
            "newtab_ms": med([x.get("ms") for x in nt]),
            "switch_ms": med([x.get("ms") for x in sw]),
            "sleeping_tab_ms": med([x.get("ms") for x in ret]),
            "key_ms": med((out["typing"] or {}).get("times") or []),
            "back_ms": med([x.get("ms") for x in bk]),
        }
        print("   ", out["summary"], flush=True)
        out["version"] = ff.metadata["version"]
    finally:
        out["close_error"] = b.close()
    return out


def case_idle(job):
    b = Browser(job, kind="used", url=local("/light", "site001.test"))
    ff = b.start()
    out = {"minutes": job["idle_s"] / 60}
    try:
        idle_startup(ff, 90)
        for i, path in enumerate(["/news", "/light", "/news", "/light"], start=2):
            ff.new_tab()
            ff.navigate(local(path, f"site{i:03d}.test"))
        ff.chrome(SELECT % 0)
        tr = Tracker(ff)
        time.sleep(30)
        ff.chrome(NETLOG_ON)
        sink_take()
        a = tr.snap()
        time.sleep(job["idle_s"])
        bsnap = tr.snap()
        reqs = ff.chrome(NETLOG_OFF)
        sink = sink_take()
        tr.close()
        d = Tracker.delta(a, bsnap)
        ext = [r[0] for r in reqs if not r[0].endswith(".test") and r[0] not in ("127.0.0.1", "localhost")]
        hosts = {}
        for h in ext:
            hosts[h] = hosts.get(h, 0) + 1
        out.update(d)
        out["requests_out"] = len(ext)
        out["requests_local_pages"] = len(reqs) - len(ext)
        out["telemetry_to_local_sink"] = sink["n"]
        out["sink_paths"] = sink.get("paths")
        out["hosts"] = dict(sorted(hosts.items(), key=lambda x: -x[1])[:15])
        out["memory_end"] = tree_totals(ff)
        out["version"] = ff.metadata["version"]
        print("   ", {k: out[k] for k in ("cpu_s", "write_mb", "requests_out", "telemetry_to_local_sink")}, flush=True)
    finally:
        out["close_error"] = b.close()
    return out


WORKS_SEARCH = """
const done = arguments[arguments.length - 1];
const win = %s;
(async () => {
  let ss = win.Services?.search || Services.search, eng = null, host = null;
  for (const url of ["moz-src:///toolkit/components/search/SearchService.sys.mjs",
                     "resource://gre/modules/SearchService.sys.mjs"]) {
    if (ss) break;
    try { const m = ChromeUtils.importESModule(url); ss = m.SearchService?.wrappedJSObject ?? m.SearchService ?? m.lazy; } catch (e) {}
  }
  try { await ss.init?.(); eng = await ss.getDefault(); host = eng.getSubmission("firefox").uri.host; } catch (e) {}
  const u = win.gURLBar; u.focus(); u.value = "firefox web browser";
  const tip = Cc["@mozilla.org/text-input-processor;1"].createInstance(Ci.nsITextInputProcessor);
  tip.beginInputTransactionForTests(win);
  const sp = new win.KeyboardEvent("", {key: "s", code: "KeyS", keyCode: 83}); tip.keydown(sp); tip.keyup(sp);
  if (u.lastQueryContextPromise) await u.lastQueryContextPromise;
  const en = new win.KeyboardEvent("", {key: "Enter", code: "Enter", keyCode: 13}); tip.keydown(en); tip.keyup(en);
  const t0 = ChromeUtils.now();
  while (ChromeUtils.now() - t0 < 15000) {
    const cu = win.gBrowser.selectedBrowser.currentURI;
    let h = ""; try { h = cu.host; } catch (e) {}
    const words = /firefox(\\+|%%20)web(\\+|%%20)browsers/i.test(cu.spec);
    if ((host && h === host) || (!host && /^https?:/.test(cu.spec) && words)) {
      done({ok: true, engine: eng?.name ?? "(engine not readable; page address checked)", host: h}); return; }
    await new Promise(r => win.setTimeout(r, 100));
  }
  done({ok: false, engine: eng?.name, host, at: win.gBrowser.selectedBrowser.currentURI.spec.slice(0, 80)});
})().catch(e => done({ok: false, error: String(e)}));
""" % WIN

WORKS_BOOKMARK = """
const done = arguments[arguments.length - 1];
const {PlacesUtils} = ChromeUtils.importESModule("resource://gre/modules/PlacesUtils.sys.mjs");
(async () => {
  const url = "%s";
  await PlacesUtils.bookmarks.insert({parentGuid: PlacesUtils.bookmarks.toolbarGuid, url, title: "test mark"});
  const f = await PlacesUtils.bookmarks.fetch({url});
  done({ok: Boolean(f && f.title === "test mark")});
})().catch(e => done({ok: false, error: String(e)}));
"""

WORKS_DOWNLOAD = """
const done = arguments[arguments.length - 1];
const win = %s;
const {Downloads} = ChromeUtils.importESModule("resource://gre/modules/Downloads.sys.mjs");
(async () => {
  const list = await Downloads.getList(Downloads.ALL);
  win.openTrustedLinkIn("%%s", "tab");
  const t0 = ChromeUtils.now();
  while (ChromeUtils.now() - t0 < 20000) {
    const all = await list.getAll();
    const d = all.find(x => x.succeeded);
    if (d) { done({ok: d.target.size === 1048576, size: d.target.size, ms: ChromeUtils.now() - t0}); return; }
    await new Promise(r => win.setTimeout(r, 200));
  }
  const all = await list.getAll();
  done({ok: false, downloads: all.map(x => [x.source.url, x.succeeded, String(x.error)])});
})().catch(e => done({ok: false, error: String(e)}));
""" % WIN

WORKS_SETTINGS = """
const done = arguments[arguments.length - 1];
const win = %s;
win.openPreferences("paneGeneral");
const t0 = ChromeUtils.now();
const poll = () => {
  const b = win.gBrowser.selectedBrowser;
  let ok = false;
  try { const d = b.contentDocument; ok = d && d.readyState === "complete" && !!d.getElementById("mainPrefPane")
        && !!d.getElementById("category-general"); } catch (e) {}
  if (ok || ChromeUtils.now() - t0 > 15000) {
    const r = {ok, ms: ChromeUtils.now() - t0, url: b.currentURI.spec};
    win.gBrowser.removeTab(win.gBrowser.selectedTab);
    done(r);
  } else win.setTimeout(poll, 50);
};
poll();
""" % WIN

WORKS_PRIVATE = """
const done = arguments[arguments.length - 1];
const main = %s;
const {PrivateBrowsingUtils} = ChromeUtils.importESModule("resource://gre/modules/PrivateBrowsingUtils.sys.mjs");
const w = main.OpenBrowserWindow({private: true});
const t0 = ChromeUtils.now();
w.addEventListener("load", () => {
  w.delayedStartupPromise.then(() => {
    w.openTrustedLinkIn("%%s", "current");
    const poll = () => {
      const b = w.gBrowser.selectedBrowser;
      const loaded = b.currentURI.spec.includes("/light") && !w.gBrowser.selectedTab.hasAttribute("busy");
      if (loaded || ChromeUtils.now() - t0 > 15000) {
        const r = {ok: PrivateBrowsingUtils.isWindowPrivate(w) && loaded, private: PrivateBrowsingUtils.isWindowPrivate(w),
                   loaded, ms: ChromeUtils.now() - t0};
        w.close();
        done(r);
      } else w.setTimeout(poll, 50);
    };
    poll();
  });
}, {once: true});
""" % WIN


def case_works(job):
    """Basic use works: pages, search, bookmark, download, settings, private window,
    restart with tabs, muted video, browser console errors."""
    dl = TMP / f"dl-{job['id']}"
    dl.mkdir(parents=True, exist_ok=True)
    extra = {"browser.startup.page": 3, "browser.download.dir": str(dl), "browser.download.folderList": 2,
             "browser.download.useDownloadDir": True, "browser.download.always_ask_before_handling_new_types": False,
             "browser.download.alwaysOpenPanel": False, "browser.sessionstore.interval": 1000}
    b = Browser(job, kind="used", extra=extra)
    ff = b.start()
    res, errs = {}, {}
    pages_ok = []
    try:
        idle_startup(ff, 90)
        ff.protocol.call("WebDriver:SetTimeouts", {"pageLoad": 30_000, "script": 10_000})
        for i, url in enumerate([local("/light", "site001.test"), local("/news", "site002.test"),
                                 "https://en.wikipedia.org/wiki/Web_browser"]):
            if i:
                ff.new_tab()
            try:
                ff.navigate(url)
                t = ff.script("return [document.readyState, document.body ? document.body.innerText.length : 0];")
                pages_ok.append(t[0] == "complete" and t[1] > 0)
            except Exception as e:  # noqa: BLE001
                pages_ok.append(False)
                errs["pages"] = str(e)[:200]
        res["open_pages"] = {"ok": all(pages_ok), "each": pages_ok}

        def step(name, fn):
            try:
                res[name] = fn()
            except Exception as e:  # noqa: BLE001
                res[name] = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}

        step("bookmark", lambda: chrome_async(ff, WORKS_BOOKMARK % local("/light", "site001.test"), 20))
        step("download", lambda: chrome_async(ff, WORKS_DOWNLOAD % local("/dl/file.bin"), 30))
        step("settings", lambda: chrome_async(ff, WORKS_SETTINGS, 25))
        step("private_window", lambda: chrome_async(ff, WORKS_PRIVATE % local("/light", "site003.test"), 30))

        def video():
            ff.new_tab()
            ff.navigate(local("/video", "site004.test"))
            t0 = time.time()
            title = ""
            while time.time() - t0 < 15:
                title = ff.script("return document.title;")
                if title.startswith("video played") or title.startswith("video error"):
                    break
                time.sleep(0.3)
            return {"ok": title.startswith("video played"), "title": title}
        step("video_muted", video)

        def search():
            ff.new_tab()
            return chrome_async(ff, WORKS_SEARCH, 30)
        step("search", search)
        errs["session1"] = ff.chrome(ERRORS)
        # restart with tabs: a clean quit, then the same profile again (session restore on)
        before = [t["url"] for t in ff.chrome(TABS)]
        time.sleep(2)
        with contextlib.suppress(Exception):
            ff.protocol.call("Marionette:Quit", {"flags": ["eAttemptQuit"]}, timeout=20)
        t0 = time.time()
        while ff.tree.collect() and time.time() - t0 < 20:
            time.sleep(0.2)
        b.close(keep=True)
        b2 = Browser(job, kind="used", extra=extra, profile=b.profile)
        ff2 = b2.start()
        try:
            idle_startup(ff2, 90)
            time.sleep(3)
            after = [t["url"] for t in ff2.chrome(TABS)]
            want = [u for u in before if u.startswith("http://site00")]
            res["restart_with_tabs"] = {"ok": all(u in after for u in want) and len(want) >= 3,
                                        "before": len(before), "after": len(after), "local_tabs_kept": sum(u in after for u in want)}
            errs["session2"] = ff2.chrome(ERRORS)
        finally:
            b2.close()
        res["version"] = ff.metadata["version"]
    finally:
        with contextlib.suppress(Exception):
            b.close()
        shutil.rmtree(dl, ignore_errors=True)
    print("   ", {k: v.get("ok") for k, v in res.items() if isinstance(v, dict)}, flush=True)
    return {"checks": res, "errors": errs}


CASES = {"start": case_start, "sites": case_sites, "memory": case_memory, "react": case_react,
         "idle": case_idle, "works": case_works}


def worker(job_path):
    job = json.loads(Path(job_path).read_text(encoding="utf-8"))
    out = {"job": job, "started": time.time(), "free_gb_start": round(psutil.virtual_memory().available / GB, 1)}
    print(f"== {job['id']} ({job['side']}: {job['exe']})", flush=True)
    try:
        out["data"] = CASES[job["case"]](job)
        out["status"] = "skipped" if isinstance(out["data"], dict) and out["data"].get("skipped") else "ok"
    except Exception as e:  # noqa: BLE001
        import traceback
        out["status"] = "failed"
        out["error"] = f"{type(e).__name__}: {str(e)[:500]}"
        out["trace"] = traceback.format_exc()[-1500:]
    out["ended"] = time.time()
    p = Path(job["out"])
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, p)
    print(f"   status {out['status']} {out.get('error', '')}", flush=True)
    return 0


# ---------------------------------------------------------------- plan and run


def plan(args, run_dir):
    quick = args.quick
    cases = args.cases.split(",")
    R = lambda full, q: args.rounds or (q if quick else full)  # noqa: E731
    jobs = []
    sides = [("a", args.a), ("b", args.b)]

    def add(case, rnd, key, **params):
        order = sides if rnd % 2 == 0 else sides[::-1]
        for side, exe in order:
            jid = f"{case}-{key}-r{rnd}-{side}"
            jobs.append({"id": jid, "case": case, "side": side, "exe": exe, "round": rnd, "key": key,
                         "headless": not args.visible, **params})

    if "start" in cases:
        for r in range(R(10, 6)):
            for kind in (["used"] if quick else ["used", "new"])[::(1 if r % 2 == 0 else -1)]:
                add("start", r, kind, kind=kind, min_free=8, timeout=240)
    if "sites" in cases:
        names = args.sites.split(",") if args.sites else (QUICK_SITES if quick else [s[1] for s in SITES])
        bad = [n for n in names if n not in {s[1] for s in SITES}]
        if bad:
            raise SystemExit(f"unknown site names: {bad}; known: {[s[1] for s in SITES]}")
        for r in range(R(3, 1)):
            add("sites", r, "all", sites=names, window_s=4.0 if quick else 6.0, min_free=8,
                pageload_ms=15_000 if quick else 25_000,
                timeout=600 + 60 * len(names))
    if "memory" in cases:
        S = 30 if quick else 60
        free = psutil.virtual_memory().available / GB
        scen = ["news-10"] if quick else ["news-1", "news-10", "news-30", "light-30", "real-26"]
        if not quick and free >= 35:
            scen.append("news-100")
        for r in range(R(2, 1)):
            for sc in scen:
                need = {"news-100": 35, "news-30": 12, "real-26": 12, "light-30": 10}.get(sc, 8)
                add("memory", r, sc, scenario=sc, sleep_s=S, check_s=65, plus3=not quick,
                    need_gb=need, min_free=need, timeout=3600 if sc == "news-100" else 1800)
    if "react" in cases:
        for r in range(R(3, 1)):
            add("react", r, "all", count=3 if quick else 5, text="wikipedia moon" if not quick else "wiki moon",
                min_free=8, timeout=600)
    if "idle" in cases and not quick:
        for r in range(R(2, 1)):
            add("idle", r, "5tabs", idle_s=600, min_free=8, timeout=1200)
    if "works" in cases:
        for r in range(R(1, 1)):
            add("works", r, "all", min_free=8, timeout=600)
    for j in jobs:
        j["out"] = str(run_dir / "jobs" / f"{j['id']}.json")
        j["pids_file"] = str(run_dir / "jobs" / f"{j['id']}.pids")
    return jobs


def stop_own(pids_file):
    """Stop processes recorded by a worker that hung: only exact (pid, start time) matches."""
    p = Path(pids_file)
    if not p.exists():
        return []
    stopped = []
    for pid, created in json.loads(p.read_text()):
        try:
            proc = psutil.Process(pid)
            if abs(proc.create_time() - created) < 0.01:
                proc.terminate()
                stopped.append(pid)
        except psutil.Error:
            pass
    return stopped


def run_job(job, run_dir, log):
    jpath = run_dir / "jobs" / f"{job['id']}.job.json"
    jpath.write_text(json.dumps(job, indent=1), encoding="utf-8")
    Path(job["pids_file"]).unlink(missing_ok=True)
    cmd = [sys.executable, "-I", str(SLOT), "--min-free", str(job.get("min_free", 8)), "--",
           sys.executable, "-I", str(Path(__file__).resolve()), "--worker", str(jpath)]
    if os.environ.get("COMPARE_IN_SLOT"):
        # the whole comparison already holds a slot (--hold-slot): wait for free memory here
        cmd = cmd[cmd.index("--") + 1:]
        while psutil.virtual_memory().available / GB < job.get("min_free", 8):
            time.sleep(3)
    t0 = time.time()
    with open(log, "a", encoding="utf-8") as lf:
        lf.write(f"\n--- {time.strftime('%H:%M:%S')} {job['id']}\n")
        lf.flush()
        proc = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT)
        try:
            proc.wait(timeout=job["timeout"] + 1800)  # + time waiting for a slot
        except subprocess.TimeoutExpired:
            # our own slot process and its worker (checked by start time), then the worker's browsers
            for p in [psutil.Process(proc.pid)] + psutil.Process(proc.pid).children(recursive=True):
                with contextlib.suppress(psutil.Error):
                    p.terminate()
            proc.wait(timeout=30)
            stopped = stop_own(job["pids_file"])
            out = {"job": job, "status": "failed", "error": f"timed out after {time.time() - t0:.0f} s; stopped {stopped}"}
            Path(job["out"]).write_text(json.dumps(out, indent=1), encoding="utf-8")
    if not Path(job["out"]).exists():
        Path(job["out"]).write_text(json.dumps({"job": job, "status": "failed",
                                                "error": f"worker exit code {proc.returncode}, no result"}), encoding="utf-8")
    return json.loads(Path(job["out"]).read_text(encoding="utf-8"))


def orchestrate(args):
    if args.hold_slot and not os.environ.get("COMPARE_IN_SLOT"):
        env = dict(os.environ, COMPARE_IN_SLOT="1")
        cmd = [sys.executable, "-I", str(SLOT), "--min-free", "8", "--", sys.executable, "-I",
               str(Path(__file__).resolve())] + sys.argv[1:]
        return subprocess.call(cmd, env=env)
    name = args.out or "{}__vs__{}{}{}".format(Path(args.a).parent.name, Path(args.b).parent.name,
                                                "-quick" if args.quick else "", "-visible" if args.visible else "")
    run_dir = HERE / "runs" / name
    (run_dir / "jobs").mkdir(parents=True, exist_ok=True)
    meta_p = run_dir / "meta.json"
    meta = {"a": args.a, "b": args.b, "quick": args.quick, "visible": args.visible, "cases": args.cases,
            "rounds": args.rounds, "name": name}
    if meta_p.exists():
        old = json.loads(meta_p.read_text())
        meta["first_started"] = old.get("first_started")
    meta.setdefault("first_started", time.time())
    meta["a_hash"] = file_id(args.a)
    meta["b_hash"] = file_id(args.b)
    meta_p.write_text(json.dumps(meta, indent=1))
    jobs = plan(args, run_dir)
    if not args.report_only:
        httpd = make_server()
        log = run_dir / "log.txt"
        try:
            todo = [j for j in jobs if not Path(j["out"]).exists()
                    or json.loads(Path(j["out"]).read_text()).get("status") not in ("ok", "skipped")]
            if todo and not args.no_warmup:
                # one unmeasured start of each copy, so that neither is first from a cold disk cache
                for side, exe in (("a", args.a), ("b", args.b)):
                    w = {"id": f"warmup-{side}", "case": "start", "side": side, "exe": exe, "round": -1,
                         "key": "warmup", "kind": "used", "headless": not args.visible, "min_free": 8,
                         "timeout": 240, "out": str(run_dir / "jobs" / f"warmup-{side}.json"),
                         "pids_file": str(run_dir / "jobs" / f"warmup-{side}.pids")}
                    Path(w["out"]).unlink(missing_ok=True)
                    print(f"warm-up {side}: {run_job(w, run_dir, log).get('status')}", flush=True)
            for i, job in enumerate(jobs, 1):
                p = Path(job["out"])
                tries_p = run_dir / "jobs" / f"{job['id']}.tries.json"
                tries = json.loads(tries_p.read_text()) if tries_p.exists() else []
                if p.exists():
                    st = json.loads(p.read_text()).get("status")
                    if st in ("ok", "skipped") or len(tries) >= 2:
                        continue
                print(f"[{i}/{len(jobs)}] {job['id']} ...", flush=True)
                res = run_job(job, run_dir, log)
                tries.append({"status": res.get("status"), "error": res.get("error"), "at": time.time()})
                tries_p.write_text(json.dumps(tries, indent=1))
                print(f"    {res.get('status')} {res.get('error', '') or ''}", flush=True)
                if res.get("status") == "failed" and len(tries) < 2:
                    print("    trying once more", flush=True)
                    res = run_job(job, run_dir, log)
                    tries.append({"status": res.get("status"), "error": res.get("error"), "at": time.time()})
                    tries_p.write_text(json.dumps(tries, indent=1))
                    print(f"    {res.get('status')} {res.get('error', '') or ''}", flush=True)
        finally:
            httpd.shutdown()
            httpd.server_close()
    import report
    report.build(run_dir, jobs, meta)
    print("report:", run_dir / "report.md")
    return 0


def file_id(exe):
    p = Path(exe).parent
    h = hashlib.md5()
    for f in ("omni.ja", "browser/omni.ja", "xul.dll"):
        q = p / f
        if q.exists():
            st = q.stat()
            h.update(f"{f}:{st.st_size}:{int(st.st_mtime)}".encode())
    return h.hexdigest()[:10]


def main():
    if "--worker" in sys.argv:
        return worker(sys.argv[sys.argv.index("--worker") + 1])
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--a", required=True, help="official firefox.exe")
    ap.add_argument("--b", required=True, help="firefox.exe to judge")
    ap.add_argument("--quick", action="store_true", help="about 15 minutes: one merge step")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--visible", action="store_true")
    g.add_argument("--headless", action="store_true")
    ap.add_argument("--cases", default="start,sites,memory,react,idle,works")
    ap.add_argument("--rounds", type=int, default=0, help="rounds per case (default: per case)")
    ap.add_argument("--out", default="", help="name of the results folder under runs/")
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--sites", default="", help="comma-separated site names for the sites case (default: all 25, quick 4)")
    ap.add_argument("--no-warmup", action="store_true", help="skip the unmeasured first start of each copy")
    ap.add_argument("--hold-slot", action="store_true",
                    help="take one slot for the whole comparison instead of one per browser run")
    args = ap.parse_args()
    for exe in (args.a, args.b):
        if not Path(exe).is_file():
            ap.error(f"not found: {exe}")
    return orchestrate(args)


if __name__ == "__main__":
    sys.exit(main())
