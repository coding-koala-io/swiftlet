# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Small test for sitefix: a page that loads a script which both Firefox's ad list (built-in
filter engine) and a SmartBlock shim watch must still finish loading.

usage: test_sitefix.py FIREFOX_FOLDER      exit 0 = pass, 1 = fail
(through the slot program, tools/slot.py; headless; local server on 127.0.0.1:FFP_PORT_SERVER)

  1. the shipped ad list has an exception for every request address the webcompat shims watch
     (browser/extensions/webcompat/data/shims.js in the same copy), and no cnn.com switch-off;
  2. end to end: http://127.0.0.1:FFP_PORT_SERVER/page loads
     http://static.adsafeprotected.com/publisher/1/t.min.js (sent to the local server through
     an http proxy setting). The ad list blocks it (||adsafeprotected.com^) and a shim
     watches it (*://*.adsafeprotected.com/*.js*). Before the fix the request never ends and
     the page's load event never fires; after it, the load event fires within 10 s;
  3. the ad script still does not run (Firefox's tracking protection blocks it);
  4. a plain ad script that no shim watches (http://adtest.test/banner_ads/x.js) is still
     blocked by the filter engine.
"""
import json, os, subprocess, sys, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse
sys.dont_write_bytecode = True
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import s2
sys.path.insert(0, __import__("os").environ["FFP_PROJECT"] + "/upstream/source/python/mozbuild")  # Mozilla's jar code
from mozpack.mozjar import JarReader  # noqa: E402

PORT = int(os.environ["FFP_PORT_SERVER"])  # config.json "ports" (set by tests/runner.py)
PAGE = ("<!doctype html><meta charset=utf-8><title>t</title><p>text</p>"
        "<script async src='http://static.adsafeprotected.com/publisher/1/t.min.js'></script>"
        "<script async src='http://adtest.test/banner_ads/x.js'></script>"
        "<script>window.__own = 1;</script>")


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        self.path = urlparse(self.path).path  # requests through the proxy carry the full address
        if self.path.startswith("/page"):
            b, t = PAGE.encode(), "text/html; charset=utf-8"
        elif self.path.startswith("/publisher/"):
            b, t = b"document.documentElement.dataset.ias = 'ran';", "text/javascript"
        elif self.path.startswith("/banner_ads/"):
            b, t = b"document.documentElement.dataset.ad = 'ran';", "text/javascript"
        else:
            b, t = b"", "text/plain"
        self.send_response(200)
        self.send_header("Content-Type", t)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)


def static_check(folder, fails):
    gre = JarReader(data=(folder / "omni.ja").read_bytes())
    name = "moz-src/browser/components/protections/adfilter-list.txt"
    if name not in gre.entries:  # a browser without the ad list (official): a plain failure, not a crash
        fails.append("the ad list is not packed (omni.ja " + name + ")")
        lst = ""
    else:
        lst = gre[name].read().decode()
    rules = set(lst.split("\n"))
    shims = JarReader(data=(folder / "browser" / "omni.ja").read_bytes())
    name = [n for n in shims.entries if n.endswith("webcompat.xpi")] or []
    src = None
    for n in shims.entries:
        if n.endswith("webcompat/data/shims.js"):
            src = shims[n].read()
    if src is None:  # built-in add-on packed as its own archive
        import io, zipfile
        for n in name:
            z = zipfile.ZipFile(io.BytesIO(shims[n].read()))
            src = z.read("data/shims.js")
    if src is None:
        fails.append("webcompat shims.js not found in the copy")
        return 0
    tmp = Path(__import__("os").environ["FFP_TESTWORK"], "tmp", "shims-under-test.js")
    tmp.write_bytes(src)
    want = subprocess.run(["node", __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), r"shim_exceptions.js"), str(tmp)],
                          capture_output=True, text=True, check=True).stdout.split()
    missing = [w for w in want if w not in rules]
    if missing:
        fails.append(f"{len(missing)} of {len(want)} shim addresses have no exception, e.g. {missing[:3]}")
    if "@@*$domain=cnn.com" in rules:
        fails.append("the list still switches the ad list off on all of cnn.com")
    return len(want)


def main(folder):
    folder = Path(folder)
    fails = []
    n = static_check(folder, fails)
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    # the two ad addresses go to the local server through a proxy setting, so they keep the
    # default port (the shim patterns and list rules are written for real addresses)
    ff = s2.launch({"network.proxy.type": 1, "network.proxy.http": "127.0.0.1", "network.proxy.http_port": PORT,
                    "network.proxy.no_proxies_on": "127.0.0.1"},
                   binary=folder / ("firefox.exe" if __import__("os").name == "nt" else "firefox"))
    try:
        ff.wait_for_idle_startup(90)
        time.sleep(4)  # the ad list is built off the main thread after start-up
        ff.protocol.call("WebDriver:SetTimeouts", {"pageLoad": 10_000, "script": 15_000})
        t0 = time.monotonic()
        timed_out = False
        try:
            ff.navigate(f"http://127.0.0.1:{PORT}/page")
        except Exception as e:  # noqa: BLE001
            timed_out = "imeout" in str(e)
            if not timed_out:
                raise
        dt = time.monotonic() - t0
        st = ff.script("return {ready: document.readyState, load: (performance.getEntriesByType('navigation')[0] || {}).loadEventEnd || 0,"
                       " ias: document.documentElement.dataset.ias || 'blocked', ad: document.documentElement.dataset.ad || 'blocked', own: window.__own || 0};")
        print("shim addresses:", n, "| navigation", round(dt, 1), "s, timed out:", timed_out, "|", json.dumps(st))
        if timed_out or not st["load"]:
            fails.append("the page's load event did not fire within 10 s")
        if st["ias"] != "blocked":
            fails.append("the shim-watched ad script ran (not blocked)")
        if st["ad"] != "blocked":
            fails.append("the plain ad script ran (filter engine not blocking)")
        if st["own"] != 1:
            fails.append("the page's own script did not run")
    finally:
        s2.finish(ff)
        srv.shutdown()
    for f in fails:
        print("FAIL:", f)
    print("PASS" if not fails else f"{len(fails)} failure(s)")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
