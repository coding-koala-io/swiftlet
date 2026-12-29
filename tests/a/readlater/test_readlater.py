# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Read later (change "readlater"), in a new temporary profile, headless, local pages only.

  python -B test_readlater.py FIREFOX_EXE [PICTURE_DIR]

- nothing of it is loaded after a start, and no folder is made;
- the page's right-click menu (opened by a right click in the window) has Read later: the page is
  saved at once with its kept copy, "Saved to Read later" is shown; on a link the link's menu has
  it: the address is saved and the link is not fetched; Ctrl+Shift+L saves the page in view;
- ordinary bookmarks: folder "Read later" in Other bookmarks, the read ones in its folder "Read"
  (so Sync carries them); only the kept copies stay on this computer;
- the main menu's Bookmarks opens the list in one click: newest first, unread first, title, site,
  date and reading time; the empty list says how to save;
- a saved page opens with the test server down: its kept text in a reading column;
- Mark as read and back, Remove and Undo (also of the kept copy), search inside kept text;
- a saved link is kept when it is first opened from the list, and only then fetched;
- after a restart the list is the same and still nothing is loaded before use;
- the look: the shared page look (contrast at least 4.5:1, 32 px controls), light and dark, no
  flash while loading, a narrow window without a gap or a side scroll.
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

exe = pathlib.Path(sys.argv[1]).resolve()
pictures = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else None
bad = 0
asked = []
up = {"on": True}

WORDS = "</p><p>".join([
    "Slow rivers carve wide valleys through soft rock over many thousands of years. Where the rock is hard, "
    "the same water cuts narrow gorges with steep walls, and the valley floor stays small.",
    "In spring the snow melts in the hills and the river rises. It carries sand and stones down to the plain, "
    "where it slows down and leaves them behind as wide banks of gravel.",
    "Over time the river swings from side to side. Each bend grows a little every year, because the water "
    "runs faster on the outside of the bend and wears the bank away.",
] * 6)
ARTICLE = f"""<!doctype html><html lang=en><meta charset=utf-8><title>How rivers shape valleys</title>
<style>body{{margin:0;font:18px sans-serif;background:#fff}}article{{max-width:40em;margin:2em auto}}</style>
<article><h1>How rivers shape valleys</h1><p>{WORDS}</p><p>The last word is meander.</p></article>"""
PAGES = {
    "/article": ARTICLE,
    "/links": "<!doctype html><html lang=en><meta charset=utf-8><title>Links</title><body style='margin:0'>"
              "<p style='margin:0;padding:40px'><a id=a href='/linked' style='font-size:40px'>A guide to mountain huts</a></p>",
    "/linked": "<!doctype html><html lang=en><meta charset=utf-8><title>Mountain huts</title><p>Huts above the tree line, with blankets.</p>",
    "/second": "<!doctype html><html lang=en><meta charset=utf-8><title>Tide tables</title><p>High water twice a day along the coast.</p>",
}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        asked.append(self.path)
        body = PAGES.get(self.path, "").encode() if up["on"] else b""
        self.send_response(200 if body else 503)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


server = ThreadingHTTPServer(("127.0.0.1", 0), H)
server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()
L = f"http://127.0.0.1:{server.server_port}"

HELP = (ROOT / "tests/lib/pagecheck.js").read_text(encoding="utf-8") + r"""
const sleep = ms => new Promise(r => setTimeout(r, ms));
const until = async (t, ms = 15000) => { const end = Date.now() + ms; for (;;) { let v; try { v = await t(); } catch (e) {} if (v || Date.now() > end) return v; await sleep(100); } };
const READLATER = "moz-src:///browser/components/keptpages/ReadLater.sys.mjs";
const kept = () => ChromeUtils.importESModule("moz-src:///browser/components/keptpages/KeptPages.sys.mjs").KeptPages;
const later = () => ChromeUtils.importESModule(READLATER).ReadLater;
const go = async url => { gBrowser.selectedBrowser.fixupAndLoadURIString(url, { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
  await until(() => gBrowser.currentURI.spec == url && !gBrowser.selectedBrowser.webProgress.isLoadingDocument); await sleep(400); };
const page = () => gBrowser.selectedBrowser.contentDocument;
const menu = document.getElementById("contentAreaContextMenu");
// a right click in the window at a point of the page, as the system gives it
async function rightClick(x, y) {
  const b = gBrowser.selectedBrowser.getBoundingClientRect(), o = { button: 2, clickCount: 1, inputSource: MouseEvent.MOZ_SOURCE_MOUSE };
  window.synthesizeMouseEvent("mousedown", b.left + x, b.top + y, { ...o, buttons: 2 }, {});
  window.synthesizeMouseEvent("mouseup", b.left + x, b.top + y, { ...o, buttons: 0 }, {});
  window.synthesizeMouseEvent("contextmenu", b.left + x, b.top + y, { ...o, buttons: 0 }, {});
  await until(() => menu.state == "open");
  const shown = [...menu.children].filter(i => !i.hidden && i.localName == "menuitem" && i.closest("menupopup") == menu);
  return shown;
}
async function choose(id) { const item = document.getElementById(id); menu.activateItem(item); await until(() => menu.state == "closed"); await sleep(300); }
const hint = async () => { const p = document.getElementById("confirmation-hint"); await until(() => p?.state == "open" && p.querySelector("#confirmation-hint-message")?.textContent); return [p?.state, p?.querySelector("#confirmation-hint-message")?.textContent]; };
const folderOf = async url => { const out = []; await PlacesUtils.bookmarks.fetch({ url }, b => out.push(b)); const p = out[0] && await PlacesUtils.bookmarks.fetch(out[0].parentGuid); const g = p && await PlacesUtils.bookmarks.fetch(p.parentGuid); return out.length ? [out.length, p.title, g.guid == PlacesUtils.bookmarks.unfiledGuid ? "Other bookmarks" : g.title, out[0].type] : null; };
const listed = () => [...page().querySelectorAll("#list li")].map(li => li.classList.contains("group") ? "-" + li.textContent : li.querySelector("span").textContent + " | " + li.querySelector(".where").textContent);
const pick = async title => { [...page().querySelectorAll("#list button")].find(b => b.querySelector("span").textContent == title).click(); await sleep(400); };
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
  box.append(...kids); document.documentElement.append(holder); await sleep(500);
  window.shotBack = () => { for (const [k, parent, next] of places.reverse()) parent.insertBefore(k, next); if (!menuRows) kids[0].style.display = ""; holder.remove(); p.id = id; };
}
const unInline = () => window.shotBack?.();
const bar = () => [...page().querySelectorAll("#bar button")].filter(b => b.checkVisibility()).map(b => b.textContent + (b.classList.contains("primary") ? "*" : "") + (b.getAttribute("aria-pressed") == "true" ? "!" : ""));
"""


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail != '' and not ok else ''}", flush=True)


def js(f, source, timeout=60):
    r = f.chrome("const done=arguments[0];(async()=>{" + HELP + source + "})().then(done,e=>done('ERR '+e+' '+e.stack));",
                 asynchronous=True, timeout=timeout)
    if isinstance(r, str) and r.startswith("ERR"):
        print("  browser error:", r[:800], flush=True)
    return r


def shot(f, name):
    if pictures:
        f.protocol.call("Marionette:SetContext", {"value": "chrome"})
        r = f.protocol.call("WebDriver:TakeScreenshot", {"full": False})
        f.protocol.call("Marionette:SetContext", {"value": "content"})
        (pictures / f"{name}.png").write_bytes(base64.b64decode(r["value"]))


def start(profile, dark=0):
    f = fb.Firefox(exe, profile, {"termsofuse.bypassNotification": True, "browser.keptPages.testing": True, "browser.aboutwelcome.enabled": False,
                                  "browser.shell.checkDefaultBrowser": False, "focusmanager.testmode": True, "ui.systemUsesDarkTheme": dark}, True)
    f.start()
    f.wait_for_idle_startup()
    return f


LOADED = """return [Cu.isESModuleLoaded(READLATER), Services.prefs.getStringPref("browser.readLater.folder", ""),
  (await PlacesUtils.bookmarks.search({ title: "Read later" })).length]"""

temp = tempfile.TemporaryDirectory(prefix="later-", dir=os.environ.get("FFP_TESTWORK"), ignore_cleanup_errors=True)
profile = pathlib.Path(temp.name) / "p"
profile.mkdir()
os.environ["MOZ_HEADLESS_WIDTH"], os.environ["MOZ_HEADLESS_HEIGHT"] = "1280", "800"
f = start(profile, int(os.environ.get("DARK", "0")))
try:
    r = js(f, LOADED)
    check("nothing of it is loaded after a start, no folder made", r == [False, "", 0], r)

    r = js(f, """const w = await pageCheck.watch(() => { gBrowser.selectedTab = gBrowser.addTrustedTab("about:bookmarks?view=later"); }, page, 2000);
      const d = page(); const shown = [...d.querySelectorAll("h1,p,input,ul,main,button")].filter(e => e.checkVisibility()).map(e => e.id || e.localName);
      const out = { ...w, shown, text: d.body.innerText.trim(), title: d.title, style: pageCheck.style(d) }; gBrowser.removeTab(gBrowser.selectedTab); return out""")
    ok = isinstance(r, dict)
    check("the empty list says how to save, and nothing else; no flash while loading",
          ok and r["shown"] == ["h1", "emptyLater"] and r["title"] == "Read later"
          and r["text"].split() == "Read later Nothing to read later yet. Right-click a page or a link and choose Read later.".split()
          and r["flashes"] == [] and r["moves"] == [], r)
    check("the empty list: the shared page look", ok and r["style"] == [], ok and r["style"])
    if pictures:
        js(f, """gBrowser.selectedTab = gBrowser.addTrustedTab("about:bookmarks?view=later"); await sleep(1200);""")
        shot(f, "readlater-empty")
        js(f, "gBrowser.removeTab(gBrowser.selectedTab);")

    # the page's menu
    r = js(f, f"""await go("{L}/article"); const items = await rightClick(400, 300); const ids = items.map(i => i.id);
      const item = document.getElementById("context-readlater");
      const row = [item.label, item.accessKey, item.getAttribute("key"), !document.getElementById("context-readlaterlink").hidden];
      await choose("context-readlater"); const h = await hint();
      await until(async () => await kept().info("{L}/article"));
      return {{ row, place: ids.indexOf("context-readlater") > ids.indexOf("context-savepage"), h, folder: await folderOf("{L}/article"), info: await kept().info("{L}/article") }}""")
    ok = isinstance(r, dict)
    check("the page's menu has Read later (access key, Ctrl+Shift+L shown), not the link's row",
          ok and r["row"] == ["Read later", "e", "key_swiftletReadLater", False], r)
    check("Read later saves the page and says so", ok and r["h"] == ["open", "Saved to Read later"], ok and r["h"])
    check("an ordinary bookmark in Other bookmarks, folder Read later", ok and r["folder"] == [1, "Read later", "Other bookmarks", 1], ok and r["folder"])
    check("the page is kept at once with its text and its reading length", ok and r["info"] and r["info"]["words"] > 300, ok and r["info"])
    article_min = max(1, round(r["info"]["words"] / 230)) if ok and r["info"] else 0
    shot(f, "readlater-saved-hint")

    # a mouse press on a same-site link may already fetch it (change linkspeed): count from the open menu
    r = js(f, f"""await go("{L}/links"); const items = await rightClick(100, 65); await sleep(1000);
      const ids = items.map(i => i.id); return [ids.includes("context-readlaterlink"), ids.includes("context-readlater"), ids.indexOf("context-readlaterlink") == ids.indexOf("context-bookmarklink") + 1]""")
    menu_rows = r
    before = list(asked)
    r = js(f, f"""const both = {json.dumps(r[:2] if isinstance(r, list) else None)}, place = {json.dumps(r[2] if isinstance(r, list) else None)};
      await choose("context-readlaterlink"); await sleep(1500);
      return {{ both, place, folder: await folderOf("{L}/linked"), title: (await PlacesUtils.bookmarks.fetch({{ url: "{L}/linked" }}))?.title, kept: !!(await kept().info("{L}/linked")) }}""")
    ok = isinstance(r, dict)
    check("the link's menu has Read later right after Bookmark Link, not the page's row", ok and r["both"] == [True, False] and r["place"], r)
    check("a link: its address is saved with its words as title, not kept yet",
          ok and r["folder"] == [1, "Read later", "Other bookmarks", 1] and r["title"] == "A guide to mountain huts" and not r["kept"], r)
    check("the link is not fetched (no request the person did not ask for)", "/linked" not in asked[len(before):], asked[len(before):])
    if pictures:
        js(f, "await rightClick(100, 65); await sleep(300); await inline(menu);")
        shot(f, "readlater-link-menu")
        js(f, "unInline();")
        js(f, "menu.hidePopup(); await sleep(200); await go(\"" + L + "/article\"); await rightClick(500, 300); await sleep(300); await inline(menu);")
        shot(f, "readlater-page-menu")
        js(f, "unInline();")
        js(f, "menu.hidePopup(); await sleep(200);")

    r = js(f, f"""await go("{L}/second"); const tip = Cc["@mozilla.org/text-input-processor;1"].createInstance(Ci.nsITextInputProcessor); tip.beginInputTransactionForTests(window);
      const k = (key, code, keyCode) => new KeyboardEvent("", {{ key, code, keyCode }});
      tip.keydown(k("Control", "ControlLeft", 17)); tip.keydown(k("Shift", "ShiftLeft", 16)); tip.keydown(k("L", "KeyL", 76)); tip.keyup(k("L", "KeyL", 76)); tip.keyup(k("Shift", "ShiftLeft", 16)); tip.keyup(k("Control", "ControlLeft", 17));
      await until(async () => await kept().info("{L}/second")); return [await folderOf("{L}/second"), !!(await kept().info("{L}/second"))]""")
    check("Ctrl+Shift+L saves the page in view, kept", r == [[1, "Read later", "Other bookmarks", 1], True], r)

    # the list, from the main menu's Bookmarks, with the test server down
    up["on"] = False
    r = js(f, """PanelUI.panel.state == "open" || await PanelUI.show(); await until(() => PanelUI.panel.state == "open"); document.getElementById("appMenu-bookmarks-button").click();
      const item = await until(() => document.getElementById("panelMenu_readLater")); await sleep(300); const label = item.getAttribute("label");
      const next = item.previousElementSibling?.id; const w = await pageCheck.watch(() => item.click(), page, 2000); await until(() => page()?.querySelectorAll("#list button").length == 3);
      const d = page(); const today = ChromeUtils.importESModule("chrome://browser/content/swiftletPage.mjs").shortDate(Date.now(), { time: false });
      return { today, label, next, url: gBrowser.currentURI.spec, title: d.title, w, rows: listed(), count: d.getElementById("count").textContent, views: [...d.querySelectorAll("#views button")].map(b => b.textContent + (b.getAttribute("aria-pressed") == "true" ? "!" : "")),
        selected: d.getElementById("title").textContent, state: d.getElementById("state").textContent, bar: bar(), style: pageCheck.style(d, { wide: true }) }""")
    ok = isinstance(r, dict)
    check("the main menu's Bookmarks: Read later right after Bookmarks page, one click to the list",
          ok and r["label"] == "Read later" and r["next"] == "panelMenu_bookmarksPage" and r["url"] == "about:bookmarks?view=later" and r["title"] == "Read later", r)
    today = r["today"] if ok else "?"
    want = [f"Tide tables | 127.0.0.1:{server.server_port} · {today} · 1 min read",
            f"A guide to mountain huts | 127.0.0.1:{server.server_port} · {today}",
            f"How rivers shape valleys | 127.0.0.1:{server.server_port} · {today} · {article_min} min read"]
    check("newest first, with title, site, date and reading time", ok and r["rows"] == want and r["count"] == "3 to read", ok and [r["rows"], r["count"]])
    check("All | Read later, one switch", ok and r["views"] == ["All", "Read later!"], ok and r["views"])
    check("the newest is shown: Open page, Mark as read, Remove, Text | Picture (text first)",
          ok and r["selected"] == "Tide tables" and r["bar"] == ["Open page*", "Mark as read", "Remove", "Text!", "Picture"]
          and r["state"] == f"Saved {today} · 1 min read · Kept: opens without the internet", ok and [r["bar"], r["state"]])
    check("the list: the shared page look (type, 32 px controls, contrast at least 4.5:1)", ok and r["style"] == [], ok and r["style"])
    check("the list: nothing appears and disappears while loading, no button jumps", ok and r["w"]["flashes"] == [] and r["w"]["moves"] == [], ok and r["w"])
    r = js(f, """await pick("How rivers shape valleys"); const d = page(); await until(() => /meander/.test(d.getElementById("text").textContent));
      const t = d.getElementById("text"), cs = d.defaultView.getComputedStyle(t);
      return { reader: t.classList.contains("reader"), shown: t.checkVisibility(), font: cs.fontSize, width: parseFloat(cs.maxWidth), last: /The last word is meander/.test(t.textContent),
        picture: d.getElementById("picture").hidden, heading: d.querySelector("#text .h")?.textContent }""")
    ok = isinstance(r, dict)
    check("with the site down a saved page opens: its kept text in a reading column", ok and r["reader"] and r["shown"] and r["last"] and r["font"] == "17px"
          and r["picture"] and r["heading"] == "How rivers shape valleys", r)
    shot(f, "readlater-list")
    r = js(f, """page().getElementById("asPicture").click(); await until(() => page().querySelector("#picture img")?.naturalWidth); return page().querySelectorAll("#picture img").length""")
    check("its picture too", isinstance(r, int) and r >= 1, r)
    up["on"] = True

    # read and unread
    r = js(f, f"""const d = page(); d.getElementById("read").click(); await until(() => d.getElementById("count").textContent == "2 to read, 1 read" && d.getElementById("read").textContent == "Mark as unread");
      const after = [listed(), d.getElementById("read").textContent, (await folderOf("{L}/article"))?.[1], d.querySelector("#list li.done span")?.textContent];
      d.getElementById("read").click(); await until(() => d.getElementById("count").textContent == "3 to read" && d.getElementById("read").textContent == "Mark as read");
      return [after, (await folderOf("{L}/article"))?.[1]]""")
    ok = isinstance(r, list)
    check("Mark as read: moves below a quiet Read line, into the folder Read", ok and r[0][0][-2:] == ["-Read", want[2]] and r[0][1] == "Mark as unread"
          and r[0][2] == "Read" and r[0][3] == "How rivers shape valleys", r)
    check("Mark as unread: back on top among the unread", ok and r[1] == "Read later", r)
    js(f, """const d = page(); await pick("How rivers shape valleys"); d.getElementById("read").click(); await until(() => d.getElementById("count").textContent == "2 to read, 1 read");""")
    if pictures:
        shot(f, "readlater-list-read")

    # remove and undo, also of the kept copy
    r = js(f, f"""const d = page(); await pick("How rivers shape valleys"); const guid = (await PlacesUtils.bookmarks.fetch({{ url: "{L}/article" }})).guid;
      d.getElementById("drop").click(); await until(() => !d.getElementById("removed").hidden); await sleep(300);
      const gone = [listed().length, d.getElementById("removedText").textContent, d.activeElement?.id, await folderOf("{L}/article"), !!(await kept().info("{L}/article"))];
      d.getElementById("undo").click(); await until(() => listed().length == 4); await sleep(300);
      const back = await PlacesUtils.bookmarks.fetch({{ url: "{L}/article" }});
      return [gone, back?.guid == guid, (await folderOf("{L}/article"))?.[1], !!(await kept().info("{L}/article")), d.getElementById("removed").hidden, listed().at(-1)]""")
    ok = isinstance(r, list)
    check("Remove: gone from the list and from the bookmarks, with its kept copy; Removed and Undo, the focus on Undo",
          ok and r[0] == [2, "Removed “How rivers shape valleys”", "undo", None, False], r)
    check("Undo: the same bookmark is back where it was, with its kept copy", ok and r[1:5] == [True, "Read", True, True] and r[5] == want[2], r)

    # search
    r = js(f, """const d = page(); const find = async w => { const i = d.getElementById("find"); i.value = w; i.dispatchEvent(new d.defaultView.Event("input")); await sleep(500); return listed().filter(x => x[0] != "-").map(x => x.split(" | ")[0]); };
      return [await find("meander"), await find("tide"), await find("zzz"), d.getElementById("count").textContent, (await find("")).length]""")
    check("search finds words of the titles and inside the kept text", r == [["How rivers shape valleys"], ["Tide tables"], [], "0 to read", 3], r)

    # a link is kept when it is first opened from the list
    before = len(asked)
    r = js(f, f"""const d = page(); await pick("A guide to mountain huts"); const state = d.getElementById("state").textContent; const tabs = gBrowser.tabs.length;
      d.getElementById("open").click(); await until(async () => await kept().info("{L}/linked"), 20000);
      const out = [state, gBrowser.tabs.length - tabs, gBrowser.currentURI.spec, !!(await kept().info("{L}/linked"))]; gBrowser.removeTab(gBrowser.selectedTab); return out""")
    check("a saved link is kept when it is first opened from the list (opened in a new tab)",
          r == [f"Saved {today} · Not kept yet: it is kept when you open it", 1, f"{L}/linked", True], r)
    check("the link is fetched once, when it is opened", asked[before:].count("/linked") == 1, asked[before:])

    # All bookmarks still lists them as bookmarks; light and dark; narrow window
    r = js(f, """const d = page(); d.getElementById("viewAll").click(); await until(() => d.title == "Bookmarks" && d.getElementById("read").hidden); await sleep(300);
      return [d.getElementById("count").textContent, listed().length, bar()]""")
    check("All shows them as ordinary bookmarks, with the bookmark page's own buttons",
          isinstance(r, list) and r[0] == "3 bookmarks, 3 kept pages" and r[1] == 3 and "Mark as read" not in r[2], r)
    r = js(f, """const d = page(); d.getElementById("viewLater").click(); await until(() => d.title == "Read later" && !d.getElementById("read").hidden); await sleep(300);
      Services.prefs.setIntPref("ui.systemUsesDarkTheme", 1 - Services.prefs.getIntPref("ui.systemUsesDarkTheme", 0)); await sleep(800);
      const dark = d.defaultView.matchMedia("(prefers-color-scheme: dark)").matches; const style = pageCheck.style(d, { wide: true }); return [dark, style]""")
    check("the other colour scheme: the shared page look too", isinstance(r, list) and r[1] == [], r)
    shot(f, "readlater-list-" + ("dark" if r and r[0] else "light"))
    js(f, """Services.prefs.setIntPref("ui.systemUsesDarkTheme", 1 - Services.prefs.getIntPref("ui.systemUsesDarkTheme", 0)); await sleep(500);""")
    r = js(f, """window.resizeTo(520, 800); await sleep(800); const d = page(); const nav = d.querySelector("nav").getBoundingClientRect(), main = d.querySelector("main").getBoundingClientRect();
      const out = { gap: Math.round(main.top - nav.bottom), scrollW: d.documentElement.scrollWidth, clientW: d.documentElement.clientWidth, style: pageCheck.style(d, { wide: true }) }; return out""")
    check("narrow window: the page follows the list without a gap, nothing wider than the window",
          isinstance(r, dict) and 0 <= r["gap"] <= 1 and r["scrollW"] <= r["clientW"] and r["style"] == [], r)
    shot(f, "readlater-narrow")
    js(f, "window.resizeTo(1280, 800); await sleep(500);")

    # restart
    f.close()
    f = start(profile)
    r = js(f, LOADED)
    check("after a restart nothing of it is loaded before use", isinstance(r, list) and r[0] is False and r[1] != "" and r[2] == 1, r)
    up["on"] = False
    r = js(f, """gBrowser.selectedTab = gBrowser.addTrustedTab("about:bookmarks?view=later"); await until(() => page()?.querySelectorAll("#list button").length == 3); await sleep(300);
      await pick("How rivers shape valleys"); await until(() => /meander/.test(page().getElementById("text").textContent)); return [listed().length, page().getElementById("count").textContent]""")
    check("after a restart: the same list, the kept text opens without the site", r == [4, "2 to read, 1 read"], r)
    up["on"] = True
    check("only pages the person opened or saved were asked for", all(p in ("/article", "/links", "/linked", "/second", "/favicon.ico") for p in asked), sorted(set(asked)))
finally:
    f.close()
    server.shutdown()
print("PASS" if not bad else f"{bad} failure(s)")
sys.exit(1 if bad else 0)
