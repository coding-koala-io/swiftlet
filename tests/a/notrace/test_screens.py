# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""No screen a user meets names Mozilla or Firefox (change "notrace"), in a new temporary
profile, headless and without the internet.

  python -B test_screens.py FIREFOX_EXE

Reads the visible texts and links of: the first start, every Settings page, the add-ons pages,
about:protections, about:debugging, the help menu, the address bar and
the About window. Allowed: the account pages of Sync, addons.mozilla.org as a link and web developer documentation.
The About window names neither Mozilla nor Firefox (no "Based on" line, no trademark sentence): it shows
Swiftlet's own version (the project's VERSION).
"""
import os
import pathlib
import re
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "lib" / "harness"))
import ffbench_browser as fb  # noqa: E402

READ = """
const out = [];
const seen = e => { try { return e.checkVisibility({ checkVisibilityCSS: true }); } catch { return true; } };
const walk = n => {
  for (let c = n.firstChild; c; c = c.nextSibling) {
    if (c.nodeType == 3) {
      const p = c.parentElement;
      if (c.data.trim() && p && !/^(script|style)$/i.test(p.localName) && seen(p)) out.push(c.data.replace(/\\s+/g, " ").trim());
    } else if (c.nodeType == 1 && seen(c)) {
      for (const a of ["label", "title", "aria-label", "placeholder", "alt", "tooltiptext", "description", "href", "message"]) {
        const v = c.getAttribute(a);
        if (v) out.push(`[${c.localName}${c.id ? "#" + c.id : ""} ${a}] ${v}`);
      }
      if (c.shadowRoot) walk(c.shadowRoot);
      walk(c);
    }
  }
};
walk(DOC.documentElement);
return out;"""
ALLOWED = [r"https://(accounts|api\.accounts)\.firefox\.com", r"https://addons\.mozilla\.org/",
           r"addons://|^\S+@mozilla\.org$",  # internal ids (a Sync device knows the themes by them)
           r"https://firefox-source-docs\.mozilla\.org/",  # documentation for web developers
           # Settings, file types: Windows gives the name of the default program of this PC
           r"^(\[\S+ \w+\] )?Use Firefox \(default\)$"]
bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail != '' else ''}")


def screen(name, lines, least=5):
    left = sorted({t for t in lines if re.search("mozilla|firefox", t, re.I) and not any(re.search(a, t) for a in ALLOWED)
                   and not re.search(r"\] (chrome|about|resource):", t)})
    check(f"{name}: {len(lines)} texts, none names Mozilla or Firefox", len(lines) >= least and not left,
          " | ".join(t[:110] for t in left[:6]) if left else "")


def wait(f, script, seconds=15, chrome=False):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        r = (f.chrome if chrome else f.script)(script)
        if r:
            return r
        time.sleep(0.2)
    return None


page = READ.replace("DOC", "document")
os.environ["MOZ_HEADLESS_WIDTH"], os.environ["MOZ_HEADLESS_HEIGHT"] = "1280", "900"
with tempfile.TemporaryDirectory(prefix="screens-", ignore_cleanup_errors=True) as t:
    prefs = {"browser.shell.checkDefaultBrowser": False, "remote.prefs.recommended": False,
             "network.proxy.type": 1, "network.proxy.no_proxies_on": "localhost, 127.0.0.1"}
    for p in ("http", "ssl"):
        prefs.update({f"network.proxy.{p}": "127.0.0.1", f"network.proxy.{p}_port": 9})
    f = fb.Firefox(pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(t).resolve(), prefs, True)
    try:
        f.start()
        f.wait_for_idle_startup()
        time.sleep(3)
        r = f.chrome("return { dialog: gDialogBox.isOpen, accepted: Services.prefs.getIntPref('termsofuse.acceptedVersion', 0) };")
        check("no terms window at the first start, and none recorded as accepted", not r["dialog"] and not r["accepted"], r)
        f.chrome("if (gDialogBox.isOpen) gDialogBox.dialog.close(); return true;")
        f.navigate("about:preferences")
        ids = wait(f, "const c = [...document.querySelectorAll('#categories > moz-page-nav-button')]"
                      ".filter(c => c.checkVisibility()).map(c => c.getAttribute('view')).filter(Boolean); return c.length > 5 && c;")
        check("Settings has its pages", bool(ids), len(ids or []))
        for v in ids or []:
            f.script(f"gotoPref('{v}');")
            time.sleep(1)
            screen(f"Settings, {v}", f.script(page))
        f.navigate("about:addons")
        time.sleep(1)
        for v in ("extension", "theme", "plugin"):
            f.script(f"gViewController.loadView('addons://list/{v}');")
            time.sleep(1)
            screen(f"Add-ons, {v}", f.script(page))
        for u in ("about:protections", "about:debugging#/runtime/this-firefox"):
            f.navigate(u)
            time.sleep(1.5)
            screen(u.split("#")[0], f.script(page))
        screen("Help menu", f.chrome("""buildHelpMenu();
            return [...document.querySelectorAll("#menu_HelpPopup > menuitem")].filter(m => !m.hidden)
              .map(m => m.label || m.dataset.l10nId);"""), 4)
        label = f.chrome("return document.l10n.formatMessages([{ id: 'urlbar-group-firefox-suggest' }])"
                         ".then(m => m[0].attributes[0].value);")
        screen("Address bar, own history", [label], 1)
        f.chrome("openAboutDialog(); return true;")
        about = wait(f, "const w = Services.wm.getMostRecentWindow('Browser:About');"
                        "return w && w.document.readyState == 'complete' && w.document.getElementById('version').textContent;", chrome=True)
        lines = f.chrome(READ.replace("DOC", "Services.wm.getMostRecentWindow('Browser:About').document"))
        screen("About window", lines)
        version = (pathlib.Path(__file__).resolve().parents[3] / "VERSION").read_text(encoding="utf-8").strip()
        check(f"About window shows Swiftlet's own version {version}, no Based on line", (about or "").startswith(f"Version {version} (")
              and not re.search("mozilla|firefox|based on", about or "", re.I), about)
        f.chrome("Services.wm.getMostRecentWindow('Browser:About').close(); return true;")
        links = f.chrome("return ['app.support.baseURL', 'app.feedback.baseURL', "
                         "'swiftlet.releaseNotesURL'].map(p => Services.urlFormatter.formatURLPref(p));")
        check("help, feedback and what's new open our project page",
              all(u.startswith("https://github.com/coding-koala-io/swiftlet") for u in links), links)
    finally:
        f.close()
print("screens:", "FAILED" if bad else "ok")
sys.exit(1 if bad else 0)
