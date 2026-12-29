# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""One icon family for the everyday buttons (change "icons"), headless, in the real window.

  python -B test_icons.py FIREFOX_EXE [PICTURES_DIR]

Light and dark, at 100, 125, 150 and 200 %: back, forward, reload, stop, home, new tab, close
tab, all tabs, downloads, star (empty and filled), extensions, account, AI control (off,
connected, acting, paused), Profiles (alone and on tiles in several profile colours), Quick
settings, menu and sidebar each draw a picture of the family (16 px grid, 1.5 px line, Swiftlet's
own file, not Mozilla's), inside its 16 px box, with contrast at least 3:1 against what is behind
it, normal, hovered and pressed (switched-off buttons are not judged: WCAG exempts them); at 200 %
most of each line is solid (sharp). Star, AI control and Profiles do not look alike (their drawn
shapes, outline and inside, overlap less than half), nor do account and Profiles. Reload turns into Stop while a slow
local page loads and back after. Right to left, back and forward point the other way. The
download animation still plays, and not with reduced motion. A PICTURES_DIR gets the sheets.
"""
import base64
import json
import os
import pathlib
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "lib" / "harness"))
import ffbench_browser as fb  # noqa: E402

PAGE_HTML = b"<!doctype html><meta charset=utf-8><title>Test page</title><p>A plain page."


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/slow"):
            time.sleep(3)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE_HTML)))
        self.end_headers()
        self.wfile.write(PAGE_HTML)

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("FFP_PORT_SERVER", "0"))), Page)
threading.Thread(target=srv.serve_forever, daemon=True).start()
PAGE = f"http://127.0.0.1:{srv.server_address[1]}/page"
SLOW = f"http://127.0.0.1:{srv.server_address[1]}/slow"
PICTURES = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else None
if PICTURES:
    PICTURES.mkdir(parents=True, exist_ok=True)
# profile colours (tile, person): Firefox's profile themes and a pair too close to read
LOOKS = [["#2d6a4f", "#ffd166"], ["rgb(255, 230, 153)", "rgb(21, 20, 26)"], ["rgb(28, 27, 34)", "rgb(251, 251, 254)"],
         ["#7542e5", "#ffffff"], ["rgb(249, 249, 251)", "rgb(21, 20, 26)"], ["#3a7bd5", "#4a90e2"]]
BODY = (HERE / "icons.js").read_text(encoding="utf-8")
bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail not in ('', [], None) else ''}", flush=True)


def ours(name, svg):
    """Swiftlet's own line picture: one 1.5 px line (1.25 for the 12 px tab close), not Mozilla's file."""
    if "proton" in svg or "<svg" not in svg:
        return False
    if name == "closetab":
        return 'stroke-width="1.25"' in svg
    return 'stroke-width="1.5"' in svg


def browser(t, prefs):
    base = {"browser.shell.checkDefaultBrowser": False, "termsofuse.bypassNotification": True,
            "browser.aboutwelcome.enabled": False, "datareporting.policy.dataSubmissionEnabled": False,
            "browser.download.autohideButton": False, "ui.prefersReducedMotion": 0}
    return fb.Firefox(pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(t).resolve(), {**base, **prefs}, True)


def run(f, shots):
    src = ("const done = arguments[arguments.length - 1]; const PAGE = " + json.dumps(PAGE) + "; const LOOKS = "
           + json.dumps(LOOKS) + "; const SHOTS = " + json.dumps(shots) + ";"
           "(async () => {" + BODY + "})().then(v => done(JSON.stringify(v)), e => done(JSON.stringify({error: e + ' ' + e.stack})));")
    return json.loads(f.chrome(src, asynchronous=True, timeout=240))


SWITCH = r"""const done = arguments[arguments.length - 1]; (async () => {
const sleep = t => new Promise(r => setTimeout(r, t)), $ = s => document.querySelector(s);
const shown = e => e.getBoundingClientRect().width > 0;
gBrowser.selectedBrowser.loadURI(Services.io.newURI(SLOW), { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
await sleep(1200);
const during = { stop: shown($("#stop-button")), reload: shown($("#reload-button")) };
await sleep(3500);
const after = { stop: shown($("#stop-button")), reload: shown($("#reload-button")) };
return { during, after };
})().then(done, e => done({ error: String(e) }));"""

results = {}
for dark in (0, 1):
    for scale in (1, 1.25, 1.5, 2):
        mode = f"{'dark' if dark else 'light'} {int(scale * 100)}%"
        with tempfile.TemporaryDirectory(prefix="icons-", ignore_cleanup_errors=True) as t:
            f = browser(t, {"ui.systemUsesDarkTheme": dark, "layout.css.devPixelsPerPx": str(scale)})
            try:
                f.start()
                f.wait_for_idle_startup()
                r = run(f, bool(PICTURES) and scale in (1, 2))
                sw = f.chrome(SWITCH.replace("SLOW", json.dumps(SLOW)), asynchronous=True, timeout=30) if scale == 1 else None
            finally:
                f.close()
        if "error" in r:
            check(f"{mode}: the buttons could be read", False, r["error"][:500])
            continue
        results[mode] = r
        check(f"{mode}: dark mode {'on' if dark else 'off'}, scale {r['dpr']}", r["dark"] == bool(dark) and abs(r["dpr"] - scale) < 0.01)
        for name, b in r["buttons"].items():
            if b.get("missing"):
                check(f"{mode} {name}: on the toolbar", False)
                continue
            if scale == 1:
                check(f"{mode} {name}: Swiftlet's own line picture", ours(name, b["svg"]), b["src"])
            low = {k: v["contrast"] for k, v in b["states"].items() if v["contrast"] < 3}
            check(f"{mode} {name}: contrast at least 3:1 ({', '.join(b['states'])})", not low, low or b["states"]["normal"]["contrast"])
            n = b["states"]["normal"]
            check(f"{mode} {name}: drawn inside its box", n["ink"] > 0 and n["clipped"] == 0, n)
            if scale == 2:
                check(f"{mode} {name}: sharp at 200 % (most of the line solid)", n["solid"] >= 0.5, n["solid"])
        for tile in r["tiles"]:
            check(f"{mode} Profiles on a {tile['back']} tile: the person readable (at least 3:1)",
                  tile["tile"] and tile["src"].endswith("profiles-tile.svg") and tile["contrast"] >= 3, tile)
        a = r["alike"]
        check(f"{mode}: star, AI control and Profiles do not look alike (overlap under 0.5)",
              max(a["starAi"], a["starProfiles"], a["aiProfiles"], a["starAiActing"]) < 0.5, a)
        check(f"{mode}: account and Profiles do not look alike (overlap under 0.5)", a["accountProfiles"] < 0.5, a["accountProfiles"])
        h = r["heads"]
        check(f"{mode}: back points left, forward right", 0 <= h["back"] < 7 and h["forward"] > 8.5, h)
        d = r["download"]
        check(f"{mode}: the download animation plays", d["animate"] and d["running"] > 0, d)
        if sw:
            check(f"{mode}: reload turns into stop while a page loads, and back",
                  sw.get("during") == {"stop": True, "reload": False} and sw.get("after") == {"stop": False, "reload": True}, sw)
        if PICTURES and r["shots"]:
            tag = f"icons-{'dark' if dark else 'light'}-{int(scale * 100)}"
            for k in ("sheet", "tiles", "toolbar"):
                (PICTURES / f"{tag}-{k}.png").write_bytes(base64.b64decode(r["shots"][k].split(",", 1)[1]))
            (PICTURES / f"{tag}-order.txt").write_text(" ".join(r["shots"]["order"]) + "\n", encoding="utf-8")

# right to left, and with reduced motion
with tempfile.TemporaryDirectory(prefix="icons-rtl-", ignore_cleanup_errors=True) as t:
    f = browser(t, {"intl.l10n.pseudo": "bidi", "ui.prefersReducedMotion": 1})
    try:
        f.start()
        f.wait_for_idle_startup()
        r = run(f, False)
    finally:
        f.close()
if "error" in r:
    check("right to left: the buttons could be read", False, r["error"][:500])
else:
    h = r["heads"]
    check("right to left: the window is right to left", r["rtl"])
    check("right to left: back points right, forward left (mirrored)", h["back"] > 8.5 and 0 <= h["forward"] < 7, h)
    check("reduced motion: no download animation", not r["download"]["animate"] and r["download"]["running"] == 0, r["download"])
srv.shutdown()
print("icons look:", "FAILED" if bad else "ok", f"({bad} failed)" if bad else "")
sys.exit(1 if bad else 0)
