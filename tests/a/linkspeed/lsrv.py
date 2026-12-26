# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Local listener for linkspeed proofs: counts accepted TCP connections and logs requests.

Pages:
  /spec.html   page with a speculation-rules block (document rules, moderate) and links /t1 /t2
  /plain.html  page with links, no rules
  anything else: small HTML page, Cache-Control: no-store (so only a prefetch record can be reused)
"""
import http.server, os, socketserver, threading, time

PORT = int(os.environ["FFP_PORT_SERVER"])  # config.json "ports" (set by tests/runner.py)

SPEC = b"""<!doctype html><title>spec</title>
<script type="speculationrules">{"prefetch":[{"source":"document","eagerness":"moderate"}]}</script>
<style>a{display:block;font-size:40px;margin:30px;padding:20px;background:#eee}</style>
<a id="t1" href="/t1">target one</a><a id="t2" href="/t2">target two</a><div id="far" style="height:400px">far</div>"""
PLAIN = b"""<!doctype html><title>plain</title>
<style>a{display:block;font-size:40px;margin:30px;padding:20px;background:#eee}</style>
<a id="t1" href="/p1">target one</a><a id="t2" href="/p2">target two</a><a id="out" href="/logout">sign out</a>
<a id="dl" href="/file.zip" download>file</a><a id="q" href="/p3?action=delete&id=4">delete</a>
<a id="t4" href="/p4?page=2">query link</a><a id="t5" href="/p5">five</a><a id="t6" href="/p6">six</a><a id="t7" href="/p7">seven</a>
<div id="far" style="height:400px">far</div>"""


class State:
    def __init__(self):
        self.conns = []
        self.reqs = []
        self.lock = threading.Lock()


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        st = self.server.st
        with st.lock:
            st.reqs.append({"t": time.monotonic(), "path": self.path, "purpose": self.headers.get("Sec-Purpose", ""),
                            "conn": id(self.connection)})
        if self.path == "/spec.html":
            body, cc = SPEC, "no-store"
        elif self.path == "/plain.html":
            body, cc = PLAIN, "no-store"
        else:
            body = b"<!doctype html><title>t</title><p>target page " + self.path.encode() + b"</p>"
            cc = "no-store"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", cc)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def get_request(self):
        s, a = super().get_request()
        with self.st.lock:
            self.st.conns.append(time.monotonic())
        return s, a


def start(port=PORT):
    srv = Server(("127.0.0.1", port), Handler)
    srv.st = State()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
