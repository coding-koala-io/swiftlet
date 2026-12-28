# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""No visible "Mozilla" or "Firefox" anywhere in the browser (change "names"), outside the
short allow-list below; in a new temporary profile, headless, with a dead proxy.

  python -B test_names.py FIREFOX_EXE

1. Every localisation text of both archives (.ftl, .properties, .dtd), with the brand terms
   put in (a term like { -vendor-short-name } counts as the name it stands for).
2. Rendered: every about: page the browser registers (each Settings pane, the add-on lists,
   about:support ...), the Settings search for both names, the About window (it must say
   "Version <VERSION> (64-bit)" with this project's VERSION and nothing about Firefox), every
   label, tooltip and accessible name of the main window (menus, context menus, panels), the
   page-info window, the default bookmarks and the search engine names.
A text is fine when the name is only part of an address, an id or a chrome path. Exit 0 = no
visible name outside the allow-list.
"""
import os
import pathlib
import re
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests/lib/harness"))
sys.path.insert(0, str(ROOT / "upstream/source/python/mozbuild"))
import ffbench_browser as fb  # noqa: E402
from mozpack.mozjar import JarReader  # noqa: E402

exe = pathlib.Path(sys.argv[1]).resolve()
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
NAME = re.compile(r"(?<![\w@./:#$-])(mozilla|firefox)(?![\w@/:-]|\.\w)", re.I)
# Addresses and host names are not the name of a product on screen (the add-on store, Sync's
# sign-in, developer help in console messages keep theirs); they are cut before the search.
ADDRESS = re.compile(r"(?:https?|wss?|moz-extension)://\S*|\b[\w.-]+\.(?:mozilla|firefox)\.(?:org|com|net)\S*", re.I)
# Folder names are the engine's own (the program's data folders, set in Mozilla's signed program).
PATH = re.compile(r"\b[A-Za-z]:\\\S*|(?<!\w)/(?:home|Users|tmp|usr|opt)/\S*")

# The allow-list. Each entry: (where, pattern of the text). Keep it short; every entry says why.
ALLOWED = [
    # Mozilla's own crash program (crashreporter.exe, unchanged, signed) sends a report only to
    # Mozilla and only when the user ticks the box; it must say so truthfully.
    ("crashreporter.ftl", r"report the problem to|Tell \{ -vendor-short-name \} about this crash"),
    # Remote debugging of a phone: the browser on the phone is Firefox for Android (another browser).
    ("aboutdebugging.ftl", r"Firefox (on|for) (the )?Android"),
    # The licence page: the MPL notices must stay (about:license).
    ("about:license", r".*"),
    # Copying a profile from Firefox: there the name is the user's other browser.
    ("about:import", r".*"),
    ("migration", r"Firefox"),
    # Web developer compatibility data: the site fixes of about:compat are named after the
    # browser versions a site gets wrong.
    ("about:compat", r"Firefox"),
    # about:url-classifier lists the providers of the safety lists by their id ("mozilla").
    ("about:url-classifier", r"^mozilla$"),
    # Settings, file types: Windows gives the name of this PC's default program (an installed Firefox).
    ("Settings, paneDownloads", r"^(\[\S+ \w+\] )?Use Firefox \(default\)$"),
]
counts = {"localisation": 0, "rendered": 0}
bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail != '' else ''}")


def allowed(where, text):
    return any(w in where and re.search(p, text) for w, p in ALLOWED)


def named(text):
    return NAME.search(PATH.sub(" ", ADDRESS.sub(" ", text)))


# ------------------------------------------------------------------ 1. localisation text
def messages(name, text):
    """(id, value) of every message and term of a .ftl / .properties / .dtd text."""
    out, cur, buf = [], None, []
    if name.endswith(".ftl"):
        for line in text.split("\n") + ["x = end"]:
            if line.startswith("#"):
                continue
            m = re.match(r"^(-?[A-Za-z][\w-]*)\s*=(.*)$", line)
            if m:
                if cur:
                    out.append((cur, "\n".join(buf)))
                cur, buf = m[1], [m[2]]
            elif line[:1] in (" ", "\t") and cur:
                buf.append(line)
        return out
    pat = r"^\s*([\w.-]+)\s*=(.*)$" if name.endswith(".properties") else r'<!ENTITY\s+(\S+)\s+"(.*)"'
    return [(m[1], m[2]) for m in (re.match(pat, line) for line in text.split("\n")
                                   if not line.lstrip().startswith("#")) if m]


texts = {}
for jar in ("omni.ja", "browser/omni.ja"):
    j = JarReader(str(exe.parent / jar))
    for n in j.entries:
        if n.endswith((".ftl", ".properties", ".dtd")):
            texts[f"{jar}!{n}"] = messages(n, j[n].read().decode("utf-8", "replace"))
terms = {i: v for ms in texts.values() for i, v in ms if i.startswith("-")}


def resolve(v, depth=0):
    """The text with every brand term put in (terms may hold other terms)."""
    if depth > 3:
        return v
    return re.sub(r"\{\s*(-[\w-]+)[^{}]*\}", lambda m: resolve(terms.get(m[1], ""), depth + 1), v)


left = []
for where, ms in texts.items():
    for i, v in ms:
        if i.startswith("-"):
            continue  # a term is no text of its own; the messages that use it are checked
        shown = resolve(re.sub(r'data-l10n-name="[^"]*"', "", v))
        if named(shown):
            counts["localisation"] += 1
            if not allowed(where, v):
                left.append(f"{where.split('!')[1]}: {i} = {shown.strip()[:120]}")
check(f"localisation: {sum(len(m) for m in texts.values())} texts in {len(texts)} files, none names Mozilla or "
      f"Firefox outside the allow-list ({counts['localisation']} found, {len(left)} not allowed)",
      len(texts) > 300 and not left)
for t in left:
    print("   ", t.replace("\n", " "))

# ------------------------------------------------------------------ 2. rendered
READ = r"""
const out = [];
const seen = e => { try { return e.checkVisibility({ checkVisibilityCSS: true }); } catch { return true; } };
const walk = (n, all) => {
  for (let c = n.firstChild; c; c = c.nextSibling) {
    if (c.nodeType == 3) {
      const p = c.parentElement;
      if (c.data.trim() && p && !/^(script|style)$/i.test(p.localName) && (all || seen(p))) out.push(c.data.replace(/\s+/g, " ").trim());
    } else if (c.nodeType == 1 && (all || seen(c))) {
      for (const a of ["label", "title", "aria-label", "placeholder", "alt", "tooltiptext", "description", "message", "heading", "value"]) {
        const v = c.getAttribute(a);
        if (v && typeof v == "string" && !(a == "value" && !/^(label|description)$/.test(c.localName))) out.push(`[${c.localName}${c.id ? "#" + c.id : ""} ${a}] ${v}`);
      }
      if (c.shadowRoot) walk(c.shadowRoot, all);
      walk(c, all);
    }
  }
};
walk(DOC.documentElement, ALL);
if (DOC.title) out.push(`[title] ${DOC.title}`);
return out;"""
PAGE = READ.replace("DOC", "document").replace("ALL", "false")
# about: pages not opened: they crash or hang on purpose, need arguments, or are not pages
def read(f, js):
    """Reads the page; message boxes of the page itself (about:fingerprintingprotection on Linux
    shows several, one after another) are closed first: each try closes one."""
    for _ in range(12):
        try:
            return f.script(js)
        except fb.BenchmarkError as e:
            if "unexpected alert open" not in str(e):
                raise
            time.sleep(0.3)
    raise fb.BenchmarkError("the page keeps showing message boxes")


SKIP = {"crashparent", "crashcontent", "crashgpu", "crashextensions", "crashparentnull", "blank", "srcdoc",
        "reader", "devtools-toolbox", "tabcrashed", "framecrashed", "restartrequired", "logo", "cache-entry",
        "home", "newtab", "neterror", "certerror", "blocked", "sessionrestore", "welcomeback", "unloads",
        # the profile pages read and change the profile list of this PC (the user's real profiles)
        "profiles", "profilemanager", "editprofile", "deleteprofile", "newprofile",
        # Mozilla's first-start pages; never opened by Swiftlet (change lean), their text is checked above
        "welcome"}
BLOCKED = "blockedByPolicy|about:blocked"


def screen(where, lines, least=1):
    global left
    hits = [t for t in lines if named(t)]
    counts["rendered"] += len(hits)
    not_ok = sorted({t for t in hits if not allowed(where, t)})
    check(f"{where}: {len(lines)} texts, none names Mozilla or Firefox", len(lines) >= least and not not_ok,
          " | ".join(t[:110] for t in not_ok[:8]) if not_ok else f"only {len(lines)} texts")


def wait(f, script, seconds=15, chrome=False):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        r = (f.chrome if chrome else f.script)(script)
        if r:
            return r
        time.sleep(0.2)
    return None


os.environ["MOZ_HEADLESS_WIDTH"], os.environ["MOZ_HEADLESS_HEIGHT"] = "1280", "900"
with tempfile.TemporaryDirectory(prefix="names-", ignore_cleanup_errors=True) as t:
    prefs = {"browser.shell.checkDefaultBrowser": False, "remote.prefs.recommended": False,
             "network.proxy.type": 1, "network.proxy.no_proxies_on": "localhost, 127.0.0.1"}
    for p in ("http", "ssl"):
        prefs.update({f"network.proxy.{p}": "127.0.0.1", f"network.proxy.{p}_port": 9})
    f = fb.Firefox(exe, pathlib.Path(t).resolve(), prefs, True)
    try:
        f.start()
        f.wait_for_idle_startup()
        time.sleep(2)
        # the main window: every label, tooltip and accessible name, hidden ones too (menus,
        # context menus, panels and the lazy panel templates, as Fluent formats them)
        win = f.chrome("""const done = arguments[0];
            const roots = [document.documentElement, ...[...document.querySelectorAll("template")].map(t => t.content).filter(Boolean)];
            const out = [], keys = [];
            for (const r of roots) for (const e of r.querySelectorAll("*")) {
              const id = e.getAttribute("data-l10n-id");
              if (id) { keys.push({ id, args: JSON.parse(e.getAttribute("data-l10n-args") || "{}") }); continue; }
              for (const a of ["label", "tooltiptext", "aria-label", "title", "placeholder", "description"]) {
                const v = e.getAttribute(a);
                if (v) out.push(`[${e.localName}${e.id ? "#" + e.id : ""} ${a}] ${v}`);
              }
            }
            out.push("[window title] " + document.title);
            document.l10n.formatMessages(keys).then(ms => {
              ms.forEach((m, i) => { if (!m) return; if (m.value) out.push(`[${keys[i].id}] ${m.value}`);
                for (const a of m.attributes || []) out.push(`[${keys[i].id} ${a.name}] ${a.value}`); });
              done(out);
            }, e => done(out.concat(["formatMessages failed: " + e])));""", asynchronous=True, timeout=40)
        screen("main window (menus, panels, tooltips)", win or [], 500)
        # default bookmarks and the search engines
        marks = f.chrome("""const done = arguments[0];
            PlacesUtils.promiseBookmarksTree(PlacesUtils.bookmarks.rootGuid).then(tree => {
              const out = []; const go = n => { if (n.title) out.push(n.title); if (n.uri) out.push(`[uri] ${n.uri}`); (n.children || []).forEach(go); };
              go(tree); done(out); });""", asynchronous=True, timeout=20)
        screen("default bookmarks", marks or [], 3)
        engines = f.chrome("""const done = arguments[0];
            const { SearchService } = ChromeUtils.importESModule("moz-src:///toolkit/components/search/SearchService.sys.mjs");
            SearchService.init().then(() => SearchService.getEngines()).then(es => done(es.map(e => e.name)));""", asynchronous=True, timeout=20)
        screen("search engines", engines or [], 2)
        # the About window
        f.chrome("openAboutDialog(); return true;")
        about = wait(f, "const w = Services.wm.getMostRecentWindow('Browser:About');"
                        "return w && w.document.readyState == 'complete' && w.document.getElementById('version').textContent;", chrome=True)
        lines = f.chrome(READ.replace("DOC", "Services.wm.getMostRecentWindow('Browser:About').document").replace("ALL", "false"))
        screen("About window", lines, 3)
        check(f"About window: Swiftlet's own version ({VERSION})", bool(about) and about.startswith(f"Version {VERSION} ("), about)
        # links: those of the update panel that is shown, and the rest of the window
        links = f.chrome("""const d = Services.wm.getMostRecentWindow('Browser:About').document;
            const deck = d.getElementById('updateDeck');
            return [...d.querySelectorAll('a, label.text-link, [href]')].filter(e => e.checkVisibility() && !e.hidden)
              .filter(e => !deck || !deck.contains(e) || deck.selectedPanel?.contains(e))
              .map(e => (e.getAttribute('href') || e.href || '') + ' ' + e.textContent.trim());""")
        own = "https://github.com/coding-koala-io/swiftlet"
        check("About window: a licences link (about:license) and otherwise only the project's own pages",
              any(x.startswith("about:license") for x in links) and all(x.startswith(("about:license", own)) for x in links), links)
        f.chrome("Services.wm.getMostRecentWindow('Browser:About').close(); return true;")
        # every registered about: page
        names = f.chrome("""return Object.keys(Cc).filter(k => k.startsWith('@mozilla.org/network/protocol/about;1?what='))
            .map(k => k.split('what=')[1]).sort();""")
        opened, websites = 0, []
        for n in names:
            if n in SKIP or n.startswith("crash"):
                continue
            try:
                f.navigate(f"about:{n}")
            except fb.BenchmarkError as e:
                if re.search(BLOCKED, str(e)):
                    continue  # blocked on purpose (a policy or an earlier change)
                if re.search(r"Reached error page: about:neterror\?e=\w+&u=https", str(e)):
                    # Mozilla's program sends about:rights, about:credits to a web site (fixed in
                    # firefox.exe); the site is not a text of the browser (and the proxy is dead)
                    websites.append(n)
                    continue
                if "timed out" not in str(e):
                    check(f"about:{n} opens", False, str(e)[:120])
                    continue
            time.sleep(1.2)
            url = read(f, "return document.documentURI;") or ""
            if re.search(BLOCKED, url):
                continue
            if re.match(r"about:neterror\?e=\w+&u=https", url) or url.startswith("https:"):
                websites.append(n)
                continue
            opened += 1
            screen(f"about:{n}", read(f, PAGE))
        check("about: pages opened", opened > 30, opened)
        print(f"about: addresses that lead to a web site, not a browser page: {', '.join(websites) or 'none'}")
        try:
            f.navigate("http://example.invalid/")
        except fb.BenchmarkError:
            pass  # the error page is what this step reads
        time.sleep(1.5)
        screen("error page (address not found)", f.script(PAGE))
        # every Settings pane, and its search for both names
        f.navigate("about:preferences")
        ids = wait(f, "const c = [...document.querySelectorAll('#categories > moz-page-nav-button')]"
                      ".filter(c => c.checkVisibility()).map(c => c.getAttribute('view')).filter(Boolean); return c.length > 5 && c;")
        for v in ids or []:
            f.script(f"gotoPref('{v}');")
            time.sleep(1)
            screen(f"Settings, {v}", f.script(PAGE))
        for word in ("Mozilla", "Firefox"):
            f.script(f"""const s = document.getElementById('searchInput'); s.value = '{word}';
                s.dispatchEvent(new Event('command')); s.dispatchEvent(new Event('input'));""")
            time.sleep(2)
            found = f.script("return [...document.querySelectorAll('.search-highlight, [data-hidden-from-search=false] .search-highlight')]"
                             ".filter(e => e.checkVisibility()).map(e => e.closest('[data-category]')?.id || e.textContent);")
            check(f"Settings search for {word}: no result", not found, found)
        f.navigate("about:addons")
        time.sleep(1)
        for v in ("extension", "theme", "plugin", "locale"):
            f.script(f"gViewController.loadView('addons://list/{v}');")
            time.sleep(1)
            screen(f"Add-ons, {v}", f.script(PAGE))
        # the page-info window
        f.navigate("about:robots")
        time.sleep(0.5)
        f.chrome("BrowserCommands.pageInfo(); return true;")
        info = wait(f, "const w = Services.wm.getMostRecentWindow('Browser:page-info');"
                       "return w && w.document.readyState == 'complete';", chrome=True)
        if info:
            time.sleep(1)
            screen("Page info window", f.chrome(READ.replace("DOC", "Services.wm.getMostRecentWindow('Browser:page-info').document")
                                               .replace("ALL", "true")), 5)
            f.chrome("Services.wm.getMostRecentWindow('Browser:page-info').close(); return true;")
        else:
            check("Page info window opens", False)
    finally:
        f.close()
print(f"names found: localisation {counts['localisation']}, rendered {counts['rendered']} (allowed ones included)")
print("names:", "FAILED" if bad else "ok")
sys.exit(1 if bad else 0)
