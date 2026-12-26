# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""10 starts in a row, each with a new empty profile: the browser starts, finishes its
start-up jobs, shows a local page and quits cleanly. No internet (local counting proxy).

  python -B starts.py FIREFOX_DIR [N]        exit 0 = every start passed
"""
import pathlib, sys, time

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "b"))
import budgets as B  # noqa: E402  (same launcher, prefs and proxy as the budget runs)

exe = pathlib.Path(sys.argv[1]) / ("firefox.exe" if __import__("os").name == "nt" else "firefox")
n = int(sys.argv[2]) if len(sys.argv) > 2 else 10
B.WORK.mkdir(parents=True, exist_ok=True)
proxy = B.Proxy(B.PROXY_PORT)
ok = 0
for i in range(n):
    t0 = time.time()
    try:
        ff = B.launch(exe)
        try:
            ff.wait_for_idle_startup()
            t = ff.loaded_page("http://site01.test/site")
            good = t["url"] == "http://site01.test/site"
        finally:
            B.finish(ff)
        print(f"{'PASS' if good else 'FAIL'} start {i + 1}: {time.time() - t0:.1f} s")
        ok += good
    except Exception as e:
        print(f"FAIL start {i + 1}: {e!r}"[:300])
print("TOTAL", "pass" if ok == n else "fail", ok, "of", n)
sys.exit(0 if ok == n else 1)
