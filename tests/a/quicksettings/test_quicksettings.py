# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Quick settings and its first switch, Mark AI content (change "quicksettings"), in a new
temporary profile, headless, with a local site of made-up files.

  python -B test_quicksettings.py FIREFOX_EXE

- off at start: no actor, no module of it loaded; the button stands right after Profiles;
- the panel's switch marks the page that is open already, asks the site for nothing more, and
  counts the marks; switching off removes them;
- a file's own label: Content Credentials in JPEG (also over several segments), PNG and MP4, XMP
  in JPEG and WebP, generator settings in PNG; a camera's label, a file that only mentions the
  words and a plain file get no mark;
- what the site says: ai-disclosure, schema.org digitalSourceType, a link to an AI picture site;
- the label a site writes next to a post (Instagram's page rebuilt, under its name): the post's
  pictures are marked; not for a comment about AI, a face, another post, a post without a
  picture, a grid, or the same words on another site;
- pages: a strict style policy (CSP), a frame, a box that scrolls, a dialog over the picture, a
  picture swapped for another, one added later, back and forward; the page sees no change.
"""
import base64
import io
import json
import pathlib
import struct
import sys
import tempfile
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "lib" / "harness"))
import ffbench_browser as fb  # noqa: E402

JPEG = base64.b64decode("/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAA0JCgsKCA0LCgsODg0PEyAVExISEyccHhcgLikxMC4pLSwzOko+MzZGNywtQFdBRkxOUlNSMj5aYVpQYEpRUk//2wBDAQ4ODhMREyYVFSZPNS01T09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT0//wAARCAAYACADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDiv7L/ANmj+y/9mu1/sz/Zo/sz/ZoA4r+y/wDZo/sv/Zrtf7M/2aP7M/2aAO0/sz/Zo/sz/ZoooAP7M/2aP7M/2aKKAP/Z")
WEBP = base64.b64decode("UklGRkYAAABXRUJQVlA4IDoAAADQAwCdASogABgAPrVCrVanI6SklADgFolpAAvgHr+iNvvyKXl/3AAA/vanMC6yjlrTl694+y7NgAAA")
SOURCE = b"http://cv.iptc.org/newscodes/digitalsourcetype/"
AI, EDITED, CAMERA = b"trainedAlgorithmicMedia", b"compositeWithTrainedAlgorithmicMedia", b"digitalCapture"
BOX = bytes.fromhex("d8fec3d61b0e483c92975828877ec481")


def box(kind, body):
    return struct.pack(">I", len(body) + 8) + kind + body


def credentials(kind, fill=0):
    """The shape of a Content Credentials store: boxes with a c2pa label and a source type."""
    return box(b"jumb", box(b"jumd", b"c2pa\0" + b"\1" * fill + b"c2pa.actions.v2\0digitalSourceType\x78\x46" + SOURCE + kind + b"\0"))


def xmp(kind):
    return b'<x:xmpmeta xmlns:x="adobe:ns:meta/" Iptc4xmpExt:DigitalSourceType="' + SOURCE + kind + b'"/>'


def jpeg(store=b"", app1=b"", cut=60000):
    segments = b""
    if app1:
        p = b"http://ns.adobe.com/xap/1.0/\0" + app1
        segments += b"\xff\xe1" + struct.pack(">H", len(p) + 2) + p
    head, body = store[:8], store[8:]
    for n in range(0, len(body), cut):
        p = b"JP" + struct.pack(">HI", 1, n // cut + 1) + head + body[n:n + cut]
        segments += b"\xff\xeb" + struct.pack(">H", len(p) + 2) + p
    return JPEG[:2] + segments + JPEG[2:]


def png(*chunks):
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    rows = b"".join(b"\0" + b"".join(bytes((x * 7, y * 10, 90)) for x in range(32)) for y in range(24))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 32, 24, 8, 2, 0, 0, 0)) +
            b"".join(chunk(k, b) for k, b in chunks) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def webp(meta):
    body = b"VP8X" + struct.pack("<I", 10) + bytes([4, 0, 0, 0, 31, 0, 0, 23, 0, 0]) + WEBP[12:]
    body += b"XMP " + struct.pack("<I", len(meta)) + meta + b"\0" * (len(meta) & 1)
    return b"RIFF" + struct.pack("<I", len(body) + 4) + b"WEBP" + body


def mp4(kind):
    return box(b"ftyp", b"isom\0\0\2\0isom") + (box(b"uuid", BOX + b"\0\0\0\0manifest\0" + b"\0" * 8 + credentials(kind)) if kind else b"") + box(b"mdat", b"\7" * 9000)


SETTINGS = b"parameters\0a red fox\nSteps: 20, Sampler: Euler a, CFG scale: 7, Seed: 1"
FILES = {  # name: (bytes, type, what its label says)
    "ai.jpg": (jpeg(credentials(AI)), "image/jpeg", "ai"),
    "large.jpg": (jpeg(credentials(AI, 150000)), "image/jpeg", "ai"),
    "cut.jpg": (jpeg(credentials(AI), cut=70), "image/jpeg", "ai"),   # the words themselves go over two segments
    "edited.jpg": (jpeg(credentials(EDITED)), "image/jpeg", "edited"),
    "camera.jpg": (jpeg(credentials(CAMERA)), "image/jpeg", ""),
    "plain.jpg": (jpeg(), "image/jpeg", ""),
    "xmp.jpg": (jpeg(app1=xmp(AI)), "image/jpeg", "ai"),
    "c2pa.png": (png((b"caBX", credentials(AI))), "image/png", "ai"),
    "settings.png": (png((b"tEXt", SETTINGS)), "image/png", "ai"),
    "words.png": (png((b"tEXt", b"Comment\0a talk about trainedAlgorithmicMedia, 3 Steps: easy")), "image/png", ""),
    "plain.png": (png(), "image/png", ""),
    "xmp.webp": (webp(xmp(AI)), "image/webp", "ai"),
    "plain.webp": (WEBP, "image/webp", ""),
    "ai.mp4": (mp4(AI), "video/mp4", "ai"),
    "plain.mp4": (mp4(b""), "video/mp4", ""),
}
CSS = ".post{font:14px/16px sans-serif}img{width:200px;height:120px;display:block}#icon,.face{width:32px!important;height:32px!important}.sp{height:300px}#scroller{height:200px;overflow:auto}#dialog{display:none;position:fixed;inset:0;background:#fff}iframe{width:300px;height:200px}"
PICTURES = [n for n in FILES if not n.endswith("mp4")]
HTML = "<!doctype html><html lang=en><meta charset=utf-8><title>t</title><link rel=stylesheet href=/s.css>"
PAGES = {
    "/files": HTML + "".join(f"<img src=/{n}>" for n in PICTURES),
    "/page": HTML + """<main><img id=a src=/ai.jpg?a><img id=icon src=/ai.jpg?i><a href="https://www.midjourney.com/jobs/1"><img id=gallery src=/plain.jpg?g></a>
<a href="https://notmidjourney.com/"><img src=/plain.jpg?n></a><p ai-disclosure=ai-generated>Written with AI.</p><p ai-disclosure=none>Written by a person.</p>
<div id=scroller><div class=sp></div><img id=inner src=/ai.jpg?s><div class=sp></div></div><img id=swap src=/ai.jpg?w><iframe src=/frame></iframe></main><div id=dialog></div>""",
    "/frame": HTML + "<img src=/ai.jpg?f>",
    "/article": HTML + """<script type="application/ld+json">{"@graph":[{"@type":"NewsArticle","digitalSourceType":"https://schema.org/TrainedAlgorithmicMediaDigitalSource"}]}</script><article><h1>One</h1><p>Text</p></article>""",
}
POST = "<div class=post><div><div><div><img class=face src=/plain.jpg?u{0}><span>someone</span></div><div>{1}</div></div></div><div>{2}</div><div><span>Nice, no ai in here</span></div></div>"
LABEL = "<div role=button><span><span>{}</span></span></div>"
PAGES["/feed"] = HTML + "<main>" + "".join(POST.format(n, *p) for n, p in enumerate((
    (LABEL.format("AI content"), "<img id=p0 src=/plain.jpg?p0>"),
    ("Paris", "<img id=p1 src=/plain.jpg?p1>"),
    (LABEL.format("AI-generated profile"), "<img id=p2 src=/plain.jpg?p2><img id=p3 src=/plain.jpg?p3>"),
    ("<span>I made AI content today</span>", "<img id=p4 src=/plain.jpg?p4>"),
    (LABEL.format("AI info"), "<a href=/x><img id=p5 src=/ai.jpg?p5></a>")))) + "</main>"
PAGES["/grid"] = HTML + "<main><section>" + LABEL.format("AI-generated profile") + "</section><div>" + "".join(
    f"<a href=/p/{n}><img src=/plain.jpg?q{n}></a>" for n in range(9)) + "</div></main>"
# one post on its own page: the label's column holds the comments, one of them with a picture
PAGES["/post"] = HTML + "<main><div><div><div><img id=own src=/plain.jpg?o></div></div><div><div>" + LABEL.format("AI content") + \
    "</div><div id=scroller><img class=face src=/plain.jpg?c1><img id=answer src=/plain.jpg?c2><div class=sp></div></div></div></div></main>"
PAGES["/text"] = HTML + "<main><article>" + LABEL.format("AI content") + "<p>Only words</p></article><article><img src=/plain.jpg?t></article></main>"
asked = []


class Site(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        asked.append(self.path)
        if path in PAGES:
            body, kind = PAGES[path].encode(), "text/html; charset=utf-8"
        elif path == "/s.css":
            body, kind = CSS.encode(), "text/css"
        else:
            body, kind = FILES.get(path[1:], (b"", "text/plain", ""))[:2]
        self.send_response(200 if body else 404)
        for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "max-age=600"),
                     ("Content-Security-Policy", "default-src 'none'; img-src 'self'; style-src 'self'; frame-src 'self'")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)


LIB = r"""
const sleep = t => new Promise(r => setTimeout(r, t));
const until = async (f, ms = 10000) => { const end = Date.now() + ms; for (;;) { let v; try { v = await f(); } catch (e) {} if (v || Date.now() > end) return v; await sleep(100); } };
const QUICK = "moz-src:///browser/components/aimarks/QuickSettings.sys.mjs";
const count = () => ChromeUtils.importESModule(QUICK).countMarks(gBrowser.selectedBrowser);
// the number of marks once it stays the same for a second
const settled = async () => { let last = "", same = 0; for (let i = 0; i < 60 && same < 5; i++) { const now = JSON.stringify(await count()); same = now == last ? same + 1 : 0; last = now; await sleep(200); } return JSON.parse(last); };
const go = async url => { gBrowser.selectedBrowser.fixupAndLoadURIString(url, { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
  await until(() => gBrowser.currentURI.spec == url && !gBrowser.selectedBrowser.webProgress.isLoadingDocument); };
const actor = () => { try { return !!gBrowser.selectedBrowser.browsingContext.currentWindowGlobal.getActor("AIMarks"); } catch (e) { return false; } };
const mark = on => Services.prefs.setBoolPref("swiftlet.aimarks.enabled", on);
"""
bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail != '' and not ok else ''}", flush=True)


def js(f, body):
    r = f.chrome("const done = arguments[arguments.length - 1];" + LIB + "(async () => {" + body +
                 "})().then(done, e => done({error: String(e) + ' ' + e.stack}));", asynchronous=True, timeout=60)
    if isinstance(r, dict) and "error" in r:
        print("  browser error:", r["error"][:800], flush=True)
    return r


def page(f, body):
    return f.protocol.call("WebDriver:ExecuteScript", {"script": body, "args": [], "sandbox": None})["value"]


def drawn(f):
    """The orange squares in a picture of the page (see purple)."""
    return purple(f, b"\xe8\x89\x0c")


def purple(f, colour=b"\x7c\x5c\xff"):
    """The purple squares in a picture of the page: the left end of each mark drawn, from the top."""
    raw = base64.b64decode(f.protocol.call("WebDriver:TakeScreenshot", {"full": False})["value"])
    at, size, data = 8, None, b""
    while at < len(raw):
        n, kind = struct.unpack(">I4s", raw[at:at + 8])
        if kind == b"IHDR":
            size = struct.unpack(">IIBB", raw[at + 8:at + 18])
        elif kind == b"IDAT":
            data += raw[at + 8:at + 8 + n]
        at += 12 + n
    w, h, _, form = size
    step = 4 if form == 6 else 3
    rows, before, found = io.BytesIO(zlib.decompress(data)), bytearray(w * step), []
    for y in range(h):
        kind, row = rows.read(1)[0], bytearray(rows.read(w * step))
        if kind == 2:
            row = bytearray((a + b) & 255 for a, b in zip(row, before))
        elif kind:
            for i in range(len(row)):
                a, b, c = row[i - step] if i >= step else 0, before[i], before[i - step] if i >= step else 0
                if kind == 4:
                    p = a + b - c
                    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                    a = a if pa <= pb and pa <= pc else b if pb <= pc else c
                row[i] = (row[i] + (a if kind in (1, 4) else (a + b) // 2)) & 255
        x = bytes(row).find(colour)
        if x >= 0 and x % step == 0 and not any(0 <= y - other < 12 for _, other in found):
            found.append((x // step, y))
        before = row
    return found


server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{server.server_address[1]}"

with tempfile.TemporaryDirectory(prefix="quick-", ignore_cleanup_errors=True) as t:
    f = fb.Firefox(pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(t).resolve(), {
        "browser.shell.checkDefaultBrowser": False, "termsofuse.bypassNotification": True, "ui.systemUsesDarkTheme": 0,
        "network.dns.localDomains": "www.instagram.com,www.threads.com", "network.stricttransportsecurity.preloadlist": False,
        "dom.security.https_first": False, "browser.aboutwelcome.enabled": False, "datareporting.policy.dataSubmissionEnabled": False}, True)
    try:
        f.start()
        f.wait_for_idle_startup()
        r = js(f, f'await go("{BASE}/page"); return [document.getElementById("swiftlet-quick-button")?.previousElementSibling?.id, Cu.isESModuleLoaded(QUICK), actor(), Services.prefs.getBoolPref("swiftlet.aimarks.enabled", false)];')
        check("off at start: button right after Profiles, nothing of it loaded, no actor in the page", r == ["swiftlet-profiles-button", False, False, False], r)
        time.sleep(1)
        elements = page(f, "return document.querySelectorAll('*').length")
        page(f, "window.changes = 0; new MutationObserver(m => window.changes += m.length).observe(document, {childList: true, subtree: true, attributes: true, characterData: true});")
        before = len(asked)
        r = js(f, r"""
Services.prefs.setBoolPref("focusmanager.testmode", true); window.focus();
document.getElementById("swiftlet-quick-button").doCommand();
const view = await until(() => { const v = document.getElementById("PanelUI-swiftlet-quick"); return v?.closest("panel")?.state == "open" && v; });
const toggle = [...view.querySelectorAll("moz-toggle")].find(t => t.label == "Mark AI content"), list = view.querySelector("dl"); await toggle.updateComplete;
const before = [toggle.label, toggle.pressed, list.hidden];
toggle.buttonEl.click();
await settled(); await sleep(1300);
const numbers = [...list.querySelectorAll("dd")].map(d => d.textContent);
const role = toggle.buttonEl.getAttribute("aria-pressed");
view.closest("panel").hidePopup();
return { before, numbers, role, shown: !list.hidden, now: await count() };""")
        check("the panel: Mark AI content is off, a click switches it on and shows the numbers",
              r.get("before") == ["Mark AI content", False, True] and r.get("role") == "true" and r.get("shown"), r)
        check("the open page is marked: 3 files (its own, the swapped one, the frame's), 2 by the site (link, text); not the icon, the look-alike address or the person's text",
              r.get("now") == {"file": 3, "site": 2} and r.get("numbers") == ["3", "2"], r)
        check("the site is asked for nothing more", len(asked) == before, asked[before:])
        check("the page sees no change", page(f, "return [window.changes, document.querySelectorAll('*').length]") == [0, elements])
        first = purple(f)
        check("the mark is drawn in the picture's lower left corner, also under a strict style policy", first and first[0][0] < 40 and 100 < first[0][1] < 130, first)
        page(f, "document.getElementById('scroller').scrollTop = 250; document.getElementById('dialog').style.display = 'block';")
        time.sleep(1.5)
        check("no mark over a dialog that covers the pictures", purple(f) == [], purple(f))
        page(f, "document.getElementById('dialog').style.display = '';")
        r = js(f, "return settled();")
        check("a picture scrolled into view in its own box is marked", r == {"file": 4, "site": 2}, r)
        time.sleep(1.2)
        a = purple(f)
        page(f, "window.scrollTo(0, 60);")
        time.sleep(.5)
        b = purple(f)
        check("marks go with the page when it scrolls", a and b and (a[0][0], a[0][1] - 60) in b, [a, b])
        page(f, "window.scrollTo(0, 0); document.getElementById('swap').src = '/plain.jpg?later'")
        r = js(f, "await sleep(500); return settled();")
        check("a picture swapped for a plain one loses its mark", r == {"file": 3, "site": 2}, r)
        page(f, "const i = new Image(); i.src = '/edited.jpg?new'; document.querySelector('main').prepend(i);")
        r = js(f, "await sleep(500); return settled();")
        check("a picture added later is marked", r == {"file": 4, "site": 2}, r)
        r = js(f, f'await go("{BASE}/article"); const a = await settled(); gBrowser.goBack(); await until(() => gBrowser.currentURI.spec.endsWith("/page")); await sleep(500); return [a, (await settled()).site];')
        check("an article whose data says AI is marked; back to the page before, its marks are there", r == [{"file": 0, "site": 1}, 2], r)
        r = js(f, f'await go("{BASE}/files");')
        for y in range(0, 2400, 300):
            page(f, f"window.scrollTo(0, {y});")
            time.sleep(.25)
        want = sum(bool(FILES[n][2]) for n in PICTURES)
        r = js(f, "return settled();")
        check(f"the page of files: {want} of {len(PICTURES)} say AI", r == {"file": want, "site": 0}, r)
        port = server.server_address[1]
        r = js(f, f"""const out = {{}};
for (const [name, address] of [["feed", "http://www.instagram.com:{port}/feed"], ["grid", "http://www.instagram.com:{port}/grid"],
    ["text", "http://www.threads.com:{port}/text"], ["post", "http://www.instagram.com:{port}/post"], ["elsewhere", "{BASE}/feed"]]) {{ await go(address); await sleep(900); out[name] = await settled(); }}
return out;""")
        check("a site's own label next to a post marks that post's pictures (one of them by its file); no comment, face, other post, grid or other site",
              r == {"feed": {"file": 1, "site": 3}, "grid": {"file": 0, "site": 0}, "text": {"file": 0, "site": 0}, "post": {"file": 0, "site": 1}, "elsewhere": {"file": 1, "site": 0}}, r)
        js(f, f'await go("http://www.instagram.com:{port}/post"); await settled(); await sleep(1200); return 1;')
        at = page(f, "return ['own', 'answer'].map(i => document.getElementById(i).getBoundingClientRect()).map(b => [Math.round(b.left), Math.round(b.bottom)])")
        marks = drawn(f)
        check("on a post's own page the mark stands on the post, not on a picture in the comments",
              len(marks) == 1 and 0 < marks[0][0] - at[0][0] < 30 and 0 < at[0][1] - marks[0][1] < 30, [marks, at])
        js(f, f'await go("http://www.instagram.com:{port}/feed"); await settled(); return 1;')
        clear, large = "position:absolute;width:200px;height:120px", "position:absolute;width:600px;height:600px"
        seen = []
        for style in (clear, large):
            page(f, f"""const b = document.getElementById('p0').getBoundingClientRect(), o = document.createElement('div'); o.id = 'over';
o.style.cssText = '{style}' + ';left:' + (b.left + scrollX) + 'px;top:' + (b.top + scrollY) + 'px'; document.body.append(o);""")
            time.sleep(1.3)
            seen.append(len(drawn(f)))
            page(f, "document.getElementById('over').remove()")
        check("the mark stays under the site's own clear layer over a picture, not under a larger box", seen[0] > seen[1], seen)
        page(f, "document.querySelector('main').insertAdjacentHTML('afterbegin', document.querySelector('.post').outerHTML.replaceAll('p0', 'n0'));")
        r = js(f, "await sleep(900); return settled();")
        check("a post that arrives later is marked too", r == {"file": 1, "site": 4}, r)
        page(f, "document.querySelector('.post [role=button]').remove(); document.getElementById('n0').src = '/plain.jpg?y'; document.getElementById('p1').src = '/plain.jpg?z';")
        r = js(f, "await sleep(900); return settled();")
        check("a place that shows another post without a label now loses the mark", r == {"file": 1, "site": 3}, r)
        r = js(f, "mark(false); await sleep(500); return actor();")
        page(f, "window.scrollTo(0, 0);")
        time.sleep(.5)
        check("switched off: the marks and the actor are gone", r is False and purple(f) == [], [r, purple(f)])
        packed = {n: base64.b64encode(b).decode() for n, (b, _, _) in FILES.items()}
        r = js(f, f"const files = {json.dumps(packed)};" + r"""
const { labelParts, readLabel } = ChromeUtils.importESModule("moz-src:///browser/components/aimarks/AILabels.sys.mjs");
const out = {};
for (const [name, text] of Object.entries(files)) {
  const b = Uint8Array.fromBase64(text);
  const whole = readLabel(labelParts(b).parts);
  // in pieces, as it arrives; and cut short or damaged: never an error
  let pieces = ""; for (let n = 1; n <= b.length && !pieces; n = Math.ceil(n * 1.7)) pieces = readLabel(labelParts(b.subarray(0, Math.min(n, b.length))).parts);
  for (let i = 0; i < 60; i++) { const c = b.slice(); c[(i * 7919) % Math.min(c.length, 4000)] ^= 255; labelParts(c); }
  out[name] = whole;
  if (pieces && pieces != whole) out[name] += "!" + pieces;
}
return out;""")
        wrong = {n: r.get(n) for n in FILES if r.get(n) != FILES[n][2]}
        check(f"all {len(FILES)} files read right, whole and in pieces; damaged ones give no error", not wrong, wrong)
    finally:
        f.close()
server.shutdown()
print(f"\n{'all passed' if not bad else f'{bad} failed'}")
sys.exit(1 if bad else 0)
