# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""What's new (change "tour"), headless, new temporary profiles, no network.

  python -B test_tour.py FIREFOX_EXE suggest|steps

suggest: no suggestion and nothing of the tour loaded under automation without the test pref, or
  when this version was offered already; with the test pref one small panel at the main menu button
  that takes no focus (typing in the address bar goes on) and opens no tab; a new profile gets the
  first-visit words and every step, an update the newer steps first; Esc, Not now, a click elsewhere
  (which reaches the page) and the tour each count as offered: the next start shows nothing and
  loads nothing; never in kiosk mode, in a private window or while an AI app is in control.
steps: Help, What's new in the main menu and the menu bar; every step's card is beside its real
  button or tab, which has a flat line around it (seen in a picture of the window), the card is on
  screen, readable (4.5:1) and not cut off, in light and dark, narrow and right-to-left; Enter, Tab,
  arrow keys, Back, Esc and Done; the panels the tour opens are closed again; no setting changes but
  swiftlet.tour.seen, no request is made; the Windows step opens Windows settings only on a click; a
  removed button is skipped; a tab change and a closed window end the tour cleanly.

The AI control step opens the AI menu, which looks for the AI apps of this PC's user (their
settings files). This test leaves that panel closed (the same code opens Profiles and Quick
settings, which are checked) so that it reads nothing of the person's AI apps.
"""
import base64
import io
import json
import os
import pathlib
import struct
import subprocess
import sys
import tempfile
import time
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "lib" / "harness"))
import ffbench_browser as fb  # noqa: E402

VERSION = (pathlib.Path(__file__).resolve().parents[3] / "VERSION").read_text(encoding="utf-8").strip()

FIREFOX = pathlib.Path(sys.argv[1]).resolve()
WINDOWS = sys.platform == "win32"
MODE = sys.argv[2] if len(sys.argv) > 2 else "suggest"
BASE = {"browser.shell.checkDefaultBrowser": False, "termsofuse.bypassNotification": True,
        "browser.aboutwelcome.enabled": False, "datareporting.policy.dataSubmissionEnabled": False,
        "ui.systemUsesDarkTheme": 0,
        # nothing leaves this PC: every request goes to a local port where nobody answers
        "network.proxy.type": 1, "network.proxy.http": "127.0.0.1", "network.proxy.ssl": "127.0.0.1",
        "network.proxy.http_port": int(os.environ.get("FFP_PORT_AUX", "8973")),
        "network.proxy.ssl_port": int(os.environ.get("FFP_PORT_AUX", "8973")), "network.proxy.allow_hijacking_localhost": True}
ON = {"swiftlet.tour.testing": True}
# Marionette's own recommended prefs mark every start as "not the first one"
# (browser.startup.homepage_override.mstone = ignore); a real first start needs them off.
FIRST = {"remote.prefs.recommended": False}
TOUR = "moz-src:///browser/components/tour/Tour.sys.mjs"
KEYS = {"Enter": "\ue007", "Escape": "\ue00c", "Tab": "\ue004", "Shift": "\ue008",
        "ArrowLeft": "\ue012", "ArrowRight": "\ue014"}

LIB = r"""
const sleep = t => new Promise(r => setTimeout(r, t));
const until = async (f, ms = 8000) => { const end = Date.now() + ms; for (;;) { let v; try { v = await f(); } catch (e) {} if (v || Date.now() > end) return v; await sleep(100); } };
const TOUR = "moz-src:///browser/components/tour/Tour.sys.mjs";
const $ = id => document.getElementById(id);
const box = e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map(Math.round); };
const tour = () => ChromeUtils.importESModule(TOUR).Tour;
const loaded = () => Cu.isESModuleLoaded(TOUR);
const suggestion = () => $("swiftlet-tour-suggest");
const card = () => $("swiftlet-tour-card");
const isOpen = p => p?.state == "open";
const openPanels = () => [...document.querySelectorAll("panel, menupopup")].filter(p => p.state == "open" || p.state == "showing").map(p => p.id || p.localName);
const focusIn = p => { let f = Services.focus.focusedElement; while (f) { if (f == p) return true; f = f.parentNode ?? f.host; } return false; };
const seen = () => Services.prefs.getStringPref("swiftlet.tour.seen", "");
const version = () => Services.prefs.getStringPref("swiftlet.version", "");
const canvas = document.createElementNS("http://www.w3.org/1999/xhtml", "canvas").getContext("2d", { willReadFrequently: true });
const rgb = (...colours) => { canvas.clearRect(0, 0, 1, 1); for (const c of colours) { canvas.fillStyle = c; canvas.fillRect(0, 0, 1, 1); } return [...canvas.getImageData(0, 0, 1, 1).data].slice(0, 3); };
// No AI menu in this test (see the file's head).
const noAIMenu = () => { const s = ChromeUtils.importESModule(TOUR).STEPS.find(x => x.id == "ai-control"); if (s) s.panel = false; };
// What the open card shows, where it is and what it points at.
function readCard() {
  const c = card(), body = c.querySelector(".swiftlet-tour-body"), part = c.shadowRoot.querySelector("[part~=content]");
  const target = document.querySelector("[swiftlet-tour-target]");
  const drawn = target?.id == "urlbar" ? target.querySelector(".urlbar-input-container") : target;
  const s = drawn && getComputedStyle(drawn);
  const bg = getComputedStyle(part).backgroundColor;
  const colours = ["swiftlet-tour-count", "swiftlet-tour-title", "swiftlet-tour-text"].map(id => [rgb(bg), rgb(bg, getComputedStyle($(id)).color)]);
  const anchorPanel = c.anchorNode?.localName == "panel" ? c.anchorNode : null;
  const scr = c.getOuterScreenRect(), win = { x: window.mozInnerScreenX, y: window.mozInnerScreenY };
  return {
    count: $("swiftlet-tour-count").textContent, title: $("swiftlet-tour-title").textContent, text: $("swiftlet-tour-text").textContent,
    next: $("swiftlet-tour-next").textContent, back: !$("swiftlet-tour-back").hidden, action: $("swiftlet-tour-action").hidden ? "" : $("swiftlet-tour-action").textContent,
    target: target?.id, targets: document.querySelectorAll("[swiftlet-tour-target]").length,
    drawn: drawn && box(drawn), outline: s && [s.outlineStyle, s.outlineWidth, rgb(s.outlineColor)],
    anchor: anchorPanel ? "panel of " + anchorPanel.anchorNode?.closest("toolbarbutton")?.id : (c.anchorNode == target ? "target" : c.anchorNode?.id),
    panelOpen: anchorPanel ? isOpen(anchorPanel) : null, panelBox: anchorPanel && box(anchorPanel.shadowRoot.querySelector("[part~=content]")),
    cardBox: box(part), window: [innerWidth, innerHeight], screen: [scr.left - win.x, scr.top - win.y, scr.width, scr.height].map(Math.round),
    fits: body.scrollWidth <= body.clientWidth + 1 && [...body.querySelectorAll("h2, p")].every(e => e.scrollWidth <= e.clientWidth + 1),
    colours, focus: focusIn(c), focusNext: focusIn($("swiftlet-tour-next")), role: c.getAttribute("role"),
    label: $(c.getAttribute("aria-labelledby"))?.textContent, described: $(c.getAttribute("aria-describedby"))?.textContent,
  };
}
const waitCard = async (count) => { await until(() => isOpen(card()) && (!count || $("swiftlet-tour-count").textContent == count) && !card().hasAttribute("animating")); await sleep(250); return isOpen(card()) ? readCard() : { closed: true, panels: openPanels() }; };
"""
bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail != '' and not ok else ''}", flush=True)


def js(f, body, timeout=60):
    r = f.chrome("const done = arguments[arguments.length - 1];" + LIB + "(async () => {" + body +
                 "})().then(done, e => done({error: String(e) + ' ' + e.stack}));", asynchronous=True, timeout=timeout)
    if isinstance(r, dict) and "error" in r:
        print("  browser error:", str(r["error"])[:800], flush=True)
    return r


def keys(f, *names):
    """Real key presses in the browser window (Marionette actions), e.g. keys(f, "Shift+Tab")."""
    seq = []
    for n in names:
        if n in KEYS or "+" in n:
            parts = [KEYS[p] for p in n.split("+")]
            seq += [{"type": "keyDown", "value": p} for p in parts] + [{"type": "keyUp", "value": p} for p in reversed(parts)]
        else:
            for ch in n:      # plain text
                seq += [{"type": "keyDown", "value": ch}, {"type": "keyUp", "value": ch}]
    f.protocol.call("Marionette:SetContext", {"value": "chrome"})
    try:
        f.protocol.call("WebDriver:PerformActions", {"actions": [{"type": "key", "id": "keyboard", "actions": seq}]})
        f.protocol.call("WebDriver:ReleaseActions", {})
    finally:
        f.protocol.call("Marionette:SetContext", {"value": "content"})
    time.sleep(.4)


def click_at(f, x, y):
    f.protocol.call("Marionette:SetContext", {"value": "chrome"})
    try:
        f.protocol.call("WebDriver:PerformActions", {"actions": [{"type": "pointer", "id": "mouse", "parameters": {"pointerType": "mouse"}, "actions": [
            {"type": "pointerMove", "x": int(x), "y": int(y), "origin": "viewport"}, {"type": "pointerDown", "button": 0}, {"type": "pointerUp", "button": 0}]}]})
        f.protocol.call("WebDriver:ReleaseActions", {})
    finally:
        f.protocol.call("Marionette:SetContext", {"value": "content"})
    time.sleep(.5)


def picture(f):
    """The browser window as pixels: (width, height, rows of RGB bytes)."""
    f.protocol.call("Marionette:SetContext", {"value": "chrome"})
    try:
        raw = base64.b64decode(f.protocol.call("WebDriver:TakeScreenshot", {"full": False}, timeout=30)["value"])
    finally:
        f.protocol.call("Marionette:SetContext", {"value": "content"})
    at, size, data = 8, None, b""
    while at < len(raw):
        n, kind = struct.unpack(">I4s", raw[at:at + 8])
        if kind == b"IHDR":
            size = struct.unpack(">IIBB", raw[at + 8:at + 18])
        elif kind == b"IDAT":
            data += raw[at + 8:at + 8 + n]
        at += 12 + n
    w, h, _, colour = size
    step = 4 if colour == 6 else 3
    rows, before, out = io.BytesIO(zlib.decompress(data)), bytearray(w * step), []
    for _ in range(h):
        kind, row = rows.read(1)[0], bytearray(rows.read(w * step))
        for i in range(len(row)):
            a, b, c = row[i - step] if i >= step else 0, before[i], before[i - step] if i >= step else 0
            if kind == 1:
                row[i] = (row[i] + a) & 255
            elif kind == 2:
                row[i] = (row[i] + b) & 255
            elif kind == 3:
                row[i] = (row[i] + (a + b) // 2) & 255
            elif kind == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                row[i] = (row[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        out.append(bytes(row))
        before = row
    return w, h, step, out


def outline_seen(f, drawn, colour):
    """The line around the target, in a picture of the window: its colour on all four sides."""
    w, h, step, rows = picture(f)
    x, y, bw, bh = drawn
    near = lambda px, py: (0 <= px < w and 0 <= py < h and
                           max(abs(rows[py][px * step + k] - colour[k]) for k in range(3)) <= 40)
    sides = {"left": [(x + d, y + bh // 2) for d in (0, 1)], "right": [(x + bw - 1 - d, y + bh // 2) for d in (0, 1)],
             "top": [(x + bw // 2, y + d) for d in (0, 1)], "bottom": [(x + bw // 2, y + bh - 1 - d) for d in (0, 1)]}
    return {k: any(near(*p) for p in v) for k, v in sides.items()}


def light(c):
    a = [v / 255 / 12.92 if v <= 10 else ((v / 255 + .055) / 1.055) ** 2.4 for v in c]
    return .2126 * a[0] + .7152 * a[1] + .0722 * a[2]


def contrast(a, b):
    a, b = sorted((light(a), light(b)))
    return round((b + .05) / (a + .05), 2)


def browser(profile, prefs, kiosk=False):
    f = fb.Firefox(FIREFOX, profile, {**BASE, **prefs}, True)
    if kiosk:
        popen = fb.subprocess.Popen
        fb.subprocess.Popen = lambda cmd, *a, **k: popen([*cmd, "--kiosk"], *a, **k)
        try:
            f.start()
        finally:
            fb.subprocess.Popen = popen
    else:
        f.start()
    f.wait_for_idle_startup()
    return f


def after_start(f):
    """Whether a suggestion came within a few seconds of the idle start, and what of it."""
    return js(f, r"""
await until(() => isOpen(suggestion()), 4000);
const p = suggestion();
return { open: isOpen(p), loaded: loaded(), seen: seen(), version: version(), tabs: gBrowser.tabs.length,
  anchor: p?.anchorNode?.id, title: p?.querySelector("h2")?.textContent, line: p?.querySelector("p")?.textContent,
  buttons: p ? [...p.querySelectorAll("moz-button")].map(b => b.textContent) : [], focusInPanel: !!p && focusIn(p),
  role: p?.getAttribute("role"), noautofocus: p?.getAttribute("noautofocus"), steps: loaded() ? tour().STEPS.length : 0 };""")


# ---------------------------------------------------------------- suggest
def suggest(root):
    def fresh(name, prefs, kiosk=False):
        d = root / name
        d.mkdir()
        return d, browser(d, prefs, kiosk)

    d, f = fresh("automation", {})
    try:
        r = after_start(f)
        check("under automation without the test pref: no suggestion, nothing of it loaded, nothing marked",
              not r["open"] and not r["loaded"] and r["seen"] == "", r)
    finally:
        f.close()

    d, f = fresh("offered", {**ON, "swiftlet.tour.seen": VERSION})
    try:
        r = after_start(f)
        check("this version offered already: no suggestion, nothing of it loaded (one pref compare)",
              not r["open"] and not r["loaded"] and r["version"] == VERSION, r)
    finally:
        f.close()

    d, f = fresh("kiosk", ON, kiosk=True)
    try:
        r = after_start(f)
        check("kiosk mode: no suggestion, nothing of it loaded", not r["open"] and not r["loaded"] and r["seen"] == "", r)
    finally:
        f.close()

    # A new profile: first-visit words, all steps; Esc; typing goes on; then never again.
    d, f = fresh("first", {**ON, **FIRST})
    try:
        js(f, "gURLBar.focus(); return true;")
        r = after_start(f)
        check("a new profile: one small panel at the main menu button, 'New to Swiftlet?', Take the tour and Not now",
              r["open"] and r["anchor"] == "PanelUI-menu-button" and r["title"] == "New to Swiftlet?"
              and sorted(r["buttons"]) == ["Not now", "Take the tour"] and r["tabs"] == 1, r)
        check("it takes no focus, says itself to a screen reader, and is offered once (seen = this version)",
              not r["focusInPanel"] and r["noautofocus"] == "true" and r["role"] == "alert" and r["seen"] == r["version"], r)
        keys(f, "Escape")
        r = js(f, "await until(() => !isOpen(suggestion()), 3000); return { open: isOpen(suggestion()), gone: !suggestion(), focus: Services.focus.focusedElement == gURLBar.inputField, tabs: gBrowser.tabs.length };")
        check("Esc closes it; the focus stays in the address bar; no tab opened", r == {"open": False, "gone": True, "focus": True, "tabs": 1}, r)
        # shown again the way the start shows it, then typed over
        r = js(f, 'Services.prefs.setStringPref("swiftlet.tour.seen", ""); tour().suggest(true); gURLBar.focus(); gURLBar.value = ""; return await until(() => isOpen(suggestion()), 3000);')
        keys(f, "abc")
        r = js(f, "return { value: gURLBar.value, focus: Services.focus.focusedElement == gURLBar.inputField, seen: seen() == version() };")
        check("typing in the address bar goes on while it is shown (it may close, as Not now)", r == {"value": "abc", "focus": True, "seen": True}, r)
        js(f, "suggestion()?.hidePopup(); return true;")
    finally:
        f.close()
    f = browser(d, {**ON, **FIRST})
    try:
        r = after_start(f)
        check("after Esc the next start shows nothing and loads nothing", not r["open"] and not r["loaded"], r)
    finally:
        f.close()

    # An update from a version without the tour: the new version's words, every step.
    d, f = fresh("update", ON)
    try:
        r = after_start(f)
        check("an update: 'New in Swiftlet <version>', A short tour shows what is new",
              r["open"] and r["title"] == "New in Swiftlet " + VERSION.rsplit(".", 1)[0] and r["line"] == "A short tour shows what is new.", r)
        r = js(f, r"""noAIMenu(); suggestion().querySelector("moz-button[type=primary]").click();
const c = await waitCard(); const t = tour().current; const ids = t?.steps;
return { ids, usual: ids && tour().STEPS.map(s => s.id).filter(id => ids.includes(id)), count: c.count };""")
        check("Take the tour: every step in its usual order, the default browser last",
              r.get("ids") and r["ids"] == r["usual"] and r["count"].startswith("1 of ")
              and (sys.platform != "win32" or r["ids"][-1] == "default-browser"), r)
        js(f, r"""for (let i = 0; i < 12 && isOpen(card()); i++) { $("swiftlet-tour-next").click(); await sleep(600); await until(() => !isOpen(card()) || !card().hasAttribute("animating")); } return true;""")
        r = js(f, "await sleep(500); return { card: !!card(), current: !!tour().current, panels: openPanels(), targets: document.querySelectorAll('[swiftlet-tour-target]').length };")
        check("Done ends the tour: no card, no panel open, no line left", r == {"card": False, "current": False, "panels": [], "targets": 0}, r)
    finally:
        f.close()
    f = browser(d, ON)
    try:
        r = after_start(f)
        check("after the tour the next start shows nothing and loads nothing", not r["open"] and not r["loaded"], r)
    finally:
        f.close()

    # Not now, and a click elsewhere, which still reaches the page.
    d, f = fresh("later", ON)
    try:
        r = after_start(f)
        js(f, 'suggestion().querySelectorAll("moz-button")[1].click(); return true;')
        r = js(f, "await until(() => !isOpen(suggestion()), 3000); return { open: isOpen(suggestion()), seen: seen() == version() };")
        check("Not now closes it and counts as offered", r == {"open": False, "seen": True}, r)
    finally:
        f.close()
    f = browser(d, ON)
    try:
        r = after_start(f)
        check("after Not now the next start shows nothing and loads nothing", not r["open"] and not r["loaded"], r)
    finally:
        f.close()

    d, f = fresh("elsewhere", ON)
    try:
        r = after_start(f)
        f.navigate("data:text/html,<body style='height:100vh;margin:0' onmousedown='document.title=\"pressed\"'>page</body>")
        at = js(f, "const b = gBrowser.selectedBrowser.getBoundingClientRect(); return [b.left + b.width / 3, b.top + b.height / 2];")
        click_at(f, *at)
        r2 = js(f, "await until(() => !isOpen(suggestion()), 3000); return { open: isOpen(suggestion()), title: gBrowser.selectedBrowser.contentTitle, seen: seen() == version() };")
        p = js(f, "const p = suggestion(); return p && [p.getAttribute('consumeoutsideclicks'), p.hasAttribute('noautohide'), p.getAttribute('type')];")
        # A real click elsewhere closes an autohide panel (the platform's rollup, which headless
        # windows do not have); what is checked: the panel lets that click through to the page.
        check("a click elsewhere reaches the page while it is shown (an ordinary autohide panel that lets clicks through)",
              r["open"] and r2["title"] == "pressed" and r2["seen"] and p == ["false", False, "arrow"], [r, r2, p])
    finally:
        f.close()

    # Called the way the start calls it, but with an AI app in control or a private window in front.
    d, f = fresh("cases", {})
    try:
        r = js(f, r"""
const { AIControlUI } = ChromeUtils.importESModule("moz-src:///browser/components/aicontrol/ui/AIControlUI.sys.mjs");
const out = {};
for (const state of ["acting", "connected"]) {
  Object.defineProperty(AIControlUI, "state", { get: () => state, configurable: true });
  tour().suggest(false); await sleep(800);
  out[state] = [isOpen(suggestion()), seen()];
}
delete AIControlUI.state;
const priv = OpenBrowserWindow({ private: true });
const { BrowserWindowTracker } = ChromeUtils.importESModule("resource:///modules/BrowserWindowTracker.sys.mjs");
await until(() => priv.gBrowser?.selectedBrowser && BrowserWindowTracker.getTopWindow() == priv);
tour().suggest(false); await sleep(800);
out.private = [!!priv.document.getElementById("swiftlet-tour-suggest"), isOpen(suggestion()), seen()];
priv.close(); await until(() => BrowserWindowTracker.getTopWindow() == window);
tour().suggest(false);
out.normal = [await until(() => isOpen(suggestion()), 3000), seen() == version()];
suggestion()?.hidePopup();
return out;""")
        check("not while an AI app is in control (acting or connected): nothing shown, not marked",
              r.get("acting") == [False, ""] and r.get("connected") == [False, ""], r)
        check("not in a private window: nothing shown, not marked", r.get("private") == [False, False, ""], r)
        check("in a normal window it is shown (and marked)", r.get("normal") == [True, True], r)
    finally:
        f.close()


# ---------------------------------------------------------------- steps
def run_tour(f):
    """Help, What's new, then every step by keyboard; returns the cards."""
    r = js(f, r"""
noAIMenu();
PanelUI.show(); await until(() => PanelUI.panel.state == "open");
await PanelUI.showSubView("PanelUI-helpView", PanelMultiView.getViewNode(document, "appMenu-help-button2"));
const view = PanelMultiView.getViewNode(document, "PanelUI-helpView");
await until(() => view.hasAttribute("current"));
const row = view.querySelector("#appMenu_swiftlet-whatsnew");
buildHelpMenu();
const menubar = document.getElementById("swiftlet-whatsnew");
const rows = [...view.querySelectorAll("toolbarbutton")].map(b => b.id);
row?.click();
return { row: !!row, label: row?.getAttribute("label"), rows, menubar: menubar?.getAttribute("label"),
  menubarNext: menubar?.nextElementSibling?.id, first: await waitCard() };""")
    return r


def steps(root):
    for dark, rtl, narrow in ((0, False, False), (1, False, False), (0, True, False), (0, False, True)):
        mode = ("dark" if dark else "light") + (", right to left" if rtl else "") + (", narrow window" if narrow else "")
        d = root / f"steps-{dark}-{rtl}-{narrow}"
        d.mkdir()
        prefs = {"ui.systemUsesDarkTheme": dark, **({"intl.l10n.pseudo": "bidi"} if rtl else {})}
        f = browser(d, prefs)
        try:
            full = not dark and not rtl and not narrow
            if narrow:
                js(f, "window.resizeTo(560, 700); await until(() => innerWidth <= 560); await sleep(800); return true;")
            if full:
                js(f, r"""
// The Profiles list keeps the look of the profile in use the first time it opens (its own
// cache, also on a person's click): opened once here, before the count.
$("swiftlet-profiles-button").doCommand();
await until(() => isOpen($("customizationui-widget-panel")));
await sleep(800);
$("customizationui-widget-panel").hidePopup();
// quiet first: the browser's own jobs after start (they go to the dead proxy)
let last = Date.now(); const w = { observe: () => { last = Date.now(); } };
Services.obs.addObserver(w, "http-on-opening-request");
await until(() => Date.now() - last > 5000, 60000);
Services.obs.removeObserver(w, "http-on-opening-request");
// every pref and every request from here on
window.__prefs = Object.fromEntries(Services.prefs.getChildList("").map(n => { try { return [n, Services.prefs.getPrefType(n) == 32 ? Services.prefs.getStringPref(n) : Services.prefs.getPrefType(n) == 64 ? Services.prefs.getIntPref(n) : Services.prefs.getBoolPref(n)]; } catch (e) { return [n, null]; } }));
window.__requests = [];
// The browser's own remote settings sync retries every few seconds here (the proxy answers
// nothing); it runs with or without the tour and is told apart by where the request comes from.
window.__watch = { observe: s => { if (!/resource:\/\/services-settings\//.test(new Error().stack)) window.__requests.push(s.QueryInterface(Ci.nsIChannel).URI.spec); } };
Services.obs.addObserver(window.__watch, "http-on-opening-request");
const { ShellService } = ChromeUtils.importESModule("moz-src:///browser/components/shell/ShellService.sys.mjs");
window.__settings = 0; window.__shell = ShellService.setDefaultBrowser;
ShellService.setDefaultBrowser = () => { window.__settings++; };
return true;""", timeout=100)
            r = run_tour(f)
            if full:
                rows = r.get("rows") or []
                check("Help in the main menu and in the menu bar has What's new, right before About",
                      r.get("row") and r.get("label") == "What’s new" and r.get("menubar") == "What’s new" and r.get("menubarNext") == "aboutName"
                      and "appMenu_swiftlet-whatsnew" in rows and rows[rows.index("appMenu_swiftlet-whatsnew") + 1:][:1] == ["appMenu_aboutName"], r)
            cards, n = [], None
            first = r.get("first") or {}
            n = int(first.get("count", "0 of 0").split(" of ")[1] or 0)
            c = first
            for i in range(n):
                if c.get("closed"):
                    break
                c["outline_seen"] = outline_seen(f, c["drawn"], c["outline"][2]) if c.get("drawn") else {}
                cards.append(c)
                if i + 1 < n:
                    keys(f, "Enter")      # the focus is on Next
                    c = js(f, f"return waitCard('{i + 2} of {n}');")
            ids = [c.get("target") for c in cards]
            check(f"{mode}: the tour shows {n} cards, one after the other", len(cards) == n and n >= (2 if narrow else 5), [x.get("count") for x in cards])
            for c in cards:
                name = f"{mode}, {c.get('count')} {c.get('title')}"
                cb, wb = c["cardBox"], c["window"]
                on_screen = cb[0] >= 0 and cb[1] >= 0 and cb[0] + cb[2] <= wb[0] and cb[1] + cb[3] <= wb[1]
                tb = c["drawn"]
                covers = cb[0] < tb[0] + tb[2] and tb[0] < cb[0] + cb[2] and cb[1] < tb[1] + tb[3] and tb[1] < cb[1] + cb[3]
                check(f"{name}: a flat 2 px line around its button or tab, and only there",
                      c["outline"][:2] == ["solid", "2px"] and c["targets"] == 1 and all(c["outline_seen"].values()), [c["target"], c["outline"], c["outline_seen"]])
                beside = c["anchor"] == "target" or (c["anchor"] == f"panel of {c['target']}" and c["panelOpen"])
                check(f"{name}: the card is attached to it (or to the panel it opened), inside the window, and leaves it uncovered",
                      beside and on_screen and not covers, [c["anchor"], cb, tb, wb])
                gaps = [contrast(*x) for x in c["colours"]]
                check(f"{name}: text readable (at least 4.5:1) and not cut off", min(gaps) >= 4.5 and c["fits"] and c["title"] and c["text"], [gaps, c["fits"]])
                check(f"{name}: a dialog a screen reader names by its title and text; the focus on Next",
                      c["role"] == "dialog" and c["label"] == c["title"] and c["described"] == c["text"] and c["focusNext"], [c["role"], c["label"], c["focusNext"]])
            if cards:
                check(f"{mode}: Back only after the first card; the last one says Done",
                      not cards[0]["back"] and all(x["back"] for x in cards[1:]) and cards[-1]["next"] == "Done"
                      and all(x["next"] == "Next" for x in cards[:-1]), [(x["back"], x["next"]) for x in cards])
            if full:
                check("light: the steps point at Quick settings, the address bar, Profiles, AI control and the main menu",
                      {"swiftlet-profiles-button", "swiftlet-quick-button", "urlbar", "ai-control-button", "PanelUI-menu-button"} <= set(ids), ids)
                win = next((x for x in cards if x.get("action")), None)
                if WINDOWS:
                    check("light: the Windows step has Open Windows settings, nothing opened before the click",
                          win and win["action"] == "Open Windows settings" and js(f, "return window.__settings;") == 0, win and win["action"])
                else:
                    check("light: no Windows step on this system", win is None, win)
            # Esc at the last card; then no card, no panel, no line
            keys(f, "Escape")
            r = js(f, "await sleep(600); return { card: !!card(), current: !!tour().current, panels: openPanels(), targets: document.querySelectorAll('[swiftlet-tour-target]').length };")
            check(f"{mode}: Esc ends it: no card, no panel open, no line left", r == {"card": False, "current": False, "panels": [], "targets": 0}, r)
            if rtl:
                r = js(f, r"""tour().start(window); let a = await waitCard("1 of " + tour().current.steps.length); return [a.count, getComputedStyle(card()).direction];""")
                keys(f, "ArrowLeft")
                a = js(f, "return waitCard();")
                keys(f, "ArrowRight")
                b = js(f, "return waitCard();")
                check("right to left: the arrow to the left goes on, the arrow to the right goes back",
                      isinstance(r, list) and r[1] == "rtl" and a.get("count", "").startswith("2 of") and b.get("count", "").startswith("1 of"), [r, a.get("count"), b.get("count")])
                js(f, "tour().current?.end(); return true;")
            if full:
                keyboard(f)
                r = js(f, r"""
Services.obs.removeObserver(window.__watch, "http-on-opening-request");
const { ShellService } = ChromeUtils.importESModule("moz-src:///browser/components/shell/ShellService.sys.mjs");
ShellService.setDefaultBrowser = window.__shell;
const now = Object.fromEntries(Services.prefs.getChildList("").map(n => { try { return [n, Services.prefs.getPrefType(n) == 32 ? Services.prefs.getStringPref(n) : Services.prefs.getPrefType(n) == 64 ? Services.prefs.getIntPref(n) : Services.prefs.getBoolPref(n)]; } catch (e) { return [n, null]; } }));
const changed = Object.keys({ ...now, ...window.__prefs }).filter(n => now[n] !== window.__prefs[n]);
return { changed, requests: window.__requests, settings: window.__settings };""")
                # the browser's own timers, which run with or without the tour
                own = [n for n in r["changed"] if n.startswith(("app.update.lastUpdateTime.", "browser.safebrowsing.", "toolkit.startup."))]
                check("no setting changed but swiftlet.tour.seen (besides the browser's own timers)",
                      set(r["changed"]) - set(own) <= {"swiftlet.tour.seen"}, r["changed"])
                check("no request made (besides the browser's own remote settings sync)", r["requests"] == [], r["requests"][:5])
                check("Open Windows settings asks Windows once, on the click only", r["settings"] == (1 if WINDOWS else 0), r["settings"])
                ends(f)
        finally:
            f.close()


def keyboard(f):
    """Back and forth by keyboard and mouse; the Windows button; panels closed when leaving a step."""
    r = js(f, r"""tour().start(window); const a = await waitCard("1 of " + tour().current.steps.length); return a;""")
    keys(f, "ArrowRight")
    b = js(f, "return waitCard('2 of ' + tour().current.steps.length);")
    keys(f, "ArrowLeft")
    c = js(f, "return waitCard('1 of ' + tour().current.steps.length);")
    check("arrow keys: right goes on, left goes back", r.get("count", "").startswith("1 of") and b.get("count", "").startswith("2 of")
          and c.get("count", "").startswith("1 of"), [r.get("count"), b.get("count"), c.get("count")])
    keys(f, "Tab")
    t1 = js(f, "return [focusIn(card()), Services.focus.focusedElement?.getRootNode()?.host?.id];")
    keys(f, "Tab")
    t2 = js(f, "return [focusIn(card()), Services.focus.focusedElement?.getRootNode()?.host?.id];")
    check("Tab moves between the card's buttons and stays in the card", t1[0] and t2[0] and t1[1] != t2[1], [t1, t2])
    r = js(f, r"""
const out = [];
const n = tour().current.steps.length;
for (let i = 1; i <= n; i++) {
  const c = await waitCard(i + " of " + n);
  const step = tour().STEPS.find(s => s.id == tour().current.steps[i - 1]);
  out.push({ id: step.id, panel: c.panelOpen, open: openPanels().filter(p => p != "swiftlet-tour-card") });
  if (step.action) { $("swiftlet-tour-action").click(); await sleep(300); }
  if (i < n) { $("swiftlet-tour-next").click(); }
}
$("swiftlet-tour-back").click();
const back = await waitCard((n - 1) + " of " + n);
$("swiftlet-tour-close").click(); await sleep(600);
return { out, back: back.count, after: { card: !!card(), panels: openPanels() } };""")
    out = r.get("out", [])
    own = [x for x in out if x["panel"]]
    check("Profiles and Quick settings open their own panel beside the card, and only that one",
          {x["id"] for x in own} >= {"profiles", "quick-settings"} and all(len(x["open"]) == 1 for x in own), out)
    check("steps without a panel have none open (the step before closed its own)",
          all(not x["open"] for x in out if not x["panel"]), out)
    check("Back goes back; the X ends it and closes everything", r.get("after") == {"card": False, "panels": []}, r)


def ends(f):
    """A tab change and a closed window end it; a removed button is skipped."""
    r = js(f, r"""
tour().start(window); await waitCard();
const before = tour().current.steps.length;
gBrowser.selectedTab = gBrowser.addTab("about:blank", { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
await sleep(800);
const tab = { current: !!tour().current, card: !!card(), panels: openPanels(), targets: document.querySelectorAll("[swiftlet-tour-target]").length };
const other = OpenBrowserWindow();
await until(() => other.gBrowser?.selectedBrowser && other.document.readyState == "complete");
await sleep(500);
other.focus();
tour().start(other);
await until(() => other.document.getElementById("swiftlet-tour-card")?.state == "open");
const running = !!tour().current;
other.close();
await sleep(800);
const closed = { current: !!tour().current };
CustomizableUI.removeWidgetFromArea("swiftlet-quick-button");
tour().start(window); await waitCard();
const without = tour().current.steps;
tour().current.end();
return { tab, running, closed, before, without };""")
    check("a tab change ends the tour cleanly", r.get("tab") == {"current": False, "card": False, "panels": [], "targets": 0}, r.get("tab"))
    check("a closed window ends the tour cleanly", r.get("running") and r.get("closed") == {"current": False}, r)
    check("a removed button: its step is left out, the others are shown",
          "quick-settings" not in (r.get("without") or ["quick-settings"]) and len(r.get("without", [])) == r.get("before", 0) - 1, r)


with tempfile.TemporaryDirectory(prefix="tour-", ignore_cleanup_errors=True) as t:
    root = pathlib.Path(t).resolve()
    # the Profiles list looks only at an empty made-up Firefox folder (as tests/a/profiles does)
    (root / "firefox").mkdir()
    os.environ["SWIFTLET_TEST_FIREFOX_DIR"] = str(root / "firefox")
    (suggest if MODE == "suggest" else steps)(root)
print(f"\n{'all passed' if not bad else f'{bad} failed'}")
sys.exit(1 if bad else 0)
