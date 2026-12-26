# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Local HTTP server and deterministic page-load fixtures."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import mimetypes
import struct
import threading
from urllib.parse import unquote, urlsplit
import zlib


PAGES = ("long_text", "large_dom", "css_layout", "many_images", "heavy_script")


def html(title, body, style=""):
    return (
        f"<!doctype html><html lang='en'><meta charset='utf-8'><title>{title}</title>"
        f"<style>body {{font: 16px sans-serif; margin: 20px}} {style}</style>"
        f"<main><h1>{title}</h1>{body}</main></html>"
    ).encode("utf-8")


def fixed_pages():
    paragraph = (
        "Firefox loads this fixed paragraph from a local server. The text includes "
        "different word lengths and punctuation for line breaking, selection, and shaping. "
        "A second sentence gives every paragraph enough text to wrap at ordinary window sizes."
    )
    items = "".join(f"<p>{index}. {paragraph}</p>" for index in range(1600))
    dom = "".join(
        f"<article><h2>Item {index}</h2><p>Text <span>{index % 37}</span></p></article>"
        for index in range(5000)
    )
    cards = "".join(
        f"<article><h2>Card {index}</h2><section><figure>{index % 9}</figure>"
        "<p>Grid inside a flex panel with wrapped content.</p></section></article>"
        for index in range(900)
    )
    css = """
        .grid {display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
            gap: 9px; align-items: stretch}
        article {display: flex; flex-direction: column; border: 1px solid; padding: 7px;
            container-type: inline-size}
        article section {flex: 1; display: grid; grid-template-columns: minmax(0, 1fr) 2fr;
            gap: 5px; align-items: center}
        article figure {margin: 0; padding: 12px; background: linear-gradient(45deg,#acf,#dfe)}
        @container (max-width: 230px) {article section {grid-template-columns: 1fr}}
    """
    images = "".join(
        f"<img src='/img/{index}.png' width='96' height='96' alt='Pattern {index}'>"
        for index in range(96)
    )
    script = """
        <p id="result"></p>
        <script>
        let seed = 1031;
        let checksum = 0;
        for (let round = 0; round < 12; round++) {
            const values = Array.from({length: 24000}, () => {
                seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
                return {key: seed, text: seed.toString(36)};
            });
            values.sort((a, b) => a.key - b.key);
            for (const value of values) checksum = (checksum + value.text.charCodeAt(0)) >>> 0;
        }
        document.getElementById("result").textContent = checksum;
        </script>
    """
    return {
        "/startup": ("text/html; charset=utf-8", html("Startup", "<p>Local test page.</p>")),
        "/memory": ("text/html; charset=utf-8",
                    html("Memory tab", "<p>Local page on a distinct test site.</p>")),
        "/pages/long_text": ("text/html; charset=utf-8", html("Long text", items)),
        "/pages/large_dom": ("text/html; charset=utf-8", html("Large DOM", dom)),
        "/pages/css_layout": ("text/html; charset=utf-8",
                               html("CSS layout", f"<div class='grid'>{cards}</div>", css)),
        "/pages/many_images": ("text/html; charset=utf-8", html("Many images", images)),
        "/pages/heavy_script": ("text/html; charset=utf-8", html("Heavy script", script)),
    }


def png_chunk(kind, payload):
    return (struct.pack(">I", len(payload)) + kind + payload
            + struct.pack(">I", zlib.crc32(kind + payload)))


def png(index):
    size = 96
    pixels = bytearray()
    for y in range(size):
        pixels.append(0)
        for x in range(size):
            pixels.extend(((x * 9 + y + index * 13) % 256, (y * 7 + x * index) % 256,
                           (x * y + index * 17) % 256))
    return (b"\x89PNG\r\n\x1a\n"
            + png_chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + png_chunk(b"IDAT", zlib.compress(pixels))
            + png_chunk(b"IEND", b""))


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, *args):
        pass

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        if path in self.server.fixtures:
            self.respond(*self.server.fixtures[path])
            return
        root = self.server.speedometer_dir
        if root is not None and path.startswith("/speedometer/"):
            candidate = (root / path.removeprefix("/speedometer/")).resolve()
            if candidate.is_relative_to(root) and candidate.is_dir():
                # Speedometer's Perf-Dashboard suite loads a folder URL
                # (perf.webkit.org/public/v3/#...); serve its index.html as any web server does.
                if not path.endswith("/"):
                    self.send_response(301)
                    raw = urlsplit(self.path)
                    self.send_header("Location", raw.path + "/" + (f"?{raw.query}" if raw.query else ""))
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                candidate = candidate / "index.html"
            if candidate.is_relative_to(root) and candidate.is_file():
                types = {".mjs": "text/javascript", ".js": "text/javascript",
                         ".wasm": "application/wasm"}
                content_type = types.get(candidate.suffix) or mimetypes.guess_type(candidate.name)[0]
                self.respond(content_type or "application/octet-stream", candidate.read_bytes())
                return
        self.send_error(404)

    def respond(self, content_type, data):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def site_page():
    """A modest article page for the new-site and tab-switch tests (added in 1.4.0)."""
    paragraph = ("This page stands for an ordinary article on a site the browser has not "
                 "opened before in this session. It has text, a few images and a small script.")
    body = "".join(f"<p>{index}. {paragraph}</p>" for index in range(150))
    images = "".join(f"<img src='/img/{index}.png' width='96' height='96' alt='Figure {index}'>"
                     for index in range(8))
    script = ("<script>let total = 0; for (let i = 0; i < 200000; i++) total = (total + i * 7) % 1000003;"
              "document.title += ' ' + total;</script>")
    return html("Site page", images + body + script)


def all_fixtures():
    fixtures = fixed_pages()
    fixtures["/site"] = ("text/html; charset=utf-8", site_page())
    fixtures.update({f"/img/{index}.png": ("image/png", png(index)) for index in range(96)})
    return fixtures


@contextmanager
def serve(speedometer_dir=None):
    fixtures = all_fixtures()
    # FFP_CONTENT_PORT: the project's own port for this server (tests/runner.py sets it).
    import os
    with ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("FFP_CONTENT_PORT", "0"))), Handler) as server:
        server.speedometer_dir = speedometer_dir
        server.fixtures = fixtures
        server.timeout = 0.2
        stop = threading.Event()

        def serve_requests():
            while not stop.is_set():
                server.handle_request()

        worker = threading.Thread(target=serve_requests, daemon=True)
        worker.start()
        try:
            yield server.server_address[1]
        finally:
            stop.set()
            worker.join(timeout=2)
            if worker.is_alive():
                raise RuntimeError("The local HTTP server did not stop")
