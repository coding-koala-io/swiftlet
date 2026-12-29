# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""The Profiles button beside AI control (change profiles), with made-up profiles, headless.

  python -B test_profiles.py FIREFOX_FOLDER [--pictures DIR]

Swiftlet runs from a folder laid out as install.ps1 / install.sh lay it out (as in
tests/a/import), with its first profile empty. Made-up Firefox profiles are copied into
"<first profile> from Firefox" with the real copy program (move.py), which keeps their names in
names.json; beside them a copy made before names.json existed, an unfinished copy (.copying) and
a hostile name. Checked, clicked as a person clicks (mouse events at the middle of each item, and
keys through the browser's own key handling):
- the button stands right after AI control, also in a toolbar saved by an earlier Swiftlet, and is
  the only place (no row in the main menu); nothing of the feature is loaded after start, and
  opening the list starts no program;
- its list, open at the button, has the first profile and the copies that Firefox's own profile menu shows, with name, picture and colours, the one in use
  marked; Show more adds those Firefox hides; names.json of an earlier Swiftlet is brought up to
  date once; no unfinished copy; names as text only, plain rows: no other picture, no round corner,
  check-button roles for screen readers, arrow keys move through it;
- a click on a copy starts Swiftlet with that profile; Copy from Firefox… opens about:import;
- in a running copy: the button has the copy's colours and says "Profiles: Work"; Open Swiftlet with this profile writes main.txt (the start
  command's main copy), the undo removes it;
- move.py fills names.json again for copies made before, also when it is missing or broken;
- the empty first profile's new tab says "Your Firefox profiles are here:" with Open one, which
  opens the list at the button (at the main menu's button when the owner took it off the
  toolbar); a copy's new tab and a first profile with history do not.
Exit 1 if any check fails.
"""
import base64
import contextlib
import json
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

import psutil

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests/lib/harness"))
import ffbench_browser as fb  # noqa: E402

WIN = os.name == "nt"
build = pathlib.Path(sys.argv[1]).resolve()
EXE = "firefox" if not WIN else "swiftlet.exe" if (build / "swiftlet.exe").exists() else "firefox.exe"
PICTURES = pathlib.Path(sys.argv[sys.argv.index("--pictures") + 1]) if "--pictures" in sys.argv else None
MOVE = ROOT / "tools/pack/move.py"
VERSION = json.loads((ROOT / "upstream.json").read_text(encoding="utf-8"))["official"]["version"]
bad = 0
sys.stdout.reconfigure(errors="backslashreplace")

NET = {"network.proxy.type": 1, "network.proxy.http": "127.0.0.1", "network.proxy.http_port": 9,
       "network.proxy.ssl": "127.0.0.1", "network.proxy.ssl_port": 9, "network.proxy.failover_direct": False,
       "browser.shell.checkDefaultBrowser": False, "termsofuse.bypassNotification": True,
       "browser.aboutwelcome.enabled": False, "browser.startup.page": 0}
HOSTILE = '<img src=x onerror="window.hit=1"><b>Bold</b> "Q"'
VIEW = "PanelUI-swiftlet-profiles"
ITEM = "swiftlet-profiles-button"
MODULE = "moz-src:///browser/components/firefoximport/Profiles.sys.mjs"


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail not in ('', None) and not ok else ''}", flush=True)
    return ok


LIB = r"""
const sleep = t => new Promise(r => setTimeout(r, t));
const until = async (f, ms = 20000) => { for (let i = 0; i < ms / 100; i++) { try { const v = await f(); if (v) return v; } catch (e) {} await sleep(100); } return null; };
const click = async el => {
  el.scrollIntoView?.({ block: "center" });
  await sleep(50);
  const r = el.getBoundingClientRect(), win = el.ownerDocument.defaultView;
  const x = r.left + r.width / 2, y = r.top + r.height / 2;
  win.synthesizeMouseEvent("mousedown", x, y, { button: 0, buttons: 1, clickCount: 1 });
  win.synthesizeMouseEvent("mouseup", x, y, { button: 0, buttons: 0, clickCount: 1 });
};
const key = async (k, code = k) => {
  const tip = Cc["@mozilla.org/text-input-processor;1"].createInstance(Ci.nsITextInputProcessor);
  tip.beginInputTransactionForTests(W());
  const e = new (W().KeyboardEvent)("", { key: k, code });
  tip.keydown(e); tip.keyup(e);
  await sleep(150);
};
const W = () => Services.wm.getMostRecentWindow("navigator:browser");
const doc = () => W().document;
const shown = id => new Promise(res => { const f = e => { if (e.target.id == id) { W().removeEventListener("ViewShown", f, true); res(true); } }; W().addEventListener("ViewShown", f, true); });
const panel = () => doc().getElementById("PANEL")?.closest("panel");
const state = () => panel()?.state ?? "closed";
const closeMenu = async () => { panel()?.hidePopup(); await until(() => state() == "closed", 5000); };
const rows = () => [...doc().querySelectorAll(`#PANEL .swiftlet-profile`)];
const items = () => [...doc().getElementById("PANEL").querySelectorAll(".panel-subview-body toolbarbutton, .panel-subview-body description")].map(e => ({
  label: e.getAttribute("label") ?? e.textContent, checked: e.hasAttribute("checked"), disabled: e.disabled }));
const openProfiles = async () => {
  const s = shown("PANEL");
  await click(doc().getElementById("ITEM"));
  return (await Promise.race([s, sleep(5000)])) ? true : "the list did not open";
};
""".replace("PANEL", VIEW).replace("ITEM", ITEM)


def js(f, body, timeout=60):
    src = ("const done = arguments[arguments.length - 1];" + LIB +
           "(async () => {" + body + "})().then(done, e => done({ error: String(e) + ' ' + e.stack }));")
    r = f.chrome(src, asynchronous=True, timeout=timeout)
    if isinstance(r, dict) and "error" in r:
        print("  browser error:", r["error"][:1500])
    return r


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


def browsers_with(profile):
    """Running main browser processes started with this profile folder."""
    found = []
    for p in psutil.process_iter(["cmdline"]):
        with contextlib.suppress(psutil.Error):
            c = p.info["cmdline"] or []
            if any(os.path.normcase(a) == os.path.normcase(str(profile)) for a in c) and "-contentproc" not in c:
                found.append(p)
    return found


def stop(procs):
    """Ends the browsers this test started (and their own helper processes)."""
    for p in procs:
        with contextlib.suppress(psutil.Error):
            for c in [p, *p.children(recursive=True)]:
                with contextlib.suppress(psutil.Error):
                    c.kill()
    psutil.wait_procs(procs, timeout=20)


def programs_below(pid):
    """Names of the programs the browser started (copy program, PowerShell, Python)."""
    with contextlib.suppress(psutil.Error):
        return sorted({c.name().lower() for c in psutil.Process(pid).children(recursive=True)} - {EXE, "firefox-bin"})
    return []


def move(store, *args):
    r = subprocess.run([sys.executable, "-I", "-B", str(MOVE), *map(str, args), "--store", str(store)],
                       capture_output=True, text=True, timeout=120, input="")
    try:
        return json.loads(r.stdout.splitlines()[-1])
    except (IndexError, ValueError):
        return {"ok": False, "why": r.stdout[-300:] + r.stderr[-300:]}


tmp = pathlib.Path(tempfile.mkdtemp(prefix="profiles-")).resolve()
links, started = [], []
try:
    # ---- made-up Firefox profiles, copied with the real copy program
    ff = tmp / "Firefox"
    leaves = {"Work": "ab12cd34.work", "Home": "ef56gh78.home", HOSTILE: "ij90kl12.hostile"}
    ini = ""
    for i, (name, leaf) in enumerate(leaves.items()):
        (ff / "Profiles" / leaf).mkdir(parents=True)
        (ff / "Profiles" / leaf / "prefs.js").write_text('user_pref("browser.startup.page", 0);\n', encoding="utf-8")
        ini += f"[Profile{i}]\nName={name}\nIsRelative=1\nPath=Profiles/{leaf}\n\n"
    # as Firefox keeps them: Work, Home and the hostile one in the group of the profile it starts with (its own
    # profile menu shows these, with pictures and colours); an old one that its menu does not show
    leaves_hidden = {"Old and hidden": "op56qr78.hidden"}
    (ff / "Profiles" / leaves_hidden["Old and hidden"]).mkdir()
    (ff / "Profiles" / leaves_hidden["Old and hidden"] / "prefs.js").write_text("\n", encoding="utf-8")
    ini += (f"[Profile9]\nName=Old and hidden\nIsRelative=1\nPath=Profiles/{leaves_hidden['Old and hidden']}\n\n"
            f"[Install1234]\nDefault=Profiles/{leaves['Work']}\nLocked=1\n")
    (ff / "profiles.ini").write_text(ini, encoding="utf-8")
    looks = {"Work": ("briefcase", "rgb(0,31,43)", "rgb(97,220,233)"), "Home": ("heart", "rgb(41,11,15)", "rgb(255,160,170)"),
             HOSTILE: ("5a1b0c2d-0000-4000-8000-000000000001", "red;x:url(http://x.example)", "")}
    (ff / "Profile Groups").mkdir()
    with contextlib.closing(sqlite3.connect(ff / "Profile Groups" / "x1.sqlite")) as c:
        c.execute("CREATE TABLE Profiles (id INTEGER, path TEXT, name TEXT, avatar TEXT, themeId TEXT, themeFg TEXT, themeBg TEXT)")
        for i, (name, (avatar, back, front)) in enumerate(looks.items()):
            c.execute("INSERT INTO Profiles VALUES (?, ?, ?, ?, '', ?, ?)", (i, f"Profiles/{leaves[name]}", name, avatar, front, back))
        c.commit()
    expect = {leaves[n]: {k: v for k, v in zip(("name", "picture", "back", "front"), (n, *look)) if v} for n, look in looks.items()}
    expect[leaves_hidden["Old and hidden"]] = {"name": "Old and hidden", "other": True}

    target = tmp / "Swiftlet"
    target.mkdir()
    if WIN:
        link(target / "firefox", build)
        links.append(target / "firefox")
    else:   # a real folder, as install.sh makes it: Linux names a linked program by its real place
        shutil.copytree(build, target / "firefox", symlinks=True)
    pkg = target / "package"
    (pkg / "patches").mkdir(parents=True)
    for n in ("move.py", "move.ps1"):
        shutil.copyfile(ROOT / "tools/pack" / n, pkg / n)
    for p in (ROOT / "patches").glob("*/change.patch"):
        shutil.copyfile(p, pkg / "patches" / f"{p.parent.name}.patch")
    prof = tmp / "Swiftlet profile"
    prof.mkdir()
    store = tmp / "Swiftlet profile from Firefox"
    store.mkdir()
    if WIN:
        link(target / "python", pathlib.Path(sys.base_prefix))
        links.append(target / "python")
        (target / "profile-folder.txt").write_text(str(prof), encoding="ascii")
        (store / "made-by-install.ps1.txt").write_text("test", encoding="ascii")
    else:
        (target / "install.json").write_text(json.dumps({
            "madeBy": "Swiftlet install.sh", "program": str(target), "profile": str(prof),
            "launcher": str(tmp / "swiftlet"), "desktop": str(tmp / "swiftlet.desktop"), "python": sys.executable}))
    for name, leaf in {**leaves, **leaves_hidden}.items():
        r = move(store, "copy", "--from", ff / "Profiles" / leaf, "--patches", pkg / "patches", "--version", VERSION,
                 "--firefox-dir", ff)
        check(f"(made-up profile {name[:12]} copied)", r.get("ok"), r)
    names = json.loads((store / "names.json").read_text(encoding="utf-8"))
    check("the copy program keeps each copy's name, picture and colours in names.json, and which one Firefox's own list hides",
          names == expect, names)

    # names.json again for copies made before it existed, also when it is missing or broken
    (store / "names.json").unlink()
    move(store, "list", "--firefox-dir", ff)
    again = json.loads((store / "names.json").read_text(encoding="utf-8"))
    (store / "names.json").write_text("{broken", encoding="utf-8")
    listed = move(store, "list", "--firefox-dir", ff)
    fixed = json.loads((store / "names.json").read_text(encoding="utf-8"))
    check("names.json is made again by the next list, also from a broken one", again == names and fixed == names
          and isinstance(listed, list) and len(listed) == 4, [again, fixed])
    check("the hidden one is last in the list for the import page, and the only one marked",
          [p["other"] for p in listed] == [False] * 3 + [True], listed)
    old_style = {k: v["name"] for k, v in names.items()}        # names.json of an earlier Swiftlet: names only
    (store / "names.json").write_text(json.dumps(old_style), encoding="utf-8")
    check("names.json is written whole (no part file left)", not (store / "names.json.new").exists())

    # the browser's copy program looks only at the made-up Firefox folder (as in tests/a/import)
    os.environ["SWIFTLET_TEST_FIREFOX_DIR"] = str(ff)
    os.environ["SWIFTLET_TEST_SHORTCUT_DIR"] = str(tmp / "shortcuts")
    (tmp / "shortcuts").mkdir()
    old = store / "mn34op56.old-one"            # a copy made before names.json, its Firefox profile gone
    old.mkdir()
    (old / "prefs.js").write_text("\n", encoding="utf-8")
    (store / "qr78st90.half.copying").mkdir()   # an unfinished copy
    (store / "qr78st90.half.copying" / "prefs.js").write_text("\n", encoding="utf-8")
    work = store / leaves["Work"]
    want_rows = ["First profile", *sorted([*leaves, "old-one"], key=lambda n: n.lower())]

    sw = fb.Firefox(target / "firefox" / EXE, prof, NET, True)
    try:
        sw.start()
        sw.wait_for_idle_startup()
        time.sleep(2)
        r = js(sw, f"const b = doc().getElementById({json.dumps(ITEM)}); return {{ loaded: Cu.isESModuleLoaded({json.dumps(MODULE)}), after: b.previousElementSibling?.id, image: b.getAttribute('image'), tip: b.getAttribute('tooltiptext'), width: b.getBoundingClientRect().width }};")
        check("nothing of it is loaded after start", r.get("loaded") is False, r)
        check("the button stands right after AI control, with the plain picture in the first profile",
              r.get("after") == "ai-control-button" and r.get("image", "").endswith("/profiles.svg") and r.get("tip") == "Profiles" and r.get("width", 0) > 0, r)
        before = programs_below(sw.process.pid)

        r = js(sw, r"""
const o = await openProfiles();
if (o !== true) return { error: o };
const item = doc().getElementById("ITEM");
const at = [item.hasAttribute("open"), doc().getElementById("PanelUI-menu-button").hasAttribute("open"), panel().id];
const view = doc().getElementById("PANEL");
const all = [...view.querySelectorAll(".panel-subview-body *")];   // the header's back arrow is Mozilla's own
const cs = e => e.ownerDocument.defaultView.getComputedStyle(e);
const round = all.filter(e => { const r = e.getBoundingClientRect(); const rad = parseFloat(cs(e).borderTopLeftRadius) || 0; return r.height && rad > 4; }).map(e => e.localName + "." + e.className);
// a picture: an image drawn (list-style-image, src or image attribute) or a background picture; the profile's own is the one allowed
const tick = e => e.parentNode.classList?.contains("swiftlet-profile") && e.classList.contains("toolbarbutton-icon");
const pictures = all.filter(e => ((e.localName == "image" || e.localName == "img") && (cs(e).listStyleImage != "none" || e.src) && !tick(e))
  || e.hasAttribute("image") || cs(e).backgroundImage != "none").filter(e => e.getBoundingClientRect().width).map(e => e.localName + "." + e.className + ":" + (e.getAttribute("label") || ""));
// what screen readers get: a check button (toolbarbutton type checkbox), checked for the one in use, named by its label
const roles = rows().map(b => [b.localName == "toolbarbutton" && b.getAttribute("type") == "checkbox" ? "checkbutton" : b.localName,
                               b.checked === true, b.getAttribute("label")]);
const note = view.querySelector(".swiftlet-profiles-note")?.getAttribute("role");
const lefts = rows().map(b => Math.round(b.querySelector(".toolbarbutton-text").getBoundingClientRect().left));
const pics = rows().map(b => { const i = b.querySelector(".toolbarbutton-icon"), c = cs(i); return [b.getAttribute("label"), c.listStyleImage.split("/").pop().replace(/"?\)$/, ""), c.backgroundColor, Math.round(i.getBoundingClientRect().width), b.getAttribute("shortcut") || ""]; });
return { pics, at, label: item.getAttribute("tooltiptext"), items: items(), round, pictures, roles, lefts,
         tags: rows().flatMap(b => [...b.querySelectorAll("img, b, script")]).length,
         hit: !!W().hit, note };
""".replace("PANEL", VIEW).replace("ITEM", ITEM), timeout=60)
        labels = [x["label"] for x in r.get("items", []) if "checked" in x]
        check("a click opens the list at the button, which says \"Profiles: First profile\"",
              r.get("label") == "Profiles: First profile" and r.get("at") == [True, False, "customizationui-widget-panel"], [r.get("label"), r.get("at")])
        rowlabels = [x["label"] for x in r.get("items", [])][:len(want_rows)]
        check("it lists the first profile and every copy by name; a copy without a saved name by its folder name; no unfinished copy",
              rowlabels == want_rows, rowlabels)
        ticked = [x["label"] for x in r.get("items", []) if x.get("checked")]
        check("only the profile in use is ticked", ticked == ["First profile"], ticked)
        check("names are text only", r.get("tags") == 0 and not r.get("hit"), r)
        check("plain rows: no picture but the profile's own", r.get("pictures") == [], r.get("pictures"))
        pics = {p[0]: p[1:] for p in r.get("pics") or []}
        check("each row has the picture and colour Firefox shows for the profile; one's own picture and a bad colour give the plain one",
              pics.get("Work") == ["16_briefcase.svg", "rgb(0, 31, 43)", 16, ""] and pics.get("Home") == ["16_heart.svg", "rgb(41, 11, 15)", 16, ""]
              and pics.get(HOSTILE) == ["16_default-favicon.svg", "rgba(0, 0, 0, 0)", 16, ""]
              and pics.get("First profile", [""])[0].startswith("icon16") and pics["First profile"][3] == "In use", pics)
        check("no round shapes (every corner at most 4 px)", r.get("round") == [], r.get("round"))
        roles = r.get("roles") or []
        check("screen readers hear each row as a check button, the one in use checked, by its name; the quiet line as a status",
              len(roles) == len(want_rows) and all(x[0] in ("checkbutton", "check menu item") for x in roles)
              and [x[1] for x in roles] == [True] + [False] * (len(want_rows) - 1) and [x[2] for x in roles] == want_rows
              and r.get("note") == "status", [roles, r.get("note")])
        check("all names start at the same place", len(set(r.get("lefts") or [0, 1])) == 1, r.get("lefts"))
        rest = [x["label"] for x in r.get("items", [])][len(want_rows):]
        check("below: Show 1 more (hidden in Firefox), Copy from Firefox…, and a quiet line which profile Swiftlet starts with",
              rest[:2] == ["Show 1 more", "Copy from Firefox…"] and rest[-1:] == ["Swiftlet starts with \u201c\u2068First profile\u2069\u201d."]
              and "Open Swiftlet with this profile" not in rest, rest)
        now = json.loads((store / "names.json").read_text(encoding="utf-8"))
        check("names.json of an earlier Swiftlet is brought up to date when the list opens", now == {**expect, "mn34op56.old-one": {"name": "old-one"}}, now)
        r = js(sw, r"""
const at = (await IOUtils.stat(NAMES)).lastModified;
await closeMenu();
if (await openProfiles() !== true) return { error: "not open" };
const b = doc().querySelector("#PANEL .swiftlet-profiles-more");
const n = rows().length;
await click(b);
await until(() => rows().length > n, 5000);
const r = { rows: rows().map(b => b.getAttribute("label")), more: !!doc().querySelector("#PANEL .swiftlet-profiles-more"), focus: doc().activeElement?.getAttribute("label"), open: state() };
await closeMenu();
await openProfiles();
return { ...r, again: rows().length == n, same: (await IOUtils.stat(NAMES)).lastModified == at };
""".replace("PANEL", VIEW).replace("NAMES", json.dumps(str(store / "names.json"))))
        check("Show 1 more adds the one Firefox hides, the menu stays open; the next time it is hidden again",
              r.get("rows") == [*want_rows, "Old and hidden"] and r.get("more") is False and r.get("focus") == "Old and hidden"
              and r.get("open") == "open" and r.get("again") is True, r)
        check("opening the list again runs no copy program", r.get("same") is True and programs_below(sw.process.pid) == before,
              [r, programs_below(sw.process.pid)])

        # keyboard: the list is reached and walked with keys
        r = js(sw, r"""
await closeMenu();
const item = doc().getElementById("ITEM");
item.setAttribute("tabindex", "-1");       // as the toolbar's own keyboard walk does
item.focus();
const s = shown("PANEL");
await key("Enter");
const opened = await Promise.race([s, sleep(5000)]);
await sleep(300);
const seen = [];
for (let i = 0; i < 3; i++) { await key("ArrowDown", "ArrowDown"); seen.push(doc().activeElement?.getAttribute("label")); }
W().PanelUI.show();
await until(() => W().PanelUI.panel.state == "open", 5000);
const inMain = [...W().PanelUI.panel.querySelectorAll("toolbarbutton")].map(b => b.getAttribute("label") ?? "").filter(l => /^Profiles/.test(l));
W().PanelUI.hide();
await closeMenu();
return { opened, seen, inMain };
""".replace("PANEL", VIEW).replace("ITEM", ITEM))
        seen = r.get("seen") or []
        check("the main menu has no second Profiles row", r.get("inMain") == [], r)
        check("keys: Enter opens the list, arrow keys go from name to name",
              r.get("opened") is True and len(seen) == 3 and all(s in want_rows for s in seen) and len(set(seen)) == 3, r)

        if PICTURES:
            PICTURES.mkdir(parents=True, exist_ok=True)

        # a click on a copy starts Swiftlet with it
        r = js(sw, r"""
const o = await openProfiles();
if (o !== true) return { error: o };
await click(rows().find(b => b.getAttribute("label") == "Work"));
await sleep(300);
return { closed: state() };
""")
        for _ in range(450):
            found = browsers_with(work)
            if found:
                break
            time.sleep(0.1)
        started += found
        check("a click on Work starts Swiftlet with that copy, and the menu closes",
              len(found) == 1 and pathlib.Path(found[0].exe()).name.lower() in (EXE, "firefox-bin")
              and r.get("closed") in ("closed", "hiding"), [r, found])
        time.sleep(4)
        r = js(sw, r"""
const o = await openProfiles();
if (o !== true) return { error: o };
await click(rows().find(b => b.getAttribute("label") == "Work"));
await sleep(300);
return 1;
""")
        time.sleep(3)
        now = browsers_with(work)
        started += [p for p in now if p not in started]
        # Headless, Firefox's own remote start is off, so the second start cannot hand over to the
        # running one and waits; with windows it opens a new window there (not checked here).
        check("a second click on the running one starts it again with the same profile (Firefox hands it to the running one)",
              len(now) == 2 and all(p.is_running() for p in found), now)
        stop(started)
        started = []
        check("(the test browser still runs)", js(sw, "return 1;") == 1)

        # Copy from Firefox…
        r = js(sw, r"""
const o = await openProfiles();
if (o !== true) return { error: o };
const b = [...doc().getElementById("PANEL").querySelectorAll("toolbarbutton")].find(x => x.getAttribute("label") == "Copy from Firefox…");
await click(b);
const tab = await until(() => W().gBrowser.selectedBrowser.currentURI.spec == "about:import");
// (it may use the empty tab: closing the last tab would close the window)
if (W().gBrowser.tabs.length > 1) W().gBrowser.removeTab(W().gBrowser.selectedTab);
return { tab: !!tab };
""".replace("PANEL", VIEW))
        check("Copy from Firefox… opens about:import", r.get("tab"), r)

        # the empty first profile's new tab says where the profiles are
        r = js(sw, r"""
const w = W();
w.BrowserCommands.openTab();
const d = await until(() => { const x = w.gBrowser.selectedBrowser.contentDocument; return x?.getElementById("profiles") && x; }, 10000);
if (!d) return { text: null };
const p = d.getElementById("profiles");
const b = p.querySelector("button");
const r = { text: p.textContent, buttons: p.querySelectorAll("button").length, label: b?.textContent,
            loaded: Cu.isESModuleLoaded(MODULE) };
const s = shown("PANEL");
await click(b);
r.menu = await Promise.race([s, sleep(5000)]);
r.focusRow = rows().length;
r.at = doc().getElementById("ITEM").hasAttribute("open");
await closeMenu();
// taken off the toolbar by its owner: the list opens at the main menu's button
const { CustomizableUI } = ChromeUtils.importESModule("moz-src:///browser/components/customizableui/CustomizableUI.sys.mjs");
CustomizableUI.removeWidgetFromArea("ITEM");
const s2 = shown("PANEL");
await click(b);
r.without = (await Promise.race([s2, sleep(5000)])) === true && doc().getElementById("PanelUI-menu-button").hasAttribute("open");
await closeMenu();
CustomizableUI.reset();
w.gBrowser.removeTab(w.gBrowser.selectedTab);
return r;
""".replace("PANEL", VIEW).replace("MODULE", json.dumps(MODULE)).replace("ITEM", ITEM), timeout=60)
        check("the empty first profile's new tab says \"Your Firefox profiles are here: Open one\", one button",
              r.get("text") == "Your Firefox profiles are here: Open one" and r.get("buttons") == 1, r)
        check("Open one opens the list at the button; without the button at the main menu's",
              r.get("menu") is True and r.get("at") is True and r.get("without") is True, r)
        if PICTURES:
            for scheme, value in (("light", 1), ("dark", 0)):
                sw.chrome(f'Services.prefs.setIntPref("layout.css.prefers-color-scheme.content-override", {value}); return 1;')
                png = js(sw, r"""
const w = W(); w.BrowserCommands.openTab();
const d = await until(() => { const x = w.gBrowser.selectedBrowser.contentDocument; return x?.getElementById("profiles") && x; }, 10000);
await sleep(500);
const win = d.defaultView, c = d.createElement("canvas"); c.width = 900; c.height = 260;
c.getContext("2d").drawWindow(win, 0, 0, 900, 260, "rgb(255,255,255)");
const u = c.toDataURL("image/png"); w.gBrowser.removeTab(w.gBrowser.selectedTab); return u;""")
                if isinstance(png, str):
                    (PICTURES / f"newtab-profiles-{scheme}.png").write_bytes(base64.b64decode(png.split(",", 1)[1]))
            sw.chrome('Services.prefs.clearUserPref("layout.css.prefers-color-scheme.content-override"); return 1;')

        # Open Swiftlet with this profile, from the first profile while a copy is the main one: undo
        check("(a copy made the main one by the copy program)", move(store, "main", "--set", leaves["Work"]).get("main") == leaves["Work"])
        r = js(sw, r"""
const o = await openProfiles();
if (o !== true) return { error: o };
const before = items();
const b = [...doc().getElementById("PANEL").querySelectorAll("toolbarbutton")].find(x => x.getAttribute("label") == "Open Swiftlet with this profile");
if (!b) return { before };
await click(b);
await until(() => !items().some(x => x.label == "Saving…") && !items().some(x => x.label == "Open Swiftlet with this profile"), 60000);
const after = items();
await closeMenu();
return { before, after, open: true };
""".replace("PANEL", VIEW), timeout=90)
        check("the first profile, while Work is the main one: the line says so and offers Open Swiftlet with this profile",
              any(x["label"] == "Swiftlet starts with \u201c\u2068Work\u2069\u201d." for x in r.get("before", [])) and r.get("open"), r.get("before"))
        check("Open Swiftlet with this profile in the first profile: the main copy is undone", not (store / "main.txt").exists()
              and any(x["label"] == "Swiftlet starts with \u201c\u2068First profile\u2069\u201d." for x in r.get("after", [])), r.get("after"))

        # a first profile with history to speak of: no line on the new tab
        r = js(sw, r"""
const { PlacesUtils } = ChromeUtils.importESModule("resource://gre/modules/PlacesUtils.sys.mjs");
for (const h of ["a", "b", "c"]) await PlacesUtils.history.insert({ url: `https://${h}.example/`, visits: [{ date: new Date() }] });
const w = W(); w.BrowserCommands.openTab();
// (a new tab prepared before the visits may still show the old list; the line looks at the history again)
await until(() => w.gBrowser.selectedBrowser.contentDocument?.readyState == "complete", 10000);
await sleep(1500);
const hint = !!w.gBrowser.selectedBrowser.contentDocument?.getElementById("profiles");
w.gBrowser.selectedBrowser.reload();
await sleep(500);
const d = await until(() => { const x = w.gBrowser.selectedBrowser.contentDocument; return x?.querySelectorAll("#sites li").length >= 3 && x; }, 10000);
await sleep(1500);
const r = { sites: d?.querySelectorAll("#sites li").length, hint: hint || !!d?.getElementById("profiles") };
w.gBrowser.removeTab(w.gBrowser.selectedTab);
return r;
""")
        check("a first profile with history: no line on the new tab", (r.get("sites") or 0) >= 3 and r.get("hint") is False, r)
    finally:
        sw.close()
        stop(started)
        started = []

    # ---- in a running copy: its name, the tick, and making it the main one
    saved = {"placements": {"nav-bar": ["back-button", "forward-button", "stop-reload-button", "urlbar-container", "downloads-button",
             "fxa-toolbar-menu-button", "ai-control-button", "history-panelmenu", "unified-extensions-button"],
             "TabsToolbar": ["tabbrowser-tabs", "new-tab-button", "alltabs-button"]},
             "seen": ["developer-button", "ai-control-button"], "dirtyAreaCache": ["nav-bar"], "currentVersion": 24, "newElementCount": 1}
    cw = fb.Firefox(target / "firefox" / EXE, work, {**NET, "browser.uiCustomization.state": json.dumps(saved),
        # (this copy was started above by the new Swiftlet: back to one that has seen neither button)
        "browser.toolbarbuttons.introduced.swiftlet-profiles-button": False,
        "browser.toolbarbuttons.introduced.swiftlet-quick-button": False}, True)
    try:
        cw.start()
        cw.wait_for_idle_startup()
        r = js(cw, r"""
const b0 = doc().getElementById("ITEM");
await until(() => b0.hasAttribute("own-picture"), 10000);
return [b0.previousElementSibling?.id, b0.nextElementSibling?.id, b0.getAttribute("image").split("/").pop(), b0.style.getPropertyValue("--picture-back"), b0.getAttribute("tooltiptext")];
""".replace("ITEM", ITEM))
        check("in a copy whose toolbar an earlier Swiftlet saved: the button is right after AI control, always the person (a picture can be a star like the bookmark button's), in the copy's colour",
              # the person on a tile in the copy's colours (change icons: profiles-tile.svg)
              r == ["ai-control-button", "swiftlet-quick-button", "profiles-tile.svg", "rgb(0, 31, 43)", "Profiles: Work"]
              or r == ["ai-control-button", "swiftlet-quick-button", "profiles-tile.svg", "rgb(0,31,43)", "Profiles: Work"], r)
        r = js(cw, r"""
const o = await openProfiles();
if (o !== true) return { error: o };
const r = { label: doc().getElementById("ITEM").getAttribute("tooltiptext"), before: items() };
const b = [...doc().getElementById("PANEL").querySelectorAll("toolbarbutton")].find(x => x.getAttribute("label") == "Open Swiftlet with this profile");
if (!b) return r;
await click(b);
await until(() => items().some(x => x.label == "Open Swiftlet with the first profile"), 60000);
r.after = items();
r.focus = doc().activeElement?.textContent;
return r;
""".replace("PANEL", VIEW).replace("ITEM", ITEM), timeout=90)
        ticked = [x["label"] for x in r.get("before", []) if x.get("checked")]
        check("in the copy Work: \"Profiles: Work\", Work ticked", r.get("label") == "Profiles: Work" and ticked == ["Work"], r)
        main = (store / "main.txt").read_text(encoding="ascii") if (store / "main.txt").exists() else None
        check("Open Swiftlet with this profile makes Work the main one (main.txt, read by the start command)", main == leaves["Work"], main)
        check("then the menu says so and offers the way back, and tells it to screen readers",
              any(x["label"] == "Swiftlet starts with \u201c\u2068Work\u2069\u201d." for x in r.get("after", []))
              and r.get("focus") == "Swiftlet starts with \u201c\u2068Work\u2069\u201d.", r.get("after"))
        r = js(cw, r"""
const b = [...doc().getElementById("PANEL").querySelectorAll("toolbarbutton")].find(x => x.getAttribute("label") == "Open Swiftlet with the first profile");
await click(b);
await until(() => items().some(x => x.label == "Open Swiftlet with this profile"), 60000);
const after = items();
await closeMenu();
const w = W(); w.BrowserCommands.openTab();
await until(() => w.gBrowser.selectedBrowser.contentDocument?.readyState == "complete", 10000);
await sleep(1500);
const hint = !!w.gBrowser.selectedBrowser.contentDocument.getElementById("profiles");
return { after, hint };
""".replace("PANEL", VIEW), timeout=90)
        check("Open Swiftlet with the first profile undoes it", not (store / "main.txt").exists()
              and any(x["label"] == "Swiftlet starts with \u201c\u2068First profile\u2069\u201d." for x in r.get("after", [])), r.get("after"))
        check("a copy's new tab has no line about the profiles", r.get("hint") is False, r)
    finally:
        cw.close()
finally:
    stop(started)
    for l in links:
        unlink(l)
    if any(l.exists() for l in links):
        print("links left; not removing", tmp)
    else:
        shutil.rmtree(tmp, ignore_errors=True)
print(f"{bad} failed")
sys.exit(1 if bad else 0)
