# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Import data > Firefox: everything (change import), with made-up profiles, headless.

  python -B test_import.py FIREFOX_FOLDER OFFICIAL_FOLDER [--pictures DIR]

The official Firefox makes a made-up profile (3 saved passwords, a bookmark, a cookie, a history
entry, a setting, an add-on: Mozilla's signed test add-on of tests/a/move). Beside it the made-up
Firefox folder has a profile with a hostile name, one with a very long name, one with letters the
Windows start file cannot read, one that the official Firefox holds open and keeps writing history
into (about 4 times a second), and broken lines in
profiles.ini. Swiftlet runs from a folder laid out as install.ps1 / install.sh lay it out (the
program and Python linked in, the real package files), with SWIFTLET_TEST_FIREFOX_DIR naming the
made-up folder, so nothing of this PC's own Firefox is looked at.

Clicked as a person clicks (mouse events at the place of each button): Settings > Import Data >
"Firefox: everything" > Import, then on about:import Copy, Open it, Use it as my main Swiftlet,
the undo, Copy all. The copy that "Open it" started is checked with the browser itself:
passwords, bookmark, cookie, history, setting and add-on. Also: the profile in use has Copy and the
note "open in Firefox now", Copy all copies it while Firefox writes (its databases pass SQLite's
check, its history arrives), after the last copy the page offers the profile used last as the main
one,
the names are text only, the main copy is what the start command opens (and undone again), a web
page cannot open, link, frame or fetch about:import, the import window from the Library (its own
window) has the choice too, and a Swiftlet that is not installed says how instead of failing.
Exit 1 if any check fails.
"""
import contextlib
import hashlib
import http.server
import json
import os
import pathlib
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

import psutil

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests/lib/harness"))
import ffbench_browser as fb  # noqa: E402

WIN = os.name == "nt"
EXE = "firefox.exe" if WIN else "firefox"
build = pathlib.Path(sys.argv[1]).resolve()
official = pathlib.Path(sys.argv[2]).resolve() / EXE
PICTURES = pathlib.Path(sys.argv[sys.argv.index("--pictures") + 1]) if "--pictures" in sys.argv else None
bad = 0
sys.stdout.reconfigure(errors="backslashreplace")


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail not in ('', None) and not ok else ''}", flush=True)
    return ok


NET = {"network.proxy.type": 1, "network.proxy.http": "127.0.0.1", "network.proxy.http_port": 9,
       "network.proxy.ssl": "127.0.0.1", "network.proxy.ssl_port": 9, "network.proxy.failover_direct": False,
       "network.proxy.no_proxies_on": "", "network.proxy.allow_hijacking_localhost": False,
       "browser.shell.checkDefaultBrowser": False, "termsofuse.bypassNotification": True,
       "browser.aboutwelcome.enabled": False, "browser.startup.page": 0}

# Helpers run in the browser (chrome scope). click() is a real mouse press and release at the
# middle of the element, through the page's own hit testing.
LIB = r"""
const sleep = t => new Promise(r => setTimeout(r, t));
const until = async (f, ms = 20000) => { for (let i = 0; i < ms / 100; i++) { try { const v = await f(); if (v) return v; } catch (e) {} await sleep(100); } return null; };
const click = async el => {
  el.scrollIntoView({ block: "center" });
  await sleep(50);
  const r = el.getBoundingClientRect(), win = el.ownerDocument.defaultView;
  const x = r.left + r.width / 2, y = r.top + r.height / 2;
  win.synthesizeMouseEvent("mousedown", x, y, { button: 0, buttons: 1, clickCount: 1 });
  win.synthesizeMouseEvent("mouseup", x, y, { button: 0, buttons: 0, clickCount: 1 });
};
const W = () => Services.wm.getMostRecentWindow("navigator:browser");
const importTab = () => W().gBrowser.tabs.find(t => t.linkedBrowser.currentURI.spec == "about:import");
const page = () => importTab()?.linkedBrowser.contentDocument;
const rows = () => [...page().querySelectorAll("#list li")].map(li => ({
  name: li.querySelector(".name").textContent, text: li.textContent,
  buttons: [...li.querySelectorAll("button")].map(b => b.textContent) }));
const rowOf = name => [...page().querySelectorAll("#list li")].find(li => li.querySelector(".name").textContent == name);
const button = (name, label) => [...rowOf(name).querySelectorAll("button")].find(b => b.textContent == label);
const idle = () => until(() => page() && page().getElementById("working").hidden && page().getElementById("list").getAttribute("aria-busy") != "true" && page().querySelector("#list li, #actions:not([hidden])") && page().getElementById("message").textContent, 180000);
const message = () => page().getElementById("message").textContent;
"""
LIB = (ROOT / "tests/lib/pagecheck.js").read_text(encoding="utf-8") + LIB   # change pagetidy


def js(f, body, timeout=60):
    src = ("const done = arguments[arguments.length - 1];" + LIB +
           "(async () => {" + body + "})().then(done, e => done({ error: String(e) + ' ' + e.stack }));")
    r = f.chrome(src, asynchronous=True, timeout=timeout)
    if isinstance(r, dict) and "error" in r:
        print("  browser error:", r["error"][:1500])
    return r


MAKE = r"""
const { PlacesUtils } = ChromeUtils.importESModule("resource://gre/modules/PlacesUtils.sys.mjs");
const { AddonManager } = ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
for (let i = 0; i < 3; i++) {
  const l = Cc["@mozilla.org/login-manager/loginInfo;1"].createInstance(Ci.nsILoginInfo);
  l.init(`https://site${i}.example`, `https://site${i}.example`, null, "user" + i, "made-up-" + i, "", "");
  await Services.logins.addLoginAsync(l);
}
// A new Firefox profile loads its default bookmarks in the background and replaces all bookmarks then.
const defaults = await until(async () => (await PlacesUtils.bookmarks.fetch({ parentGuid: PlacesUtils.bookmarks.menuGuid, index: 0 }))?.title);
await PlacesUtils.bookmarks.insert({ parentGuid: PlacesUtils.bookmarks.toolbarGuid, url: "https://bookmark.example/", title: "Made-up bookmark" });
await PlacesUtils.history.insert({ url: "https://visited.example/", visits: [{ date: new Date() }] });
Services.cookies.add(".site1.example", "/", "signedin", "yes", true, true, false, Date.now() + 864e6, {}, Ci.nsICookie.SAMESITE_LAX, Ci.nsICookie.SCHEME_HTTPS);
Services.prefs.setStringPref("intl.accept_languages", "fa, en");
const inst = await AddonManager.getInstallForFile(await IOUtils.getFile(XPI));
await inst.install();
await sleep(1000);
Services.prefs.savePrefFile(null);
return { addon: inst.state, defaults };
"""

LOOK = r"""
const { PlacesUtils } = ChromeUtils.importESModule("resource://gre/modules/PlacesUtils.sys.mjs");
const { AddonManager } = ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
const L = (await Services.logins.getAllLogins()).filter(l => l.origin.startsWith("https://site"));
const ad = (await AddonManager.getAddonsByTypes(["extension"])).find(a => a.id == "amosigned-xpi@tests.mozilla.org");
return {
  passwords: L.filter(l => l.password == "made-up-" + l.username.slice(4)).length,
  bookmark: !!(await PlacesUtils.bookmarks.fetch({ url: "https://bookmark.example/" })),
  history: await PlacesUtils.history.hasVisits("https://visited.example/"),
  cookie: Services.cookies.getCookiesFromHost("site1.example", {}).map(c => c.name + "=" + c.value).join(),
  setting: Services.prefs.getStringPref("intl.accept_languages"),
  addon: ad ? [ad.isActive, ad.signedState > 0].join() : "missing",
};
"""

HOSTILE = '<img src=x onerror="window.hit=1"><b>Bold</b> "Q" &amp; \u202eRTL'
LONG = "Long " + "name " * 70
ODD = "R&D \u06a9\u0627\u0631"


def digest(d):
    return {p.relative_to(d).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in d.rglob("*") if p.is_file()}


def link(at, to):
    """A folder link: a junction on Windows (no rights needed), a symbolic link on Linux."""
    if WIN:
        subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(at), str(to)], check=True, capture_output=True)
    else:
        at.symlink_to(to, target_is_directory=True)


def unlink(at):
    """Removes only the link, never what it points to."""
    if at.is_symlink() or (WIN and os.path.isjunction(at)):
        os.rmdir(at) if WIN else at.unlink()


def place_browser(at):
    """The tested browser at another place."""
    if WIN:
        link(at, build)
        links.append(at)
    else:   # a real folder, as install.sh makes it: Linux names a linked program by its real place
        shutil.copytree(build, at, symlinks=True)


def browsers_with(profile):
    """Running main browser processes started with this profile folder."""
    found = []
    for p in psutil.process_iter(["cmdline"]):
        c = p.info["cmdline"] or []
        if any(os.path.normcase(a) == os.path.normcase(str(profile)) for a in c) and "-contentproc" not in c:
            found.append(p)
    return found


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = (b"<!doctype html><title>web</title><a id=a href='about:import'>import</a>"
                b"<button id=o onclick=\"try{tries.push('open:'+!!window.open('about:import'))}catch(e){tries.push('open:'+e.name)}\">open</button>"
                b"<iframe id=f src='about:import'></iframe><script>window.tries=[];"
                b"fetch('about:import').then(()=>tries.push('fetch:ok'),e=>tries.push('fetch:'+e.name));"
                b"</script>")
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


tmp = pathlib.Path(tempfile.mkdtemp(prefix="import-")).resolve()
target = tmp / "Swiftlet"
links = []
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
threading.Thread(target=server.serve_forever, daemon=True).start()
try:
    # ---- the made-up Firefox folder
    ff = tmp / "Firefox"
    xpi = tmp / "amosigned.xpi"
    shutil.copyfile(ROOT / "tests/a/move/amosigned.xpi", xpi)
    leaves = {"Work": "ab12.work", HOSTILE: "cd34.hostile", LONG: "ef56.long", ODD: f"gh78.{ODD}", "In use": "ij90.inuse"}
    for leaf in leaves.values():
        (ff / "Profiles" / leaf).mkdir(parents=True)
    work = ff / "Profiles" / leaves["Work"]
    f = fb.Firefox(official, work, NET, True)
    try:
        f.start()
        f.wait_for_idle_startup()
        made = js(f, f"const XPI = {json.dumps(str(xpi))};" + MAKE, timeout=90)
    finally:
        f.close()
        (work / "user.js").unlink(missing_ok=True)
    # The remote-control port of this test must not come along: a browser that Swiftlet starts inherits
    # remote control here (never outside a test), and closes itself when that port is taken. 0: any free port.
    text = (work / "prefs.js").read_text(encoding="utf-8")
    (work / "prefs.js").write_text(re.sub(r'(user_pref\("marionette\.port", )\d+', r"\g<1>0", text), encoding="utf-8", newline="")
    check("made-up profile made with the official Firefox", isinstance(made, dict) and "error" not in made and made.get("defaults"), made)
    with contextlib.closing(sqlite3.connect(work / "places.sqlite")) as c:
        there = c.execute("SELECT count(*) FROM moz_bookmarks WHERE title = 'Made-up bookmark'").fetchone()[0]
    check("the bookmark is in Firefox's own profile before the copy", there == 1, there)
    for name in (HOSTILE, LONG, ODD):
        (ff / "Profiles" / leaves[name] / "prefs.js").write_text('user_pref("browser.startup.page", 3);\n')
    ini = "garbage line without a section\n[General]\nStartWithLastProfile=1\n\n"
    for i, (name, leaf) in enumerate(leaves.items()):
        ini += f"[Profile{i}]\nName={name}\nIsRelative=1\nPath=Profiles/{leaf}\n\n"
    ini += "[Profile7]\nName=gone\nIsRelative=1\nPath=Profiles/does-not-exist\n\n[Profile8]\nName=no path\n\n[Profile9\n"
    (ff / "profiles.ini").write_text(ini, encoding="utf-8")
    before = digest(ff / "Profiles" / leaves["Work"])

    # ---- a Swiftlet folder laid out as the installers lay it out
    target.mkdir()
    place_browser(target / "firefox")
    pkg = target / "package"
    (pkg / "patches").mkdir(parents=True)
    for n in ("move.py", "move.ps1"):
        shutil.copyfile(ROOT / "tools/pack" / n, pkg / n)
    for p in (ROOT / "patches").glob("*/change.patch"):
        shutil.copyfile(p, pkg / "patches" / f"{p.parent.name}.patch")
    prof = tmp / "Swiftlet profile"
    prof.mkdir()
    store = tmp / "Swiftlet profile from Firefox"
    shortcuts = tmp / "shortcuts"
    shortcuts.mkdir()
    if WIN:
        link(target / "python", pathlib.Path(sys.base_prefix))
        links.append(target / "python")
        (target / "profile-folder.txt").write_text(str(prof), encoding="ascii")
        for n in ("Swiftlet.cmd",):
            shutil.copyfile(ROOT / "tools/pack/win" / n, target / n)
        shutil.copyfile(ROOT / "brand/brand.json", target / "Swiftlet.ico")   # only its path is used
    else:
        home = tmp / "home"
        (home / ".local/bin").mkdir(parents=True)
        (home / ".local/share/applications").mkdir(parents=True)
        launcher, desktop = home / ".local/bin/swiftlet", home / ".local/share/applications/swiftlet.desktop"
        launcher.write_text((ROOT / "tools/pack/linux/swiftlet").read_text().replace("@PROGRAM@", str(target)).replace("@PROFILE@", str(prof)))
        launcher.chmod(0o755)
        desktop.write_text((ROOT / "tools/pack/linux/swiftlet.desktop").read_text().replace("@LAUNCHER@", str(launcher)))
        (target / "install.json").write_text(json.dumps({
            "madeBy": "Swiftlet install.sh", "program": str(target), "profile": str(prof), "launcher": str(launcher),
            "desktop": str(desktop), "python": sys.executable}))
    os.environ["SWIFTLET_TEST_FIREFOX_DIR"] = str(ff)
    os.environ["SWIFTLET_TEST_SHORTCUT_DIR"] = str(shortcuts)

    held = fb.Firefox(official, ff / "Profiles" / leaves["In use"], NET, True)
    held.start()
    sw = fb.Firefox(target / "firefox" / EXE, prof, {**NET, "browser.migrate.content-modal.about-welcome-behavior": "default"}, True)
    opened = None
    try:
        sw.start()
        sw.wait_for_idle_startup()
        # As on a PC whose only other browser is Firefox: the window must still open with our choice.
        r = js(sw, r"""
const { MigrationUtils } = ChromeUtils.importESModule("moz-src:///browser/components/migration/MigrationUtils.sys.mjs");
Object.defineProperty(MigrationUtils, "availableMigratorKeys", { configurable: true, get: () => [] });
return MigrationUtils.availableMigratorKeys.length;
""")
        check("(no other browser is offered to the import window)", r == 0, r)
        r = js(sw, r"""
const w = W();
w.openPreferences("paneGeneral");
const pref = await until(() => { const d = w.gBrowser.selectedBrowser.contentDocument; return d?.readyState == "complete" && d.location.href.startsWith("about:preferences") && d; });
const deep = (root, id) => root.getElementById?.(id) || [...root.querySelectorAll("*")].map(e => e.shadowRoot && deep(e.shadowRoot, id)).find(Boolean);
const b = await until(() => { const x = deep(pref, "data-migration"); return x && x.getBoundingClientRect().height && x; });
if (!b) return { error: "no Import Data button" };
await click(b.buttonEl ?? b);
const wiz = await until(() => pref.querySelector("migration-wizard")?.shadowRoot?.querySelector("div[name='page-selection'] panel-list panel-item, panel-list panel-item") && pref.querySelector("migration-wizard"));
if (!wiz) return { error: "the import window did not open" };
await until(() => wiz.shadowRoot.querySelector("#migrator-name")?.textContent.trim());
const items = [...(wiz.shadowRoot.querySelector("panel-list") ?? pref.querySelector("panel-list")).querySelectorAll("panel-item")].map(i => i.displayName);
const first = wiz.shadowRoot.querySelector("#migrator-name").textContent;
const note = wiz.shadowRoot.querySelector(".everything-note");
const noteShown = !!note && note.getBoundingClientRect().height > 0;
const details = wiz.shadowRoot.querySelector(".resource-selection-details").getBoundingClientRect().height;
await click(wiz.shadowRoot.querySelector("#import"));
const tab = await until(importTab);
await idle();
return { items, first, noteShown, details, tab: !!tab, selected: W().gBrowser.selectedTab == tab,
         dialogOpen: pref.getElementById("migrationWizardDialog").open };
""", timeout=240)
        check("Settings > Import Data: the first choice is \"Firefox: everything\"", r.get("first") == "Firefox: everything" and (r.get("items") or [None])[0] == "Firefox: everything", r)
        check("the choice says in one line what comes along, no tick boxes", r.get("noteShown") and r.get("details") == 0, r)
        check("Import opens about:import in a tab and closes the import window", r.get("tab") and r.get("selected") and r.get("dialogOpen") is False, r)

        r = js(sw, r"""
await idle();
const d = page();
return { rows: rows(), hit: !!d.defaultView.wrappedJSObject.hit, tags: [...d.querySelectorAll("#list img, #list b, #list script")].length,
         overflow: d.documentElement.scrollWidth - d.documentElement.clientWidth, message: message(),
         what: d.getElementById("what").textContent, copyAll: !d.getElementById("copyAll").hidden };
""")
        names = [x["name"] for x in r.get("rows", [])]
        check("the page lists the 5 profiles that were used, by name; broken lines do no harm", sorted(n.strip() for n in names) == sorted(n.strip() for n in leaves), names)
        check("it says what comes along and that Firefox keeps everything",
              all(w in r.get("what", "") for w in ("Passwords", "bookmarks", "history", "website sign-ins", "add-ons", "settings", "open tabs", "Firefox keeps everything")), r.get("what"))
        check("a hostile profile name is shown as text only", HOSTILE in names and r.get("tags") == 0 and not r.get("hit"), r)
        check("names are kept apart from the text around them (writing direction)", js(sw, "return page().defaultView.getComputedStyle(page().querySelector('#list .name')).unicodeBidi;") == "isolate")
        check("a very long name wraps (no sideways scrolling)", LONG.strip() in [n.strip() for n in names] and r.get("overflow", 1) <= 0, r.get("overflow"))
        inuse = next((x for x in r.get("rows", []) if x["name"] == "In use"), {})
        check("the profile Firefox holds open has a Copy button and the quiet note \"open in Firefox now\"",
              "open in Firefox now" in inuse.get("text", "") and "Copy" in inuse.get("buttons", [])
              and "Close Firefox" not in inuse.get("text", ""), inuse)
        # change pagetidy: one name, plain words, one date style, the shared look, no flash
        r = js(sw, r"""
const w = await pageCheck.watch(() => importTab().linkedBrowser.reload(), page, 6000);
await idle();
return { w, h1: page().querySelector("h1").textContent, title: page().title, message: message(), style: pageCheck.style(page()),
         used: [...page().querySelectorAll("#list .who .quiet")].map(e => e.textContent) };
""", timeout=120)
        check("one name: the tab and the heading say Copy from Firefox", r.get("h1") == "Copy from Firefox" and r.get("title") == "Copy from Firefox", r)
        check("it asks to choose a Firefox profile", r.get("message") == "Choose a Firefox profile.", r.get("message"))
        check("last use as a day and month, not as YYYY-MM-DD", bool(r.get("used")) and all(re.match(r"last used \S", u) and not re.search(r"\d{4}-\d\d-\d\d", u) for u in r.get("used", [])), r.get("used"))
        check("the shared page look (width, type, buttons, secondary text, language, main area)", r.get("style") == [], r.get("style"))
        check("nothing appears and disappears while it loads, no button jumps", r.get("w", {}).get("flashes") == [] and r.get("w", {}).get("moves") == [], r.get("w"))

        if PICTURES:
            PICTURES.mkdir(parents=True, exist_ok=True)
        r = js(sw, r"""
await click(page().getElementById("again"));
await sleep(200); await idle();
await click(button("Work", "Copy"));
await until(() => !page().getElementById("working").hidden, 5000);
const working = message();
await idle();
return { working, message: message(), row: rows().find(x => x.name == "Work") };
""", timeout=300)
        check("Copy shows that it is working", "Copying" in r.get("working", ""), r)
        check("after Copy: \"Copied\" with Open it and Use it as my main Swiftlet",
              "Copied" in r.get("row", {}).get("text", "") and {"Open it", "Use it as my main Swiftlet"} <= set(r.get("row", {}).get("buttons", [])), r)
        copy = store / leaves["Work"]
        check("the copy is in the copies folder under the same folder name", (copy / "prefs.js").is_file())
        check("Firefox's profile is unchanged, byte for byte", digest(ff / "Profiles" / leaves["Work"]) == before)
        if WIN:
            check("the copy has its own shortcut \"Swiftlet Work\" (desktop and Start menu)", (shortcuts / "Swiftlet Work.lnk").is_file(), sorted(os.listdir(shortcuts)))
        else:
            check("the copy has its own start command and menu entry", (home / ".local/bin/swiftlet-work").is_file()
                  and (home / ".local/share/applications/swiftlet-work.desktop").is_file()
                  and "main copy" not in (home / ".local/bin/swiftlet-work").read_text(), sorted(os.listdir(home / ".local/bin")))
        if PICTURES:
            for scheme, value in (("light", 1), ("dark", 0)):
                sw.chrome(f'Services.prefs.setIntPref("layout.css.prefers-color-scheme.content-override", {value}); return 1;')
                time.sleep(0.8)
                png = sw.chrome(r"""
const b = Services.wm.getMostRecentWindow("navigator:browser").gBrowser.tabs.find(t => t.linkedBrowser.currentURI.spec == "about:import").linkedBrowser;
const w = b.contentWindow; const c = w.document.createElement("canvas");
const m = w.document.querySelector("main").getBoundingClientRect();
const left = Math.max(0, Math.floor(m.left) - 24);
c.width = Math.ceil(m.width) + 48; c.height = Math.min(Math.ceil(m.bottom) + 24, 1000);
const x = c.getContext("2d"); x.drawWindow(w, left, 0, c.width, c.height, "rgb(255,255,255)");
return c.toDataURL("image/png");""")
                import base64
                (PICTURES / f"import-{scheme}.png").write_bytes(base64.b64decode(png.split(",", 1)[1]))
            sw.chrome('Services.prefs.clearUserPref("layout.css.prefers-color-scheme.content-override"); return 1;')

        r = js(sw, r"""
await click(button("Work", "Open it"));
await sleep(300);
return { message: message() };
""")
        check("Open it says so", "opens in its own window" in r.get("message", ""), r)
        for _ in range(450):
            found = browsers_with(copy)
            if found:
                break
            time.sleep(0.1)
        opened = found[0] if found else None
        check("Open it starts Swiftlet with the copy", opened is not None and pathlib.Path(opened.exe()).name.lower() in (EXE.lower(), "firefox-bin"))   # Linux: firefox-bin
        lock = copy / ("parent.lock" if WIN else ".parentlock")
        for _ in range(300):
            if lock.exists() or not opened:
                break
            time.sleep(0.1)
        time.sleep(3)
        running = browsers_with(copy)      # looked up again: one that ends by itself is a failure
        check("it keeps running", len(running) >= 1)
        for b in running:
            with contextlib.suppress(psutil.NoSuchProcess):   # a helper process ends by itself with the main one
                for p in [b, *b.children(recursive=True)]:
                    with contextlib.suppress(psutil.NoSuchProcess):
                        p.kill()
        psutil.wait_procs(running, timeout=20)
        opened = None

        r = js(sw, r"""
await click(button("Work", "Use it as my main Swiftlet"));
await sleep(200); await idle();
const d = page();
return { message: message(), row: rows().find(x => x.name == "Work"), banner: d.getElementById("mainNote").hidden ? "" : d.getElementById("mainNote").textContent };
""", timeout=120)
        check("Use it as my main Swiftlet: said, marked, undo and restart offered",
              "opens with" in r.get("message", "") and "Your main Swiftlet" in r.get("row", {}).get("text", "")
              and "Restart Swiftlet with it" in r.get("row", {}).get("buttons", []) and "Use the former profile again" in r.get("banner", "")
              and "AI apps" in r.get("banner", ""), r)
        check("the copies folder names it as the main one", (store / "main.txt").read_text() == leaves["Work"])
        if WIN:
            probe = target / "Swiftlet probe.cmd"
            text = (target / "Swiftlet.cmd").read_bytes().decode()
            start = 'start "" "%HERE%firefox\\firefox.exe" -profile "%PROFILE_DIR%"%ARGS%'
            own = 'start "" "%HERE%firefox\\swiftlet.exe" -profile "%PROFILE_DIR%"%ARGS% && exit /b 0'
            check("(the start file has the lines the probe replaces)", start in text and own in text)
            probe.write_bytes(text.replace(own, "echo PROFILE=%PROFILE_DIR%& exit /b 0").replace(start, "echo PROFILE=%PROFILE_DIR%").encode())
            (target / "firefox-folder.txt").write_text(str(build), encoding="ascii")
            run = lambda *a: subprocess.run(f'cmd /d /s /c ""{probe}"{"".join(f' "{x}"' for x in a)}"', capture_output=True, text=True, timeout=60).stdout
            check("the start file opens the main copy", f"PROFILE={copy}" in run(), run())
            check("an explicit -profile still wins (the copies' own shortcuts)", f"PROFILE={prof}" in run("-profile", str(prof)))
        else:
            fake = tmp / "fakeprog"
            (fake / "firefox").mkdir(parents=True)
            (fake / "firefox/firefox").write_text('#!/bin/sh\necho "ARGS $*"\n')
            (fake / "firefox/firefox").chmod(0o755)
            probe = tmp / "probe.sh"
            probe.write_text((ROOT / "tools/pack/linux/swiftlet").read_text().replace("@PROGRAM@", str(fake)).replace("@PROFILE@", str(prof)))
            run = lambda: subprocess.run(["sh", str(probe), "https://x.example/"], capture_output=True, text=True, timeout=60).stdout
            check("the start command (and links from other programs) open the main copy", f"--profile {copy} https://x.example/" in run(), run())

        r = js(sw, r"""
await click(page().getElementById("undoMain"));
await sleep(200); await idle();
return { message: message(), banner: !page().getElementById("mainNote").hidden, row: rows().find(x => x.name == "Work") };
""", timeout=120)
        check("undo: the former profile is the main one again", not (store / "main.txt").exists() and not r.get("banner")
              and "former profile" in r.get("message", "") and "Use it as my main Swiftlet" in r.get("row", {}).get("buttons", []), r)
        if WIN:
            check("the start file opens the former profile again", f"PROFILE={prof}" in run())
        else:
            check("the start command opens the former profile again", f"--profile {prof} " in run(), run())
        check("the former profile is kept", prof.is_dir() and (prof / "prefs.js").exists())

        written = js(held, r"""
const { PlacesUtils } = ChromeUtils.importESModule("resource://gre/modules/PlacesUtils.sys.mjs");
const w = W(); w.madeUpWrites = 0;
const write = async () => { await PlacesUtils.history.insert({ url: `https://w${w.madeUpWrites}.example/`, visits: [{ date: new Date() }] }); w.madeUpWrites++; };
w.madeUpWriter = w.setInterval(() => write().catch(() => {}), 250);
await until(() => w.madeUpWrites >= 8);
return w.madeUpWrites;
""")
        r = js(sw, r"""
await click(page().getElementById("copyAll"));
await until(() => /Copying 1 of/.test(message()), 10000);
const working = message();
await idle();
const offer = page().getElementById("lastOffer");
return { working, message: message(), rows: rows(), offer: offer.hidden ? "" : offer.textContent,
         offerButtons: [...offer.querySelectorAll("button")].map(b => b.textContent) };
""", timeout=400)
        ca = r
        js(held, 'W().clearInterval(W().madeUpWriter); return 1;')
        check("Copy all copies the others one after another, the one open in Firefox too",
              "Copying 1 of 4" in r.get("working", "") and "Copied 4 of 4" in r.get("message", ""), r)
        live = store / leaves["In use"]
        quick = {}
        for p in sorted(live.glob("*.sqlite")):
            with contextlib.closing(sqlite3.connect(p)) as c:
                quick[p.name] = c.execute("PRAGMA quick_check").fetchone()[0]
        with contextlib.closing(sqlite3.connect(live / "places.sqlite")) as c:
            arrived = c.execute("SELECT count(*) FROM moz_places WHERE url LIKE 'https://w%.example/' AND visit_count > 0").fetchone()[0]
        check("the copy of the open profile: its databases pass SQLite's check, the history written before arrived",
              "places.sqlite" in quick and set(quick.values()) == {"ok"} and isinstance(written, int) and arrived >= written,
              [quick, written, arrived])
        check("after the last copy: one button makes the profile used last the main one",
              "All your Firefox profiles are copied" in r.get("offer", "") and "\u201c\u2068In use\u2069\u201d" in r.get("offer", "")
              and r.get("offerButtons") == ["Use it as my main Swiftlet"], r.get("offer"))
        r = js(sw, r"""
await click(page().getElementById("lastMain"));
await sleep(200); await idle();
const d = page();
return { message: message(), offer: !d.getElementById("lastOffer").hidden, banner: d.getElementById("mainNote").hidden ? "" : d.getElementById("mainNote").textContent };
""", timeout=120)
        check("that button makes it the main one", (store / "main.txt").exists() and (store / "main.txt").read_text() == leaves["In use"]
              and "In use" in r.get("banner", "") and not r.get("offer"), r)
        r = js(sw, r"""
await click(page().getElementById("undoMain"));
await sleep(200); await idle();
return { message: message() };
""", timeout=120)
        check("(and undone again)", not (store / "main.txt").exists(), r)
        held.close()
        held = None
        odd = next((x for x in ca.get("rows", []) if x["name"] == ODD), {})
        check("a folder name the start file cannot read: no main button, Open it works", "Open it" in odd.get("buttons", []) and "Use it as my main Swiftlet" not in odd.get("buttons", []), odd)
        if WIN:
            lnks = sorted(os.listdir(shortcuts))
            check("shortcut names of odd profile names are made safe and short", len(lnks) == 5 and all(
                n.endswith(".lnk") and len(n) <= 80 and not any(c in n for c in '<>"\u202e') for n in lnks), lnks)

            # the same without a window: move.ps1 -Choose, into another Swiftlet folder's store
            other = tmp / "Other"
            other.mkdir()
            for n in ("package", "python", "firefox"):
                link(other / n, target / n)
                links.append(other / n)
            (other / "profile-folder.txt").write_text(str(tmp / "Other profile"), encoding="ascii")
            r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(other / "package/move.ps1"), "-Target", str(other),
                                "-Choose", "Work", "-FirefoxDir", str(ff), "-DesktopDir", str(shortcuts), "-StartMenuDir", str(shortcuts)],
                               capture_output=True, text=True, timeout=120)
            check("move.ps1 -Choose copies the named profile without a window", r.returncode == 0 and "Copied: Work." in r.stdout
                  and (tmp / "Other profile from Firefox" / leaves["Work"] / "places.sqlite").is_file(), r.stdout[-500:] + r.stderr[-500:])

        # a web page cannot open, link to, frame or fetch about:import (clicked for real, so a
        # popup blocker is not what stops it)
        site = f"http://127.0.0.1:{server.server_port}/web"
        r = js(sw, f"const SITE = {json.dumps(site)};" + r"""
const w = W();
const t = w.gBrowser.addTab(SITE, { triggeringPrincipal: Services.scriptSecurityManager.createNullPrincipal({}) });
w.gBrowser.selectedTab = t;
await until(() => t.linkedBrowser.currentURI.spec == SITE && !t.linkedBrowser.webProgress.isLoadingDocument);
await sleep(1000);
return 1;
""")
        handles = sw.protocol.call("WebDriver:GetWindowHandles")
        handles = handles.get("value", handles) if isinstance(handles, dict) else handles
        for h in handles:
            sw.protocol.call("WebDriver:SwitchToWindow", {"handle": h})
            if sw.script("return location.href") == site:
                break
        for sel in ("#o", "#a"):
            el = sw.protocol.call("WebDriver:FindElement", {"using": "css selector", "value": sel})
            el = el.get("value", el)
            sw.protocol.call("WebDriver:ElementClick", {"id": list(el.values())[0]})
            time.sleep(1.5)
        tries = sw.script("return window.tries")
        r = js(sw, f"const SITE = {json.dumps(site)};" + r"""
const w = W();
const t = w.gBrowser.tabs.find(x => x.linkedBrowser.currentURI.spec == SITE);
const frame = t?.linkedBrowser.browsingContext.children[0]?.currentWindowGlobal;
return { url: t?.linkedBrowser.currentURI.spec, tabs: w.gBrowser.tabs.map(x => x.linkedBrowser.currentURI.spec),
         frame: frame ? [frame.documentURI?.spec, frame.documentPrincipal.isSystemPrincipal] : null };
""")
        check("a web page's link and window.open (real clicks) do not open about:import",
              r.get("url") == site and r.get("tabs", []).count("about:import") == 1, r)
        check("a web page cannot frame about:import", r.get("frame") is not None and r["frame"][0] != "about:import" and r["frame"][1] is False, r.get("frame"))
        check("a web page's fetch of about:import fails", isinstance(tries, list) and tries and "fetch:ok" not in tries, tries)

        # the import window of the Library (its own window) has the choice too
        r = js(sw, r"""
const { MigrationUtils } = ChromeUtils.importESModule("moz-src:///browser/components/migration/MigrationUtils.sys.mjs");
const tabs = () => W().gBrowser.tabs.filter(t => t.linkedBrowser.currentURI.spec == "about:import").length;
W().gBrowser.removeTab(importTab());
MigrationUtils.showMigrationWizard(null, { entrypoint: MigrationUtils.MIGRATION_ENTRYPOINTS.PLACES });
const dlg = await until(() => [...Services.wm.getEnumerator(null)].find(x => x.location?.href == "chrome://browser/content/migration/migration-dialog-window.html" && x.document.readyState == "complete"));
if (!dlg) return { error: "no import window" };
const wiz = await until(() => { const x = dlg.document.querySelector("migration-wizard"); return x?.shadowRoot?.querySelector("#migrator-name")?.textContent.trim() && x; });
const first = wiz.shadowRoot.querySelector("#migrator-name").textContent;
await click(wiz.shadowRoot.querySelector("#import"));
await until(() => tabs() == 1);
await sleep(500);
return { first, tabs: tabs(), closed: dlg.closed };
""", timeout=120)
        check("the Library's import window: first choice Firefox: everything, Import opens about:import", r.get("first") == "Firefox: everything" and r.get("tabs") == 1 and r.get("closed"), r)
    finally:
        for b in (held, sw):
            if b:
                b.close()
        if opened:
            with contextlib.suppress(psutil.NoSuchProcess):
                opened.kill()

    # ---- the copy itself: what arrived
    got = None
    g = fb.Firefox(target / "firefox" / EXE, copy, NET, True)
    try:
        g.start()
        g.wait_for_idle_startup()
        got = js(g, LOOK, timeout=60)
    finally:
        g.close()
        (copy / "user.js").unlink(missing_ok=True)
    want = {"passwords": 3, "bookmark": True, "history": True, "cookie": "signedin=yes", "setting": "fa, en", "addon": "true,true"}
    for k, v in want.items():
        check(f"in the copy: {k}", isinstance(got, dict) and got.get(k) == v, got and got.get(k))

    # ---- a Swiftlet that is not installed says how
    plain = tmp / "plain profile"
    plain.mkdir()
    alone = tmp / "not installed" / "firefox"   # nothing beside it, also when the tested browser is an installed one
    alone.parent.mkdir()
    place_browser(alone)
    p2 = fb.Firefox(alone / EXE, plain, NET, True)
    try:
        p2.start()
        p2.wait_for_idle_startup()
        r = js(p2, r"""
W().switchToTabHavingURI("about:import", true, { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
await until(importTab);
await until(() => page()?.getElementById("working").hidden && message());
return { message: message(), rows: page().querySelectorAll("#list li").length };
""")
        check("not installed: the page says how, and copies nothing", "needs the installed Swiftlet" in r.get("message", "") and r.get("rows") == 0, r)
    finally:
        p2.close()
finally:
    server.shutdown()
    for l in links:
        unlink(l)
    if any(l.exists() for l in links):
        print("links left; not removing", tmp)
    else:
        shutil.rmtree(tmp, ignore_errors=True)
print(f"{bad} failed")
sys.exit(1 if bad else 0)
