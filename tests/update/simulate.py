# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Make a simulated newer official Firefox for the update proof (tests of `ff.py update`).

  python -B tests/update/simulate.py OFFICIAL_DIR OUT_DIR [--archives-only]

Copies the official folder to OUT_DIR and changes, inside the archives, two places that our
changes touch (as a Mozilla update would): one line in the address-bar controller right
where firsttext changes it, and one line in the new-tab preloading right where memory and
polish change it. application.ini says 163.0 (build 20270101000000). Everything else stays
byte-identical. `ff.py update --official OUT_DIR` must then list exactly those changes as tasks.
"""
import pathlib, shutil, sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "upstream/source/python/mozbuild"))
from mozpack.mozjar import JAR_STORED, JarReader, JarWriter  # noqa: E402

src, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
# (archive, entry, line as in 162.0.2, line in the "new" version)
EDITS = [
    ("omni.ja", "moz-src/browser/components/urlbar/UrlbarParentController.sys.mjs", None, None),
    ("omni.ja", "moz-src/browser/components/tabbrowser/NewTabPagePreloading.sys.mjs",
     "  getPreloadedBrowser(window) {", "  getPreloadedBrowser(window, options = {}) {"),
]


def first_context_line(patch, path):
    """A line our change's first part of PATH relies on (removed or context line)."""
    t = patch.read_text(encoding="utf-8")
    i = t.index(f"diff --git a/{path} ")
    j = t.find("\ndiff --git", i + 1)
    part = t[i: j if j > 0 else None]
    for l in part.splitlines():
        if l.startswith("-") and not l.startswith("---") and l[1:].strip().endswith((";", "{", ")")):
            return l[1:]
    raise SystemExit(f"no removed line in {path}")


if out.exists():
    shutil.rmtree(out)
KEEP = {"omni.ja", "browser/omni.ja", "application.ini", "platform.ini"}
if "--archives-only" in sys.argv:   # enough for `update` (no build): a quick dry run
    for k in KEEP:
        (out / k).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / k, out / k)
else:
    shutil.copytree(src, out)
line = first_context_line(ROOT / "patches/05-firsttext/change.patch", "browser/components/urlbar/UrlbarParentController.sys.mjs")
EDITS[0] = (EDITS[0][0], EDITS[0][1], line, line.rstrip() + " // changed in 163")
for arch in sorted({e[0] for e in EDITS}):
    r = JarReader(data=(src / arch).read_bytes())
    rep = {}
    for a, name, old, new in EDITS:
        if a != arch:
            continue
        text = r[name].read().decode("utf-8")
        if text.count(old + "\n") != 1:
            raise SystemExit(f"{name}: the line to change is not there exactly once: {old!r}")
        rep[name] = text.replace(old + "\n", new + "\n").encode("utf-8")
        print(f"changed {arch} {name}:\n  - {old.strip()}\n  + {new.strip()}")
    names = list(r.entries)
    w = JarWriter(file=str(out / arch), compress=JAR_STORED)
    for n in names:
        w.add(n, rep.get(n, r[n]), compress=JAR_STORED)
    last = r.last_preloaded
    w.preload(names[: names.index(last) + 1] if last else [])
    w.finish()
for ini in ("application.ini", "platform.ini"):
    p = out / ini
    t = p.read_text(encoding="utf-8")
    t = t.replace("162.0.2", "163.0").replace("20261218144139", "20270101000000")
    p.write_text(t, encoding="utf-8")
print(f"simulated Firefox 163.0 in {out}")
