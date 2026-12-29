# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Build Swiftlet from the installed official Firefox plus this package.
No compiling, nothing outside this folder is needed except the official Firefox
(and the test-slot lock files of the folder FFP_SLOTS names, if it is set).

  python -I -B make.py [--official DIR] [--base DIR] [--no-start]

  --official DIR  the official Firefox to build from (default C:/Program Files/Mozilla Firefox)
  --base DIR      the result goes to DIR/firefox (default: the folder above this package)
  --no-start      skip the headless start check

What it does:
 1. every package file has the hash package.json gives (the ad list: the hash
    adlist.py wrote when it replaced it); else it stops.
 2. for every official file the base or a patch changes, the change (release
    version -> our version, both in source/) is applied to the file packed in
    the installed Firefox, so a newer Firefox works as long as the lines around
    our changes are the same; new files are added; prefs added to firefox.js
    are appended to the packed firefox.js; removed start-up lines and built-in
    add-ons (the lean patch) are taken out; files of a leave-out list are not copied;
    archive entries of a leave-out-entries list are not packed.
 3. packs omni.ja and browser/omni.ja with Mozilla's own jar code (official
    entries as raw bytes in their order, preload block kept).
 4. checks every archive entry and every other file against official, the
    helper, policies.json, no test-rig files; then one headless start.
 5. only then firefox.new becomes firefox. On any failure firefox stays as it was.
If our change no longer fits a new Firefox, the STOPPED line says in one
sentence what to do.
"""
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zlib

sys.dont_write_bytecode = True
PKG = pathlib.Path(__file__).resolve().parent


def arg(name, default):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 >= len(sys.argv):
            sys.exit(f"{name} needs a folder")
        return pathlib.Path(sys.argv[i + 1])
    return default


OFFICIAL = arg("--official", pathlib.Path("C:/Program Files/Mozilla Firefox"))
BASEDIR = arg("--base", PKG.parent)

# make_base.py: the base build program; with source/manifest.json beside it,
# it reads the frozen package (source/work, source/head) instead of git.
_saved = sys.argv
sys.argv = [_saved[0], "--base", str(BASEDIR), "--official", str(OFFICIAL)]
sys.path.insert(0, str(PKG))
import make_base as make  # noqa: E402
from mozpack.mozjar import JAR_STORED, JarLocalFileHeader, JarReader, JarWriter  # noqa: E402
sys.argv = _saved
if not make.IN_BUNDLE:
    sys.exit(f"STOPPED: {PKG / 'source/manifest.json'} is missing; run collect.py. Nothing was changed.")
SRC = make.SRC                       # package/source/work
HEAD = PKG / "source/head"
OUT, NEW = make.OUT, make.NEW
make.REPORT = BASEDIR / "make-report.json"
report = make.report
report["package"] = {}
import os
SLOTS = pathlib.Path(os.environ["FFP_SLOTS"]) if os.environ.get("FFP_SLOTS") else None  # set by tools/ff.py from config.json
NOT_HASHED = {"package.json", "adlist-state.json"}
ADLIST = "browser/components/protections/adfilter-list.txt"


def fail(msg):
    make.fail(msg)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def plain_stop(what):
    """One plain sentence for a change that no longer fits this Firefox."""
    have = make.copy_version()
    ver = report.get("official", {}).get("version", "?")
    keep = f"Swiftlet stays at Firefox {have}, keep using it" if have else "Swiftlet is not built yet"
    fail(f"Firefox {ver} changed {what} right where our changes go, so {keep}, and ask for a "
         f"new package made for Firefox {ver} (run tools/ff.py update in the project, as UPDATE.md "
         f"says, then package and install again).")


# ------------------------------------------------------------- 1. package
def check_package():
    meta = json.loads((PKG / "package.json").read_text(encoding="utf-8"))
    bad, missing = [], []
    for rel, h in meta["files"].items():
        f = PKG / rel
        if not f.exists():
            missing.append(rel)
        elif sha(f.read_bytes()) != h:
            bad.append(rel)
    have = {f.relative_to(PKG).as_posix() for f in PKG.rglob("*") if f.is_file()
            and "__pycache__" not in f.parts}
    extra = sorted(have - set(meta["files"]) - NOT_HASHED)
    make.check("package: every file present with the hash package.json gives",
               not bad and not missing, f"changed {bad[:5]} missing {missing[:5]}")
    make.check("package: no files beyond the ones package.json lists", not extra, str(extra[:5]))
    report["package"] = {"collected": meta["collected"], "patches": meta["patches"],
                         "adList": meta["files"].get("source/work/" + ADLIST)}
    return meta


# ------------------------------------------------------------ leave-outs
def leave_out():
    files, addons = [], []
    for e in json.loads((PKG / "patches.json").read_text(encoding="utf-8")):
        lo = e.get("leaveOut")
        if not lo:
            continue
        floor = False
        lines = (PKG / lo).read_text(encoding="utf-8").splitlines()
        if make.PLATFORM == "linux":
            # Linux: the program files of the "Linux" section (names without .exe/.dll);
            # the archive lines (built-in add-ons) above hold for both platforms
            at = next((i for i, l in enumerate(lines) if l.startswith("Linux (")), len(lines))
            for line in lines[at + 1:]:
                m = re.match(r"^([\w./-]+)\s{2,}", line)
                if m:
                    files.append(m.group(1))
            lines = [l for l in lines[:at] if not re.match(r"^[\w./-]+\.(?:exe|dll)\s{2,}", l)]
        for line in lines:
            if line.startswith("Floor build only"):
                floor = True
            if floor:
                continue
            m = re.match(r"^browser/omni\.ja:\s+chrome/browser/builtin-addons/([\w-]+)/", line)
            if m:
                addons.append(m.group(1))
                continue
            m = re.match(r"^([\w./-]+)\s{2,}", line)
            if m:
                files.append(m.group(1))
    return sorted(set(files)), sorted(set(addons))


ENTRY_LINE = re.compile(r"^(omni\.ja|browser/omni\.ja)\s{2,}(\S+)\s{2,}\S")


def leave_out_entries():
    """(change, archive key, entry or folder/) of every change's leave-out-entries.txt:
    archive entries that are not packed. Lines that do not start with omni.ja or
    browser/omni.ja are explanations."""
    out = []
    for e in json.loads((PKG / "patches.json").read_text(encoding="utf-8")):
        if not e.get("leaveOutEntries"):
            continue
        for line in (PKG / e["leaveOutEntries"]).read_text(encoding="utf-8").splitlines():
            if line.startswith(("omni.ja", "browser/omni.ja")):
                m = ENTRY_LINE.match(line)
                if not m:
                    fail(f"{e['name']} leave-out-entries.txt: line not understood (archive, entry, "
                         f"reason, each two spaces apart): {line}")
                out.append((e["name"], "gre" if m.group(1) == "omni.ja" else "browser", m.group(2)))
    return out


SETTINGS_DUMP = re.compile(r"^defaults/settings/([\w-]+)/([\w-]+)\.json$")
DUMP_TIMES = "defaults/settings/last_modified.json"


def apply_leave_out_entries(official, replace, add, drop, lines):
    """Adds the entries of the leave-out-entries lists to drop. Strict: a line that
    matches nothing in the official archive stops the build, and so does a left-out
    entry that a change still patches or replaces. A left-out settings dump
    (defaults/settings/<bucket>/<name>.json) also loses its line in last_modified.json,
    or remote settings would expect a dump that is not there."""
    gone = {"gre": set(), "browser": set()}
    for change, k, prefix in lines:
        hits = {n for n in official[k].entries
                if n == prefix or (prefix.endswith("/") and n.startswith(prefix))}
        if not hits:
            report["notFitting"] = {"file": f"{k} {prefix}", "detail": f"left out by {change}; not in the official archive"}
            plain_stop(f"the archive entry {prefix}, which the change {change} leaves out (it is no longer there)")
        both = sorted(hits & (set(replace[k]) | set(add[k])))
        if both:
            fail(f"{change} leaves out {k} {both[:3]}, which a change patches or replaces")
        gone[k] |= hits
    dumps = sorted("/".join(m.groups()) for m in (SETTINGS_DUMP.match(n) for n in gone["browser"]) if m)
    if dumps:
        if DUMP_TIMES in replace["browser"]:
            fail(f"{DUMP_TIMES} is replaced by a change and changed for left-out dumps")
        raw = official["browser"][DUMP_TIMES].read().decode("utf-8")
        times = json.loads(raw)
        if json.dumps(times) != raw:
            plain_stop(f"the form of {DUMP_TIMES} (it is no longer one plain JSON line)")
        missing = [d for d in dumps if d not in times]
        if missing:
            plain_stop(f"{DUMP_TIMES} (it does not list the left-out settings {missing[:3]})")
        for d in dumps:
            del times[d]
        replace["browser"][DUMP_TIMES] = (json.dumps(times).encode("utf-8"),
                                          f"lines of the left-out settings dumps taken out: {', '.join(dumps)}")
    for k in gone:
        drop[k] |= gone[k]
    report["leftOutEntries"] = {k: sorted(v) for k, v in gone.items()}
    return gone


# ------------------------------------------------------------ packing
# Source manifests that Mozilla's build joins into browser/omni.ja components/components.manifest
# (their category lines are added to or taken out of that packed file).
COMPONENT_MANIFESTS = [
    "browser/components/BrowserComponents.manifest",
    "browser/components/aiwindow/ui/aiwindow.manifest",
]
SPECIAL = {
    "browser/app/profile/firefox.js",
    *COMPONENT_MANIFESTS,
    "browser/extensions/moz.build",
    "browser/components/protections/moz.build",
    "browser/components/protections/AdFilter.sys.mjs",
    ADLIST,
}


def head_text(p):
    return (HEAD / p).read_text(encoding="utf-8")


def work_text(p):
    return (SRC / p).read_text(encoding="utf-8")


def plan_all(official, lo_addons):
    orig = make.changed_paths
    paths = orig()
    make.changed_paths = lambda: [p for p in paths if p not in SPECIAL]
    orig_apply = make.apply_patch

    def apply_patch(name, target_text, change):
        try:
            return orig_apply(name, target_text, change)
        except SystemExit as e:
            first = e
        # Fluent (.ftl) and .properties files are packed without their comment lines, so a
        # part whose surrounding lines include comments cannot be found as written. Second
        # try, for these two kinds only: the same part without its comment lines and without
        # blank lines at its ends; it must still be found exactly as the first try requires.
        if name.endswith((".ftl", ".properties")):
            def bare(ls):
                ls = [x for x in ls if not x.lstrip().startswith("#")]
                while ls and not ls[0].strip():
                    ls = ls[1:]
                while ls and not ls[-1].strip():
                    ls = ls[:-1]
                return ls
            alt = [(s, bare(o), bare(n)) for s, o, n in change]
            if all(o for _, o, _ in alt):
                try:
                    r = orig_apply(name, target_text, alt)
                    report.setdefault("patchedWithoutComments", []).append(name)
                    return r
                except SystemExit:
                    pass
        report["notFitting"] = {"file": name, "detail": str(first)}
        plain_stop(name)
    make.apply_patch = apply_patch
    try:
        replace, add = make.plan(official)
    finally:
        make.changed_paths = orig
        make.apply_patch = orig_apply
    report["changedInSource"] = paths
    drop = {"gre": set(), "browser": set()}
    br = official["browser"]
    changed = set(paths)

    p = "browser/app/profile/firefox.js"
    if p in changed:
        added, removed = make.diff_lines(head_text(p), work_text(p))
        if removed:
            fail(f"{p}: lines changed or removed, only added prefs are handled: {removed[:5]}")
        bad = [a for a in added if a.strip() and not a.startswith(("pref(", "//"))]
        if bad:
            fail(f"{p}: added lines that are not pref() or comments: {bad[:5]}")
        n = "defaults/preferences/firefox.js"
        text = br[n].read().decode("utf-8").rstrip("\n")
        # This comment is packed into firefox.js: kept word for word so builds stay byte-identical.
        text += ("\n\n// Added by Swiftlet's make.py (prefs added to firefox.js in the "
                 "base and the patches):\n" + "\n".join(added) + "\n")
        replace["browser"][n] = (text.encode("utf-8"), p + " (added lines)")

    n = "components/components.manifest"
    lines = br[n].read().decode("utf-8").split("\n")
    for p in (m for m in COMPONENT_MANIFESTS if m in changed):
        added, removed = make.diff_lines(head_text(p), work_text(p))
        # A line the source has only inside #if/#ifdef blocks is packed only on the platforms
        # the block is for (DefaultAgentScheduler: Windows only); where it is not packed there
        # is nothing to remove. Any other removed line must be found exactly once.
        cond, plain, depth = set(), set(), 0
        for l in head_text(p).split("\n"):
            s = l.strip()
            if re.match(r"#(if|ifdef|ifndef)\b", s):
                depth += 1
            elif s == "#endif":
                depth -= 1
            elif s and not s.startswith("#"):
                (cond if depth else plain).add(s)
        for m in removed:
            if m.strip().startswith("#") or not m.strip():
                continue
            hits = [i for i, l in enumerate(lines) if l.strip() == m.strip()]
            if not hits and m.strip() in cond and m.strip() not in plain:
                report.setdefault("manifestLinesNotInThisPlatform", []).append(m)
                continue
            if len(hits) != 1:
                report["notFitting"] = {"file": p, "detail": f"line found {len(hits)} times: {m}"}
                plain_stop("its list of start-up parts (components.manifest)")
            del lines[hits[0]]
        extra = [a for a in added if a.strip() and not a.strip().startswith("#")]
        bad = [a for a in extra if not a.startswith("category ")]
        if bad:
            fail(f"{p}: added lines other than 'category' lines are not handled: {bad[:3]}")
        lines = lines + extra
        done = replace["browser"].get(n, (None, ""))[1]
        replace["browser"][n] = ("\n".join(lines).encode("utf-8"), f"{done}, {p}" if done else p)
        report.setdefault("manifestLinesRemoved", []).extend(
            m for m in removed if m.strip() and not m.startswith("#"))
        report.setdefault("manifestLinesAdded", []).extend(extra)

    p = "browser/components/protections/moz.build"
    if p in changed:
        added, removed = make.diff_lines(head_text(p), work_text(p))
        if removed:
            fail(f"{p}: removed lines are not handled: {removed}")
        for a in added:
            m = re.match(r'^\s*"([\w.-]+)",\s*$', a)
            if not m:
                fail(f"{p}: added line other than a file name: {a}")
            f = "browser/components/protections/" + m.group(1)
            if f not in SPECIAL or f not in changed:
                fail(f"{p}: {f} is not a new file this script knows")
            if "moz-src/" + f in official["gre"].entries:
                plain_stop(f"the file {f} (it now has its own)")
            add["gre"]["moz-src/" + f] = ((SRC / f).read_bytes(), f)

    addons = set(lo_addons)
    p = "browser/extensions/moz.build"
    if p in changed:
        added, removed = make.diff_lines(head_text(p), work_text(p))
        if added:
            fail(f"{p}: added lines are not handled: {added}")
        for r_ in removed:
            m = re.match(r'^\s*"([\w-]+)",\s*$', r_)
            if not m:
                fail(f"{p}: removed line other than a DIRS entry: {r_}")
            addons.add(m.group(1))
    if addons:
        n = "chrome/browser/content/browser/built_in_addons.json"
        data = json.loads(br[n].read())
        ids = []
        for folder in sorted(addons):
            pre = f"chrome/browser/builtin-addons/{folder}/"
            ents = {e for e in br.entries if e.startswith(pre)}
            if not ents or pre + "manifest.json" not in ents:
                plain_stop(f"its built-in add-on {folder}, which we leave out")
            man = json.loads(br[pre + "manifest.json"].read())
            aid = (man.get("browser_specific_settings") or man.get("applications") or {}).get("gecko", {}).get("id")
            if not aid or aid not in [b["addon_id"] for b in data["builtins"]]:
                plain_stop(f"its built-in add-on {folder}, which we leave out")
            ids.append(aid)
            drop["browser"] |= ents
        data["builtins"] = [b for b in data["builtins"] if b["addon_id"] not in ids]
        replace["browser"][n] = (json.dumps(data).encode("utf-8"), "removed built-in add-ons")
        report["removedBuiltinAddons"] = dict(zip(sorted(addons), ids))
    return replace, add, drop


def binary_files(official, replace, add, lo_files=()):
    """Binary archive entries and loose files of changes (binary.json, written by
    tools/ff.py from a series entry's "files"). An archive entry REPLACES an
    official entry; one marked "new" is ADDED and may not exist yet; a loose file may only be ADDED (never over an official file, unless a
    leave-out list leaves that file out: then ours stands in its place)."""
    f = PKG / "binary.json"
    loose = {}
    if not f.exists():
        return loose
    spec = json.loads(f.read_text(encoding="utf-8"))
    for k in ("gre", "browser"):
        for n, rec in spec.get("omni", {}).get(k, {}).items():
            data = (PKG / rec["file"]).read_bytes()
            if sha(data) != rec["sha256"]:
                fail(f"binary file {rec['file']} does not have the hash of binary.json")
            if rec.get("new"):
                if n in official[k].entries or n in add[k]:
                    plain_stop(f"the archive entry {n} (it already has one; ours would take its place)")
                add[k][n] = (data, f"whole file of {rec['change']}")
                continue
            if n not in official[k].entries:
                plain_stop(f"the archive entry {n} (a picture or file we replace is gone)")
            if n in replace[k]:
                fail(f"{k} {n}: replaced by a text change and by a binary file of {rec['change']}")
            replace[k][n] = (data, f"binary file of {rec['change']}")
    for rel, rec in spec.get("loose", {}).items():
        data = (PKG / rec["file"]).read_bytes()
        if sha(data) != rec["sha256"]:
            fail(f"loose file {rec['file']} does not have the hash of binary.json")
        if (OFFICIAL / rel).exists() and rel not in lo_files:
            plain_stop(f"the file {rel} (it now ships its own; ours would replace an official file)")
        loose[rel] = (data, rec["change"])
    report["binaryFiles"] = {"omni": {k: sorted(spec.get("omni", {}).get(k, {})) for k in ("gre", "browser")},
                             "loose": sorted(loose)}
    return loose


def entry_mode(reader, n):
    """The unix mode Mozilla's packer stored for an entry (Linux: the file's own mode,
    0o100644 or 0o100755; Windows: always the default 0o100644)."""
    return (reader.entries[n]["external_attr"] >> 16) & 0xFFFF


def preload_names(reader, drop):
    """The official preload block minus removed entries (Linux browser/omni.ja preloads
    newtab files, which lean removes: the block then ends at the last kept entry before)."""
    names = list(reader.entries)
    last = reader.last_preloaded
    return [n for n in names[: names.index(last) + 1] if n not in drop] if last else []


def write_omni(reader, dest, replace, add, drop):
    """Follows the official archive's layout: entry order, preload block (optimized or not),
    each entry's compression and unix mode. New entries get the archive's compression
    (stored on Windows and Linux: JAR_COMPRESSION none) and mode 0o100644."""
    names = [n for n in reader.entries if n not in drop]
    w = JarWriter(file=str(dest), compress=JAR_STORED)
    for n in names:
        w.add(n, replace[n][0] if n in replace else reader[n],
              compress=reader.entries[n]["compression"], mode=entry_mode(reader, n))
    for n in sorted(add):
        w.add(n, add[n][0], compress=reader.compression)
    w.preload(preload_names(reader, drop))
    w.finish()


def check_writer(official):
    """The writer, given no change, must give back each official archive byte for byte
    (layout, compression, modes, central directory). Checked on every build, so the Linux
    omni.ja layout is proven on the real file the first time it is built from."""
    for k, rel in (("gre", "omni.ja"), ("browser", "browser/omni.ja")):
        tmp = BASEDIR / "work" / f"identity-{k}.ja"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        write_omni(official[k], tmp, {}, {}, set())
        same = tmp.read_bytes() == (OFFICIAL / rel).read_bytes()
        tmp.unlink()
        make.check(f"{k} omni.ja: the writer reproduces the official archive byte for byte "
                   f"(optimized {official[k].is_optimized}, "
                   f"compression {sorted({e['compression'] for e in official[k].entries.values()})}, "
                   f"modes {sorted({oct(entry_mode(official[k], n)) for n in official[k].entries})})", same)


def verify_omni(key, official, path, replace, add, drop, entries_gone=()):
    old = official[key]
    new_data = path.read_bytes()
    new = JarReader(data=new_data)
    on = [n for n in old.entries if n not in drop]
    nn = list(new.entries)
    make.check(f"{key} omni.ja: official entries kept in order (minus {len(drop)} removed), new at the end",
               nn[: len(on)] == on and nn[len(on):] == sorted(add), f"{len(on)} + {len(nn) - len(on)}")
    if entries_gone:
        left = sorted(n for n in entries_gone if n in new.entries)
        make.check(f"{key} omni.ja: the {len(entries_gone)} entries of the leave-out-entries lists are gone",
                   not left, str(left[:5]))
    pre = preload_names(old, drop)
    make.check(f"{key} omni.ja: same preload block (minus removed entries)",
               new.last_preloaded == (pre[-1] if pre else old.last_preloaded),
               f"ends at {new.last_preloaded}" + (" (official end removed)" if old.last_preloaded in drop else ""))
    same = 0
    for n in nn:
        e = new.entries[n]
        h = JarLocalFileHeader(new._data[e["offset"]:])
        content = bytes(new._data[e["offset"] + h.size: e["offset"] + h.size + e["compressed_size"]])
        if e["compression"] != JAR_STORED:
            content = zlib.decompress(content, -15)
        if zlib.crc32(content) != e["crc32"]:
            make.check(f"{key}: {n} has a correct checksum", False)
        if n in old.entries and (e["compression"] != old.entries[n]["compression"]
                                 or entry_mode(new, n) != entry_mode(old, n)):
            make.check(f"{key}: {n} keeps the official compression and mode", False)
        if n in add and (e["compression"] != old.compression or entry_mode(new, n) != 0o100644):
            make.check(f"{key}: {n} added with the archive's compression and mode 644", False)
        if n in replace:
            make.check(f"{key}: {n} patched ({replace[n][1]})", content == replace[n][0])
        elif n in add:
            make.check(f"{key}: {n} added ({add[n][1]})", content == add[n][0])
        else:
            oe = old.entries[n]
            oh = JarLocalFileHeader(old._data[oe["offset"]:])
            old_raw = bytes(old._data[oe["offset"]: oe["offset"] + oh.size + oe["compressed_size"]])
            new_raw = bytes(new._data[e["offset"]: e["offset"] + h.size + e["compressed_size"]])
            cd_old, cd_new = dict(oe), dict(e)
            cd_old.pop("offset"), cd_new.pop("offset")
            if old_raw != new_raw or cd_old != cd_new:
                make.check(f"{key}: {n} byte-identical to official (header, data, directory record)", False)
            same += 1
    make.check(f"{key} omni.ja: every other entry byte-identical to official",
               same == len(on) - len([n for n in replace if n in old.entries]), f"{same} entries")
    report.setdefault("omni", {})[key] = {
        "sha256": sha(new_data), "entries": len(nn), "unchanged": same,
        "patched": {n: v[1] for n, v in replace.items()}, "added": {n: v[1] for n, v in add.items()},
        "removed": len(drop)}


def add_own_exe(root):
    """swiftlet.exe: firefox.exe with our name and picture (ownexe.py says why). Without it
    (a virus scanner holds the new file, say) the start file uses firefox.exe."""
    import ownexe
    ico = next((root / "browser/chrome/icons/default").glob("*.ico"), None)
    if make.PLATFORM != "win" or not ico:
        return
    version = make.ini(root / "application.ini")["App"]["Version"]
    for left in (2, 1, 0):
        try:
            ownexe.make(root / "firefox.exe", root / make.OWN_EXE, ico, "Swiftlet", version)
            break
        except OSError as e:
            if not left:
                report["ownExe"] = f"not made: {e}"
                print(f"WARNING: {make.OWN_EXE} could not be made ({e}); Windows will show the name Firefox")
                return
            time.sleep(2)
    # the same program: every part but the pictures and texts (.rsrc) is Mozilla's, byte for byte
    a, b = (ownexe.sections(root / n) for n in ("firefox.exe", make.OWN_EXE))
    make.check(f"{make.OWN_EXE} is firefox.exe with only name, version text and pictures changed",
               a == b and len(a) > 3, f"{sorted(a)}")


def verify_files(root, helper, lo_files, loose=None):
    loose = loose or {}
    off, cpy = make.all_files(OFFICIAL), make.all_files(root)
    expected = {r for r in off if not make.left_out(r) and r not in lo_files}
    ours = {"omni.ja", "browser/omni.ja", "distribution/policies.json", make.HELPER_NAME} | set(loose)
    if make.PLATFORM == "win":
        ours.add(make.OWN_EXE)
    if loose:
        bad = [r for r, (data, _) in loose.items() if r not in cpy or cpy[r].read_bytes() != data]
        make.check(f"loose files of changes added, byte-equal to the change ({len(loose)})", not bad, str(bad[:5]))
    missing = sorted(expected - set(cpy))
    extra = sorted(set(cpy) - expected - ours)
    make.check("every official file is there except the ones left out", not missing, str(missing[:5]))
    make.check("no files beyond omni.ja, policies.json, swiftlet-agent.exe, swiftlet.exe"
               + (" and the loose files of changes" if loose else ""), not extra, str(extra[:5]))
    make.check("left-out files are not there", not any(f in cpy for f in lo_files if f not in loose), str(lo_files))
    # policies.json is ours (checked below), also when the official folder already has one
    diff = [r for r in sorted(expected - {"omni.ja", "browser/omni.ja", "distribution/policies.json"})
            if off[r].stat().st_size != cpy[r].stat().st_size or off[r].read_bytes() != cpy[r].read_bytes()]
    make.check("every other file byte-identical to official", not diff, str(diff[:5]))
    if make.PLATFORM == "linux":
        check_modes(root, expected, ours)
    make.check(f"{make.HELPER_NAME} is the helper of the package",
               sha(cpy[make.HELPER_NAME].read_bytes()) == sha(helper))
    pol = json.loads((root / "distribution/policies.json").read_text())
    make.check("distribution/policies.json is the ai-base one", pol == make.POLICIES)
    make.check("no test rig files in the product copy", not any((root / f).exists() for f in make.RIG_FILES))
    report["leftOutFiles"] = sorted(set(make.LEAVE_OUT) | set(lo_files))


def links(root):
    """{relative path: link target} of every symbolic link under root."""
    out = {}
    for d, dirs, files in os.walk(root):
        for n in dirs + files:
            p = pathlib.Path(d) / n
            if p.is_symlink():
                out[p.relative_to(root).as_posix()] = os.readlink(p)
    return out


def check_modes(root, expected, ours):
    """Linux: every official file and folder keeps its mode, every link stays the same link;
    our files: the helper 755, the others 644."""
    import stat
    lo = links(OFFICIAL)
    lc = links(root)
    keep = {r: t for r, t in lo.items() if not make.left_out(r)}
    make.check(f"symbolic links kept as links with the same target ({len(keep)})", lc == keep,
               str(sorted(set(lc.items()) ^ set(keep.items()))[:5]))
    bad = []
    for d, dirs, files in os.walk(OFFICIAL):
        for n in dirs + files:
            p = pathlib.Path(d) / n
            r = p.relative_to(OFFICIAL).as_posix()
            if make.left_out(r) or r in lo or (r not in expected and not p.is_dir()):
                continue
            q = root / r
            if not q.exists() or stat.S_IMODE(p.lstat().st_mode) != stat.S_IMODE(q.lstat().st_mode):
                bad.append(r)
    make.check("every official file and folder keeps its mode", not bad, str(bad[:5]))
    want = {r: (0o755 if r == make.HELPER_NAME else 0o644) for r in ours}
    wrong = [r for r, m in want.items() if stat.S_IMODE((root / r).lstat().st_mode) != m]
    make.check("our files: the helper 755, the others 644", not wrong, str(wrong[:5]))


def check_platform():
    """The official folder must be Mozilla's build for the platform this package is for,
    and the build runs on that platform (file modes and links on Linux, signatures on Windows)."""
    plat = make.PLATFORM
    marker = {"win": "firefox.exe", "linux": "libxul.so"}[plat]
    make.check(f"official folder is Mozilla's {plat} build ({marker} present)", (OFFICIAL / marker).exists(),
               str(OFFICIAL))
    host = "win" if sys.platform == "win32" else "linux" if sys.platform.startswith("linux") else sys.platform
    make.check(f"building on {plat} (here: {host})", host == plat)
    report["platform"] = plat


# ---------------------------------------------------------- start check
def free_gb():
    import ctypes

    class MS(ctypes.Structure):
        _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong) for n in "tp ap tf af tv av ae".split()]
    m = MS()
    m.l = ctypes.sizeof(m)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ap / 2**30


def take_slot(need=12):
    """When FFP_SLOTS names a folder with slot.py (a test PC): one of the six shared test-browser
    slots (the lock files of slot.py), once 12 GB are free. Elsewhere: nothing."""
    if not SLOTS or not (SLOTS / "slot.py").exists() or sys.platform != "win32":
        return None   # Linux (WSL): the caller holds a slot by running the build through slot.py
    import msvcrt
    t0 = time.time()
    while True:
        if free_gb() >= need:
            for i in reversed(range(6)):
                f = open(SLOTS / f"slot{i}.lock", "a+")
                try:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    print(f"slot {i}: waited {time.time() - t0:.0f} s, {free_gb():.1f} GB free", flush=True)
                    return f
                except OSError:
                    f.close()
        time.sleep(3)


def start_check(root, exe):
    """One headless start with a picture of a page. For swiftlet.exe the answer is returned,
    for Mozilla's own program a failure stops the build."""
    work = BASEDIR / "work"
    work.mkdir(exist_ok=True)
    prof = pathlib.Path(tempfile.mkdtemp(prefix="startcheck-", dir=work))
    # A first start of a new profile may write shortcuts into the user's Start menu; these
    # three prefs stop it (the same as every test profile).
    (prof / "user.js").write_text("".join(
        f'user_pref("{p}", true);\n' for p in ("browser.bypassAutoTriggerActions",
                                              "browser.privacySegmentation.createdShortcut",
                                              "browser.shell.customIcon.perUserStartMenuShortcutCreated")),
        encoding="utf-8")
    page = work / "startcheck.html"
    page.write_text("<!doctype html><title>ok</title><h1>start check</h1>", encoding="utf-8")
    png = work / "startcheck.png"
    if png.exists():
        png.unlink()
    cmd = [str(root / exe), "-headless", "-no-remote", "-profile", str(prof),
           "--screenshot", str(png), page.as_uri()]
    slot = take_slot()
    try:
        t0 = time.time()
        # Linux: no display at all (WSLg would otherwise show a window on the Windows desktop)
        env = None if sys.platform == "win32" else {
            k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
        except OSError as e:
            if exe != make.OWN_EXE:
                raise
            print(f"{exe}: {e}")
            shutil.rmtree(prof, ignore_errors=True)
            return False
        try:
            p.communicate(timeout=90)
        except subprocess.TimeoutExpired:
            for line in make.running_from(root.resolve()):
                if sys.platform == "win32":
                    subprocess.run(["C:/Windows/System32/taskkill.exe", "/F", "/PID", line.split()[0]],
                                   capture_output=True)
                else:
                    try:
                        os.kill(int(line.split()[0]), 9)
                    except OSError:
                        pass
            p.kill()
            if exe == make.OWN_EXE:
                return False
            fail("start check: the new copy did not finish a headless screenshot within 90 s")
    finally:
        if slot:
            slot.close()
    ok = png.exists() and png.stat().st_size > 1000
    shutil.rmtree(prof, ignore_errors=True)
    report["startCheck"] = {"program": exe, "ok": ok, "seconds": round(time.time() - t0, 1), "exit": p.returncode}
    if ok or exe != make.OWN_EXE:
        make.check(f"start check ({exe}): headless start, page loaded, screenshot written", ok,
                   f"{report['startCheck']['seconds']} s; exit {p.returncode}")
    return ok


def switch():
    make.check_not_running("just before the switch")
    old = BASEDIR / "firefox.old"
    for _ in range(60):
        if not make.running_from(NEW.resolve()):
            break
        time.sleep(1)
    last = None
    for _ in range(30):
        try:
            if old.exists():
                shutil.rmtree(old)
            if OUT.exists():
                OUT.rename(old)
            NEW.rename(OUT)
            shutil.rmtree(old, ignore_errors=True)
            return
        except OSError as e:
            last = e
            if old.exists() and not OUT.exists():
                try:
                    old.rename(OUT)
                except OSError:
                    pass
            time.sleep(2)
    fail(f"could not switch to the new copy ({last}); firefox.new is kept for a look")


def check_adlist():
    """The ad list is made by adlist.py (install and update run it); the package itself
    holds only its header, so a build without a made list stops here."""
    f = SRC / ADLIST
    if not f.exists():
        return  # a series without the ad-list change
    n = sum(1 for l in f.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("!"))
    if n == 0:
        fail("the ad list has not been made yet: run adlist.py of this package first "
             "(the installer and the update do this; tools/ff.py refresh-adlist in the project)")
    make.check(f"ad list made ({n} rules)", True)


def main():
    t0 = time.time()
    meta = check_package()
    check_adlist()
    lo_files, lo_addons = leave_out()
    lo_entries = leave_out_entries()
    check_platform()
    make.check_not_running("before building")
    make.versions()
    helper = make.check_helper()
    official = make.read_official()
    check_writer(official)
    replace, add, drop = plan_all(official, lo_addons)
    loose = binary_files(official, replace, add, lo_files)
    entries_gone = apply_leave_out_entries(official, replace, add, drop, lo_entries)
    for k in ("gre", "browser"):
        for n, v in replace[k].items():
            print(f"  {k}: patch   {n} <- {v[1]}")
        for n, v in add[k].items():
            print(f"  {k}: add     {n} <- {v[1]}")
        if drop[k]:
            print(f"  {k}: remove  {len(drop[k])} entries (removed built-in add-ons: "
                  f"{len(drop[k]) - len(entries_gone[k])}, leave-out-entries lists: {len(entries_gone[k])})")
    for rel, v in loose.items():
        print(f"  loose: add     {rel} <- {v[1]}")
    make.building = True
    if NEW.exists():
        shutil.rmtree(NEW)
    shutil.copytree(OFFICIAL, NEW, symlinks=make.PLATFORM == "linux", ignore=lambda d, names: [
        n for n in names
        if make.left_out((pathlib.Path(d) / n).relative_to(OFFICIAL).as_posix())
        or (pathlib.Path(d) / n).relative_to(OFFICIAL).as_posix() in lo_files])
    for rel in lo_files:  # no empty folder where the only files were left out
        d = (NEW / rel).parent
        while d != NEW and d.is_dir() and not any(d.iterdir()):
            d.rmdir()
            d = d.parent
    for k, rel in (("gre", "omni.ja"), ("browser", "browser/omni.ja")):
        write_omni(official[k], NEW / rel, replace[k], add[k], drop[k])
    (NEW / "distribution").mkdir(exist_ok=True)
    (NEW / "distribution/policies.json").write_text(json.dumps(make.POLICIES, indent=2))
    (NEW / make.HELPER_NAME).write_bytes(helper)
    for rel, (data, _) in loose.items():
        (NEW / rel).parent.mkdir(parents=True, exist_ok=True)
        (NEW / rel).write_bytes(data)
    if make.PLATFORM == "linux":
        # modes of our files whatever the umask: the helper runs, the others are read
        os.chmod(NEW / "distribution", 0o755)
        for rel in ["distribution/policies.json", *loose]:
            os.chmod(NEW / rel, 0o644)
        os.chmod(NEW / make.HELPER_NAME, 0o755)
    for k, rel in (("gre", "omni.ja"), ("browser", "browser/omni.ja")):
        verify_omni(k, official, NEW / rel, replace[k], add[k], drop[k], entries_gone[k])
    add_own_exe(NEW)
    verify_files(NEW, helper, lo_files, loose)
    if "--no-start" not in sys.argv:
        own = NEW / make.OWN_EXE
        if own.exists() and not start_check(NEW, make.OWN_EXE):
            own.unlink()       # Windows (a policy, a scanner) does not let it run: Mozilla's file is used
            report["ownExe"] = "removed: it did not start"
            print(f"WARNING: {make.OWN_EXE} did not start on this PC and was removed; Windows will show the name Firefox")
        if not own.exists():
            start_check(NEW, "firefox.exe" if make.PLATFORM == "win" else "firefox")
    prev = None
    if make.REPORT.exists():
        try:
            prev = json.loads(make.REPORT.read_text()).get("omni")
        except Exception:
            prev = None
    switch()
    make.building = False
    same = bool(prev) and all(prev.get(k, {}).get("sha256") == report["omni"][k]["sha256"]
                              for k in ("gre", "browser"))
    report["sameAsPreviousBuild"] = same
    report["copyAfter"] = make.copy_version()
    report["result"] = "OK"
    report["seconds"] = round(time.time() - t0, 1)
    make.REPORT.write_text(json.dumps(report, indent=1))
    print(f"OK in {report['seconds']} s: {OUT} = official {report['official']['version']} + "
          + ", ".join(meta["patches"])
          + f"; archives {'byte-equal to' if same else 'differ from'} the previous build; report {make.REPORT}")


if __name__ == "__main__":
    main()
