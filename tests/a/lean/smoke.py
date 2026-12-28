# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Smoke test of a build: open pages, new tab, home, settings, bookmark,
download, menus, restart with tabs; collect console errors.

  python -B smoke.py VARIANT [--visible]
"""
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import json, shutil, time
import lm
import ffbench_content as fc

V = lm.ARGS[1]

CHECKS = r"""
const done = arguments[arguments.length - 1];
(async () => {
const r = {};
const win = Services.wm.getMostRecentWindow("navigator:browser");
const gB = win.gBrowser;
const wait = ms => new Promise(res => win.setTimeout(res, ms));
async function loaded(b, url) {
  for (let i = 0; i < 200; i++) {
    const wg = b.browsingContext && b.browsingContext.currentWindowGlobal;
    if (wg && wg.documentURI && wg.documentURI.spec.startsWith(url) && !wg.isInitialDocument) return true;
    await wait(25);
  }
  return false;
}
// new tab
win.BrowserCommands.openTab();
r.newtab_loaded = await loaded(gB.selectedBrowser, "about:newtab");
await wait(500);
const b = gB.selectedBrowser;
r.newtab_remoteType = b.remoteType || "parent";
if (!b.isRemoteBrowser) {
  const d = b.contentDocument;
  r.newtab_title = d.title;
  r.newtab_sites = d.querySelectorAll("#sites a").length;
  // no second search box (change pagetidy): searching is done in the address bar, which has the focus
  r.newtab_own_page = !!d.getElementById("sites") && !d.querySelector("input, form");
  r.newtab_urlbar_focus = win.document.activeElement == win.gURLBar.inputField;
  r.newtab_principal_system = d.nodePrincipal.isSystemPrincipal;
}
r.urlbar_value_empty = win.gURLBar.value === "";
gB.removeTab(gB.selectedTab);
// home
const home = gB.addTrustedTab("about:home");
gB.selectedTab = home;
r.home_loaded = await loaded(home.linkedBrowser, "about:home");
gB.removeTab(home);
// settings
const pref = gB.addTrustedTab("about:preferences");
gB.selectedTab = pref;
r.settings_loaded = await loaded(pref.linkedBrowser, "about:preferences");
await wait(1500);
try { r.settings_panes = pref.linkedBrowser.contentDocument.querySelectorAll("[data-category]").length; } catch (e) { r.settings_panes = String(e); }
gB.removeTab(pref);
// about:addons
const ad = gB.addTrustedTab("about:addons");
gB.selectedTab = ad;
r.addons_loaded = await loaded(ad.linkedBrowser, "about:addons");
gB.removeTab(ad);
// bookmark
const { PlacesUtils } = ChromeUtils.importESModule("resource://gre/modules/PlacesUtils.sys.mjs");
const bm = await PlacesUtils.bookmarks.insert({parentGuid: PlacesUtils.bookmarks.toolbarGuid, url: arguments[0], title: "lean smoke"});
r.bookmark = !!(await PlacesUtils.bookmarks.fetch(bm.guid));
// download
const { Downloads } = ChromeUtils.importESModule("resource://gre/modules/Downloads.sys.mjs");
const dir = Services.dirsvc.get("ProfD", Ci.nsIFile).path;
const dl = await Downloads.createDownload({source: arguments[1], target: PathUtils.join(dir, "smoke-download.html")});
await dl.start();
r.download = dl.succeeded && (await IOUtils.stat(dl.target.path)).size > 0;
// menus: open and close the main menu and the app menu
try {
  const popup = win.document.getElementById("appMenu-popup");
  win.PanelUI.show(); await wait(400); r.appmenu_open = win.PanelUI.panel.state; win.PanelUI.hide();
} catch (e) { r.appmenu_open = String(e); }
try {
  const ctx = win.document.getElementById("contentAreaContextMenu");
  r.context_menu_exists = !!ctx;
  const help = win.document.getElementById("menu_HelpPopup"); r.help_menu = !!help;
  const tools = win.document.getElementById("menu_ToolsPopup"); r.tools_menu = !!tools;
} catch (e) { r.menus = String(e); }
// tabs for restart
gB.addTrustedTab(arguments[2]); gB.addTrustedTab(arguments[3]);
await wait(1500);
r.tabs_before = gB.tabs.map(t => t.linkedBrowser.currentURI.spec);
done(r);
})().catch(e => done("ERROR " + e + " " + e.stack));
"""

# Lean: no background update task and no messaging targeting snapshot for it (updates are off
# by policy). Read after the idle start-up tasks ran; the harness normally switches the task off
# for automation (app.update.disabledForTesting), so the smoke start sets that pref false.
NO_UPDATE_TASK = r"""
const path = PathUtils.join(PathUtils.profileDir, "targeting.snapshot.json");
return {module: Cu.isESModuleLoaded("resource://gre/modules/BackgroundUpdate.sys.mjs"),
        snapshot_file: await IOUtils.exists(path)};
"""

AFTER = r"""
const win = Services.wm.getMostRecentWindow("navigator:browser");
return win.gBrowser.tabs.map(t => t.linkedBrowser.currentURI.spec);
"""


def main():
    proxy = lm.Proxy()
    out = {"variant": V}
    with fc.serve() as port:
        base = f"http://127.0.0.1:{port}"
        profile = lm.new_profile(V)
        ff = lm.launch(V, proxy, f"{base}/site", profile=profile,
                       extra_prefs={"app.update.disabledForTesting": False})
        try:
            ff.wait_for_idle_startup()
            time.sleep(3)
            ff.protocol.call("Marionette:SetContext", {"value": "chrome"})
            ff.protocol.call("WebDriver:SetTimeouts", {"script": 20000})
            out["update_task"] = ff.protocol.call("WebDriver:ExecuteAsyncScript", {
                "script": "const done = arguments[arguments.length - 1]; (async () => {" + NO_UPDATE_TASK +
                          "})().then(done, e => done('ERROR ' + e));"}, timeout=30)["value"]
            ff.protocol.call("WebDriver:SetTimeouts", {"script": 60000})
            ff.protocol.call("Marionette:SetContext", {"value": "chrome"})
            res = ff.protocol.call("WebDriver:ExecuteAsyncScript", {
                "script": CHECKS, "args": [f"{base}/site", f"{base}/startup",
                                           f"http://site01.test:{port}/site", f"http://site02.test:{port}/site"]},
                timeout=70)["value"]
            ff.protocol.call("Marionette:SetContext", {"value": "content"})
            out["checks"] = res
            out["errors_1"] = ff.chrome(lm.ERRORS)
        finally:
            ff.close()
        # restart with tabs: same profile, session restore on
        ff = lm.launch(V, proxy, None, profile=profile, extra_prefs={"browser.startup.page": 3})
        try:
            ff.wait_for_idle_startup()
            time.sleep(2)
            out["tabs_after_restart"] = ff.chrome(AFTER)
            out["errors_2"] = ff.chrome(lm.ERRORS)
        finally:
            ff.close()
            shutil.rmtree(profile, ignore_errors=True)
    lm.write(lm.RES / "smoke" / f"{V}.json", out)
    print(json.dumps(out, indent=1)[:6000])
    # Verdict (added in the project; the earlier script was judged by eye).
    c = out.get("checks") if isinstance(out.get("checks"), dict) else {}
    verdict = {
        "new tab loads": c.get("newtab_loaded") is True,
        "lean: the light new tab (in the parent process, own page, searching in the focused address bar)":
            c.get("newtab_remoteType") == "parent" and c.get("newtab_own_page") is True
            and c.get("newtab_urlbar_focus") is True,
        "home loads": c.get("home_loaded") is True,
        "settings load with their panes": c.get("settings_loaded") is True and isinstance(c.get("settings_panes"), int) and c["settings_panes"] > 0,
        "add-ons page loads": c.get("addons_loaded") is True,
        "bookmark saved": c.get("bookmark") is True,
        "download finished": c.get("download") is True,
        "app menu opens": c.get("appmenu_open") == "open",
        "lean: no background update task, no targeting snapshot":
            out.get("update_task") == {"module": False, "snapshot_file": False},
        "tabs come back after a restart": bool(c.get("tabs_before")) and out.get("tabs_after_restart") == c.get("tabs_before"),
    }
    for k, v in verdict.items():
        print(("PASS" if v else "FAIL"), k)
    print("TOTAL", "pass" if all(verdict.values()) else "fail", sum(verdict.values()), "of", len(verdict))
    sys.exit(0 if all(verdict.values()) else 1)


if __name__ == "__main__":
    main()
