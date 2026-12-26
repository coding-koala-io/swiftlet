# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Local test server on 127.0.0.1:FFP_PORT_SERVER (HTTP/1.1, threads). Hosts siteNN.test map here.

/slow?n=K    page that arrives in 14 pieces, 70 ms apart (like a slow server or network)
/news?n=K    news-like page that stays busy while idle: 250 ms timer with DOM work,
             animation-frame loop, CSS animation, a poll request every 2 s, 12 pictures
/link?n=K    page with 10 links (for the back and new-tab tests)
/img?i       a 256x256 picture (SVG, varied)
/ping        tiny reply
"""
import os, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

PORT = int(os.environ["FFP_PORT_SERVER"])  # config.json "ports" (set by tests/runner.py)
PARA = "<p>" + "Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor. " * 10 + "</p>\n"
HEAD = ("<!doctype html><html><head><meta charset=utf-8><title>{t}</title>"
        "<style>body{{font:16px/1.45 Georgia,serif;margin:0 auto;max-width:900px}}"
        "nav a{{margin:0 6px}} .card{{display:inline-block;width:260px;margin:6px;vertical-align:top}}"
        ".spin{{width:40px;height:40px;background:#c33;animation:s 1s linear infinite}}"
        "@keyframes s{{to{{transform:rotate(360deg)}}}}</style></head><body>")


def svg(i):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256">'
            f'<rect width="256" height="256" fill="hsl({i * 37 % 360},60%,50%)"/>'
            f'<circle cx="128" cy="128" r="{40 + i % 80}" fill="#fff8"/></svg>').encode()


NEWS_JS = """<script>
let n = 0;
setInterval(() => { const d = document.getElementById('tick'); d.textContent = 'updated ' + (++n);
  const s = document.createElement('span'); s.textContent = n; d.appendChild(s); if (d.childNodes.length > 50) d.innerHTML = ''; }, 250);
(function f() { document.getElementById('bar').style.width = (performance.now() / 20 % 100) + '%'; requestAnimationFrame(f); })();
setInterval(() => fetch('/ping?' + Date.now()).catch(() => {}), 2000);
</script>"""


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
        n = q.get("n", ["0"])[0]
        if u.path == "/slow":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            parts = [HEAD.format(t=f"slow {n}") + f"<h1>Slow page {n}</h1>"]
            parts += [f"<h2>Part {i}</h2>" + PARA * 6 for i in range(13)]
            parts[-1] += "</body></html>"
            for i, p in enumerate(parts):
                b = p.encode()
                self.wfile.write(f"{len(b):x}\r\n".encode() + b + b"\r\n")
                self.wfile.flush()
                if i < len(parts) - 1:
                    time.sleep(0.07)
            self.wfile.write(b"0\r\n\r\n")
        elif u.path == "/news":
            cards = "".join(f"<div class=card><img src='/img?{int(n) * 20 + i}' width=256 height=160>"
                            f"<h3>Story {i}</h3>{PARA}</div>" for i in range(12))
            body = (HEAD.format(t=f"news {n}") + "<nav>" + "".join(f"<a href='#'>Section {i}</a>" for i in range(12))
                    + f"</nav><div id=bar style='height:4px;background:#36c'></div><div class=spin></div>"
                    f"<div id=tick></div><h1>News {n}</h1>{cards}{PARA * 20}{NEWS_JS}</body></html>")
            self.send(body, "text/html; charset=utf-8")
        elif u.path == "/link":
            links = "".join(f"<li><a href='http://site{(int(n) + i) % 30 + 1:02d}.test:{PORT}/news?n={i}'>link {i}</a>"
                            for i in range(10))
            self.send(HEAD.format(t=f"links {n}") + f"<h1>Links {n}</h1><ul>{links}</ul>{PARA * 10}</body></html>",
                      "text/html; charset=utf-8")
        elif u.path == "/img":
            self.send(svg(int(u.query or 0)), "image/svg+xml", "max-age=600")
        elif u.path == "/ping":
            self.send("ok", "text/plain")
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()


def start():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
