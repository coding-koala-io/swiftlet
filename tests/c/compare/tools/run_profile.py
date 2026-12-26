# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Profile-memory runs for official Firefox 162.0.2 on Windows.

Modes
  matrix   --page light|news : 1, 10, 30, 100 tabs (100 only with >= 20 GB available),
           then unload background tabs at 100 (TabUnloader), return-to-tab times,
           close all but one tab, 10 idle minutes, "Minimize memory usage".
           Full checkpoint at each state: Windows numbers per process, an outside
           walk of each process's address space, ChromeUtils.requestProcInfo, and
           Firefox's own memory reports for every process saved as .json.gz.
  settings --variant NAME    : 1, 10, 30 light tabs with one setting changed, then the
           cost: new-site open times (3 spaced + burst of 4) and 6 tab switches.
           Variant "base" also unloads tabs at 30 and times the return.
  unload   --page P --tabs N : N tabs, unload with TabUnloader, return-to-tab times.
  probe    --binary B        : one tab, list every process (type, command line).

Never touches a process it did not start (harness ProcessTree ownership rules).
Stops if available memory falls below 10 GB.
"""

import argparse
import gzip
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
from statistics import median

import psutil

sys.path.insert(0, (__import__("os").environ["FFP_HARNESS"] + r""))
sys.path.insert(0, str(Path(__file__).parent))
from ffbench_browser import BenchmarkError, Firefox, tree_memory, until  # noqa: E402
from ffbench_extra import TAB_SWITCH, measure_newsite  # noqa: E402
import pages  # noqa: E402
import vmwalk  # noqa: E402

ROOT = Path((__import__("os").environ["FFP_TESTWORK"] + r"\profile-memory"))
BINARY = Path((__import__("os").environ["FFP_TESTWORK"] + r"\firefox\firefox.exe"))
GB = 1024 ** 3
STOP_FREE = 10 * GB
NEED_FREE_100 = 20 * GB
SITES = [f"site{i:03d}.test" for i in range(1, 111)]

VARIANTS = {
    "base": {},
    "prelaunch0": {"dom.ipc.processPrelaunch.fission.number": 0},
    "prelaunch1": {"dom.ipc.processPrelaunch.fission.number": 1},
    "bgpressure1": {"dom.memory.memory_pressure_on_background": 1},
    "bgpressure2": {"dom.memory.memory_pressure_on_background": 2},
    "nofgcache": {"dom.memory.foreground_content_processes_have_larger_page_cache": False},
    "nopreload": {"browser.newtab.preload": False},
    "nopreload_nokeep": {"browser.newtab.preload": False,
                         "dom.ipc.keepProcessesAlive.privilegedabout": 0},
    "gcsooner": {"javascript.options.mem.gc_allocation_threshold_mb": 10},
}


class LowMemory(Exception):
    pass


class Guard:
    """Background check of available memory; sets a flag below 10 GB."""

    def __init__(self):
        self.low = False
        self.min_avail = psutil.virtual_memory().available
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def loop(self):
        while not self.stop.wait(1):
            avail = psutil.virtual_memory().available
            self.min_avail = min(self.min_avail, avail)
            if avail < STOP_FREE:
                self.low = True

    def check(self):
        if self.low:
            raise LowMemory("available memory fell below 10 GB")


def preferences(extra):
    prefs = json.loads(Path((__import__("os").environ["FFP_HARNESS"] + r"\ffbench_prefs.json")).read_text())
    prefs["network.dns.localDomains"] = ",".join(SITES + ["ads1.test", "ads2.test"])
    for key, value in extra.items():
        prefs[key] = value
    return prefs


def proc_type(cmdline):
    if not cmdline:
        return "?"
    exe = os.path.basename(cmdline[0]).lower()
    if exe != "firefox.exe":
        return exe
    if "-contentproc" not in cmdline:
        return "main"
    return cmdline[-1]


def windows_snapshot(tree):
    rows = []
    for p in tree.collect():
        try:
            with p.oneshot():
                mi = p.memory_info()
                rows.append({
                    "pid": p.pid, "created": p.create_time(), "kind": proc_type(p.cmdline()),
                    "private": mi.private, "working_set": mi.rss,
                    "private_ws": __import__("ffbench_browser").windows_private_working_set(p.pid),
                    "threads": p.num_threads(), "handles": p.num_handles(),
                })
        except psutil.NoSuchProcess:
            continue
    return rows


PROCINFO = """
const done = arguments[arguments.length - 1];
ChromeUtils.requestProcInfo().then(info => {
  const kids = info.children.map(c => ({pid: c.pid, type: c.type, origin: c.origin || "",
      threads: c.threads.length, memory: c.memory,
      windows: (c.windows || []).map(w => w.documentURI ? w.documentURI.spec : "")}));
  done({pid: info.pid, type: info.type, threads: info.threads.length, memory: info.memory, children: kids});
}, e => done({error: String(e)}));
"""

DUMP = """
const done = arguments[arguments.length - 1];
const d = Cc["@mozilla.org/memory-info-dumper;1"].getService(Ci.nsIMemoryInfoDumper);
const t0 = Date.now();
d.dumpMemoryReportsToNamedFile(%s, () => done(Date.now() - t0), null, false, false);
"""

MINIMIZE = """
const done = arguments[arguments.length - 1];
Services.obs.notifyObservers(null, "child-mmu-request");
const mgr = Cc["@mozilla.org/memory-reporter-manager;1"].getService(Ci.nsIMemoryReporterManager);
mgr.minimizeMemoryUsage(() => done(true));
"""

TABS = """
const win = Services.wm.getMostRecentWindow("navigator:browser");
return win.gBrowser.tabs.map((tab) => ({url: tab.linkedBrowser.currentURI.spec,
  loaded: Boolean(tab.linkedPanel) && !tab.hasAttribute("pending") && !tab.hasAttribute("busy"),
  pending: tab.hasAttribute("pending"), crashed: tab.hasAttribute("crashed"),
  selected: tab.selected}));
"""

# What the proposed change (terminate the idle language-detection worker) would give back:
# the existing WorkerManager.flushWorker() path, called once, ends the worker 10 s later.
END_CLD_WORKER = """
const {workerManager} = ChromeUtils.importESModule(
  "moz-src:///toolkit/components/translations/LanguageDetector.sys.mjs");
const had = Boolean(workerManager.worker);
if (had) { workerManager.worker.terminate(); workerManager.worker = null; workerManager.workerPromise = null; }
return had;
"""

CLOSE_ALL_BUT_FIRST = """
const win = Services.wm.getMostRecentWindow("navigator:browser");
const g = win.gBrowser;
g.selectedTab = g.tabs[0];
g.removeAllTabsBut(g.tabs[0], {animate: false, skipWarnAboutClosingTabs: true});
return g.tabs.length;
"""

CLOSE_FROM = """
const win = Services.wm.getMostRecentWindow("navigator:browser");
const g = win.gBrowser;
const keep = %d;
g.selectedTab = g.tabs[0];
const extra = g.tabs.slice(keep);
for (const t of extra) g.removeTab(t, {animate: false});
return g.tabs.length;
"""

UNLOAD = """
const done = arguments[arguments.length - 1];
let mod;
for (const url of ["moz-src:///browser/components/tabbrowser/TabUnloader.sys.mjs",
                   "resource:///modules/TabUnloader.sys.mjs"]) {
  try { mod = ChromeUtils.importESModule(url); break; } catch (e) {}
}
(async () => {
  let n = 0;
  const t0 = ChromeUtils.now();
  while (await mod.TabUnloader.unloadLeastRecentlyUsedTab(0)) { n++; if (n > 200) break; }
  done({unloaded: n, ms: ChromeUtils.now() - t0});
})().catch(e => done({error: String(e)}));
"""

RETURN_TO = """
const done = arguments[arguments.length - 1];
const win = Services.wm.getMostRecentWindow("navigator:browser");
const g = win.gBrowser;
const tab = g.tabs[%d];
const wasPending = tab.hasAttribute("pending");
let switched = null, loaded = null;
const start = ChromeUtils.now();
const h = (ev) => { if (ev.detail?.tab === tab && switched === null) switched = ChromeUtils.now() - start; };
const listener = {
  onStateChange(browser, webProgress, request, flags, status) {
    if (browser === tab.linkedBrowser && webProgress.isTopLevel && loaded === null &&
        (flags & Ci.nsIWebProgressListener.STATE_STOP) && (flags & Ci.nsIWebProgressListener.STATE_IS_WINDOW)) {
      loaded = ChromeUtils.now() - start;
    }
  },
};
g.addEventListener("TabSwitched", h);
g.addTabsProgressListener(listener);
g.selectedTab = tab;
const poll = () => {
  const el = ChromeUtils.now() - start;
  const ready = switched !== null && (loaded !== null || !wasPending);
  if (ready || el > 30000) {
    g.removeEventListener("TabSwitched", h);
    g.removeTabsProgressListener(listener);
    done({was_pending: wasPending, switched_ms: switched, loaded_ms: loaded, timeout: !ready,
          url: tab.linkedBrowser.currentURI.spec, crashed: tab.hasAttribute("crashed")});
  } else win.setTimeout(poll, 5);
};
poll();
"""


UNCERTAIN_SEEN = {}


def note_uncertain(tree):
    """Processes the harness cannot attribute (e.g. a PID reused by another program).
    They are left alone and excluded; their image path is recorded so a Firefox
    process of ours would be noticed."""
    for pid, reason in list(tree.uncertain.items()):
        if pid in UNCERTAIN_SEEN:
            continue
        try:
            exe = psutil.Process(pid).exe()
        except psutil.Error as exc:
            exe = f"unreadable ({type(exc).__name__})"
        UNCERTAIN_SEEN[pid] = {"reason": reason, "exe": exe}
        print(f"    note: uncertain process {pid}: {exe} ({reason})", flush=True)


def tree_totals(tree):
    note_uncertain(tree)
    procs = tree.collect()
    ours = [p for p in procs]
    ids = {(p.pid, p.create_time()) for p in ours}
    total = 0
    for p in ours:
        try:
            total += p.memory_info().private
        except psutil.NoSuchProcess:
            return None
    return ids, {"private_bytes": total}


NEWTAB_OPEN = """
const done = arguments[arguments.length - 1];
const win = Services.wm.getMostRecentWindow("navigator:browser");
const g = win.gBrowser;
let switched = null, tab = null, basic = null;
const events = [];
const start = ChromeUtils.now();
const h = (ev) => { events.push([ev.detail?.tab, ChromeUtils.now() - start]); };
g.addEventListener("TabSwitched", h);
win.BrowserCommands.openTab();
tab = g.selectedTab;
const poll = () => {
  const el = ChromeUtils.now() - start;
  if (switched === null) { const e = events.find(x => x[0] === tab); if (e) switched = e[1]; }
  if (basic === null && !tab.hasAttribute("busy") && tab.linkedBrowser.currentURI.spec === "about:newtab") basic = el;
  const ready = switched !== null && basic !== null;
  if (ready || (basic !== null && el > basic + 3000) || el > 15000) {
    g.removeEventListener("TabSwitched", h);
    const r = {ready_ms: switched !== null ? Math.max(switched, basic) : null, switched_ms: switched,
               not_busy_ms: basic, timeout: !ready, url: tab.linkedBrowser.currentURI.spec,
               remoteType: tab.linkedBrowser.remoteType};
    g.removeTab(tab, {animate: false});
    done(r);
  } else win.setTimeout(poll, 5);
};
poll();
"""


def newtab_times(browser, count=3, gap_s=4):
    out = []
    for _ in range(count):
        time.sleep(gap_s)
        out.append(browser.chrome(NEWTAB_OPEN, asynchronous=True, timeout=20))
    browser.protocol.call("WebDriver:SetTimeouts", {"script": 10_000})
    return out


def settle(browser, guard, min_wait=10, window=5, max_wait=120):
    time.sleep(min_wait)
    start = time.monotonic()
    hist = []
    while True:
        guard.check()
        current = tree_totals(browser.tree)
        if current is not None:
            ids, totals = current
            hist.append((ids, totals["private_bytes"]))
            hist = hist[-window:]
            if len(hist) == window and all(h[0] == hist[0][0] for h in hist):
                vals = [h[1] for h in hist]
                if max(vals) - min(vals) <= max(0.01 * vals[-1], 3 * 2 ** 20):
                    return {"stable": True, "waited_s": min_wait + time.monotonic() - start}
        if time.monotonic() - start > max_wait:
            return {"stable": False, "waited_s": min_wait + time.monotonic() - start}
        time.sleep(1)


def checkpoint(browser, guard, folder, name, full=True, dump=None, min_wait=10):
    guard.check()
    cp = {"name": name, "time": time.time()}
    cp["settle"] = settle(browser, guard, min_wait=min_wait)
    cp["available_bytes"] = psutil.virtual_memory().available
    rows = windows_snapshot(browser.tree)
    cp["windows"] = rows
    cp["total_private"] = sum(r["private"] for r in rows)
    cp["total_private_ws"] = sum(r["private_ws"] or 0 for r in rows)
    cp["process_count"] = len(rows)
    cp["tabs"] = browser.chrome(TABS)
    cp["uncertain_seen"] = dict(UNCERTAIN_SEEN)
    if full:
        t0 = time.monotonic()
        cp["vm"] = {str(r["pid"]): vmwalk.walk(r["pid"]) for r in rows}
        cp["vm_seconds"] = time.monotonic() - t0
        cp["procinfo"] = browser.chrome(PROCINFO, asynchronous=True, timeout=60)
    if full or dump:
        path = folder / f"reports-{name}.json.gz"
        cp["dump_ms"] = browser.chrome(DUMP % json.dumps(str(path)), asynchronous=True, timeout=400)
        cp["dump_file"] = path.name
        after = windows_snapshot(browser.tree)
        cp["total_private_after_dump"] = sum(r["private"] for r in after)
    print(f"    {name}: {cp['process_count']} processes, private {cp['total_private'] / 2**20:.0f} MiB, "
          f"private WS {cp['total_private_ws'] / 2**20:.0f} MiB, settle {cp['settle']}, "
          f"avail {cp['available_bytes'] / GB:.1f} GB", flush=True)
    return cp


def open_tabs(browser, guard, port, page, start, end, urls):
    for i in range(start, end):
        guard.check()
        if i > 0:
            browser.new_tab()
        url = f"http://{SITES[i]}:{port}/{page}"
        browser.loaded_page(url)
        urls.append(url)


def tab_switch_times(browser, a, b, count=6, background_s=5):
    times = []
    target = a
    browser.chrome(f"Services.wm.getMostRecentWindow('navigator:browser').gBrowser.selectedTab = "
                   f"Services.wm.getMostRecentWindow('navigator:browser').gBrowser.tabs[{b}];")
    for _ in range(count):
        time.sleep(background_s)
        out = browser.chrome(TAB_SWITCH % target, asynchronous=True, timeout=15)
        if not isinstance(out, dict) or "ms" not in out:
            raise BenchmarkError(f"tab switch failed: {out}")
        times.append(out["ms"])
        target = b if target == a else a
    browser.protocol.call("WebDriver:SetTimeouts", {"script": 10_000})
    return times


def return_times(browser, indexes):
    out = []
    for idx in indexes:
        r = browser.chrome(RETURN_TO % idx, asynchronous=True, timeout=40)
        out.append(r)
        time.sleep(2)
    browser.protocol.call("WebDriver:SetTimeouts", {"script": 10_000})
    return out


def launch(extra, headless, binary):
    prof = Path(tempfile.mkdtemp(prefix="prof-", dir=ROOT / "profiles"))
    browser = Firefox(binary, prof, preferences(extra), headless)
    browser.start()
    browser.wait_for_idle_startup(60)
    return browser, prof


def finish(browser, prof, run):
    try:
        browser.close()
    except Exception as exc:
        run["cleanup_error"] = repr(exc)
    if browser.tree is not None:
        run["owned_processes"] = browser.tree.owned()
    shutil.rmtree(prof, ignore_errors=True)


def run_matrix(args, folder, run):
    guard = Guard()
    server = pages.Server()
    browser, prof = launch({}, args.headless, args.binary)
    cps = run["checkpoints"] = []
    urls = []
    try:
        run["firefox"] = browser.metadata
        time.sleep(10)
        cps.append(checkpoint(browser, guard, folder, "0_blank"))
        last = 0
        for n in (1, 10, 30, 100):
            if n > args.max_tabs:
                break
            if n == 100 and psutil.virtual_memory().available < NEED_FREE_100:
                run["skipped_100"] = f"available {psutil.virtual_memory().available / GB:.1f} GB < 20 GB"
                print("    skip 100 tabs:", run["skipped_100"], flush=True)
                break
            t0 = time.monotonic()
            open_tabs(browser, guard, server.port, args.page, last, n, urls)
            run[f"open_{n}_s"] = time.monotonic() - t0
            last = n
            cps.append(checkpoint(browser, guard, folder, f"{n}_tabs", min_wait=15))
            if n == 30 and args.page == "news":
                # Do background tabs give back their decoded images after a few more minutes?
                time.sleep(180)
                cps.append(checkpoint(browser, guard, folder, "30_tabs_plus3min", min_wait=0))
        if last >= 30 and args.unload:
            r = browser.chrome(UNLOAD, asynchronous=True, timeout=300)
            run[f"unload_{last}"] = r
            cps.append(checkpoint(browser, guard, folder, f"{last}_unloaded", min_wait=15))
            states = browser.chrome(TABS)
            pend = [i for i, s in enumerate(states) if s["pending"]]
            picks = [pend[0], pend[len(pend) // 2], pend[-1]] if len(pend) >= 3 else pend
            run[f"return_{last}"] = return_times(browser, picks)
            if args.page == "news" and args.start >= 6:
                # Frames of unloaded tabs in the shared ad-frame processes go away only at a
                # later garbage collection: measure again 3 minutes after unloading.
                time.sleep(150)
                cps.append(checkpoint(browser, guard, folder, f"{last}_unloaded_3min", min_wait=0))
            time.sleep(5)
        n_tabs = browser.chrome(CLOSE_ALL_BUT_FIRST)
        run["after_close_tabs"] = n_tabs
        cps.append(checkpoint(browser, guard, folder, "closed_30s", min_wait=30))
        if args.idle_min:
            time.sleep(args.idle_min * 60)
            cps.append(checkpoint(browser, guard, folder, f"idle_{args.idle_min}min", min_wait=0))
        browser.chrome(MINIMIZE, asynchronous=True, timeout=120)
        browser.protocol.call("WebDriver:SetTimeouts", {"script": 10_000})
        cps.append(checkpoint(browser, guard, folder, "minimized", min_wait=5))
        try:
            run["cld_worker_was_running"] = browser.chrome(END_CLD_WORKER)
            cps.append(checkpoint(browser, guard, folder, "cld_worker_ended", min_wait=10))
        except Exception as exc:
            run["cld_worker_error"] = f"{type(exc).__name__}: {exc}"
        run["status"] = "ok"
    except LowMemory as exc:
        run["status"] = "stopped_low_memory"
        run["reason"] = str(exc)
    except Exception as exc:
        run["status"] = "failed"
        run["reason"] = f"{type(exc).__name__}: {exc}"
    finally:
        run["min_available_bytes"] = guard.min_avail
        guard.stop.set()
        finish(browser, prof, run)
        server.close()


def run_settings(args, folder, run):
    guard = Guard()
    server = pages.Server()
    extra = VARIANTS[args.variant]
    run["extra_prefs"] = extra
    browser, prof = launch(extra, args.headless, args.binary)
    cps = run["checkpoints"] = []
    urls = []
    try:
        run["firefox"] = browser.metadata
        time.sleep(10)
        cps.append(checkpoint(browser, guard, folder, "0_blank", full=False))
        last = 0
        for n in (1, 10, 30):
            t0 = time.monotonic()
            open_tabs(browser, guard, server.port, args.page, last, n, urls)
            run[f"open_{n}_s"] = time.monotonic() - t0
            last = n
            cps.append(checkpoint(browser, guard, folder, f"{n}_tabs", full=False, dump=(n == 30),
                                  min_wait=15))
        # cost of the setting: opening new sites and switching tabs, with 30 tabs open
        metrics, details = {}, {}
        measure_newsite(browser, server.port, metrics, details, SITES[30:37])
        run["newsite"] = {**metrics, **details}
        run["tabswitch_ms"] = tab_switch_times(browser, 2, 20)
        try:
            run["newtab_open"] = newtab_times(browser)
        except Exception as exc:
            run["newtab_open_error"] = f"{type(exc).__name__}: {exc}"
        seen = browser.chrome("const n = %s; const o = {}; for (const k of n) { const t = Services.prefs.getPrefType(k);"
                              " o[k] = t == 128 ? Services.prefs.getBoolPref(k) : t == 64 ? Services.prefs.getIntPref(k)"
                              " : t == 32 ? Services.prefs.getStringPref(k) : null; } return o;" % json.dumps(list(extra)))
        run["prefs_seen"] = seen
        if any(seen[k] != v for k, v in extra.items()):
            raise BenchmarkError(f"setting not applied: {seen}")
        if args.variant == "base":
            browser.chrome(CLOSE_FROM % 30)
            cps.append(checkpoint(browser, guard, folder, "30_before_unload", full=False, min_wait=20))
            run["unload_30"] = browser.chrome(UNLOAD, asynchronous=True, timeout=300)
            cps.append(checkpoint(browser, guard, folder, "30_unloaded", full=False, dump=True, min_wait=15))
            states = browser.chrome(TABS)
            pend = [i for i, s in enumerate(states) if s["pending"]]
            picks = [pend[0], pend[len(pend) // 2], pend[-1]] if len(pend) >= 3 else pend
            run["return_30"] = return_times(browser, picks)
        run["status"] = "ok"
    except LowMemory as exc:
        run["status"] = "stopped_low_memory"
        run["reason"] = str(exc)
    except Exception as exc:
        run["status"] = "failed"
        run["reason"] = f"{type(exc).__name__}: {exc}"
    finally:
        run["min_available_bytes"] = guard.min_avail
        guard.stop.set()
        finish(browser, prof, run)
        server.close()


def run_unload(args, folder, run):
    guard = Guard()
    server = pages.Server()
    browser, prof = launch({}, args.headless, args.binary)
    cps = run["checkpoints"] = []
    urls = []
    try:
        run["firefox"] = browser.metadata
        time.sleep(10)
        open_tabs(browser, guard, server.port, args.page, 0, args.tabs, urls)
        cps.append(checkpoint(browser, guard, folder, f"{args.tabs}_tabs", full=False, min_wait=15))
        run[f"unload_{args.tabs}"] = browser.chrome(UNLOAD, asynchronous=True, timeout=300)
        cps.append(checkpoint(browser, guard, folder, f"{args.tabs}_unloaded", full=False, dump=True,
                              min_wait=15))
        states = browser.chrome(TABS)
        pend = [i for i, s in enumerate(states) if s["pending"]]
        picks = [pend[0], pend[len(pend) // 2], pend[-1]] if len(pend) >= 3 else pend
        run[f"return_{args.tabs}"] = return_times(browser, picks)
        run["status"] = "ok"
    except LowMemory as exc:
        run["status"] = "stopped_low_memory"
        run["reason"] = str(exc)
    except Exception as exc:
        run["status"] = "failed"
        run["reason"] = f"{type(exc).__name__}: {exc}"
    finally:
        run["min_available_bytes"] = guard.min_avail
        guard.stop.set()
        finish(browser, prof, run)
        server.close()


GC_CC = """
const resolve = arguments[arguments.length - 1];
Services.obs.notifyObservers(null, "child-gc-request");
Services.obs.notifyObservers(null, "child-cc-request");
Components.utils.forceGC(); Components.utils.forceCC();
setTimeout(() => { Services.obs.notifyObservers(null, "child-gc-request"); resolve(true); }, 5000);
"""


def run_unloadgc(args, folder, run):
    """Unload, then wait 3 minutes, then ask every process for a GC and CC: does the
    shared ad-frame process give back the frames of unloaded tabs by itself?"""
    guard = Guard()
    server = pages.Server()
    browser, prof = launch({}, args.headless, args.binary)
    cps = run["checkpoints"] = []
    urls = []
    try:
        run["firefox"] = browser.metadata
        time.sleep(10)
        open_tabs(browser, guard, server.port, args.page, 0, args.tabs, urls)
        cps.append(checkpoint(browser, guard, folder, f"{args.tabs}_tabs", full=True, min_wait=15))
        run[f"unload_{args.tabs}"] = browser.chrome(UNLOAD, asynchronous=True, timeout=300)
        cps.append(checkpoint(browser, guard, folder, "unloaded_20s", full=True, min_wait=15))
        time.sleep(180)
        cps.append(checkpoint(browser, guard, folder, "unloaded_3min", full=True, min_wait=5))
        browser.chrome(GC_CC, asynchronous=True, timeout=120)
        cps.append(checkpoint(browser, guard, folder, "unloaded_gc_cc", full=True, min_wait=15))
        run["status"] = "ok"
    except LowMemory as exc:
        run["status"] = "stopped_low_memory"
        run["reason"] = str(exc)
    except Exception as exc:
        run["status"] = "failed"
        run["reason"] = f"{type(exc).__name__}: {exc}"
    finally:
        run["min_available_bytes"] = guard.min_avail
        guard.stop.set()
        finish(browser, prof, run)
        server.close()


def run_probe(args, folder, run):
    guard = Guard()
    server = pages.Server()
    browser, prof = launch({}, args.headless, args.binary)
    try:
        run["firefox"] = browser.metadata
        time.sleep(10)
        browser.loaded_page(f"http://{SITES[0]}:{server.port}/light")
        cp = checkpoint(browser, guard, folder, "1_tab", full=False, dump=True, min_wait=15)
        cp["procinfo"] = browser.chrome(PROCINFO, asynchronous=True, timeout=60)
        cmd = {}
        for p in browser.tree.collect():
            try:
                c = p.cmdline()
                cmd[p.pid] = [a for a in c if not a.startswith("-prefsHandle") and len(a) < 200][:3] + c[-3:]
            except psutil.Error:
                pass
        cp["cmdlines"] = cmd
        run["checkpoints"] = [cp]
        run["status"] = "ok"
    except Exception as exc:
        run["status"] = "failed"
        run["reason"] = f"{type(exc).__name__}: {exc}"
    finally:
        guard.stop.set()
        finish(browser, prof, run)
        server.close()


ADDONS = """
const done = arguments[arguments.length - 1];
const {AddonManager} = ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
const {ExtensionParent} = ChromeUtils.importESModule("resource://gre/modules/ExtensionParent.sys.mjs");
AddonManager.getAllAddons().then(list => {
  const out = list.filter(a => a.isActive).map(a => {
    const ext = ExtensionParent.GlobalManager.getExtension(a.id);
    return {id: a.id, name: a.name, builtin: a.isBuiltin, system: a.isSystem, type: a.type,
            uuid: ext ? ext.uuid : null, background: ext ? Boolean(ext.manifest.background) : null};
  });
  done(out);
}, e => done({error: String(e)}));
"""

PROCDETAIL = """
const done = arguments[arguments.length - 1];
ChromeUtils.requestProcInfo().then(info => {
  done(info.children.map(c => ({pid: c.pid, type: c.type, origin: c.origin || "",
     utilityActors: (c.utilityActors || []).map(a => a.actorName),
     windows: (c.windows || []).map(w => w.documentURI ? w.documentURI.spec : "")})));
}, e => done({error: String(e)}));
"""

PREFS_READ = """
const n = ["dom.ipc.processPrelaunch.enabled", "dom.ipc.processPrelaunch.fission.number",
  "dom.ipc.processPrelaunch.delayMs", "fission.autostart", "browser.newtab.preload",
  "media.rdd-process.enabled", "dom.ipc.processCount.webIsolated", "dom.ipc.keepProcessesAlive.privilegedabout",
  "memory.phc.enabled", "browser.tabs.unloadOnLowMemory", "javascript.options.mem.gc_allocation_threshold_mb"];
const o = {};
for (const k of n) { const t = Services.prefs.getPrefType(k);
  o[k] = t == 128 ? Services.prefs.getBoolPref(k) : t == 64 ? Services.prefs.getIntPref(k) : t == 32 ? Services.prefs.getStringPref(k) : null; }
o.fissionAutostart = Services.appinfo.fissionAutostart;
return o;
"""


def run_probe2(args, folder, run):
    """Built-in add-ons, utility actors, prefs, and the process list at 15 s and 60 s."""
    guard = Guard()
    server = pages.Server()
    browser, prof = launch({}, args.headless, args.binary)
    try:
        run["firefox"] = browser.metadata
        browser.loaded_page(f"http://{SITES[0]}:{server.port}/light")
        time.sleep(15)
        run["procs_15s"] = browser.chrome(PROCDETAIL, asynchronous=True, timeout=30)
        time.sleep(45)
        run["procs_60s"] = browser.chrome(PROCDETAIL, asynchronous=True, timeout=30)
        run["addons"] = browser.chrome(ADDONS, asynchronous=True, timeout=30)
        browser.protocol.call("WebDriver:SetTimeouts", {"script": 10_000})
        run["prefs"] = browser.chrome(PREFS_READ)
        run["status"] = "ok"
    except Exception as exc:
        run["status"] = "failed"
        run["reason"] = f"{type(exc).__name__}: {exc}"
    finally:
        guard.stop.set()
        finish(browser, prof, run)
        server.close()


def run_warm(args, folder, run):
    """Second launch of a profile that has already written its startup caches."""
    guard = Guard()
    server = pages.Server()
    prof = Path(tempfile.mkdtemp(prefix="prof-", dir=ROOT / "profiles"))
    first = Firefox(args.binary, prof, preferences({}), args.headless)
    try:
        first.start()
        first.wait_for_idle_startup(60)
        first.loaded_page(f"http://{SITES[0]}:{server.port}/{args.page}")
        time.sleep(90)
    finally:
        first.close()
        run["first_owned"] = first.tree.owned() if first.tree else None
    run["cache_files"] = {p.name: p.stat().st_size for p in prof.rglob("*")
                          if p.is_file() and ("startupCache" in str(p) or p.name.startswith("scriptCache"))}
    browser = Firefox(args.binary, prof, preferences({}), args.headless)
    cps = run["checkpoints"] = []
    urls = []
    try:
        browser.start()
        browser.wait_for_idle_startup(60)
        run["firefox"] = browser.metadata
        time.sleep(10)
        cps.append(checkpoint(browser, guard, folder, "0_blank"))
        last = 0
        for n in (1, 10, 30):
            open_tabs(browser, guard, server.port, args.page, last, n, urls)
            last = n
            cps.append(checkpoint(browser, guard, folder, f"{n}_tabs", min_wait=15))
        run["status"] = "ok"
    except LowMemory as exc:
        run["status"] = "stopped_low_memory"
        run["reason"] = str(exc)
    except Exception as exc:
        run["status"] = "failed"
        run["reason"] = f"{type(exc).__name__}: {exc}"
    finally:
        run["min_available_bytes"] = guard.min_avail
        guard.stop.set()
        finish(browser, prof, run)
        server.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["matrix", "settings", "unload", "unloadgc", "probe", "probe2", "warm"])
    ap.add_argument("--page", default="light")
    ap.add_argument("--variant", default="base")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--tabs", type=int, default=30)
    ap.add_argument("--max-tabs", type=int, default=100)
    ap.add_argument("--idle-min", type=int, default=10)
    ap.add_argument("--no-unload", dest="unload", action="store_false")
    ap.add_argument("--visible", dest="headless", action="store_false")
    ap.add_argument("--binary", type=Path, default=BINARY)
    ap.add_argument("--label", default="")
    args = ap.parse_args()
    (ROOT / "profiles").mkdir(parents=True, exist_ok=True)
    tag = {"matrix": f"matrix-{args.page}", "settings": f"settings-{args.variant}",
           "unload": f"unload-{args.page}-{args.tabs}",
           "unloadgc": f"unloadgc-{args.page}-{args.tabs}", "probe": "probe", "probe2": "probe2",
           "warm": f"warm-{args.page}"}[args.mode]
    tag += ("-" + args.label if args.label else "") + ("" if args.headless else "-visible")
    for i in range(args.start, args.start + args.runs):
        avail = psutil.virtual_memory().available
        if avail < 8 * GB:
            print("less than 8 GB available; stopping", flush=True)
            return 2
        folder = ROOT / "runs" / f"{tag}-run{i}"
        folder.mkdir(parents=True, exist_ok=True)
        run = {"mode": args.mode, "page": args.page, "variant": args.variant, "run": i,
               "headless": args.headless, "binary": str(args.binary), "started": time.time(),
               "available_at_start": avail, "cpu_percent_at_start": psutil.cpu_percent(1)}
        print(f"== {tag} run {i}  (avail {avail / GB:.1f} GB, cpu {run['cpu_percent_at_start']}%)", flush=True)
        {"matrix": run_matrix, "settings": run_settings, "unload": run_unload,
         "unloadgc": run_unloadgc, "probe": run_probe, "probe2": run_probe2,
         "warm": run_warm}[args.mode](args, folder, run)
        run["ended"] = time.time()
        (folder / "run.json").write_text(json.dumps(run, indent=1, default=str))
        print(f"   status {run['status']} {run.get('reason', '')} ({run['ended'] - run['started']:.0f} s)",
              flush=True)
        if run["status"] == "stopped_low_memory":
            return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
