# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Local content for case 3: HTTP/1.1 keep-alive server, HTTP/2 server (harness), and a
heavier news-like page built from Speedometer 3's real Next.js news site (read from the
source tree) plus generated JPEG images, three local web fonts, twelve third-party-style
scripts and three cross-site ad iframes."""
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, (__import__("os").environ["FFP_HARNESS"] + r""))
import contextlib, io, random, threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import ffbench_content as fc

NEWS = Path(__import__("os").environ.get("FFP_FIREFOX_SOURCE", ""), "third_party", "webkit", "PerformanceTests", "Speedometer3", "resources", "newssite", "news-next", "dist")
FONTS = {"serif": Path(r"C:\Windows\Fonts\georgia.ttf"), "serifb": Path(r"C:\Windows\Fonts\georgiab.ttf"),
         "sans": Path(r"C:\Windows\Fonts\verdana.ttf")}
N_IMG = 36
N_3P = 12


def jpeg(i, w=480, h=300):
    from PIL import Image, ImageDraw, ImageFilter
    rnd = random.Random(i)
    img = Image.new("RGB", (w, h), (rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)))
    d = ImageDraw.Draw(img)
    for _ in range(60):
        x, y = rnd.randrange(w), rnd.randrange(h)
        d.ellipse((x, y, x + rnd.randrange(20, 160), y + rnd.randrange(20, 120)),
                  fill=(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)))
    noise = Image.effect_noise((w, h), 40).convert("RGB")
    img = Image.blend(img.filter(ImageFilter.GaussianBlur(2)), noise, 0.25)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=82)
    return out.getvalue()


def third_party_script(i):
    """~60-140 KB of code; about a fifth of it runs (like analytics/ads/consent bundles)."""
    rnd = random.Random(1000 + i)
    parts = [f"(function(){{'use strict';var M{i}={{}};"]
    nfun = 300 + rnd.randrange(400)
    for f in range(nfun):
        body = ";".join(f"var v{k}=(a*{rnd.randrange(1, 99)}+b*{k})^{rnd.randrange(1000)}" for k in range(6))
        parts.append(f"M{i}.f{f}=function(a,b){{{body};if(a>b){{return v1+v3}}"
                     f"else{{return [v0,v2,v4,v5].map(function(x){{return x*2}}).join('-')}}}};")
    run = ";".join(f"r+=String(M{i}.f{rnd.randrange(nfun)}(j,{k}))" for k in range(nfun // 5))
    parts.append(f"var r='';for(var j=0;j<20;j++){{{run}}}")
    parts.append(f"var el=document.createElement('div');el.id='tp{i}';el.style.display='none';"
                 f"el.textContent=r.length;document.documentElement.appendChild(el);"
                 f"document.querySelectorAll('div,span,a,img').forEach(function(n){{n.dataset&&n.dataset.tp{i}}});"
                 f"window.addEventListener('scroll',function(){{}},{{passive:true}});}})();")
    return "".join(parts).encode()


def ad_page(i):
    imgs = "".join(f"<img src='/news-img/{(i * 5 + k) % N_IMG}.jpg' width=150 height=94>" for k in range(2))
    return (f"<!doctype html><meta charset=utf-8><body style='margin:0;font:12px sans-serif'>"
            f"<div>Advertisement {i}</div>{imgs}<script src='/tp/{i % N_3P}.js'></script></body>").encode()


def news_index(ad_origin):
    html = (NEWS / "index.html").read_text(encoding="utf-8")
    html = html.replace("./_next/", "/news/_next/")
    fonts = "".join(
        f"@font-face{{font-family:'Local{n}';src:url('/fonts/{n}.ttf') format('truetype');font-display:swap}}"
        for n in FONTS)
    style = (f"<style>{fonts} body{{font-family:'Localserif',serif}} h1,h2,h3{{font-family:'Localserifb',serif}}"
             f" nav,button,.meta{{font-family:'Localsans',sans-serif}}"
             f" .gallery img{{width:240px;height:150px;object-fit:cover;margin:4px}}"
             f" .ads iframe{{width:320px;height:250px;border:0;margin:4px}}</style>")
    head_scripts = "".join(f"<script src='/tp/{k}.js'></script>" for k in range(2))          # blocking
    async_scripts = "".join(f"<script async src='/tp/{k}.js'></script>" for k in range(2, 8))
    defer_scripts = "".join(f"<script defer src='/tp/{k}.js'></script>" for k in range(8, N_3P))
    gallery = "<div class='gallery'>" + "".join(
        f"<img src='/news-img/{k}.jpg' alt='Photo {k}'{' loading=lazy' if k >= 24 else ''}>" for k in range(N_IMG)) + "</div>"
    ads = "<div class='ads'>" + "".join(
        f"<iframe src='{ad_origin(k)}/ad/{k}'></iframe>" for k in range(3)) + "</div>"
    html = html.replace("</head>", style + head_scripts + async_scripts + defer_scripts + "</head>", 1)
    html = html.replace("<div id=\"settings-container\">", gallery + ads + "<div id=\"settings-container\">", 1)
    return html.encode("utf-8")


def fixtures(ad_origin):
    fx = fc.all_fixtures()
    for f in NEWS.rglob("*"):
        if f.is_file() and f.name != "index.html":
            rel = f.relative_to(NEWS).as_posix()
            ctype = {".js": "text/javascript", ".css": "text/css", ".jpg": "image/jpeg",
                     ".ico": "image/x-icon", ".html": "text/html; charset=utf-8"}.get(f.suffix, "application/octet-stream")
            fx["/news/" + rel] = (ctype, f.read_bytes())
    fx["/news/"] = ("text/html; charset=utf-8", news_index(ad_origin))
    for k in range(N_IMG):
        fx[f"/news-img/{k}.jpg"] = ("image/jpeg", jpeg(k))
    for k in range(N_3P):
        fx[f"/tp/{k}.js"] = ("text/javascript", third_party_script(k))
    for k in range(3):
        fx[f"/ad/{k}"] = ("text/html; charset=utf-8", ad_page(k))
    for n, p in FONTS.items():
        fx[f"/fonts/{n}.ttf"] = ("font/ttf", p.read_bytes())
    return fx


class Handler11(fc.Handler):
    protocol_version = "HTTP/1.1"

    def respond(self, content_type, data):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


@contextlib.contextmanager
def serve11(fx):
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler11) as server:
        server.daemon_threads = True
        server.speedometer_dir = None
        server.fixtures = fx
        t = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
        t.start()
        try:
            yield server.server_address[1]
        finally:
            server.shutdown()


def sizes(fx):
    tot = {}
    for k, (ct, b) in fx.items():
        for pre in ("/news/", "/news-img/", "/tp/", "/fonts/", "/ad/"):
            if k.startswith(pre):
                tot[pre] = tot.get(pre, 0) + len(b)
    return tot
