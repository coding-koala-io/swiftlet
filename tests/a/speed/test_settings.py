# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Small test: are the speed2 settings in effect in a Firefox copy?

usage: test_settings.py FIREFOX_EXE      exit 0 = all in effect, 1 = not

New empty profile, no setting overrides except the test's own (a local name for a test
tracker host and Firefox's own test-entry pref that marks that host as a tracker).
Checks:
  1. the default values of the kept settings (read from the default branch, so they
     come from firefox.js, not from user.js);
  2. the tracking-protection category is still 'standard' (the changed defaults are the
     standard set, so users are not moved to 'custom');
  3. end to end: a page on http://127.0.0.1:FFP_PORT_SERVER that loads a script from the test
     tracker host in a normal window: the script must be blocked.
"""
import sys, json, time
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import s2, localserver

EXPECT = {
    "privacy.trackingprotection.enabled": True,
    "privacy.trackingprotection.socialtracking.enabled": True,
    "privacy.trackingprotection.emailtracking.enabled": True,
    "privacy.annotate_channels.strict_list.enabled": True,
}

READ = r"""
const names = arguments[0];
const d = Services.prefs.getDefaultBranch("");
const out = {};
for (const n of names) {
  const t = d.getPrefType(n);
  out[n] = t == 128 ? d.getBoolPref(n) : t == 64 ? d.getIntPref(n) : t == 32 ? d.getCharPref(n) : null;
}
out.__category = Services.prefs.getCharPref("browser.contentblocking.category", "");
return out;
"""


def main(exe):
    srv = localserver.start()
    ff = s2.launch({"network.dns.localDomains": "trackertest.test",
                    "urlclassifier.trackingTable.testEntries": "trackertest.test"},
                   from_template=False, binary=exe)
    fails = []
    try:
        ff.wait_for_idle_startup(90)
        got = ff.chrome(READ.replace("arguments[0]", json.dumps(list(EXPECT))))
        for k, v in EXPECT.items():
            if got.get(k) != v:
                fails.append(f"default {k} = {got.get(k)!r}, expected {v!r}")
        if got["__category"] != "standard":
            fails.append(f"category is {got['__category']!r}, expected 'standard'")
        extra = f"<script src='http://trackertest.test:{localserver.PORT}/tracker.js'></script>"
        ff.navigate(f"http://127.0.0.1:{localserver.PORT}/page?n=t&extra=" + extra.replace("'", "%27").replace(" ", "%20"))
        time.sleep(1)
        state = ff.script("return document.documentElement.dataset.tracker || 'blocked';")
        if state != "blocked":
            fails.append("the test tracker script loaded in a normal window (not blocked)")
        print("defaults:", json.dumps(got), "\ntracker script:", state)
    finally:
        s2.finish(ff)
        srv.shutdown()
    for f in fails:
        print("FAIL:", f)
    print("PASS" if not fails else f"{len(fails)} failure(s)")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
