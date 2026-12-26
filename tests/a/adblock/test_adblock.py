# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Small test: is the adblock change in effect in a Firefox copy?

usage: test_adblock.py FIREFOX_EXE      exit 0 = in effect, 1 = not

New empty profile; no setting overrides except a local name for a test ad host.
Checks:
  1. default values: the built-in filter engine is on and has a list address;
  2. the engine is built by itself after start-up (its memory report shows the rules),
     i.e. AdFilter.sys.mjs started it; nothing is done through the test connection;
  3. end to end: a page on http://127.0.0.1:FFP_PORT_SERVER loads a script from
     http://adtest.test:FFP_PORT_SERVER/banner_ads/x.js, which only the ad list (EasyList rule
     /banner_ads/*) names: the script must be blocked in a normal window;
  4. the same page's own first-party script still runs;
  5. the shipped site exception for weather.com (tracking protection off there) is present.
"""
import sys, json, time
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import s2, localserver

READ = r"""
const d = Services.prefs.getDefaultBranch("");
return {enabled: d.getBoolPref("privacy.trackingprotection.content.protection.enabled", false),
        urls: d.getStringPref("privacy.trackingprotection.content.protection.test_list_urls", ""),
        weather: Services.perms.testPermissionFromPrincipal(
          Services.scriptSecurityManager.createContentPrincipalFromOrigin("https://weather.com"), "trackingprotection")};
"""


def main(exe):
    srv = localserver.start()
    ff = s2.launch({"network.dns.localDomains": "adtest.test"}, from_template=False, binary=exe)
    fails = []
    try:
        ff.wait_for_idle_startup(90)
        got = ff.chrome(READ)
        if not got["enabled"]:
            fails.append("default privacy.trackingprotection.content.protection.enabled is not true")
        if got["weather"] != 1:
            fails.append("no shipped tracking-protection exception for weather.com")
        if not got["urls"]:
            fails.append("no default list address")
        rules = 0
        for _ in range(40):
            rep = s2.reporter(ff)
            rules = rep.get("explicit/content-classifier/engines/test_block/filter-rules", 0)
            if rules:
                break
            time.sleep(0.5)
        if not rules:
            fails.append("the filter engine was not built after start-up")
        extra = f"<script src='http://adtest.test:{localserver.PORT}/banner_ads/x.js'></script>"
        ff.navigate(f"http://127.0.0.1:{localserver.PORT}/page?n=t&extra=" + extra.replace("'", "%27").replace(" ", "%20"))
        time.sleep(1)
        state = ff.script("return [document.documentElement.dataset.ad || 'blocked', typeof window.__a];")
        if state[0] != "blocked":
            fails.append("the test ad script loaded in a normal window (not blocked)")
        if state[1] != "number":
            fails.append("the page's own script did not run")
        print("defaults:", json.dumps(got), "\nengine rule memory:", rules, "bytes\nad script:", state[0],
              "/ own script:", state[1])
    finally:
        s2.finish(ff)
        srv.shutdown()
    for f in fails:
        print("FAIL:", f)
    print("PASS" if not fails else f"{len(fails)} failure(s)")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
