# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""The selected tab is plain to see (change "seltab"), light and dark, headless.

  python -B test_tabs.py FIREFOX_EXE

Its background differs from the tab strip (contrast at least 1.2 light, 1.5 dark) and is lighter
than it, a coloured line stands on its top edge (contrast at least 3 with the strip), and only
there; the names of the other tabs are quieter but stay readable (at least 4.5).
"""
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "lib" / "harness"))
import ffbench_browser as fb  # noqa: E402

STATE = """
const done = arguments[arguments.length - 1];
(async () => {
  for (const t of ["one", "two", "three"]) gBrowser.addTab("about:blank", { skipAnimation: true, triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
  gBrowser.selectedTab = gBrowser.tabs[1];
  await new Promise(r => setTimeout(r, 700));
  const c = document.createElementNS("http://www.w3.org/1999/xhtml", "canvas").getContext("2d", { willReadFrequently: true });
  const strip = getComputedStyle(document.body).backgroundColor;
  const rgb = (...colours) => { for (const x of colours) { c.fillStyle = x; c.fillRect(0, 0, 1, 1); } return [...c.getImageData(0, 0, 1, 1).data].slice(0, 3); };
  const of = t => { const b = getComputedStyle(t.querySelector(".tab-background")), l = getComputedStyle(t.querySelector(".tab-label"));
    return { back: rgb(strip, b.backgroundColor), name: rgb(strip, b.backgroundColor, l.color), line: b.boxShadow == "none" ? null : rgb(b.boxShadow.replace(/\\) .*/, ")")) }; };
  return { strip: rgb(strip), selected: of(gBrowser.tabs[1]), other: of(gBrowser.tabs[2]) };
})().then(done, e => done({ error: String(e) }));"""
bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail != '' else ''}")


def light(c):
    a = [v / 255 / 12.92 if v <= 10 else ((v / 255 + .055) / 1.055) ** 2.4 for v in c]
    return .2126 * a[0] + .7152 * a[1] + .0722 * a[2]


def contrast(a, b):
    a, b = sorted((light(a), light(b)))
    return round((b + .05) / (a + .05), 2)


for dark in (0, 1):
    mode = "dark" if dark else "light"
    with tempfile.TemporaryDirectory(prefix="tabs-", ignore_cleanup_errors=True) as t:
        f = fb.Firefox(pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(t).resolve(), {
            "browser.shell.checkDefaultBrowser": False, "termsofuse.bypassNotification": True, "ui.systemUsesDarkTheme": dark,
            "browser.aboutwelcome.enabled": False, "datareporting.policy.dataSubmissionEnabled": False}, True)
        try:
            f.start()
            f.wait_for_idle_startup()
            s = f.chrome(STATE, asynchronous=True, timeout=30)
            if "error" in s:
                check(f"{mode}: read", False, s["error"])
                continue
            tab, other, strip = s["selected"], s["other"], s["strip"]
            c = contrast(tab["back"], strip)
            check(f"{mode}: the selected tab's background stands out from the strip and is lighter",
                  c >= (1.5 if dark else 1.2) and light(tab["back"]) > light(strip), c)
            c = contrast(tab["line"], strip) if tab["line"] else 0
            check(f"{mode}: a coloured line on the selected tab only", c >= 3 and other["line"] is None, c)
            c = [contrast(other["name"], other["back"]), contrast(tab["name"], tab["back"])]
            check(f"{mode}: the other tabs' names are quieter and readable", 4.5 <= c[0] < c[1] + 4 and c[0] < contrast(tab["name"], strip), c)
        finally:
            f.close()
sys.exit(1 if bad else 0)
