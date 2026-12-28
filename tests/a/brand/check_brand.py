# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Deterministic checks of the brand change in a built browser folder (no browser start).

  python -B check_brand.py FIREFOX_DIR

The name comes from brand/brand.json of this project (one value: "name"). Checks:
  - brand.ftl and brand.properties (packed in browser/omni.ja): the four short/full names and the
    product name are the name, and none of them says Firefox; -vendor-short-name stays Mozilla
    (no text shows it any more, change names); no trademark line (the About window has none)
  - the about dialog's version line is Swiftlet's own version ("Version { $version }"), not "Based on
    Mozilla Firefox" (change names; the credits stay in about:license, LICENSE and THIRD-PARTY.md)
  - the about dialog and Settings say "To update, close <name> and run <name> update." where
    Firefox says "Updates disabled by your organization", and the top of Settings says "Some
    settings are fixed in <name> (for example, updates are turned off)." instead of "Your browser
    is being managed by your organization"; the update-off policy is still there
  - every binary archive entry of the brand change (patches/series.json "files") is packed byte
    for byte, and differs from the official picture it replaces
  - the one loose window icon is there, byte-equal to the change, and the main window's root
    element names it (icon="<file name without .ico>")
  - the AI control's tool title carries the name
  - what must stay: firefox.exe, every .dll, application.ini and platform.ini byte-identical to
    official (Mozilla's signature, app name and ID unchanged; upstream.json hashes); on a Linux build
    (libxul.so present) firefox, firefox-bin, every .so and .sig file (upstream.json officialLinux), and
    the window icons are the Linux change's brand-window<size>.png (GTK), named by the same icon="..."
Exit 0 = all pass. On official (or a build without the brand change) the name checks fail.
"""
import hashlib, json, os, pathlib, re, sys

ROOT = pathlib.Path(os.environ.get("FFP_PROJECT", pathlib.Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(ROOT / "upstream/source/python/mozbuild"))
from mozpack.mozjar import JarReader  # noqa: E402

ff = pathlib.Path(sys.argv[1])
brand = json.loads((ROOT / "brand/brand.json").read_text(encoding="utf-8"))
NAME = brand["name"]
res = []


def check(name, ok, info=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}{': ' + str(info)[:300] if info and not ok else ''}")


def sha(b):
    return hashlib.sha256(b).hexdigest()


br = JarReader(data=(ff / "browser/omni.ja").read_bytes())
gre = JarReader(data=(ff / "omni.ja").read_bytes())
jars = {"browser/omni.ja": br, "omni.ja": gre}


def text(jar, n):
    return jar[n].read().decode("utf-8", "replace") if n in jar.entries else ""


def ftl_value(t, key):
    m = re.search(rf"(?m)^{re.escape(key)}\s*=\s*(.+)$", t)
    return m.group(1).strip() if m else None


ftl = text(br, "localization/en-US/branding/brand.ftl")
for key in ("-brand-shorter-name", "-brand-short-name", "-brand-shortcut-name", "-brand-full-name",
            "-brand-product-name"):
    v = ftl_value(ftl, key)
    check(f"brand.ftl {key} is {NAME}", v == NAME, v)
check("brand.ftl -vendor-short-name stays Mozilla", ftl_value(ftl, "-vendor-short-name") == "Mozilla",
      ftl_value(ftl, "-vendor-short-name"))
check("brand.ftl has no trademark line (the About window shows none)", ftl_value(ftl, "trademarkInfo") is None,
      ftl_value(ftl, "trademarkInfo"))
props = text(br, "chrome/en-US/locale/branding/brand.properties")
for key in ("brandShorterName", "brandShortName", "brandFullName"):
    m = re.search(rf"(?m)^{key}=(.*)$", props)
    check(f"brand.properties {key} is {NAME}", m and m.group(1).strip() == NAME, m and m.group(1))
about = text(br, "localization/en-US/browser/aboutDialog.ftl")
check("about dialog: the version line is Swiftlet's own version, with no Mozilla or Firefox",
      ftl_value(about, "aboutDialog-version") == "Version { $version } ({ $bits }-bit)"
      and not re.search(r"mozilla|firefox|based on", about, re.I), ftl_value(about, "aboutDialog-version"))
# updates are off by the browser's own policy: the about dialog and Settings say how to update
# instead of "Updates disabled by your organization" (there is no organization)
upd = f"To update, close {NAME} and run {NAME} update."
check("about dialog: update-policy-disabled says how to update", ftl_value(about, "update-policy-disabled") == upd,
      ftl_value(about, "update-policy-disabled"))
m = re.search(r"(?m)^settings-update-policy-disabled =\n\s+\.label = (.+)$", about)
check("Settings: settings-update-policy-disabled says how to update", m and m.group(1).strip() == upd, m and m.group(1))
check("no update text says 'organization'", "Updates disabled by your organization" not in about, "")
prefs_ftl = text(br, "localization/en-US/browser/preferences/preferences.ftl")
fixed = f"Some settings are fixed in {NAME} (for example, updates are turned off)."
m = re.search(r"(?m)^managed-notice-nav =\n\s+\.label = (.+)$", prefs_ftl)
check("Settings top notice says what is fixed, not 'managed by your organization'",
      ftl_value(prefs_ftl, "managed-notice") == fixed and m and m.group(1).strip() == fixed,
      (ftl_value(prefs_ftl, "managed-notice"), m and m.group(1)))
pol = ff / "distribution/policies.json"
check("update-off policy kept (distribution/policies.json DisableAppUpdate true)",
      pol.exists() and json.loads(pol.read_text(encoding="utf-8")).get("policies", {}).get("DisableAppUpdate") is True, "")

# binary entries and the loose icon, as listed in the series
series = json.loads((ROOT / "patches/series.json").read_text(encoding="utf-8"))
entry = next((e for e in series if e.get("group") == "brand"), None)
check("the series has a brand change", entry, [e["name"] for e in series])
LINUX = (ff / "libxul.so").exists()  # a Linux build: Mozilla's Linux program files, GTK window icons
up = json.loads((ROOT / "upstream.json").read_text(encoding="utf-8"))["officialLinux" if LINUX else "official"]
off_dir = pathlib.Path(os.environ.get("FFP_OFFICIAL", ""))
off_br = JarReader(data=(off_dir / "browser/omni.ja").read_bytes()) if (off_dir / "browser/omni.ja").exists() else None
loose = []
for rec in (entry or {}).get("files", []):
    if rec.get("platforms") and ("linux" if LINUX else "win") not in rec["platforms"]:
        continue  # a file of the change for the other platform only (series.json "platforms")
    data = (ROOT / entry["dir"] / rec["file"]).read_bytes()
    if rec["to"] == "loose":
        loose.append(rec["path"])
        f = ff / rec["path"]
        check(f"loose file {rec['path']} is there, byte-equal to the change", f.exists() and f.read_bytes() == data)
        continue
    jar, n = jars[rec["to"]], rec["entry"]
    check(f"{rec['to']} {n} is the change's picture", n in jar.entries and jar[n].read() == data)
    if off_br is not None and rec["to"] == "browser/omni.ja" and n in off_br.entries:
        check(f"{n} differs from official", off_br[n].read() != data)
icons = [p for p in loose if p.startswith("browser/chrome/icons/default/") and p.endswith(".ico")]
if LINUX:  # GTK reads <icon name><size>.png; the Linux change (17-linux) ships them
    lin = next((e for e in series if e.get("group") == "linux"), {})
    pngs = [r for r in lin.get("files", []) if r["to"] == "loose" and r["path"].startswith("browser/chrome/icons/default/")]
    for r in pngs:
        f = ff / r["path"]
        check(f"loose window icon {r['path']} is there, byte-equal to the Linux change",
              f.exists() and f.read_bytes() == (ROOT / lin["dir"] / r["file"]).read_bytes())
    stems = {re.sub(r"\d+$", "", pathlib.PurePosixPath(r["path"]).stem) for r in pngs}
    check("the Linux window icons are one icon in 16, 32, 48, 64 and 128 px", len(stems) == 1 and
          sorted(int(re.search(r"(\d+)$", pathlib.PurePosixPath(r["path"]).stem).group(1)) for r in pngs) == [16, 32, 48, 64, 128],
          [r["path"] for r in pngs])
    icons = [f"browser/chrome/icons/default/{s}.ico" for s in stems]  # same name, Windows file type
else:
    check("exactly one loose window icon in browser/chrome/icons/default", len(icons) == 1, loose)
xhtml = text(br, "chrome/browser/content/browser/browser.xhtml")
root = re.search(r"<html\b[^>]*>", xhtml, re.S)
want = pathlib.PurePosixPath(icons[0]).stem if icons else None
check(f"main window root element names the icon (icon=\"{want}\")",
      root and want and re.search(rf'\sicon="{re.escape(want)}"', root.group(0)), root and root.group(0)[:200])
mcp = text(br, "chrome/browser/content/browser/aicontrol/MCPServer.sys.mjs") or text(
    gre, "moz-src/browser/components/aicontrol/MCPServer.sys.mjs")
if not mcp:
    mcp = next((text(j, n) for j in (br, gre) for n in j.entries if n.endswith("/MCPServer.sys.mjs")), "")
check(f"AI control tool title is \"{NAME} AI control\"", f'"{NAME} AI control"' in mcp,
      re.findall(r'title:\s*"[^"]*"', mcp)[:3])

# what must stay
keep = sorted(p for p in up["files"] if p == "firefox.exe" or p.endswith(".dll")
              or p in ("application.ini", "platform.ini", "firefox.exe.sig")
              or (LINUX and (p in ("firefox", "firefox-bin") or p.endswith(".so") or p.endswith(".sig"))))
bad = [p for p in keep if (ff / p).exists() and sha((ff / p).read_bytes()) != up["files"][p]]
check(f"{'firefox, firefox-bin, .so and .sig files' if LINUX else 'firefox.exe, .dll files'}, application.ini, platform.ini byte-identical to official ({len(keep)} files)",
      keep and not bad, bad)
if not LINUX:
    sys.path.insert(0, str(ROOT / "tools/pack"))
    import ownexe
    own = ff / "swiftlet.exe"
    check("swiftlet.exe is there and is firefox.exe but for its name, version text and pictures",
          own.exists() and ownexe.sections(own) == ownexe.sections(ff / "firefox.exe"))
    b = own.read_bytes() if own.exists() else b""
    texts = [t.encode("utf-16-le") for t in (f"FileDescription\0\0{NAME}\0", f"FileDescription\0{NAME}\0", "based on Mozilla Firefox")]
    check(f"swiftlet.exe says {NAME} (Task Manager, taskbar, file Properties) and that it is based on Firefox",
          (texts[0] in b or texts[1] in b) and texts[2] in b)
print(f"TOTAL passed={sum(res)} failed={len(res) - sum(res)}")
sys.exit(0 if all(res) else 1)
