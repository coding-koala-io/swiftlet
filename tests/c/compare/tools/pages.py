# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Local test content for the profile-memory measurements.

/light       the harness's own memory-test page (byte-identical to ffbench_content "/memory")
/news        a heavier page shaped like a news front page: 40 scripts (~2.4 MB of JS that
             builds a component tree and keeps data alive), one large style sheet, 5 web
             fonts, 30 large photos + 40 thumbnails (JPEG), ~4,000 elements, a 1-second
             analytics timer, and two cross-site ad frames (ads1.test, ads2.test).
/site, /pages/large_dom, /img/*.png   harness fixtures (new-site and tab-switch tests)
All content is generated here or read from C:\\Windows\\Fonts; nothing is downloaded.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import random
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from ffbench_content import all_fixtures  # noqa: E402

from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

FONT_FILES = ["georgia.ttf", "georgiab.ttf", "segoeui.ttf", "segoeuib.ttf", "verdana.ttf"]
N_SCRIPTS = 40
N_PHOTOS = 30
N_THUMBS = 40


def photo(index, w, h):
    rnd = random.Random(index)
    img = Image.new("RGB", (w, h), (rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)))
    d = ImageDraw.Draw(img)
    for _ in range(60):
        x0, y0 = rnd.randrange(w), rnd.randrange(h)
        d.ellipse((x0, y0, x0 + rnd.randrange(20, w // 2), y0 + rnd.randrange(20, h // 2)),
                  fill=(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)))
    noise = Image.effect_noise((w, h), 40).convert("RGB")
    img = Image.blend(img.filter(ImageFilter.GaussianBlur(3)), noise, 0.25)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=80)
    return out.getvalue()


def script(index):
    rnd = random.Random(1000 + index)
    parts = [f"(function(){{ 'use strict'; const M{index} = {{}};"]
    for f in range(260):
        a, b = rnd.randrange(1000), rnd.randrange(1000)
        parts.append(
            f"M{index}.f{f} = function(x, y) {{ let s = {a}; for (let i = 0; i < (x|0) % 7; i++) "
            f"{{ s = (s * {b} + i + (y|0)) % 1000003; }} return {{ id: 'c{index}_{f}', v: s, "
            f"tag: 'component-{index}-{f}', props: [x, y, s, '{rnd.randrange(1 << 30):x}'] }}; }};")
    parts.append(f"""
  const data = [];
  for (let i = 0; i < 3000; i++) data.push({{ id: i, title: 'Headline ' + i + ' of module {index}',
      tags: ['news', 'world', 'm{index}', String(i % 17)], score: (i * 2654435761) % 1000,
      render: M{index}['f' + (i % 260)] }});
  const nodes = [];
  for (let i = 0; i < 260; i++) nodes.push(M{index}['f' + i](i, {index}));
  window.__newsStore = window.__newsStore || [];
  window.__newsStore.push({{ module: {index}, data, nodes, cache: new Map(data.slice(0, 500).map(d => [d.id, d])) }});
  window.__newsModules = (window.__newsModules || 0) + 1;
}})();
""")
    return "\n".join(parts).encode()


def stylesheet():
    rnd = random.Random(7)
    rules = []
    for i in range(3000):
        rules.append(f".c{i} {{ margin: {i % 9}px {i % 5}px; padding: {i % 7}px; color: #{rnd.randrange(1 << 24):06x}; "
                     f"border-left: {i % 3}px solid #{rnd.randrange(1 << 24):06x}; }}")
        rules.append(f"article.s{i % 50} > .c{i}:hover, .grid .c{i}:nth-child({i % 11 + 1}) {{ background: #{rnd.randrange(1 << 24):06x}; }}")
    faces = "".join(
        f"@font-face {{ font-family: 'NewsFont{i}'; src: url('/news/font/{i}.ttf'); }}\n"
        for i in range(len(FONT_FILES)))
    base = """
body { font-family: 'NewsFont2', sans-serif; margin: 0; }
h1, h2, h3 { font-family: 'NewsFont0', serif; } h3 { font-family: 'NewsFont1', serif; }
nav, .meta { font-family: 'NewsFont3', sans-serif; } aside { font-family: 'NewsFont4', sans-serif; }
.grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
.hero img { width: 100%; height: auto; } .thumb { width: 160px; height: 90px; }
.ad { width: 300px; height: 250px; border: 0; }
"""
    return (faces + base + "\n".join(rules)).encode()


def news_page(port):
    rnd = random.Random(3)
    out = ["<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>News front page</title>",
           "<link rel='stylesheet' href='/news/style.css'>"]
    for i in range(N_SCRIPTS // 2):
        out.append(f"<script src='/news/js/{i}.js'></script>")
    out.append("</head><body><nav>" + "".join(f"<a href='#s{i}'>Section {i}</a> " for i in range(30)) + "</nav>")
    out.append("<div class='hero'>" + "".join(
        f"<figure><img src='/news/photo/{i}.jpg' width='1200' height='675' alt='Photo {i}'>"
        f"<figcaption class='meta'>Caption {i}</figcaption></figure>" for i in range(N_PHOTOS)) + "</div>")
    out.append(f"<iframe class='ad' src='http://ads1.test:{port}/ad'></iframe>")
    out.append("<div class='grid'>")
    for i in range(400):
        out.append(f"<article class='s{i % 50} c{i}'><h3>Story {i}: {' '.join('word' + str(rnd.randrange(999)) for _ in range(6))}</h3>"
                   f"<img class='thumb' src='/news/thumb/{i % N_THUMBS}.jpg' width='160' height='90' alt=''>"
                   f"<p class='c{(i * 7) % 3000}'>{' '.join('text' + str(rnd.randrange(9999)) for _ in range(40))}</p>"
                   f"<span class='meta'>By Reporter {i % 37}</span></article>")
    out.append("</div>")
    out.append(f"<aside><iframe class='ad' src='http://ads2.test:{port}/ad'></iframe>"
               + "".join(f"<p>Sidebar {i}</p>" for i in range(100)) + "</aside>")
    for i in range(N_SCRIPTS // 2, N_SCRIPTS):
        out.append(f"<script src='/news/js/{i}.js'></script>")
    out.append("""<script>
  window.__analytics = []; setInterval(() => { window.__analytics.push({t: Date.now(), y: scrollY});
    if (window.__analytics.length > 600) window.__analytics.shift(); }, 1000);
</script></body></html>""")
    return "".join(out).encode()


def ad_page():
    return (b"<!DOCTYPE html><html><head><meta charset='utf-8'><script src='/ad/ad.js'></script></head>"
            b"<body style='margin:0'><img src='/news/photo/0.jpg' width='300' height='250' alt='ad'></body></html>")


def build(port):
    fixtures = {path: value for path, value in all_fixtures().items()}
    fixtures["/light"] = fixtures["/memory"]
    fixtures["/news"] = ("text/html; charset=utf-8", news_page(port))
    fixtures["/news/style.css"] = ("text/css", stylesheet())
    for i in range(N_SCRIPTS):
        fixtures[f"/news/js/{i}.js"] = ("text/javascript", script(i))
    for i in range(N_PHOTOS):
        fixtures[f"/news/photo/{i}.jpg"] = ("image/jpeg", photo(i, 1200, 675))
    for i in range(N_THUMBS):
        fixtures[f"/news/thumb/{i}.jpg"] = ("image/jpeg", photo(500 + i, 160, 90))
    for i, name in enumerate(FONT_FILES):
        fixtures[f"/news/font/{i}.ttf"] = ("font/ttf", (Path(r"C:\Windows\Fonts") / name).read_bytes())
    fixtures["/ad"] = ("text/html; charset=utf-8", ad_page())
    fixtures["/ad/ad.js"] = ("text/javascript", script(99) + script(98) + script(97))
    return fixtures


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        path = urlsplit(self.path).path
        item = self.server.fixtures.get(path)
        if item is None:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        content_type, data = item
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "max-age=3600")
        self.end_headers()
        self.wfile.write(data)


class Server:
    def __init__(self):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.httpd.fixtures = build(self.port)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


if __name__ == "__main__":
    s = Server()
    f = s.httpd.fixtures
    total = {k: len(v[1]) for k, v in f.items()}
    print("port", s.port, "news html", total["/news"], "js total",
          sum(v for k, v in total.items() if k.startswith("/news/js")),
          "photos", sum(v for k, v in total.items() if "/photo/" in k),
          "fonts", sum(v for k, v in total.items() if "/font/" in k))
    s.close()
