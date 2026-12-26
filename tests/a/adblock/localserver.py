# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Small local test server on 127.0.0.1:FFP_PORT_SERVER (HTTP/1.1, keep-alive, threads).

/page?n=K      a light page (text, a stylesheet, a script, two images) for site K
/tracker.js    a script that marks the page (used by the settings test)
/s.css /a.js /img.svg   sub-resources
"""
import os
import threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

PORT = int(os.environ["FFP_PORT_SERVER"])  # config.json "ports" (set by tests/runner.py)
PARA = ("<p>" + "Lorem ipsum dolor sit amet, consectetur adipiscing elit. " * 12 + "</p>\n") * 30
SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="400" height="200">'
       '<rect width="400" height="200" fill="#48c"/></svg>')


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send(self, body, ctype, cache="no-store"):
        b = body.encode() if isinstance(body, str) else body
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/page":
            n = q.get("n", ["0"])[0]
            extra = q.get("extra", [""])[0]
            body = (f"<!doctype html><html><head><meta charset=utf-8><title>site {n}</title>"
                    f"<link rel=stylesheet href='/s.css'><script src='/a.js'></script>{extra}</head>"
                    f"<body><h1>Site {n}</h1><img src='/img.svg?1'><img src='/img.svg?2'>{PARA}</body></html>")
            self.send(body, "text/html; charset=utf-8")
        elif u.path == "/tracker.js":
            self.send("document.documentElement.dataset.tracker = 'loaded';", "text/javascript")
        elif u.path.startswith("/banner_ads/"):
            self.send("document.documentElement.dataset.ad = 'loaded';", "text/javascript")
        elif u.path == "/s.css":
            self.send("body{font:16px/1.4 sans-serif;margin:2em}h1{color:#246}", "text/css", "max-age=600")
        elif u.path == "/a.js":
            self.send("window.__a = [...Array(2000).keys()].reduce((x, y) => x + y, 0);",
                      "text/javascript", "max-age=600")
        elif u.path == "/img.svg":
            self.send(SVG, "image/svg+xml", "max-age=600")
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()


def start():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
