# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Mouse gestures (change "gestures"), in a new temporary profile, headless, local pages only.

  python -B test_gestures.py FIREFOX_EXE [PICTURE_DIR]

Mouse events are made in the browser window itself (window.synthesizeMouseEvent of the
window, the way the system's own events come in: they reach the page's process through the
window), in the order Windows gives them: button down, moves, button up, then the menu event.

- off at start: the gestures file is not loaded, no listener of it; a right-drag does nothing,
  the page gets every event and the menu opens;
- Quick settings: one switch "Mouse gestures", off; on, the list of the 7 gestures;
- each gesture (back, forward, reload, close tab, reopen closed tab, previous and next tab) on a
  normal page; the line in Swiftlet's colour and the action's name while drawing; the page sees
  neither the release nor the menu event of a drawn gesture;
- a page that cancels every mouse event and is slow, a page in a frame of another site, a
  built-in page (about:bookmarks, in the browser's own process) and the new tab;
- a plain right click and a tiny move open the menu as before, also on the page that cancels;
- Esc while drawing and drawing back to the start do nothing and open no menu;
- a pen's right click, a left-button drag (text selection) and keyboard menus are left alone;
- Not on this site: there the right button is the page's;
- switched off again: nothing of it listens.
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

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests/lib/harness"))
import ffbench_browser as fb  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")   # the arrows
exe = pathlib.Path(sys.argv[1]).resolve()
pictures = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else None
bad = 0
asked = []

WATCH = """<script>window.got = []; for (const t of ["mousedown", "mousemove", "mouseup", "contextmenu"])
  addEventListener(t, e => got.push(t + ":" + e.button), true);</script>"""
PAGE = "<!doctype html><html lang=en><meta charset=utf-8><title>{0}</title><style>body{{margin:0;font:16px sans-serif;background:#fff;color:#222}}" \
       "p{{margin:20px}}</style>" + WATCH + "<h1>{0}</h1><p id=t>Some words to select on a plain page about rivers and hills.</p>"
CANCEL = """<script>for (const t of ["mousedown", "mousemove", "mouseup", "contextmenu", "pointerdown", "pointermove", "pointerup", "auxclick"])
  addEventListener(t, e => { e.preventDefault(); e.stopImmediatePropagation(); if (t == "mousedown") { const end = Date.now() + 1500; while (Date.now() < end); } }, true);</script>"""
FRAME = "<!doctype html><title>Frame</title><style>body{{margin:0}}iframe{{position:fixed;inset:0;width:100%;height:100%;border:0}}</style><iframe src='{0}/inner'></iframe>"
PAGES = {
    "/one": PAGE.format("One"), "/two": PAGE.format("Two"), "/three": PAGE.format("Three"),
    "/cancel": PAGE.format("Busy") + CANCEL,
    "/inner": PAGE.format("Inner"),
}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        asked.append(self.path)
        body = (FRAME.format(OTHER) if path == "/frame" else PAGES.get(path, "")).encode()
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


server = ThreadingHTTPServer(("127.0.0.1", 0), H)
server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()
L = f"http://127.0.0.1:{server.server_port}"
OTHER = f"http://localhost:{server.server_port}"   # another site: the frame is in its own process

LIB = r"""
// Pictures: a headless screenshot has no pop-ups, so for the picture the open pop-up's content
// (a menu's rows, a panel's open view) is moved into the window where the pop-up is, and back after.
async function inline(p) {
  const r = p.getBoundingClientRect(), part = p.shadowRoot?.querySelector('[part~="content"]') ?? p, cs = getComputedStyle(part);
  const menuRows = p.localName == "menupopup";
  const kids = menuRows ? [...p.children] : [p.querySelector("panelview[current]") ?? [...p.querySelectorAll("panelview")].find(v => v.getBoundingClientRect().height > 0 && getComputedStyle(v).visibility == "visible")];
  const width = menuRows ? r.width : kids[0].getBoundingClientRect().width;
  const places = kids.map(k => [k, k.parentNode, k.nextSibling]);
  const id = p.id; p.id = id + "-shot";
  const box = document.createXULElement("vbox"); box.id = id;
  for (const a of p.attributes) if (!["id", "style"].includes(a.name)) box.setAttribute(a.name, a.value);
  box.style.cssText = `display:flex;flex-direction:column;position:fixed;top:${r.top}px;left:${r.left}px;width:${width}px;z-index:99999;padding:${cs.padding};` +
    `background:${cs.backgroundColor};color:${cs.color};border:1px solid ${cs.borderTopColor};border-radius:${cs.borderTopLeftRadius};font:menu;`;
  const holder = document.createXULElement("vbox"); holder.style.cssText = "position:fixed;inset:0;z-index:99999;pointer-events:none"; holder.append(box);
  if (!menuRows) kids[0].style.display = "flex";
  box.append(...kids); document.documentElement.append(holder); await new Promise(r => setTimeout(r, 500));
  window.shotBack = () => { for (const [k, parent, next] of places.reverse()) parent.insertBefore(k, next); if (!menuRows) kids[0].style.display = ""; holder.remove(); p.id = id; };
}
const unInline = () => window.shotBack?.();
const sleep = t => new Promise(r => setTimeout(r, t));
const until = async (f, ms = 10000) => { const end = Date.now() + ms; for (;;) { let v; try { v = await f(); } catch (e) {} if (v || Date.now() > end) return v; await sleep(50); } };
const GESTURES = "moz-src:///browser/components/gestures/Gestures.sys.mjs";
const loaded = () => Cu.isESModuleLoaded(GESTURES);
const go = async url => { gBrowser.selectedBrowser.fixupAndLoadURIString(url, { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
  await until(() => gBrowser.currentURI.spec == url && !gBrowser.selectedBrowser.webProgress.isLoadingDocument); await sleep(300); };
const menu = document.getElementById("contentAreaContextMenu");
const MOUSE = MouseEvent.MOZ_SOURCE_MOUSE;
// Events as the system gives them, made in this window (they go to the page through it).
const send = (type, x, y, button, buttons, source = MOUSE) =>
  window.synthesizeMouseEvent(type, x, y, { button, buttons, clickCount: 1, inputSource: source }, { isDOMEventSynthesized: true });
const box = () => gBrowser.selectedBrowser.getBoundingClientRect();
// a drawing: points relative to the page's top left, every 6 px, then the release and the menu event
async function draw(points, { esc = false, source = MOUSE, during = null, button = 2 } = {}) {
  const b = box(), at = ([x, y]) => [b.left + x, b.top + y];
  let [x, y] = at(points[0]);
  const held = button == 2 ? 2 : 1;
  send("mousedown", x, y, button, held, source);
  for (const p of points.slice(1)) {
    const [tx, ty] = at(p), n = Math.max(1, Math.ceil(Math.hypot(tx - x, ty - y) / 6));
    for (let i = 1; i <= n; i++) { send("mousemove", x + (tx - x) * i / n, y + (ty - y) * i / n, 0, held, source); await sleep(4); }
    [x, y] = [tx, ty];
  }
  const shown = during ? await during() : null;
  if (esc) { const tip = Cc["@mozilla.org/text-input-processor;1"].createInstance(Ci.nsITextInputProcessor); tip.beginInputTransactionForTests(window);
    tip.keydown(new KeyboardEvent("", { key: "Escape", code: "Escape", keyCode: 27 })); tip.keyup(new KeyboardEvent("", { key: "Escape", code: "Escape", keyCode: 27 })); }
  send("mouseup", x, y, button, 0, source);
  if (button == 2) send("contextmenu", x, y, 2, 0, source);
  await sleep(400);
  const opened = menu.state == "open" || menu.state == "showing";
  if (opened) { menu.hidePopup(); await until(() => menu.state == "closed"); }
  return { opened, shown };
}
const L_ = [[300, 200], [200, 200]], R_ = [[200, 200], [300, 200]], D_ = [[300, 150], [300, 250]];
const DR = [[300, 120], [300, 220], [400, 220]], DL = [[400, 120], [400, 220], [300, 220]];
const UL = [[400, 300], [400, 200], [300, 200]], UR = [[300, 300], [300, 200], [400, 200]];
const lines = () => { const g = document.querySelector(".swiftlet-gesture"); if (!g) return null;
  const n = g.querySelector(".swiftlet-gesture-name"), s = getComputedStyle(n);
  return { name: n.hidden ? "" : n.textContent, colour: getComputedStyle(g).color, accent: getComputedStyle(document.documentElement).getPropertyValue("--color-accent-primary").trim(),
    fg: s.color, bg: s.backgroundColor, inStack: !!g.closest(".browserStack") }; };
"""


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail != '' and not ok else ''}", flush=True)


def js(f, source, timeout=60):
    r = f.chrome("const done=arguments[arguments.length-1];" + LIB + "(async()=>{" + source + "})().then(done,e=>done({error:String(e)+' '+e.stack}));",
                 asynchronous=True, timeout=timeout)
    if isinstance(r, dict) and "error" in r:
        print("  browser error:", r["error"][:800], flush=True)
    return r


def got(f):
    """The mouse events the page (or its frame) received."""
    try:
        return f.script("return (document.querySelector('iframe') ? null : window.got) ?? 'frame'")
    except Exception as e:  # noqa: BLE001
        return str(e)


def shot(f, name):
    if pictures:
        f.protocol.call("Marionette:SetContext", {"value": "chrome"})
        r = f.protocol.call("WebDriver:TakeScreenshot", {"full": False})
        f.protocol.call("Marionette:SetContext", {"value": "content"})
        (pictures / f"{name}.png").write_bytes(base64.b64decode(r["value"]))


def contrast(fg, bg):
    def lum(c):
        v = [int(x) / 255 for x in c[c.index("(") + 1:c.index(")")].split(",")[:3]]
        v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
    a, b = sorted((lum(fg), lum(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


temp = tempfile.TemporaryDirectory(prefix="gest-", dir=os.environ.get("FFP_TESTWORK"), ignore_cleanup_errors=True)
profile = pathlib.Path(temp.name) / "p"
profile.mkdir()
os.environ["MOZ_HEADLESS_WIDTH"], os.environ["MOZ_HEADLESS_HEIGHT"] = "1280", "800"
f = fb.Firefox(exe, profile, {"termsofuse.bypassNotification": True, "browser.shell.checkDefaultBrowser": False,
                              "ui.systemUsesDarkTheme": int(os.environ.get("DARK", "0")), "focusmanager.testmode": True,
                              "browser.aboutwelcome.enabled": False, "browser.sessionstore.max_tabs_undo": 10}, True)
try:
    f.start()
    f.wait_for_idle_startup()
    r = js(f, f"""await go("{L}/one"); return [loaded(), Services.prefs.getBoolPref("swiftlet.gestures.enabled", false)]""")
    check("off at start: nothing of it is loaded", r == [False, False], r)
    js(f, f"""await go("{L}/two");""")
    r = js(f, "const r = await draw(L_); return [r.opened, gBrowser.currentURI.spec, loaded(), !!document.querySelector('.swiftlet-gesture')]")
    page_saw = got(f)
    check("off: a right-drag does nothing, the menu opens as before", r == [True, f"{L}/two", False, False], r)
    check("off: the page gets every event of the right button", isinstance(page_saw, list) and "mouseup:2" in page_saw and "contextmenu:2" in page_saw
          and sum(e.startswith("mousemove") for e in page_saw) > 10, page_saw)

    # Quick settings: the switch, by a click as a person does
    r = js(f, r"""window.focus(); document.getElementById("swiftlet-quick-button").doCommand();
      const view = await until(() => { const v = document.getElementById("PanelUI-swiftlet-quick"); return v?.closest("panel")?.state == "open" && v; });
      const toggles = [...view.querySelectorAll("moz-toggle")]; await Promise.all(toggles.map(t => t.updateComplete));
      const g = toggles.find(t => t.label == "Mouse gestures"), more = g.nextElementSibling;
      const before = [toggles.map(t => t.label), g.pressed, more.hidden, loaded()];
      g.buttonEl.click(); await until(() => more.querySelectorAll("li").length);
      const items = [...more.querySelectorAll("li")].map(li => li.textContent);
      const site = more.querySelector("checkbox"); const label = site.label;
      return { before, items, pressed: g.pressed, role: g.buttonEl.getAttribute("aria-pressed"), shown: !more.hidden, label, loaded: loaded() };""")
    ok = isinstance(r, dict) and "error" not in r
    check("Quick settings: one switch Mouse gestures, off, the last row; nothing loaded by opening the panel",
          ok and r["before"] == [["Hide cookie pop-ups", "Mark AI content", "Mouse gestures"], False, True, False], r)
    check("switched on: the list of the 7 gestures and Not on this site",
          ok and r["pressed"] and r["role"] == "true" and r["shown"] and r["loaded"] and r["items"] == [
              "←Back", "→Forward", "↓Reload", "↓→Close tab", "↓←Reopen closed tab", "↑←Previous tab", "↑→Next tab"]
          and r["label"] == "Not on this site (127.0.0.1)", r)
    if pictures:
        js(f, """await inline(document.getElementById("PanelUI-swiftlet-quick").closest("panel"));""")
        shot(f, "quick-settings-gestures")
        js(f, "unInline();")
    js(f, """document.getElementById("PanelUI-swiftlet-quick").closest("panel").hidePopup(); await sleep(300);""")

    # each gesture on a normal page
    js(f, f"""await go("{L}/one"); await go("{L}/two"); await go("{L}/three");""")
    f.script("window.got = []")
    r = js(f, "const r = await draw(L_, { during: async () => { await sleep(50); return lines(); } }); await until(() => gBrowser.currentURI.spec.endsWith('/two')); return [r, gBrowser.currentURI.spec, !!document.querySelector('.swiftlet-gesture')]")
    ok = isinstance(r, list)
    check("left: back", ok and r[1] == f"{L}/two" and not r[0]["opened"], r)
    d = ok and r[0]["shown"]
    check("while drawing: a line in Swiftlet's colour and the name of the action, over the page", bool(d) and d["name"] == "←  Back" and d["inStack"]
          and d["colour"].replace(" ", "") != "" and d["accent"] != "", d)
    check("the action's name is readable (contrast at least 4.5:1)", bool(d) and contrast(d["fg"], d["bg"]) >= 4.5, d and [d["fg"], d["bg"]])
    check("the line and name are gone after the release", ok and r[2] is False, r)
    r = js(f, "await draw(R_); await until(() => gBrowser.currentURI.spec.endsWith('/three')); return gBrowser.currentURI.spec")
    check("right: forward", r == f"{L}/three", r)
    f.script("window.got = []")
    js(f, "await draw([[300, 300], [300, 200]]); await sleep(300);")   # up: no gesture, the page stays
    page_saw = got(f)
    check("the page sees neither the release nor the menu event of a drawn gesture", isinstance(page_saw, list) and "mousedown:2" in page_saw
          and "mouseup:2" not in page_saw and "contextmenu:2" not in page_saw and sum(e.startswith("mousemove") for e in page_saw) <= 4, page_saw)
    n = asked.count("/three")
    r = js(f, "await draw(D_); await sleep(800); return gBrowser.currentURI.spec")
    check("down: reload", r == f"{L}/three" and asked.count("/three") == n + 1, [r, asked.count("/three") - n])
    r = js(f, f"""gBrowser.selectedTab = gBrowser.addTrustedTab("{L}/one"); await until(() => gBrowser.currentURI.spec.endsWith('/one') && !gBrowser.selectedBrowser.webProgress.isLoadingDocument); await sleep(300);
      const tabs = gBrowser.tabs.length; await draw(DR); await until(() => gBrowser.tabs.length == tabs - 1);
      const closed = [tabs - gBrowser.tabs.length, gBrowser.currentURI.spec];
      await draw(DL); await until(() => gBrowser.tabs.length == tabs); await until(() => gBrowser.currentURI.spec.endsWith('/one'));
      return [closed, gBrowser.tabs.length - tabs, gBrowser.currentURI.spec]""")
    check("down, right: close tab", isinstance(r, list) and r[0][0] == 1 and r[0][1] == f"{L}/three", r)
    check("down, left: reopen closed tab", isinstance(r, list) and r[1] == 0 and r[2] == f"{L}/one", r)
    r = js(f, """await sleep(300); const i = gBrowser.tabContainer.selectedIndex; await draw(UL); const a = gBrowser.tabContainer.selectedIndex;
      await sleep(300); await draw(UR); return [i, a, gBrowser.tabContainer.selectedIndex]""")
    check("up, left: previous tab; up, right: next tab", isinstance(r, list) and r[1] == r[0] - 1 and r[2] == r[0], r)

    # plain right click, tiny moves, Esc, drawing back
    js(f, f"""while (gBrowser.tabs.length > 1) gBrowser.removeTab(gBrowser.tabs[1]); await go("{L}/one"); await go("{L}/two");""")
    f.script("window.got = []")
    r = js(f, "const a = await draw([[300, 200]]); const b = await draw([[300, 200], [306, 204], [301, 209]]); return [a.opened, b.opened, gBrowser.currentURI.spec]")
    check("a plain right click and a tiny move open the page's menu as before", r == [True, True, f"{L}/two"], r)
    page_saw = got(f)
    check("the page gets the plain click's release and menu event", isinstance(page_saw, list) and page_saw.count("contextmenu:2") == 2 and page_saw.count("mouseup:2") == 2, page_saw)
    r = js(f, """const a = await draw(L_, { esc: true }); const b = await draw([[300, 200], [200, 200], [300, 202]]);
      const c = await draw([[300, 200], [250, 150], [300, 100], [250, 50]]); await sleep(500);
      return [a.opened, b.opened, c.opened, gBrowser.currentURI.spec, !!document.querySelector('.swiftlet-gesture')]""")
    check("Esc while drawing, drawing back to the start and a shape that is no gesture: nothing done, no menu", r == [False, False, False, f"{L}/two", False], r)
    r = js(f, """const pen = await draw(L_, { source: MouseEvent.MOZ_SOURCE_PEN }); return [pen.opened, gBrowser.currentURI.spec]""")
    check("a pen's right-button drag is left alone (the menu opens, no gesture)", r == [True, f"{L}/two"], r)
    y = f.script("const r = document.getElementById('t').getBoundingClientRect(); return Math.round(r.top + r.height / 2)")
    r = js(f, f"""await draw([[25, {y}], [400, {y}]], {{ button: 0 }}); await sleep(200); return gBrowser.selectedBrowser.browsingContext.currentWindowGlobal ? 1 : 0""")
    sel = f.script("return String(getSelection())")
    check("a left-button drag still selects text", len(sel) > 10, sel)

    # pages: one that cancels every mouse event and is slow, a frame of another site, built-in pages
    js(f, f"""await go("{L}/one"); await go("{L}/cancel");""")
    r = js(f, f"""const t = Date.now(); await draw(L_); await until(() => gBrowser.currentURI.spec.endsWith('/one'), 15000);
      return [gBrowser.currentURI.spec]""")
    check("a page that cancels every mouse event and is slow: back", r == [f"{L}/one"], r)
    r = js(f, f"""await go("{L}/cancel"); const a = await draw([[300, 200]]); return [a.opened, gBrowser.currentURI.spec]""")
    check("there a plain right click is still the page's own (it cancels the menu)", r == [False, f"{L}/cancel"], r)
    r = js(f, f"""await go("{L}/one"); await go("{L}/frame"); await sleep(500);
      const inner = gBrowser.selectedBrowser.browsingContext.children[0]; const other = inner?.currentWindowGlobal?.isProcessRoot;
      await draw(L_); await until(() => gBrowser.currentURI.spec.endsWith('/one')); return [other, gBrowser.currentURI.spec]""")
    check("over a frame of another site (its own process): back", r == [True, f"{L}/one"], r)
    r = js(f, """await go("about:bookmarks"); const remote = gBrowser.selectedBrowser.isRemoteBrowser; await sleep(300); await draw(L_);
      await until(() => gBrowser.currentURI.spec.endsWith('/one')); const back = gBrowser.currentURI.spec;
      await draw(R_); await until(() => gBrowser.currentURI.spec == "about:bookmarks"); return [remote, back, gBrowser.currentURI.spec]""")
    check("a built-in page in the browser's own process: back and forward", r == [False, f"{L}/one", "about:bookmarks"], r)
    r = js(f, """BrowserCommands.openTab(); await until(() => gBrowser.currentURI.spec == "about:newtab" || gBrowser.currentURI.spec == "about:home"); await sleep(600);
      const tabs = gBrowser.tabs.length; const g = await draw(DR, { during: async () => (await sleep(30), lines()) }); await until(() => gBrowser.tabs.length == tabs - 1); return [g.shown?.name, tabs - gBrowser.tabs.length]""")
    check("the new tab: close tab", r == ["↓→  Close tab", 1], r)
    shot_js = """await go(arguments_url); const b = box(), at = ([x, y]) => [b.left + x, b.top + y]; let [x, y] = at([520, 160]);
      send("mousedown", x, y, 2, 2); for (const [tx, ty] of [[520, 330], [760, 330]]) { const [ex, ey] = at([tx, ty]); for (let i = 1; i <= 30; i++) { send("mousemove", x + (ex - x) * i / 30, y + (ey - y) * i / 30, 0, 2); await sleep(5); } [x, y] = [ex, ey]; }
      return [x, y];"""
    if pictures:
        js(f, "BrowserCommands.openTab(); await sleep(300);")  # the drawn gesture closes this tab, not the window
        r = js(f, shot_js.replace("arguments_url", json.dumps(f"{L}/one")))
        time.sleep(0.5)
        shot(f, "gesture-drawn")
        js(f, f"send('mouseup', {r[0]}, {r[1]}, 2, 0); send('contextmenu', {r[0]}, {r[1]}, 2, 0); await sleep(300);")

    # Not on this site: a map or a game keeps the right button
    r = js(f, f"""await go("{L}/one"); await go("{L}/two");""" + """
      document.getElementById("swiftlet-quick-button").doCommand(); const view = await until(() => { const v = document.getElementById("PanelUI-swiftlet-quick"); return v?.closest("panel")?.state == "open" && v; });
      const site = view.querySelector(".swiftlet-quick-more .swiftlet-quick-site"); await sleep(200); site.click(); const checked = site.checked; view.closest("panel").hidePopup(); await sleep(300);
      return [checked, Services.prefs.getStringPref("swiftlet.gestures.notOn", "")]""")
    check("Not on this site, ticked in Quick settings", r == [True, "127.0.0.1"], r)
    f.script("window.got = []")
    r = js(f, "const a = await draw(L_); await sleep(300); return [a.opened, gBrowser.currentURI.spec]")
    page_saw = got(f)
    check("on that site the right button is the page's: no gesture, its menu opens, it gets every event",
          r == [True, f"{L}/two"] and isinstance(page_saw, list) and "mouseup:2" in page_saw and "contextmenu:2" in page_saw, [r, page_saw])
    r = js(f, """const g = ChromeUtils.importESModule(GESTURES); g.setNotOn("127.0.0.1", false); await draw(L_); await until(() => gBrowser.currentURI.spec.endsWith('/one')); return gBrowser.currentURI.spec""")
    check("taken off the list: gestures work there again", r == f"{L}/one", r)

    # a restart keeps it on; switched off: nothing listens, the right button is untouched
    f.close()
    f = fb.Firefox(exe, profile, {"termsofuse.bypassNotification": True, "browser.shell.checkDefaultBrowser": False, "focusmanager.testmode": True}, True)
    f.start()
    f.wait_for_idle_startup()
    r = js(f, f"""await go("{L}/one"); await go("{L}/two"); await draw(L_); await until(() => gBrowser.currentURI.spec.endsWith('/one')); return [loaded(), gBrowser.currentURI.spec]""")
    check("after a restart it is still on and works", r == [True, f"{L}/one"], r)
    r = js(f, f"""const g = ChromeUtils.importESModule(GESTURES); g.setEnabled(false); await go("{L}/two");
      const mine = Services.els.getListenerInfoFor(window).filter(l => ["mousedown", "contextmenu", "mousemove", "mouseup"].includes(l.type) && l.listenerObject?.constructor?.name == "WindowGestures");
      const a = await draw(L_); return [g.isAttached(window), mine.length, a.opened, gBrowser.currentURI.spec, Services.prefs.getBoolPref("swiftlet.gestures.enabled")]""")
    check("switched off: no listener of it, a right-drag opens the menu and does nothing", r == [False, 0, True, f"{L}/two", False], r)
    check("only the test server was asked for pages", all(p.split("?")[0] in PAGES or p.split("?")[0] in ("/frame", "/favicon.ico") for p in asked), sorted(set(asked)))
finally:
    f.close()
    server.shutdown()
print("PASS" if not bad else f"{bad} failure(s)")
sys.exit(1 if bad else 0)
