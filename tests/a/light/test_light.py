# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""The lighter look (change "light"), in a new temporary profile, headless.

  python -B test_light.py FIREFOX_EXE

Bars at least 16 px lower than official Firefox at Standard size (official: 84 on Windows, 85 on
Linux, its fonts differ; Swiftlet's flat look: 68 on Windows), Standard size still higher than
Swiftlet's default, no colour gradient, the account, all-tabs,
extensions and sidebar buttons not shown at start; the all-tabs button comes back when the
tabs no longer fit, the account button in Customize toolbar, and Standard size still works.
"""
import pathlib
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "lib" / "harness"))
import ffbench_browser as fb  # noqa: E402

STATE = """
const shown = id => { const e = document.getElementById(id); return !!e && e.getBoundingClientRect().width > 0; };
return { height: document.getElementById("navigator-toolbox").getBoundingClientRect().height,
  image: getComputedStyle(document.body).backgroundImage,
  account: shown("fxa-toolbar-menu-button"), allTabs: shown("alltabs-button"),
  extensions: shown("unified-extensions-button"), sidebar: shown("sidebar-button"),
  menu: shown("PanelUI-menu-button"), ai: shown("ai-control-button"),
  overflow: document.getElementById("tabbrowser-tabs").hasAttribute("overflow"),
  customizing: document.documentElement.hasAttribute("customizing") };"""
bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail != '' else ''}")


def wait_for(f, test, seconds=15):
    end = time.monotonic() + seconds
    while True:
        s = f.chrome(STATE)
        if test(s) or time.monotonic() > end:
            return s
        time.sleep(0.2)


with tempfile.TemporaryDirectory(prefix="light-", ignore_cleanup_errors=True) as t:
    f = fb.Firefox(pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(t).resolve(), {
        "browser.shell.checkDefaultBrowser": False, "termsofuse.bypassNotification": True,
        "browser.aboutwelcome.enabled": False, "datareporting.policy.dataSubmissionEnabled": False}, True)
    try:
        f.start()
        f.wait_for_idle_startup()
        s = f.chrome(STATE)
        height = s["height"]
        check("no colour gradient", "gradient" not in s["image"], s["image"][:60])
        for name in ("account", "allTabs", "extensions", "sidebar"):
            check(f"{name} button not shown at start", not s[name])
        check("menu and AI control buttons shown", s["menu"] and s["ai"])
        f.chrome("for (let i = 0; i < 40; i++) gBrowser.addTab('about:blank', {skipAnimation: true, "
                 "triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal()});")
        s = wait_for(f, lambda s: s["allTabs"])
        check("all-tabs button back when the tabs no longer fit", s["overflow"] and s["allTabs"])
        f.chrome("gBrowser.removeAllTabsBut(gBrowser.selectedTab, {animate: false}); gCustomizeMode.enter();")
        s = wait_for(f, lambda s: s["customizing"] and s["account"])
        check("account button can be placed in Customize toolbar", s["customizing"] and s["account"])
        f.chrome("gCustomizeMode.exit();")
        s = wait_for(f, lambda s: not s["customizing"])
        f.chrome("Services.prefs.setIntPref('browser.uidensity', 0);")
        s = wait_for(f, lambda s: s["height"] > height)
        official = 85 if sys.platform.startswith("linux") else 84   # official Firefox 162 at Standard size
        check("bars at least 16 px lower than official Firefox at Standard size", 0 < height <= official - 16,
              f"{height}, official Standard {official}")
        check("Standard size can be chosen and is higher", s["height"] > height, f"{height}, Standard {s['height']}")
    finally:
        f.close()
print("light look:", "FAILED" if bad else "ok")
sys.exit(1 if bad else 0)
