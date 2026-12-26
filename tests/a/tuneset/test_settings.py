# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Small test: are the tuneset settings in effect in a Firefox copy?

usage: test_settings.py FIREFOX_EXE      exit 0 = all in effect, 1 = not

New empty profile, no setting overrides. Reads every pref("name", value) line of
kept-prefs.js and checks that the value on the default branch is the kept one and that
no user value overrides it (so it comes from the shipped firefox.js). A local page is
loaded first so that a page process has started with the values.
"""
import sys, json, re, time
from pathlib import Path
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import s2, localsrv

KEPT = Path(__import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), "kept-prefs.js")).read_text(encoding="utf-8")
EXPECT = {m[0]: json.loads(m[1]) for m in re.findall(r'^pref\("([^"]+)",\s*([^)]+)\);', KEPT, re.M)}

READ = r"""
const names = arguments[0];
const d = Services.prefs.getDefaultBranch("");
const out = {};
for (const n of names) {
  const t = d.getPrefType(n);
  out[n] = [t == 128 ? d.getBoolPref(n) : t == 64 ? d.getIntPref(n) : t == 32 ? d.getCharPref(n) : null,
            Services.prefs.prefHasUserValue(n)];
}
return out;
"""


def main(exe):
    if not EXPECT:
        print("kept-prefs.js holds no settings: nothing to test")
        return 1
    srv = localsrv.start()
    ff = s2.launch({"network.dns.localDomains": "site01.test"}, from_template=False, binary=exe)
    fails = []
    try:
        ff.wait_for_idle_startup(90)
        ff.navigate(f"http://site01.test:{localsrv.PORT}/news?n=1")
        time.sleep(1)
        got = ff.chrome(READ.replace("arguments[0]", json.dumps(list(EXPECT))))
        for k, v in EXPECT.items():
            val, user = got.get(k, [None, None])
            if val != v:
                fails.append(f"default {k} = {val!r}, expected {v!r}")
            if user:
                fails.append(f"{k} has a user value; the test must see the shipped default")
        print("defaults:", json.dumps(got))
    finally:
        s2.finish(ff)
        srv.shutdown()
    for f in fails:
        print("FAIL:", f)
    print("PASS" if not fails else f"{len(fails)} failure(s)")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
