# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Small test for the kept change: typing a never-visited address in the address bar
pre-warms the connection before Enter.

usage: test_preconnect.py FIREFOX_EXE        exit 0 = a connection arrived before Enter, 1 = none

A local listener on 127.0.0.1:FFP_PORT_SERVER counts accepted TCP connections (it never answers).
Firefox gets a new empty profile; the address 'http://127.0.0.1:FFP_PORT_SERVER/never-visited' is put
in the address bar with gURLBar.search (as typing does), and nothing is loaded. After 1.5 s
the listener must have seen at least one connection.
"""
import os, socket, sys, threading, time
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import s2

PORT = int(os.environ["FFP_PORT_SERVER"])  # config.json "ports" (set by tests/runner.py)


def main(exe):
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", PORT))
    srv.listen(16)
    srv.settimeout(0.2)
    seen, stop, held = [], threading.Event(), []

    def accept():
        while not stop.is_set():
            try:
                c, _ = srv.accept()
                seen.append(time.monotonic())
                held.append(c)
            except OSError:
                pass
    threading.Thread(target=accept, daemon=True).start()
    ff = s2.launch({}, from_template=False, binary=exe)
    try:
        ff.wait_for_idle_startup(90)
        time.sleep(1)
        before = len(seen)
        ff.chrome('const w = Services.wm.getMostRecentWindow("navigator:browser");'
                  'w.gURLBar.focus(); w.gURLBar.search("http://127.0.0.1:%d/never-visited"); return 1;' % PORT)
        time.sleep(1.5)
        got = len(seen) - before
        ff.chrome('const w = Services.wm.getMostRecentWindow("navigator:browser"); w.gURLBar.handleRevert(); return 1;')
    finally:
        s2.finish(ff)
        stop.set()
        for c in held:
            c.close()
        srv.close()
    print("connections before Enter:", got)
    print("PASS" if got >= 1 else "FAIL: no connection was pre-warmed while typing")
    return 0 if got >= 1 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
