# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""The base build program, used by make.py of the package (not run on its own).

It rebuilds <base>/firefox from the installed official Firefox, the frozen source
bundle beside this file (source/: our changed files and their unchanged release
versions, mozpack, the helper) and the helper program. No compiling of Firefox,
no downloading, no git: an update needs nothing outside the installed folder
except the installed official Firefox. Programs are started by their full path
only (powershell), never found in the current folder or on PATH.

How it copes with Firefox updates
  The installed Firefox may be newer than the Firefox release our changes were
  made for. Our changes are therefore not copied in as whole files: for every
  official file we change, the difference between the unchanged release version
  and our version is applied as a patch to the file packed in the installed
  Firefox. New files are added. If a patch no longer fits (the lines around our
  change are different in the new Firefox), or any check fails, the build stops
  with a message, removes firefox.new, and the copy in firefox stays exactly as
  it was. The switch to the new build is done only at the very end, and never
  while the copy (or its helper) is running.
"""
import ast
import configparser
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
import zlib

SYSTEM32 = pathlib.Path(os.environ.get("SystemRoot") or "C:/Windows") / "System32"
if not (SYSTEM32 / "cmd.exe").exists():
    SYSTEM32 = pathlib.Path("C:/Windows/System32")
POWERSHELL = str(SYSTEM32 / "WindowsPowerShell/v1.0/powershell.exe")

# Installed (install.ps1): a frozen source bundle beside this file.
BUNDLE = pathlib.Path(__file__).resolve().parent / "source"
IN_BUNDLE = (BUNDLE / "manifest.json").exists()
# The platform the bundle is for ("win" or "linux"; written by tools/ff.py, absent = win).
PLATFORM = (json.loads((BUNDLE / "manifest.json").read_text(encoding="utf-8")).get("platform", "win")
            if IN_BUNDLE else "win")
HELPER_NAME = "swiftlet-agent.exe" if PLATFORM == "win" else "swiftlet-agent"
# Windows: Mozilla's program with Swiftlet's name and picture (ownexe.py), beside firefox.exe.
OWN_EXE = "swiftlet.exe"
if not IN_BUNDLE:
    sys.exit(f"STOPPED: {BUNDLE / 'manifest.json'} is missing; this program builds only from a "
             "package (tools/ff.py build or package). Nothing was changed.")
MANIFEST = json.loads((BUNDLE / "manifest.json").read_text(encoding="utf-8"))
SRC = BUNDLE / "work"
HELPER_DIR = BUNDLE
HELPER = BUNDLE / HELPER_NAME


def arg(name, default):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 >= len(sys.argv):
            sys.exit(f"{name} needs a folder")
        return pathlib.Path(sys.argv[i + 1])
    return default


if IN_BUNDLE and os.environ.get("AI_BASE_OFFICIAL"):
    # Installed by install.ps1: only the official Firefox named by the update
    # script (--official) is used, never one named in the environment.
    sys.exit("STOPPED: AI_BASE_OFFICIAL is not used by an installed copy; remove it. Nothing was changed.")
OFFICIAL = arg("--official", pathlib.Path(os.environ.get("AI_BASE_OFFICIAL")
                                          or "C:/Program Files/Mozilla Firefox"))
BASE = arg("--base", pathlib.Path(__file__).resolve().parent)
OUT = BASE / "firefox"
NEW = BASE / "firefox.new"
REPORT = BASE / "make-report.json"

sys.path.insert(0, str(SRC / "python/mozbuild"))
from mozpack.mozjar import JAR_STORED, JarLocalFileHeader, JarReader, JarWriter  # noqa: E402

# Left out of the copy: they only update, service or uninstall the installed
# Firefox, or are installer leftovers. Nothing else is changed or left out.
LEAVE_OUT = [
    "updater.exe", "updater.ini", "maintenanceservice.exe",
    "maintenanceservice_installer.exe", "uninstall", "tobedeleted", "install.log",
]
if PLATFORM == "linux":
    # the same for Mozilla's Linux folder: the updater, its settings and its icon
    LEAVE_OUT = ["updater", "updater.ini", "icons/updater.png"]
# Test-only files that must never be in the product copy (the rig adds them
# for a test run and removes them after).
RIG_FILES = ["defaults/pref/autoconfig.js", "aicontrol-rig.cfg"]

POLICIES = {
    "policies": {
        "DisableAppUpdate": True,
        "AppAutoUpdate": False,
        "BackgroundAppUpdate": False,
        "DontCheckDefaultBrowser": True,
        "DisableDefaultBrowserAgent": True,
        # No first-start page. Firefox's own branding prefs (firefox-branding.js, read after
        # firefox.js) open about:welcome for a new profile; with the welcome page off it sends
        # the tab to about:home from the privileged about process, but the lean about:home
        # (change lean) loads in the browser process, so that first tab never finished loading
        # and automation waiting for it (WebDriver:NewSession) never got an answer.
        "OverrideFirstRunPage": "",
    }
}
PREFS_ENTRY = "defaults/preferences/aicontrol.js"

report = {"checks": [], "warnings": [], "official": {}, "source": {}}
building = False


def copy_version():
    try:
        return ini(OUT / "application.ini")["App"]["Version"]
    except Exception:
        return None


def fail(msg):
    global building
    report["result"] = "FAILED: " + msg
    if building and NEW.exists():
        shutil.rmtree(NEW, ignore_errors=True)
    try:
        REPORT.write_text(json.dumps(report, indent=1))
    except OSError:
        pass
    have = copy_version()
    kept = (f"Nothing was switched: the copy in {OUT} is unchanged"
            + (f" (Firefox {have})." if have else ".")) if building or have else ""
    sys.exit(f"\nSTOPPED: {msg}\n{kept}")


def check(name, ok, detail=""):
    report["checks"].append({"check": name, "ok": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + (f" -- {detail}" if detail else ""))
    if not ok:
        fail(name + (f" ({detail})" if detail else ""))


def warn(msg):
    report["warnings"].append(msg)
    print("WARN " + msg)


def git(*args, binary=False):
    """The answers git gave when the package was written (manifest.json)."""
    out = bundle_git(args)
    return out if binary else out.decode("utf-8")


def bundle_git(args):
    """The answers git gave when the bundle was written (tools/ff.py)."""
    m = MANIFEST
    if args == ("rev-parse", "HEAD"):
        return (m["head"] + "\n").encode()
    if args[:1] == ("log",):
        return (m["commitDate"] + "\n").encode()
    if args[:1] == ("status",):
        return "".join(f"{st} {p}\0" for st, p in m["status"]).encode("utf-8")
    if args[:1] == ("ls-files",):
        return (args[1] + "\n").encode() if args[1] in m["tracked"] else b""
    if args[:1] == ("show",) and args[1].startswith("HEAD:"):
        p = args[1][5:]
        if p not in m["tracked"]:
            fail(f"the source bundle has no unchanged version of {p}")
        return (BUNDLE / "head" / p).read_bytes()
    fail(f"git {' '.join(args)} is not answered by the source bundle")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def ini(path):
    c = configparser.ConfigParser()
    if not c.read(path, encoding="utf-8"):
        raise FileNotFoundError(path)
    return c


# ------------------------------------------------- 0. is the copy running?
def running_from(folder):
    """Processes whose program file is inside folder (any user program)."""
    if sys.platform.startswith("linux"):
        d, out = str(folder).rstrip("/") + "/", []
        for p in pathlib.Path("/proc").iterdir():
            if p.name.isdigit():
                try:
                    exe = os.readlink(p / "exe")
                except OSError:
                    continue
                if exe.startswith(d):
                    out.append(f"{p.name} {exe}")
        return out
    d = str(folder).rstrip("\\").replace("'", "''") + "\\"
    script = (f"$d='{d}'; Get-CimInstance Win32_Process | "
              "Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($d, "
              "[StringComparison]::OrdinalIgnoreCase) } | "
              "ForEach-Object { \"$($_.ProcessId) $($_.ExecutablePath)\" }")
    r = subprocess.run([POWERSHELL, "-NoProfile", "-Command", script],
                       capture_output=True, text=True,
                       env={k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"})
    if r.returncode:
        fail("could not list running programs: " + r.stderr[:300])
    return [line for line in r.stdout.splitlines() if line.strip()]


def check_not_running(when):
    procs = running_from(OUT.resolve()) if OUT.exists() else []
    report["checks"].append({"check": f"the copy is not running ({when})", "ok": not procs,
                             "detail": "; ".join(procs[:5])})
    if procs:
        print("FAIL the copy is not running -- " + "; ".join(procs[:5]))
        fail(f"this Firefox copy is running ({len(procs)} programs from {OUT}). Close all "
             "its windows, and any AI app that uses its swiftlet-agent.exe, then try again")
    print(f"PASS the copy is not running ({when})")


# ---------------------------------------------------------------- 1. versions
def versions():
    try:
        app = ini(OFFICIAL / "application.ini")
        plat = ini(OFFICIAL / "platform.ini")
    except FileNotFoundError as e:
        fail(f"no installed Firefox found: {e}")
    version, build = app["App"]["Version"], app["App"]["BuildID"]
    head = git("rev-parse", "HEAD").strip()
    src_version = (SRC / "config/milestone.txt").read_text().split()[-1]
    tag = f"FIREFOX_{src_version.replace('.', '_')}_RELEASE"
    tagged = MANIFEST["tagCommit"] if MANIFEST["tag"] == tag else ""
    report["official"] = {
        "folder": str(OFFICIAL), "version": version, "buildID": build,
        "sourceStamp": app["App"]["SourceStamp"],
        "platformSourceStamp": plat["Build"]["SourceStamp"],
        "repository": app["App"]["SourceRepository"],
    }
    report["source"] = {"head": head, "version": src_version, "tag": tag,
                        "headIsReleaseTag": head == tagged,
                        "commitDate": git("log", "-1", "--format=%cI", head).strip()}
    report["copyBefore"] = copy_version()
    check("official application.ini and platform.ini name the same build",
          app["App"]["SourceStamp"] == plat["Build"]["SourceStamp"]
          and plat["Build"]["BuildID"] == build)
    # Our patches are made against the release source; they are applied to the
    # official files below, whatever their version.
    check("the package source is a Firefox release (patches are made against it)",
          head == tagged, f"{head[:12]} = {tag}" if head == tagged else f"{head[:12]}, {tag} is {tagged[:12] or 'missing'}")
    if version != src_version:
        warn(f"installed Firefox is {version}, the package is made for {src_version}: our changes are "
             "applied as patches to the newer files")
    print(f"installed Firefox {version} ({build}); package made for {src_version}; "
          f"copy now {report['copyBefore'] or 'none'}")
    return version


# ------------------------------------------------- 2. what goes into omni.ja
def changed_paths():
    out = git("status", "--porcelain=v1", "-uall", "-z")
    items = [x for x in out.split("\0") if x]
    paths = []
    for x in items:
        status, path = x[:2], x[3:]
        if "D" in status or "R" in status:
            fail(f"deleted or renamed file in the package source, not handled: {path}")
        paths.append(path)
    return sorted(paths)


def is_test(path):
    parts = path.split("/")
    return (any(p in ("test", "tests") for p in parts[:-1])
            or parts[-1] in ("browser.toml", "xpcshell.toml", "mochitest.toml")
            or "/test/" in path)


def moz_build_lists(path):
    """MOZ_SRC_FILES and JAR_MANIFESTS of a moz.build file (plain lists only)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = {"MOZ_SRC_FILES": [], "JAR_MANIFESTS": [], "DIRS": [], "other": []}
    for node in ast.walk(tree):
        if isinstance(node, (ast.AugAssign, ast.Assign)):
            target = node.target if isinstance(node, ast.AugAssign) else node.targets[0]
            name = getattr(target, "id", None) or getattr(getattr(target, "value", None), "id", None)
            if name in found and isinstance(node.value, ast.List):
                found[name] += [ast.literal_eval(e) for e in node.value.elts]
            elif name in ("EXTRA_JS_MODULES", "EXTRA_COMPONENTS", "XPIDL_SOURCES",
                          "SOURCES", "UNIFIED_SOURCES", "FINAL_TARGET_FILES",
                          "XPCOM_MANIFESTS", "TESTING_JS_MODULES"):
                found["other"].append(name)
    return found


def parse_jar_mn(path):
    """{(jar, target): source path} of a jar.mn. Fails on what it cannot copy as is."""
    entries, jar, problems = {}, None, []
    base = path.parent
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].rstrip() if raw.lstrip().startswith("#") else raw.rstrip()
        if not line.strip():
            continue
        m = re.match(r"^(\[[^\]]+\]\s*)?(\S+\.jar):\s*$", line.strip())
        if m:
            jar = (m.group(1) or "").strip() + m.group(2)
            continue
        if line.strip().startswith("%"):
            entries[(jar, "%" + line.strip())] = None
            continue
        m = re.match(r"^\s*(\*)?\s*(\S+)\s*(?:\((\S+)\))?\s*$", line)
        if not m:
            problems.append(raw)
            continue
        pre, target, source = m.groups()
        if source is None:
            source = target
        if source.startswith("/"):
            src = SRC / source.lstrip("/")
        elif source.startswith("%"):
            src = None  # locale source; only allowed for entries we do not add
        else:
            src = (base / source).resolve()
        entries[(jar, target)] = (src, bool(pre))
    return entries, problems


def jar_target(jar, target, srcdir):
    """Where a jar.mn entry lands in the packaged build: (omni, name)."""
    omni = "browser" if srcdir.as_posix().startswith((SRC / "browser").as_posix()) else "gre"
    if jar.startswith("[localization]"):
        return omni, f"localization/{{locale}}/{target}"
    name = jar[:-len(".jar")]
    return omni, f"chrome/{name}/{target}"


# ------------------------------------------------------------ patches
def hunks(old, new):
    """Our change of one file as hunks: (old start line, old lines, new lines),
    each with up to 3 unchanged lines around it."""
    import difflib
    a, b = old.split("\n"), new.split("\n")
    out = []
    for group in difflib.SequenceMatcher(None, a, b, autojunk=False).get_grouped_opcodes(3):
        i1, i2 = group[0][1], group[-1][2]
        j1, j2 = group[0][3], group[-1][4]
        out.append((i1, a[i1:i2], b[j1:j2]))
    return out


def apply_patch(name, target_text, change):
    """Apply hunks to target_text. Each hunk's old lines (our changed lines and
    the lines around them) must be found exactly once in the target, or at
    the expected place; otherwise the patch does not fit and the build stops."""
    lines = target_text.split("\n")
    shift, placed = 0, []
    for n, (start, old, new) in enumerate(change, 1):
        k = len(old)
        found = [i for i in range(len(lines) - k + 1) if lines[i:i + k] == old]
        expected = start + shift
        if expected in found:
            at = expected
        elif len(found) == 1:
            at = found[0]
        else:
            have = set(lines)
            gone = [l for l in old if l not in have]
            why = (f"the line \"{gone[0].strip()[:80]}\" is no longer in it" if gone and not found
                   else "the lines around it are no longer together" if not found
                   else f"it would fit in {len(found)} places")
            fail(f"our change to {name} no longer fits the installed Firefox: part {n} of "
                 f"{len(change)} (line {start + 1} in our source): {why}. Firefox changed this "
                 "file right where we change it; the project must be moved to that Firefox "
                 "version (UPDATE.md) and the change redone before this copy can be updated")
        lines[at:at + k] = new
        placed.append({"part": n, "sourceLine": start + 1, "targetLine": at + 1,
                       "offset": at - start})
        shift = at - start + len(new) - len(old)
    return "\n".join(lines), placed


def find_entry(official, p, head_bytes, work=None):
    """The official archive entry that is the packed form of source file p."""
    base = pathlib.PurePosixPath(p).name
    cands = [(o, n) for o in ("gre", "browser") for n in official[o].entries
             if n == f"moz-src/{p}" or n.endswith("/" + base) or n == base]
    exact = [(o, n) for o, n in cands if official["hash"][o][n] == sha(head_bytes)]
    if len(exact) == 1:
        return exact[0], True
    direct = [(o, n) for o, n in cands if n == f"moz-src/{p}"]
    if len(direct) == 1:
        return direct[0], False
    if len(cands) == 1:
        return cands[0], False
    # Several entries of that name (onboarding.ftl in localization/<l>/browser/newtab and
    # localization/<l>/preview): the one that shares the longest folder tail with p, if
    # exactly one shares more than the file name (added 25 Dec 2026 for the brand change).
    def tail(n):
        a, b = pathlib.PurePosixPath(p).parts[::-1], pathlib.PurePosixPath(n).parts[::-1]
        k = 0
        while k < min(len(a), len(b)) and a[k] == b[k]:
            k += 1
        return k
    best = max(tail(n) for _, n in cands)
    longest = [(o, n) for o, n in cands if tail(n) == best]
    if best > 1 and len(longest) == 1:
        return longest[0], False
    # Or the only one in the archive that source folder is packed into (as jar_target:
    # files under browser/ go to browser/omni.ja, all others to omni.ja), e.g. the two
    # appstrings.properties of browser/locales (override) and dom/locales.
    side = "browser" if p.startswith("browser/") else "gre"
    same_side = [(o, n) for o, n in cands if o == side]
    if len(same_side) == 1:
        return same_side[0], False
    # Or the only one our change fits (appstrings.properties of dom and of the browser's
    # override): every part's old lines are found in it.
    if work is not None:
        try:
            change = hunks(head_bytes.decode("utf-8"), work.decode("utf-8"))
            def fits(o, n):
                t = official[o][n].read().decode("utf-8").split("\n")
                return all(any(t[i:i + len(old)] == old for i in range(len(t) - len(old) + 1))
                           for _, old, _ in change)
            fit = [(o, n) for o, n in cands if fits(o, n)]
        except UnicodeDecodeError:
            fit = []
        if len(fit) == 1:
            return fit[0], False
    fail(f"{p}: {len(cands)} files of that name in the installed Firefox; cannot tell "
         f"which one to patch: {cands[:4]}")


def plan(official):
    """Decide every replaced and added archive entry, from the source tree."""
    gre = official["gre"]
    locale = gre["default.locale"].read().decode().strip()
    replace = {"gre": {}, "browser": {}}   # name -> (bytes, source path)
    add = {"gre": {}, "browser": {}}
    handled, ignored = set(), []
    paths = changed_paths()
    report["changedInSource"] = paths

    def add_new(omni, name, data, source):
        if name in official[omni].entries:
            fail(f"new file {source} would replace {omni}:{name}, which the installed "
                 "Firefox already has; check what Mozilla added there")
        add[omni][name] = (data, source)

    # New directories (untracked moz.build files) with MOZ_SRC_FILES / jar.mn.
    for p in paths:
        if p.endswith("moz.build") and not is_test(p) and not git("ls-files", p).strip():
            d = SRC / p
            lists = moz_build_lists(d)
            if lists["other"]:
                fail(f"{p} uses {lists['other']}; not handled by make.py")
            rel = d.parent.relative_to(SRC).as_posix()
            for f in lists["MOZ_SRC_FILES"]:
                add_new("gre", f"moz-src/{rel}/{f}", (d.parent / f).read_bytes(), f"{rel}/{f}")
                handled.add(f"{rel}/{f}")
            for jm in lists["JAR_MANIFESTS"]:
                entries, problems = parse_jar_mn(d.parent / jm)
                if problems:
                    fail(f"{rel}/{jm}: lines not understood: {problems}")
                for (jar, target), val in entries.items():
                    if val is None:
                        fail(f"{rel}/{jm}: manifest line {target} needs a change of chrome.manifest; not handled")
                    srcf, pre = val
                    if pre:
                        fail(f"{rel}/{jm}: {target} is preprocessed; not handled")
                    omni, name = jar_target(jar, target, d.parent)
                    add_new(omni, name.format(locale=locale), srcf.read_bytes(),
                            srcf.relative_to(SRC).as_posix())
                    handled.add(srcf.relative_to(SRC).as_posix())
                handled.add(f"{rel}/{jm}")
            handled.add(p)

    for p in paths:
        if p in handled:
            continue
        tracked = bool(git("ls-files", p).strip())
        if is_test(p):
            ignored.append(p)
            continue
        if not tracked:
            continue  # checked below: must be picked up by a jar.mn or moz.build
        head_text = git("show", f"HEAD:{p}", binary=True)
        work = (SRC / p).read_bytes()
        if p.endswith("moz.build"):
            # Only new DIRS entries are allowed; their moz.build is read above.
            added, removed = diff_lines(head_text.decode(), work.decode())
            if removed or not all(re.match(r'^\s*"[\w-]+",\s*$', a) for a in added):
                fail(f"{p}: change other than new DIRS entries: {added} {removed}")
            for a in added:
                d = a.strip().strip('",')
                mb = pathlib.PurePosixPath(p).parent / d / "moz.build"
                if mb.as_posix() not in handled:
                    fail(f"{p}: new directory {d} has no new moz.build that was read")
            handled.add(p)
            continue
        if p.endswith("jar.mn"):
            entries_now, problems = parse_jar_mn(SRC / p)
            if problems:
                fail(f"{p}: lines not understood: {problems}")
            entries_head = parse_jar_mn_text(head_text.decode(), (SRC / p).parent)
            for key in entries_head:
                if key not in entries_now:
                    fail(f"{p}: entry removed: {key}")
            for key, val in entries_now.items():
                if key in entries_head:
                    continue
                jar, target = key
                if val is None:
                    fail(f"{p}: new manifest line {target}; not handled")
                srcf, pre = val
                if pre or srcf is None:
                    fail(f"{p}: new entry {target} is preprocessed or a locale source; not handled")
                omni, name = jar_target(jar, target, (SRC / p).parent)
                add_new(omni, name.format(locale=locale), srcf.read_bytes(),
                        srcf.relative_to(SRC).as_posix())
                handled.add(srcf.relative_to(SRC).as_posix())
            handled.add(p)
            continue
        if p == "browser/app/profile/firefox.js":
            added, removed = diff_lines(head_text.decode(), work.decode())
            if removed:
                fail(f"{p}: lines changed or removed, only added prefs are handled: {removed}")
            bad = [a for a in added if a.strip() and not a.startswith(("pref(", "//"))]
            if bad:
                fail(f"{p}: added lines that are not pref() or comments: {bad}")
            text = ("// Default prefs added to firefox.js by our changes (added by\n"
                    "// make_base.py; firefox.js itself is unchanged).\n"
                    + "\n".join(added) + "\n")
            add_new("browser", PREFS_ENTRY, text.encode(), p + " (added lines)")
            handled.add(p)
            continue
        # Any other changed file: apply our change (HEAD -> working tree) as a
        # patch to the file packed in the installed Firefox.
        (o, n), same = find_entry(official, p, head_text, work)
        target = official[o][n].read()
        try:
            change = hunks(head_text.decode("utf-8"), work.decode("utf-8"))
            patched, placed = apply_patch(p, target.decode("utf-8"), change)
        except UnicodeDecodeError:
            fail(f"{p}: not UTF-8 text; cannot patch")
        patched = patched.encode("utf-8")
        if same:
            # Same release: the patched file must be our file, byte for byte.
            check(f"{p}: patch on the unchanged official file gives our file", patched == work)
        added_lines = [l for _, old, new in change for l in new if l not in old]
        check(f"{p}: patch applied to {o}:{n}", all(l in patched.decode() for l in added_lines),
              f"{len(change)} parts" + ("" if same else
                                        ", official file differs from the release source, patched by context"))
        replace[o][n] = (patched, p)
        report.setdefault("patched", []).append(
            {"source": p, "entry": f"{o}:{n}", "officialEqualsSourceHead": same,
             "officialSha256": sha(target), "parts": placed})
        handled.add(p)

    for p in paths:
        if p not in handled and p not in ignored and not is_test(p):
            warn(f"{p} is new or changed in our source but not packaged (not in any moz.build or jar.mn read)")
    report["ignoredTestFiles"] = ignored
    # A new entry must land in a folder the official archive already has
    # (at least three levels deep, or its own folder if shallower), or the mapping above is wrong.
    for o in ("gre", "browser"):
        dirs = {n.rsplit("/", 1)[0] for n in official[o].entries if "/" in n}
        for n in add[o]:
            parts = n.split("/")[:-1]
            ok = any("/".join(parts[:i]) in dirs for i in range(min(3, len(parts)), len(parts) + 1))
            if not ok:
                fail(f"new entry {o}:{n} lands in no folder the official archive has")
    return replace, add


def diff_lines(old, new):
    import difflib
    added, removed = [], []
    for line in difflib.unified_diff(old.splitlines(), new.splitlines(), n=0, lineterm=""):
        if line.startswith(("+++", "---", "@@")):
            continue
        (added if line.startswith("+") else removed).append(line[1:])
    return added, removed


def parse_jar_mn_text(text, base):
    # Only the keys (jar, target) are used, so sources may resolve anywhere.
    tmp = BASE / "work" / "head.jar.mn"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(text, encoding="utf-8")
    return parse_jar_mn(tmp)[0]


# --------------------------------------------------------------- 3. omni.ja
def read_official():
    o = {}
    for key, rel in (("gre", "omni.ja"), ("browser", "browser/omni.ja")):
        data = (OFFICIAL / rel).read_bytes()
        o[key] = JarReader(data=data)
        o[key + "_bytes"] = data
    o["hash"] = {k: {n: sha(o[k][n].read()) for n in o[k].entries} for k in ("gre", "browser")}
    return o


def write_omni(reader, dest, replace, add):
    names = list(reader.entries)
    last = reader.last_preloaded
    w = JarWriter(file=str(dest), compress=JAR_STORED)
    for n in names:
        if n in replace:
            w.add(n, replace[n][0], compress=JAR_STORED)
        else:
            w.add(n, reader[n], compress=JAR_STORED)  # raw copy, no re-encoding
    for n in sorted(add):
        w.add(n, add[n][0], compress=JAR_STORED)
    w.preload(names[: names.index(last) + 1] if last else [])
    w.finish()


def verify_omni(key, official, path, replace, add):
    old, old_data = official[key], official[key + "_bytes"]
    new_data = path.read_bytes()
    new = JarReader(data=new_data)
    on, nn = list(old.entries), list(new.entries)
    check(f"{key} omni.ja: official entries kept in their order, new ones at the end",
          nn[: len(on)] == on and nn[len(on):] == sorted(add), f"{len(on)} + {len(nn) - len(on)}")
    check(f"{key} omni.ja: same optimized layout and preload end",
          new.is_optimized and new.last_preloaded == old.last_preloaded,
          f"last preloaded {new.last_preloaded}")
    same = 0
    entries = {}
    for n in nn:
        e = new.entries[n]
        h = JarLocalFileHeader(new._data[e["offset"]:])
        content = bytes(new._data[e["offset"] + h.size: e["offset"] + h.size + e["compressed_size"]])
        if e["compression"] != JAR_STORED or zlib.crc32(content) != e["crc32"]:
            check(f"{key} omni.ja: {n} stored with a correct checksum", False)
        if n in old.entries:
            oe = old.entries[n]
            oh = JarLocalFileHeader(old._data[oe["offset"]:])
            old_raw = bytes(old._data[oe["offset"]: oe["offset"] + oh.size + oe["compressed_size"]])
            new_raw = bytes(new._data[e["offset"]: e["offset"] + h.size + e["compressed_size"]])
            if n in replace:
                ok = content == replace[n][0]
                entries[n] = {"state": "patched", "source": replace[n][1],
                              "officialSha256": sha(old_raw[oh.size:]), "newSha256": sha(content)}
                check(f"{key} omni.ja: {n} patched with {replace[n][1]}", ok)
            else:
                cd_old = dict(oe)
                cd_new = dict(e)
                cd_old.pop("offset"), cd_new.pop("offset")
                if old_raw != new_raw or cd_old != cd_new:
                    check(f"{key} omni.ja: {n} byte-identical to official", False)
                same += 1
        else:
            ok = content == add[n][0]
            entries[n] = {"state": "added", "source": add[n][1], "newSha256": sha(content)}
            check(f"{key} omni.ja: {n} added from {add[n][1]}", ok)
    check(f"{key} omni.ja: every other entry byte-identical to official (header, data, directory record)",
          same == len(on) - len(replace), f"{same} entries, sha256 compared")
    report.setdefault("omni", {})[key] = {
        "officialSha256": sha(old_data), "newSha256": sha(new_data),
        "officialEntries": len(on), "unchangedEntries": same, "changed": entries,
        "lastPreloaded": new.last_preloaded,
        "preloadedEntries": on.index(old.last_preloaded) + 1,
    }


# ------------------------------------------------------------ 4. helper
def helper_sources():
    files = [HELPER_DIR / "Cargo.toml", HELPER_DIR / "Cargo.lock"]
    files += sorted(p for p in (HELPER_DIR / "src").rglob("*") if p.is_file())
    if (HELPER_DIR / "build.rs").exists():
        files.append(HELPER_DIR / "build.rs")
    return files


def check_helper():
    if IN_BUNDLE:
        # Frozen with the bundle: its hash was taken when the bundle was written.
        data = HELPER.read_bytes()
        check("swiftlet-agent.exe is the one frozen in the source bundle",
              sha(data) == MANIFEST["helper"]["sha256"], MANIFEST["helper"]["sha256"])
        report["helper"] = dict(MANIFEST["helper"], **{"from": str(HELPER)})
        return data
    if not HELPER.exists():
        fail(f"{HELPER} is missing; build it with {HELPER_DIR / 'build.cmd'} build --release")
    exe_time = HELPER.stat().st_mtime
    newer = [p.relative_to(HELPER_DIR).as_posix() for p in helper_sources()
             if p.stat().st_mtime > exe_time]
    check("swiftlet-agent.exe is built from the current helper source (newer than every source file)",
          not newer, f"changed after the build: {newer}; run build.cmd build --release" if newer else "")
    src_hash = hashlib.sha256()
    for p in helper_sources():
        src_hash.update(p.relative_to(HELPER_DIR).as_posix().encode() + b"\0" + p.read_bytes())
    data = HELPER.read_bytes()
    report["helper"] = {
        "from": str(HELPER), "sha256": sha(data), "size": len(data),
        "built": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(exe_time)),
        "sourceSha256": src_hash.hexdigest(),
        "sourceFiles": [p.relative_to(HELPER_DIR).as_posix() for p in helper_sources()],
    }
    return data


# ---------------------------------------------------------- 5. file checks
def all_files(root):
    return {p.relative_to(root).as_posix(): p for p in root.rglob("*") if p.is_file()}


def left_out(rel):
    return any(rel == x or rel.startswith(x + "/") for x in LEAVE_OUT)


def verify_files(root, helper_bytes):
    off, cpy = all_files(OFFICIAL), all_files(root)
    expected = {r for r in off if not left_out(r)}
    ours = {"omni.ja", "browser/omni.ja", "distribution/policies.json", HELPER_NAME}
    missing = sorted(expected - set(cpy))
    extra = sorted(set(cpy) - expected - ours)
    check("copy has every official file except the ones left out", not missing, str(missing[:5]))
    check("copy has no files beyond omni.ja changes, policies.json and swiftlet-agent.exe",
          not extra, str(extra[:5]))
    check(f"{HELPER_NAME} is beside firefox.exe and is the helper build",
          HELPER_NAME in cpy and sha(cpy[HELPER_NAME].read_bytes()) == sha(helper_bytes),
          report["helper"]["sha256"])
    diff = []
    # policies.json is ours (checked below), also when the official folder already has one
    for r in sorted(expected - {"omni.ja", "browser/omni.ja", "distribution/policies.json"}):
        a, b = off[r].read_bytes(), cpy[r].read_bytes()
        if a != b:
            diff.append(r)
    check("every other file byte-identical to official (sha256)", not diff,
          f"{len(expected) - 2} files" if not diff else str(diff[:5]))
    bins = sorted(r for r in cpy if r.lower().endswith((".exe", ".dll")) and r != HELPER_NAME)
    report["leftOut"] = sorted(r for r in off if left_out(r))
    report["binaries"] = {r: sha(cpy[r].read_bytes()) for r in bins}
    check("all Mozilla exe and dll files identical to official", all(
        report["binaries"][r] == sha(off[r].read_bytes()) for r in bins), f"{len(bins)} files")
    work = BASE / "work"
    work.mkdir(parents=True, exist_ok=True)
    (work / "binaries.txt").write_text(
        "\n".join(str(cpy[r]) for r in bins + [HELPER_NAME]), encoding="utf-8")
    (work / "signatures.ps1").write_text(
        "$ErrorActionPreference='Stop'; $r=@(); foreach($f in (Get-Content -LiteralPath $args[0])){ "
        "$s=Get-AuthenticodeSignature -LiteralPath $f; "
        "$r += [pscustomobject]@{f=[string]$f; s=[string]($s.Status); who=$s.SignerCertificate.Subject} }; "
        "$r | ConvertTo-Json -Compress", encoding="utf-8")
    res = subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                          str(work / "signatures.ps1"), str(work / "binaries.txt")],
                         capture_output=True, text=True,
                         # A PowerShell 7 module path breaks Windows PowerShell's own modules.
                         env={k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"})
    if res.returncode:
        fail("signature check could not run: " + res.stderr[:500])
    sigs = json.loads(res.stdout or "[]")
    sigs = sigs if isinstance(sigs, list) else [sigs]
    rel = {s["f"]: pathlib.Path(s["f"]).relative_to(root).as_posix() for s in sigs}
    moz = [s for s in sigs if rel[s["f"]] != HELPER_NAME]
    bad = [s for s in moz if s["s"] != "Valid" or "O=Mozilla Corporation" not in (s["who"] or "")
           and "Microsoft" not in (s["who"] or "")]
    report["signatures"] = {rel[s["f"]]: f"{s['s']} {s['who']}" for s in sigs}
    check("every Mozilla exe and dll has a valid Authenticode signature (Mozilla or Microsoft)",
          len(moz) == len(bins) and not bad, f"{len(moz)} checked" if not bad else str(bad[:3]))
    # Our helper is not signed by Mozilla (nor by anyone): its hash above ties
    # it to the build in ai-helper-v2. Say so in the report instead of hiding it.
    hs = [s for s in sigs if rel[s["f"]] == HELPER_NAME]
    report["helper"]["signature"] = hs[0]["s"] if hs else "not checked"
    check(f"{HELPER_NAME} is ours, not presented as Mozilla's (no Mozilla signature)",
          hs and "Mozilla" not in (hs[0]["who"] or ""), report["helper"]["signature"])
    check("no test rig files in the product copy",
          not any((root / f).exists() for f in RIG_FILES))
    pol = json.loads((root / "distribution/policies.json").read_text())
    check("distribution/policies.json is the expected one", pol == POLICIES)


# ------------------------------------------------------------------ switch
def switch():
    old = BASE / "firefox.old"
    if old.exists():
        shutil.rmtree(old)
    check_not_running("just before the switch")
    if OUT.exists():
        try:
            OUT.rename(old)
        except OSError as e:
            fail(f"could not move the old copy aside ({e}); is a file in it open?")
    try:
        NEW.rename(OUT)
    except OSError as e:
        if old.exists():
            old.rename(OUT)
        fail(f"could not switch to the new copy ({e}); the old copy was put back")
    if old.exists():
        shutil.rmtree(old, ignore_errors=True)
