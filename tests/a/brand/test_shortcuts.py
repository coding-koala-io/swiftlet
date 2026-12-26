# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""A first start writes no shortcut into the user's Start menu (brand change, 25 Dec 2026).

  python -B test_shortcuts.py FIREFOX_DIR        exit = number of failed checks

Firefox's own first-start code can write two shortcuts into the per-user Start menu
(%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs), overwriting files of the same name:
  1. "Firefox.lnk" (name compiled into the program): the automatic pin request
     PIN_FIREFOX_TASKBAR_WIN_OS_PROMPT (ASRouter, trigger defaultBrowserCheck) first makes sure
     a pinnable shortcut exists (nsWindowsShellService EnsurePinnableShortcutExists).
     Its targeting contains WIN_OS_PIN_PROMPT_ENABLED, which is false when
     browser.bypassAutoTriggerActions is true.
  2. "<brand> Private Browsing.lnk": StartupOSIntegration.ensurePrivateBrowsingShortcutExists()
     on start-up idle; it returns at once when browser.privateWindowSeparation.enabled is false.

The test never lets the browser decide for real: the profile sets the three guard prefs (as
every test profile does), so nothing is written whatever the build. It then checks the
decisions with the build's DEFAULT values, without side effects:
  - the default values of the two prefs;
  - the pin message's targeting part, evaluated by Firefox's own targeting code with the
    user value of browser.bypassAutoTriggerActions removed (default in effect; the message
    itself is filtered in automation, and its trigger has already run);
  - the shipped source of ensurePrivateBrowsingShortcutExists, run in a sandbox whose shell
    and taskbar services are fakes that only record calls (no file is ever written), with the
    user value of browser.privacySegmentation.createdShortcut removed and put back after.
A build without the brand change fails checks 1-4 (it would write both shortcuts).
"""
import pathlib
import sys

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "b"))
import budgets as B  # noqa: E402  (same launcher, prefs and local proxy as the budget runs)

DECIDE = r"""
const done = arguments[arguments.length - 1];
(async () => {
  const r = {};
  const d = Services.prefs.getDefaultBranch("");
  const def = (n) => { try { return d.getBoolPref(n); } catch (e) { return "unset"; } };
  r.bypassDefault = def("browser.bypassAutoTriggerActions");
  r.separationDefault = def("browser.privateWindowSeparation.enabled");
  r.customIconDefault = def("browser.shell.customIcon.enabled");
  r.isWindows = Services.appinfo.OS == "WINNT";

  // 1. the pin request: its targeting part, with the build's default in effect
  const C = ChromeUtils.importESModule("resource:///modules/asrouter/MessagingTargetingConstants.sys.mjs");
  const { OnboardingMessageProvider } = ChromeUtils.importESModule("resource:///modules/asrouter/OnboardingMessageProvider.sys.mjs");
  const { TargetingContext } = ChromeUtils.importESModule("resource://messaging-system/targeting/Targeting.sys.mjs");
  const msg = (await OnboardingMessageProvider.getMessages()).find(m => m.id == "PIN_FIREFOX_TASKBAR_WIN_OS_PROMPT");
  r.pinMessageUsesGate = !!msg && msg.targeting.includes(C.WIN_OS_PIN_PROMPT_ENABLED);
  const userBypass = Services.prefs.prefHasUserValue("browser.bypassAutoTriggerActions");
  Services.prefs.clearUserPref("browser.bypassAutoTriggerActions");
  try {
    r.pinGateOpen = await new TargetingContext().evalWithDefault(C.WIN_OS_PIN_PROMPT_ENABLED);
    r.setDefaultGateOpen = await new TargetingContext().evalWithDefault(C.SET_DEFAULT_OS_PROMPT_ENABLED);
  } finally {
    if (userBypass) Services.prefs.setBoolPref("browser.bypassAutoTriggerActions", true);
  }

  // 2. the private-browsing shortcut: the shipped decision with recording fakes
  const { StartupOSIntegration } = ChromeUtils.importESModule("moz-src:///browser/components/shell/StartupOSIntegration.sys.mjs");
  const { PrivateBrowsingUtils } = ChromeUtils.importESModule("resource://gre/modules/PrivateBrowsingUtils.sys.mjs");
  const src = StartupOSIntegration.ensurePrivateBrowsingShortcutExists.toString();
  const calls = [];
  const shell = {
    hasPinnableShortcut: async () => { calls.push("hasPinnableShortcut"); return false; },
    createShortcut: async (...a) => { calls.push("createShortcut " + a[7]); },
  };
  const fakeCc = {
    "@mozilla.org/browser/shell-service;1": { getService: () => shell },
    "@mozilla.org/windows-taskbar;1": { getService: () => ({ defaultPrivateGroupId: "fake-private-id" }) },
  };
  const fakeServices = {
    prefs: Services.prefs,
    sysinfo: Services.sysinfo,
    dirsvc: { get: () => ({ clone() { return { append() {}, path: "fake" }; } }) },
  };
  class FakeLocalization { async formatValues() { return ["Swiftlet-or-Firefox Private Browsing"]; } }
  const sb = Cu.Sandbox(Services.scriptSecurityManager.getSystemPrincipal(), { wantGlobalProperties: [] });
  Object.assign(sb, {
    Cc: fakeCc, Ci, Services: fakeServices, Localization: FakeLocalization,
    lazy: { PrivateBrowsingUtils },
    PRIVATE_BROWSING_BINARY: "private_browsing.exe", PRIVATE_BROWSING_EXE_ICON_INDEX: 1,
    PREF_PRIVATE_BROWSING_SHORTCUT_CREATED: "browser.privacySegmentation.createdShortcut",
  });
  const P = "browser.privacySegmentation.createdShortcut";
  const userCreated = Services.prefs.prefHasUserValue(P) ? Services.prefs.getBoolPref(P) : null;
  Services.prefs.clearUserPref(P);
  try {
    const obj = Cu.evalInSandbox("({ " + src + " })", sb, "latest", "resource://swiftlet-test/shortcuts.js", 1);
    await obj.ensurePrivateBrowsingShortcutExists();
  } catch (e) {
    r.privateError = String(e);
  } finally {
    Services.prefs.clearUserPref(P);
    if (userCreated !== null) Services.prefs.setBoolPref(P, userCreated);
  }
  r.privateCalls = calls;
  r.sourceStartsWithSeparationGate = /^async ensurePrivateBrowsingShortcutExists\(\) \{\s*if \(\s*\/\/[^\n]*\n\s*!Services\.prefs\.getBoolPref\(\s*"browser\.privateWindowSeparation\.enabled"/.test(src);
  return r;
})().then(done, e => done({ error: String(e) + " " + (e.stack || "") }));
"""


def main():
    exe = pathlib.Path(sys.argv[1]) / ("firefox.exe" if __import__("os").name == "nt" else "firefox")
    B.WORK.mkdir(parents=True, exist_ok=True)
    proxy = B.Proxy(B.PROXY_PORT)  # noqa: F841  (every request stays local)
    ff = B.launch(exe)
    try:
        ff.wait_for_idle_startup()
        r = ff.chrome(DECIDE, asynchronous=True, timeout=30)
    finally:
        B.finish(ff)
    print("decisions:", r)
    fails = 0

    def check(name, ok):
        nonlocal fails
        fails += not ok
        print(f"{'PASS' if ok else 'FAIL'} {name}")

    if "error" in r:
        check(f"decision script ran ({r['error'][:300]})", False)
        return 1
    check("browser.bypassAutoTriggerActions is true by default", r["bypassDefault"] is True)
    check("the automatic pin request (writes Firefox.lnk) is off with the default prefs",
          r["pinMessageUsesGate"] and r["pinGateOpen"] is False)
    check("browser.privateWindowSeparation.enabled is false by default", r["separationDefault"] is False)
    check("the private-browsing shortcut decision writes nothing with the default prefs",
          r["privateCalls"] == [] and "privateError" not in r and r["sourceStartsWithSeparationGate"])
    check("the automatic set-default request is off with the default prefs", r["setDefaultGateOpen"] is False)
    return fails


if __name__ == "__main__":
    sys.exit(main())
