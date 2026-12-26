# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Tests added in 1.4.0. The four original tests are not changed by this module.

h2images   The same 96-image page as pageload.many_images, served over HTTPS with
           HTTP/2 (one multiplexed connection), as most real sites serve images today.
           The original page is served over HTTP/1.0 without keep-alive (a new
           connection for every image), which is kept as it was for comparability.
newsite    Opening a site the browser has not opened before, in a new tab: the time
           from the request to the new page's load event, including picking or
           starting the page process. Measured once the browser has been idle for a
           while (spaced), and for four sites opened back to back (burst).
tabswitch  Switching back to a tab that has been in the background for a few seconds:
           the time from selecting the tab until Firefox reports the switch finished
           (its own "TabSwitched" event, sent once the tab's picture is ready to show).
"""

from statistics import median
import time

from ffbench_browser import BenchmarkError


EXTRA_TESTS = ("h2images", "newsite", "tabswitch")

NEWSITE_SETTLE_S = 10      # lets Firefox refill its spare page processes before measuring
NEWSITE_GAP_S = 4          # more than dom.ipc.processPrelaunch.delayMs (1000 ms) plus a launch
NEWSITE_SPACED = 3
NEWSITE_BURST = 4
TABSWITCH_BACKGROUND_S = 5  # time each tab spends in the background before it is selected
TABSWITCH_COUNT = 6

RESOURCE_PROTOCOLS = """
const entries = performance.getEntriesByType('resource').filter((e) => e.name.includes('/img/'));
const nav = performance.getEntriesByType('navigation')[0];
return {navigation: nav ? nav.nextHopProtocol : null,
        images: entries.map((e) => e.nextHopProtocol), count: entries.length};
"""

# Selects tab {index} and waits for AsyncTabSwitcher's "TabSwitched" event for that tab
# (browser/components/tabbrowser/AsyncTabSwitcher.sys.mjs, maybeFinishTabSwitch).
TAB_SWITCH = """
const done = arguments[arguments.length - 1];
const win = Services.wm.getMostRecentWindow("navigator:browser");
const gBrowser = win.gBrowser;
const tab = gBrowser.tabs[%d];
if (!tab) { done({error: "no such tab"}); return; }
if (gBrowser.selectedTab === tab) { done({error: "tab already selected"}); return; }
let finished = false;
const timer = win.setTimeout(() => {
    if (!finished) { finished = true; done({error: "no TabSwitched event within 10 s"}); }
}, 10000);
const handler = (event) => {
    if (event.detail?.tab !== tab || finished) return;
    finished = true;
    const elapsed = ChromeUtils.now() - start;
    gBrowser.removeEventListener("TabSwitched", handler);
    win.clearTimeout(timer);
    done({ms: elapsed, crashed: tab.hasAttribute("crashed")});
};
gBrowser.addEventListener("TabSwitched", handler);
const start = ChromeUtils.now();
gBrowser.selectedTab = tab;
"""

SELECTED_INDEX = """
const gBrowser = Services.wm.getMostRecentWindow("navigator:browser").gBrowser;
return gBrowser.tabs.indexOf(gBrowser.selectedTab);
"""


def measure_h2images(browser, h2_port, metrics, details):
    url = f"https://127.0.0.1:{h2_port}/pages/many_images"
    timing = browser.loaded_page(url)
    protocols = browser.script(RESOURCE_PROTOCOLS)
    details["h2_protocols"] = {"navigation": protocols["navigation"],
                               "image_count": protocols["count"],
                               "image_protocols": sorted(set(protocols["images"]))}
    if protocols["navigation"] != "h2" or protocols["count"] != 96 or set(protocols["images"]) != {"h2"}:
        raise BenchmarkError(f"The image page was not loaded fully over HTTP/2: {details['h2_protocols']}")
    metrics["h2images.many_images_ms"] = timing["duration_ms"]


def open_new_site(browser, url):
    """Open url in a new foreground tab; return ms from the request to its load event."""
    browser.new_tab()
    start_ms = time.time_ns() / 1e6
    timing = browser.loaded_page(url)
    elapsed = timing["end_epoch_ms"] - start_ms
    if elapsed < 0:
        raise BenchmarkError("The load event predates the request")
    return elapsed


def measure_newsite(browser, port, metrics, details, sites, sleep=time.sleep):
    if len(sites) < NEWSITE_SPACED + NEWSITE_BURST:
        raise BenchmarkError("Not enough distinct test sites for the new-site test")
    sleep(NEWSITE_SETTLE_S)
    spaced = []
    for host in sites[:NEWSITE_SPACED]:
        spaced.append(open_new_site(browser, f"http://{host}:{port}/site"))
        sleep(NEWSITE_GAP_S)
    sleep(NEWSITE_SETTLE_S)
    burst_start = time.time_ns() / 1e6
    burst = []
    for host in sites[NEWSITE_SPACED:NEWSITE_SPACED + NEWSITE_BURST]:
        burst.append(open_new_site(browser, f"http://{host}:{port}/site"))
    states = browser.tab_states()
    bad = [state["url"] for state in states if state["crashed"] or not state["loaded"]]
    if bad:
        raise BenchmarkError(f"A new-site tab was not loaded: {bad}")
    details["newsite_spaced_ms"] = spaced
    details["newsite_burst_each_ms"] = burst
    metrics["newsite.spaced_open_ms"] = median(spaced)
    metrics["newsite.burst4_total_ms"] = time.time_ns() / 1e6 - burst_start


def measure_tabswitch(browser, port, metrics, details, sites, sleep=time.sleep):
    # Tab 0: a heavy page (the page-load test's 20,000-element page) on one site.
    # Tab 1: the ordinary site page on another site. Each switch selects the tab that
    # has been in the background for TABSWITCH_BACKGROUND_S seconds.
    browser.loaded_page(f"http://{sites[0]}:{port}/pages/large_dom")
    browser.new_tab()
    browser.loaded_page(f"http://{sites[1]}:{port}/site")
    times = []
    for _ in range(TABSWITCH_COUNT):
        sleep(TABSWITCH_BACKGROUND_S)
        selected = browser.chrome(SELECTED_INDEX)
        target = 1 - selected
        outcome = browser.chrome(TAB_SWITCH % target, asynchronous=True, timeout=15)
        if not isinstance(outcome, dict) or "ms" not in outcome or outcome.get("crashed"):
            raise BenchmarkError(f"Tab switch failed: {outcome}")
        times.append(outcome["ms"])
    browser.protocol.call("WebDriver:SetTimeouts", {"script": 10_000})
    details["tabswitch_each_ms"] = times
    metrics["tabswitch.switch_back_ms"] = median(times)
    metrics["tabswitch.slowest_ms"] = max(times)
