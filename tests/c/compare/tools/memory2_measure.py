# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Memory measurements for the memory2 copy (tab sleep + memory changes).

  python -I measure.py SCENARIO --build official|sleep|ours [--prefs k=v ...]
         [--runs 5] [--visible] [--label L] [--page news|light] [--tabs N]

Scenarios
  one     1 light tab: checkpoint, then (ours) the user goes away (idle
          observer called) -> checkpoint; then the cost: 3 new tab pages,
          new sites (3 spaced + burst of 4), 6 tab switches.
  tabs    N tabs of --page, each looked at once, then "use" (back to the
          first tab, 60 s): before; tab sleep run at once (sleep time set to
          1 s and TabSleep.check() called); right after (+20 s settle);
          +3 min; return to 3 sleeping tabs. official: before and +3 min.
  real    about 15 public sites, nobody signs in or types (like tabs).

Uses (read only) the harness in tests/lib/harness and the profile tools
(pages.py, run_profile.py helpers); writes only under its own run folder.
One browser at a time; needs 10 GB free (20 GB for 100 tabs).
"""
import argparse
import json
import sys
import tempfile
import time
import shutil
from pathlib import Path
from statistics import median

sys.dont_write_bytecode = True
sys.path.insert(0, (__import__("os").environ["FFP_HARNESS"] + r""))
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import psutil  # noqa: E402
import run_profile as rp  # noqa: E402  (helpers only; main() is not run)
from ffbench_browser import Firefox  # noqa: E402
from ffbench_extra import measure_newsite  # noqa: E402
import pages  # noqa: E402

HERE = Path((__import__("os").environ["FFP_TESTWORK"] + r""))
OUT = HERE / "run"
BUILDS = {
    "official": Path((__import__("os").environ["FFP_TESTWORK"] + r"\firefox\firefox.exe")),
    "sleep": HERE / "firefox-sleep" / "firefox.exe",
    "ours": HERE / "firefox" / "firefox.exe",
}
GB = 1024 ** 3
MiB = 2 ** 20

REAL = ["https://www.bbc.com/news", "https://www.theguardian.com/international",
        "https://www.reuters.com/", "https://edition.cnn.com/", "https://en.wikipedia.org/wiki/Moon",
        "https://www.britannica.com/", "https://www.amazon.com/", "https://www.ebay.com/",
        "https://www.youtube.com/", "https://www.reddit.com/", "https://news.ycombinator.com/",
        "https://stackoverflow.com/questions", "https://github.com/explore",
        "https://www.openstreetmap.org/", "https://docs.python.org/3/"]

SLEEP_NOW = """
const done = arguments[arguments.length - 1];
const {TabSleep} = ChromeUtils.importESModule("moz-src:///browser/components/tabsleep/TabSleep.sys.mjs");
Services.prefs.setIntPref("browser.tabs.sleep.afterSeconds", 1);
Services.prefs.setIntPref("browser.tabs.sleep.unseenAfterSeconds", 1);
(async () => {
  const t0 = ChromeUtils.now();
  const checks = [];
  for (let i = 0; i < 6; i++) {
    await new Promise(r => setTimeout(r, 1500));
    const n = await TabSleep.check();
    checks.push(TabSleep.lastCheck);
    if (i >= 2 && n == 0) break;
  }
  const win = Services.wm.getMostRecentWindow("navigator:browser");
  const tabs = win.gBrowser.tabs;
  done({ms: ChromeUtils.now() - t0, checks, asleep: tabs.filter(t => !t.linkedPanel).length,
        tabs: tabs.length, why: tabs.filter(t => t.linkedPanel && !t.selected).map(t => t.linkedBrowser.currentURI.spec)});
})().catch(e => done({error: String(e)}));
"""

# What the 3-minute pass of ours does at once (for the "alone" numbers):
MEMORY_PASS = """
const done = arguments[arguments.length - 1];
const {TabSleep} = ChromeUtils.importESModule("moz-src:///browser/components/tabsleep/TabSleep.sys.mjs");
TabSleep._procs.clear();
Services.prefs.setIntPref("browser.tabs.sleep.minimizeAfterSeconds", 1);
TabSleep._awakeMs += 5000;
TabSleep._memoryPass(0).then(() => done(TabSleep.lastMemory), e => done({error: String(e)}));
"""

IDLE = """
const {TabSleep} = ChromeUtils.importESModule("moz-src:///browser/components/tabsleep/TabSleep.sys.mjs");
TabSleep.onUserIdle(arguments[0]);
return Services.prefs.getBoolPref("dom.ipc.processPrelaunch.enabled");
"""

STATE = """
const win = Services.wm.getMostRecentWindow("navigator:browser");
let cld = null;
try { cld = Boolean(ChromeUtils.importESModule("moz-src:///toolkit/components/translations/LanguageDetector.sys.mjs").workerManager.worker); } catch (e) {}
return {preloaded: Boolean(win.gBrowser.preloadedBrowser), cld,
        loaded: win.gBrowser.tabs.filter(t => t.linkedPanel).length};
"""


# Why the tabs still awake after a sleep run stay awake (parent rules read
# here as TabSleep reads them, and the page's own answer).
DIAG = """
const done = arguments[arguments.length - 1];
const {TabStateCache} = ChromeUtils.importESModule("moz-src:///browser/components/sessionstore/TabStateCache.sys.mjs");
const win = Services.wm.getMostRecentWindow("navigator:browser");
(async () => {
  const out = [];
  for (const tab of win.gBrowser.tabs) {
    if (!tab.linkedPanel || tab.selected) continue;
    const b = tab.linkedBrowser, bc = b.browsingContext;
    const why = [];
    if (tab.hasAttribute("busy")) why.push("busy");
    if (b.webProgress?.isLoadingDocument) why.push("loading");
    if (b.hasBeforeUnload) why.push("beforeunload(ignored)");
    if (tab.soundPlaying) why.push("sound");
    const h = bc?.sessionHistory;
    const e = h && h.index >= 0 ? h.getEntryAtIndex(h.index) : null;
    if (e?.postData) why.push("POST top");
    const fd = TabStateCache.get(b.permanentKey)?.formdata;
    if (fd) why.push("formdata " + JSON.stringify(fd).slice(0, 160));
    let answers = [];
    for (const c of bc?.getAllBrowsingContextsInSubtree() ?? []) {
      const g = c.currentWindowGlobal;
      if (!g || (c != bc && g.isInitialDocument)) continue;
      try {
        const a = await Promise.race([g.getActor("TabSleep").sendQuery("TabSleep:Check",
          {leftAt: tab.lastAccessed, top: c == bc, oldRules: false, storageMax: 1048576}),
          new Promise(r => setTimeout(() => r("late"), 2000))]);
        if (a == "late" || a?.keep) answers.push((c == bc ? "top " : "frame ") + (g.documentURI?.host ?? "") + ": " + JSON.stringify(a == "late" ? a : {keep: a.keep, soft: a.soft}));
      } catch (err) {}
    }
    out.push({url: b.currentURI.spec.slice(0, 80), why, answers});
  }
  done(out);
})().catch(e => done({error: String(e)}));
"""

# Back to a sleeping tab: time to the picture (tab switch) and to the end
# of loading (the tab no longer busy and its document loaded).
RETURN2 = """
const done = arguments[arguments.length - 1];
const win = Services.wm.getMostRecentWindow("navigator:browser");
const g = win.gBrowser;
const tab = g.tabs[%d];
const wasPending = tab.hasAttribute("pending");
let switched = null, seenBusy = false;
const start = ChromeUtils.now();
const h = ev => { if (ev.detail?.tab === tab && switched === null) switched = ChromeUtils.now() - start; };
g.addEventListener("TabSwitched", h);
g.selectedTab = tab;
const poll = () => {
  const el = ChromeUtils.now() - start;
  const busy = tab.hasAttribute("busy") || tab.linkedBrowser.webProgress?.isLoadingDocument;
  seenBusy ||= busy;
  if ((switched !== null && (seenBusy || !wasPending) && !busy && el > 50) || el > 30000) {
    g.removeEventListener("TabSwitched", h);
    done({was_pending: wasPending, switched_ms: switched, loaded_ms: el, timeout: el > 30000,
          url: tab.linkedBrowser.currentURI.spec.slice(0, 80)});
  } else win.setTimeout(poll, 10);
};
poll();
"""


def switch_times(browser, a, b, count=6, background_s=5):
    """Like run_profile.tab_switch_times, but a failed switch (no paint of a
    window that is covered) is recorded, not fatal."""
    times, errors = [], []
    target = a
    select(browser, b)
    for _ in range(count):
        time.sleep(background_s)
        try:
            out = browser.chrome(rp.TAB_SWITCH % target, asynchronous=True, timeout=15)
        except Exception as exc:
            out = {"error": repr(exc)}
        if isinstance(out, dict) and "ms" in out:
            times.append(out["ms"])
        else:
            errors.append(out)
        target = b if target == a else a
    browser.protocol.call("WebDriver:SetTimeouts", {"script": 10_000})
    return times, errors


def chrome_args(browser, script, args):
    browser.protocol.call("Marionette:SetContext", {"value": "chrome"})
    try:
        return browser.protocol.call("WebDriver:ExecuteScript", {"script": script, "args": args})["value"]
    finally:
        browser.protocol.call("Marionette:SetContext", {"value": "content"})


def select(browser, index):
    browser.chrome("Services.wm.getMostRecentWindow('navigator:browser').gBrowser.selectedTab = "
                   f"Services.wm.getMostRecentWindow('navigator:browser').gBrowser.tabs[{index}];")


class Run:
    def __init__(self, args, folder):
        self.args = args
        self.folder = folder
        self.guard = rp.Guard()
        self.data = {"build": args.build, "prefs": args.prefs, "scenario": args.scenario,
                     "page": args.page, "tabs": args.tabs, "headless": not args.visible,
                     "checkpoints": []}

    def checkpoint(self, browser, name, min_wait=10):
        self.guard.check()
        st = rp.settle(browser, self.guard, min_wait=min_wait)
        rows = rp.windows_snapshot(browser.tree)
        kinds = {}
        for r in rows:
            k = kinds.setdefault(r["kind"], [0, 0, 0])
            k[0] += 1
            k[1] += r["private"] / MiB
            k[2] += (r["private_ws"] or 0) / MiB
        cp = {"name": name, "settle": st, "private": sum(r["private"] for r in rows) / MiB,
              "ram": sum(r["private_ws"] or 0 for r in rows) / MiB, "processes": len(rows),
              "kinds": {k: [v[0], round(v[1], 1), round(v[2], 1)] for k, v in kinds.items()},
              "state": browser.chrome(STATE), "t": time.time()}
        self.data["checkpoints"].append(cp)
        print(f"    {name}: {cp['processes']} proc, private {cp['private']:.0f}, RAM {cp['ram']:.0f} MiB"
              f" {cp['state']}", flush=True)
        return cp


def prefs_for(args):
    out = {}
    for item in args.prefs:
        k, _, v = item.partition("=")
        out[k] = json.loads(v)
    return out


def launch(args):
    prof = Path(tempfile.mkdtemp(prefix="prof-", dir=OUT / "profiles"))
    extra = prefs_for(args)
    browser = Firefox(BUILDS[args.build], prof, rp.preferences(extra), not args.visible)
    browser.start()
    browser.wait_for_idle_startup(60)
    return browser, prof


def open_tabs(browser, run, urls, real=False):
    for i, url in enumerate(urls):
        run.guard.check()
        if i:
            browser.new_tab()
        if real:
            try:
                browser.navigate(url)
            except Exception as exc:
                print("     ", url, "load:", exc, flush=True)
        else:
            browser.loaded_page(url)


def scenario_one(browser, run, server):
    select_url = f"http://{rp.SITES[0]}:{server.port}/light"
    browser.loaded_page(select_url)
    time.sleep(20)
    run.checkpoint(browser, "1_tab", min_wait=15)
    if run.args.build == "ours" and not run.args.no_idle:
        run.data["idle"] = chrome_args(browser, IDLE, ["idle"])
        run.checkpoint(browser, "1_tab_user_away", min_wait=15)
        run.data["active"] = chrome_args(browser, IDLE, ["active"])
        time.sleep(8)
    # cost
    run.data["newtab_open"] = rp.newtab_times(browser, count=3, gap_s=3)
    metrics, details = {}, {}
    measure_newsite(browser, server.port, metrics, details, rp.SITES[30:37])
    run.data["newsite"] = {**metrics, **details}
    run.data["tabswitch_ms"], run.data["tabswitch_errors"] = switch_times(browser, 0, 2, background_s=3)
    run.checkpoint(browser, "after_cost", min_wait=10)


def scenario_tabs(browser, run, server, real=False):  # noqa: C901
    if real:
        urls = REAL[:run.args.tabs]
    else:
        urls = [f"http://{rp.SITES[i]}:{server.port}/{run.args.page}" for i in range(run.args.tabs)]
    t0 = time.monotonic()
    open_tabs(browser, run, urls, real)
    run.data["open_s"] = time.monotonic() - t0
    select(browser, 0)
    time.sleep(60 if not real else 90)
    before = run.checkpoint(browser, "before", min_wait=10)
    if run.args.tabs >= 4:
        # switching between awake background tabs (each in the background >= 5 s)
        run.data["tabswitch_ms"], run.data["tabswitch_errors"] = switch_times(browser, 1, 2)
        select(browser, 0)
    if run.args.build == "official":
        time.sleep(180)
        run.checkpoint(browser, "plus3min", min_wait=5)
        return
    if run.args.no_sleep and not run.args.memory_pass_first:
        return
    if run.args.memory_pass_first:
        # the background pass alone (what minimizeAfterSeconds does after 3 min)
        run.data["pass"] = browser.chrome(MEMORY_PASS, asynchronous=True, timeout=60)
        run.checkpoint(browser, "background_pass", min_wait=15)
        if run.args.no_sleep:
            return
    r = browser.chrome(SLEEP_NOW, asynchronous=True, timeout=120)
    run.data["sleep"] = r
    print("     sleep:", {k: r.get(k) for k in ("ms", "asleep", "tabs")}, flush=True)
    t_sleep = time.time()
    run.checkpoint(browser, "right_after", min_wait=15)
    if run.args.memory_pass_after:
        run.data["pass_after"] = browser.chrome(MEMORY_PASS, asynchronous=True, timeout=60)
        run.checkpoint(browser, "right_after_pass", min_wait=10)
    time.sleep(max(0, 180 - (time.time() - t_sleep)))
    run.checkpoint(browser, "plus3min", min_wait=0)
    if real:
        run.data["diag"] = browser.chrome(DIAG, asynchronous=True, timeout=120)
        for d in run.data["diag"] if isinstance(run.data["diag"], list) else [run.data["diag"]]:
            print("     awake:", d, flush=True)
    states = browser.chrome(rp.TABS)
    pend = [i for i, s in enumerate(states) if s["pending"]]
    picks = pend if real else ([pend[0], pend[len(pend) // 2], pend[-1]] if len(pend) >= 3 else pend)
    out = []
    for idx in picks:
        out.append(browser.chrome(RETURN2 % idx, asynchronous=True, timeout=40))
        time.sleep(3 if real else 2)
    browser.protocol.call("WebDriver:SetTimeouts", {"script": 10_000})
    run.data["return"] = out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario", choices=["one", "tabs", "real"])
    ap.add_argument("--build", choices=list(BUILDS), required=True)
    ap.add_argument("--prefs", nargs="*", default=[])
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--visible", action="store_true")
    ap.add_argument("--label", default="")
    ap.add_argument("--page", default="news")
    ap.add_argument("--tabs", type=int, default=30)
    ap.add_argument("--memory-pass-first", action="store_true")
    ap.add_argument("--memory-pass-after", action="store_true")
    ap.add_argument("--no-idle", action="store_true")
    ap.add_argument("--no-sleep", action="store_true")
    ap.add_argument("--stop-free-gb", type=float, default=10)
    args = ap.parse_args()
    rp.STOP_FREE = int(args.stop_free_gb * GB)  # stop a run below this (start still needs 10 GB)
    (OUT / "profiles").mkdir(parents=True, exist_ok=True)
    tag = f"{args.scenario}-{args.page if args.scenario == 'tabs' else ''}{args.tabs if args.scenario != 'one' else ''}" \
          f"-{args.build}{'-' + args.label if args.label else ''}{'-visible' if args.visible else ''}"
    need = 20 * GB if args.tabs >= 100 and args.page == "news" else 10 * GB
    for i in range(args.start, args.start + args.runs):
        avail = psutil.virtual_memory().available
        if avail < need:
            print(f"only {avail / GB:.1f} GB free; stopping", flush=True)
            return 2
        mine = [p for p in psutil.process_iter(["exe"]) if (p.info["exe"] or "").lower().startswith(
            str(HERE).lower())]
        if mine:
            print("a memory2 browser is still running; stopping", flush=True)
            return 2
        folder = OUT / "m" / f"{tag}-run{i}"
        folder.mkdir(parents=True, exist_ok=True)
        run = Run(args, folder)
        run.data.update(run=i, avail_start=avail / GB, started=time.time())
        print(f"== {tag} run {i} (free {avail / GB:.1f} GB)", flush=True)
        server = pages.Server()
        browser = prof = None
        try:
            browser, prof = launch(args)
            time.sleep(10)
            if args.scenario == "one":
                scenario_one(browser, run, server)
            else:
                scenario_tabs(browser, run, server, real=args.scenario == "real")
            run.data["status"] = "ok"
        except rp.LowMemory as exc:
            run.data.update(status="low_memory", reason=str(exc))
        except Exception as exc:
            run.data.update(status="failed", reason=f"{type(exc).__name__}: {exc}")
        finally:
            run.guard.stop.set()
            run.data["min_free"] = run.guard.min_avail / GB
            if browser is not None:
                try:
                    browser.close()
                except Exception as exc:
                    run.data["close_error"] = repr(exc)
            if prof is not None:
                shutil.rmtree(prof, ignore_errors=True)
            server.close()
        (folder / "run.json").write_text(json.dumps(run.data, indent=1, default=str))
        print(f"   status {run.data['status']} {run.data.get('reason', '')}", flush=True)
        if run.data["status"] == "low_memory":
            return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
