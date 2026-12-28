# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""The one entry program of this project (Python standard library only).

  python -I -B tools/ff.py build   [--official DIR] [--out DIR] [--no-start] [--compare DIR]
                                   [--upstream DIR] [--series FILE] [--assemble-only]
  python -I -B tools/ff.py test    [a|b|c|all] [--only ID[,ID]] [--firefox DIR] [--rounds N] [--window]
  python -I -B tools/ff.py update  --official NEWDIR          try the series on a newer official Firefox
  python -I -B tools/ff.py update  --accept NAME               make work/update/NAME the new upstream
  python -I -B tools/ff.py refit   PATCH [--upstream DIR]       open one change for repair (git folder)
  python -I -B tools/ff.py refit   PATCH --save [--save-to FILE] write the repaired change back (or to a variant file)
  python -I -B tools/ff.py refresh-adlist [--force] [--from-dir DIR]
  python -I -B tools/ff.py package                             the release archive in dist/ (no Mozilla files, no ad list)
  python -I -B tools/ff.py upstream --official DIR              print the upstream record of DIR
  python -I -B tools/ff.py upstream-add --from-git REPO PATH...  add release files a new change touches to upstream/source
  python -I -B tools/ff.py add-files CHANGE DIR                  binary archive entries / loose files of a change (see below)
  python -I -B tools/ff.py add-change NAME --patch FILE --group G --purpose TEXT --achieves TEXT
                                   [--files DIR] [--from-git REPO] [--tests-index FILE]
                                   a new change at the end of the series in one step
  python -I -B tools/ff.py helper  [cargo args]                 build the AI helper (needs Rust, see config)
  python -I -B tools/ff.py helper-pin OUT                       pin file for a helper built on GitHub (CONTRIBUTING.md)

Platform: every command takes --platform win|linux (default: config.json "platform", else win).
  linux uses Mozilla's official Linux folder (x86_64 tar.xz unpacked) and runs on Linux (a
  Linux PC or WSL): config.json "linux" holds the paths that differ there (official, reference,
  helper_exe, git, ...). Series entries and their binary files may carry "platforms":
  ["win"] or ["linux"]; without it they belong to both.

Binary files of a change (pictures, an .ico): a series entry may carry "files", a list of
  {"to": "omni.ja" | "browser/omni.ja", "entry": ARCHIVE ENTRY, "file": PATH IN THE CHANGE FOLDER, "sha256"}
  (replaces an existing official archive entry; with "new": true it adds one that may not exist) or
  {"to": "loose", "path": PATH IN THE FIREFOX FOLDER, "file": ..., "sha256"} (adds one new file).
add-files CHANGE DIR fills it from DIR laid out as DIR/omni.ja/<entry>, DIR/browser/omni.ja/<entry>,
DIR/loose/<path> (the layout the brand tool writes); a new archive entry lies under DIR/new/.

Every path outside this project comes from config.json (copy config.example.json).
See UPDATE.md for the procedure, tests/README.md for the tests.
"""
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
ADLIST = "browser/components/protections/adfilter-list.txt"


# ------------------------------------------------------------------ basics
def found(*names):
    """The first program of names on PATH (shutil.which), else None."""
    for n in names:
        p = shutil.which(n)
        if p:
            return pathlib.Path(p).as_posix()
    return None


def load_config():
    """config.json (else config.example.json); every path left out or null there is found
    automatically where that is possible: git, node, bash and cargo on PATH, the installed
    Firefox on Windows, the helper built by `ff.py helper`, the slot program in tools/."""
    f = ROOT / "config.json"
    if not f.exists():
        f = ROOT / "config.example.json"
    c = json.loads(f.read_text(encoding="utf-8"))
    plat = sys.argv[sys.argv.index("--platform") + 1] if "--platform" in sys.argv[:-1] else c.get("platform")
    plat = plat or ("win" if sys.platform == "win32" else "linux")
    if plat not in ("win", "linux"):
        print(f"\nSTOPPED: --platform {plat}: only win or linux", flush=True)
        sys.exit(1)
    if plat != "win":
        c.update({k: v for k, v in c.get(plat, {}).items() if k != "about"})
    c["platform"] = plat
    exe = ".exe" if plat == "win" else ""
    auto = {
        "git": lambda: found("git"),
        "node": lambda: found("node"),
        "bash": lambda: found("bash") or (
            "C:/Program Files/Git/bin/bash.exe" if pathlib.Path("C:/Program Files/Git/bin/bash.exe").exists() else None),
        "cargo": lambda: found("cargo"),
        "official": lambda: ("C:/Program Files/Mozilla Firefox"
                             if plat == "win" and pathlib.Path("C:/Program Files/Mozilla Firefox/firefox.exe").exists()
                             else None),
        "helper_exe": lambda: (ROOT / "helper/target/release" / ("swiftlet-agent" + exe)).as_posix(),
        "slots": lambda: (ROOT / "tools").as_posix(),
        "work": lambda: "work",
        "ports": lambda: [8840, 8849],
    }
    for k, fn in auto.items():
        if c.get(k) in (None, ""):
            c[k] = fn()
    c["work"] = str((ROOT / c["work"]).resolve())
    c["helper_exe"] = (ROOT / c["helper_exe"]).as_posix()   # tests start it from other folders
    return c


CFG = load_config()
WORK = pathlib.Path(CFG["work"])
GIT = CFG["git"] or "git"
PLATFORM = CFG["platform"]
HELPER_NAME = "swiftlet-agent.exe" if PLATFORM == "win" else "swiftlet-agent"


def for_platform(rec):
    return PLATFORM in rec.get("platforms", ["win", "linux"])


def die(msg, code=1):
    print(f"\nSTOPPED: {msg}", flush=True)
    sys.exit(code)


def rmtree(d, tries=10):
    """shutil.rmtree that waits out a short lock (a virus scanner or indexer holding a
    just-written file made the first build of 25 Dec 2026 stop with WinError 32)."""
    def writable(func, path, exc):
        # git marks its object files read-only; a second refit of the same change stopped
        # with WinError 5 on them (25 Dec 2026)
        os.chmod(path, 0o666)
        func(path)
    for i in range(tries):
        try:
            return shutil.rmtree(d, onexc=writable)
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(1)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def opt(name, default=None):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 >= len(sys.argv):
            die(f"{name} needs a value")
        return sys.argv[i + 1]
    return default


def env():
    e = dict(os.environ)
    e["FFP_SLOTS"] = CFG["slots"]
    e["FFP_PROJECT"] = str(ROOT)
    e["FFP_WORK"] = str(WORK)
    return e


def series():
    """The ordered changes; --series FILE gives another list (e.g. one group taken out)."""
    f = pathlib.Path(opt("--series") or ROOT / "patches/series.json")
    return [e for e in json.loads(f.read_text(encoding="utf-8")) if for_platform(e)]


def upstream():
    """upstream.json; on Linux its "official" is the Linux record ("officialLinux")."""
    up = json.loads((ROOT / "upstream.json").read_text(encoding="utf-8"))
    if PLATFORM == "linux":
        up["official"] = up.get("officialLinux") or die("upstream.json has no officialLinux record")
    return up


def patch_file(e):
    """The change file of a series entry: patches/NN-name/change.patch, or "patchFile"
    (a variant for a test series, e.g. a later change refitted for a loss proof)."""
    return ROOT / e["patchFile"] if e.get("patchFile") else ROOT / e["dir"] / "change.patch"


def patch_paths(text):
    out = []
    for line in text.splitlines():
        m = re.match(r"^diff --git a/(\S+) b/(\S+)", line)
        if m:
            out += [m.group(1), m.group(2)]
        if line.startswith(("deleted file mode", "rename from", "GIT binary patch")):
            die(f"a change deletes, renames or carries binary files ({line}); not handled")
    return sorted(set(out))


def is_test(path):
    parts = path.split("/")
    return (any(p in ("test", "tests") for p in parts[:-1])
            or parts[-1] in ("browser.toml", "xpcshell.toml", "mochitest.toml"))


def gitapply(tree, patch, check=False, reject=False):
    a = [GIT, "-c", "core.autocrlf=false", "-c", "core.safecrlf=false", "apply", "-v", "--whitespace=nowarn"]
    if check:
        a.append("--check")
    if reject:
        a.append("--reject")
    # The work folders lie inside this project's own git repository: without the
    # ceiling, git apply would take paths relative to the project and skip them all.
    e = dict(os.environ, GIT_CEILING_DIRECTORIES=str(pathlib.Path(tree).resolve().parent))
    return subprocess.run(a + [str(patch)], cwd=tree, capture_output=True, env=e)


def official_record(folder):
    folder = pathlib.Path(folder)
    import configparser
    app = configparser.ConfigParser()
    app.read(folder / "application.ini", encoding="utf-8")
    plat = configparser.ConfigParser()
    plat.read(folder / "platform.ini", encoding="utf-8")
    files = {}
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            files[p.relative_to(folder).as_posix()] = sha(p.read_bytes())
    return {"version": app["App"]["Version"], "buildID": app["App"]["BuildID"],
            "sourceStamp": app["App"]["SourceStamp"], "repository": app["App"]["SourceRepository"],
            "platformSourceStamp": plat["Build"]["SourceStamp"], "files": files}


# ---------------------------------------------------------------- assemble
def apply_series(tree, upto=None, stop_on_fail=True):
    """Apply 00-base .. 14 (or up to, not including, `upto`) on tree; returns records."""
    done = []
    main = {x["name"]: x["sha256"] for x in json.loads((ROOT / "patches/series.json").read_text(encoding="utf-8"))}
    for e in series():
        if upto and e["name"] == upto:
            break
        f = patch_file(e)
        # a test series (--series, e.g. tests/loss) uses the change files of the real series:
        # their hash is the one in patches/series.json, so a refit does not leave it stale
        want = e["sha256"] if e.get("patchFile") else main.get(e["name"], e["sha256"])
        if sha(f.read_bytes()) != want and not e.get("allowChanged"):
            die(f"{f} differs from the hash in patches/series.json; if you repaired it on purpose, "
                "run refit --save (it updates the hash)")
        r = gitapply(tree, f, check=True)
        if r.returncode:
            if stop_on_fail:
                places = re.findall(r"error: patch failed: (.+):(\d+)", r.stderr.decode(errors="replace"))
                where = "; ".join(f"{a}, part starting at line {n}" for a, n in places) or r.stderr.decode(errors="replace")[:400]
                die(f"change {e['name']} does not fit after {', '.join(x['name'] for x in done) or 'the upstream source'}: "
                    f"{where}. Run tools/ff.py update or refit (UPDATE.md).")
            done.append(dict(e, ok=False))
            continue
        r = gitapply(tree, f)
        if r.returncode:
            die(f"git apply {e['name']}: {r.stderr.decode(errors='replace')[:400]}")
        done.append(dict(e, ok=True))
    return done


OMNI_KEY = {"omni.ja": "gre", "browser/omni.ja": "browser"}


def binary_records():
    """(series entry, file record) for every binary file of the series, hashes checked."""
    out = []
    for e in series():
        for rec in (r for r in e.get("files", []) if for_platform(r)):
            f = ROOT / e["dir"] / rec["file"]
            if not f.exists():
                die(f"{e['name']}: binary file {f} is missing")
            if sha(f.read_bytes()) != rec["sha256"]:
                die(f"{e['name']}: {f} differs from the hash in patches/series.json")
            if rec["to"] not in OMNI_KEY and rec["to"] != "loose":
                die(f"{e['name']}: binary file target {rec['to']!r} is not omni.ja, browser/omni.ja or loose")
            out.append((e, rec))
    return out


def binary_spec():
    """binary.json for make.py: which archive entries and loose files come from which change."""
    spec = {"omni": {"gre": {}, "browser": {}}, "loose": {}}
    for e, rec in binary_records():
        r = {"file": f"binary/{e['name']}/{rec['file']}", "sha256": rec["sha256"], "change": e["name"],
             **({"new": True} if rec.get("new") else {})}
        if rec["to"] == "loose":
            if rec["path"] in spec["loose"]:
                die(f"loose file {rec['path']} comes from two changes")
            spec["loose"][rec["path"]] = r
        else:
            k = OMNI_KEY[rec["to"]]
            if rec["entry"] in spec["omni"][k]:
                die(f"{rec['to']} {rec['entry']} is replaced by two changes")
            spec["omni"][k][rec["entry"]] = r
    return spec


def leave_out_entry_lines():
    """(series entry, archive key, entry or folder/) of every leave-out-entries.txt of the
    series: archive entries the packer leaves out (tools/pack/make.py reads the same lines)."""
    out = []
    for e in series():
        f = ROOT / e["dir"] / "leave-out-entries.txt"
        if f.exists():
            for line in f.read_text(encoding="utf-8").splitlines():
                m = re.match(r"^(omni\.ja|browser/omni\.ja)\s{2,}(\S+)\s{2,}\S", line)
                if m:
                    out.append((e, OMNI_KEY[m.group(1)], m.group(2)))
    return out


def touched_files():
    t = set()
    for e in series():
        t |= set(patch_paths(patch_file(e).read_text(encoding="utf-8", errors="replace")))
    return t


def assemble(upstream_dir=None, adlist_overlay=True, tree_dir=None):
    """Build work/package (the layout tools/pack/make.py reads) and work/tree
    (upstream source + every change, test files included) from this project."""
    up_dir = pathlib.Path(upstream_dir) if upstream_dir else ROOT / "upstream/source"
    up = upstream()
    tree_final = pathlib.Path(tree_dir) if tree_dir else WORK / "tree"
    pkg, tree = WORK / "package.new", tree_final.with_name(tree_final.name + ".new")
    for d in (pkg, tree):
        if d.exists():
            rmtree(d)
    touched = touched_files()
    head = {}
    for p in sorted(touched):
        f = up_dir / p
        if f.exists():
            head[p] = f.read_bytes()
            (tree / p).parent.mkdir(parents=True, exist_ok=True)
            (tree / p).write_bytes(head[p])
    tree.mkdir(parents=True, exist_ok=True)
    recs = apply_series(tree)
    for r in recs:
        print(f"applied {r['name']}")
    # Swiftlet's own version (VERSION) goes in where a change has the mark @SWIFTLET_VERSION@
    # (the pref swiftlet.version, shown in the About window)
    ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip().encode()
    for p in sorted(touched):
        if (tree / p).exists() and b"@SWIFTLET_VERSION@" in (b := (tree / p).read_bytes()):
            (tree / p).write_bytes(b.replace(b"@SWIFTLET_VERSION@", ver))
    final = {p: (tree / p).read_bytes() for p in sorted(touched) if (tree / p).exists()}
    gone = sorted(p for p in head if p not in final)
    if gone:
        die(f"files removed by a change, not handled: {gone[:5]}")
    if adlist_overlay and (ROOT / "adlist/adfilter-list.txt").exists():
        final[ADLIST] = (ROOT / "adlist/adfilter-list.txt").read_bytes()
        (tree / ADLIST).write_bytes(final[ADLIST])
        print("ad list: the refreshed list in adlist/adfilter-list.txt replaces the one of the changes")
    changed = sorted(p for p in final if head.get(p) != final[p])
    pack = [p for p in changed if not is_test(p)]
    tracked = [p for p in pack if p in head]
    src = pkg / "source"
    for p in pack:
        (src / "work" / p).parent.mkdir(parents=True, exist_ok=True)
        (src / "work" / p).write_bytes(final[p])
    for p in tracked:
        (src / "head" / p).parent.mkdir(parents=True, exist_ok=True)
        (src / "head" / p).write_bytes(head[p])
    base = ROOT / "upstream/source"     # Mozilla's jar code always from the project copy
    extra = ["config/milestone.txt"] + sorted(
        p.relative_to(base).as_posix() for p in (base / "python").rglob("*.py"))
    for p in extra:
        (src / "work" / p).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(base / p, src / "work" / p)
    # leave-out lists and the patches.json make.py reads
    (pkg / "patches").mkdir(parents=True)
    pj = []
    for i, e in enumerate(series()):
        n = f"{i:02d}-{e['name']}"
        shutil.copyfile(patch_file(e), pkg / "patches" / f"{n}.patch")
        rec = {"name": e["name"], "patch": f"patches/{n}.patch", "what": e.get("purpose", "")}
        lo = ROOT / e["dir"] / "leave-out.txt"
        if lo.exists():
            shutil.copyfile(lo, pkg / "patches" / f"{n}.leave-out.txt")
            rec["leaveOut"] = f"patches/{n}.leave-out.txt"
        lo = ROOT / e["dir"] / "leave-out-entries.txt"
        if lo.exists():
            shutil.copyfile(lo, pkg / "patches" / f"{n}.leave-out-entries.txt")
            rec["leaveOutEntries"] = f"patches/{n}.leave-out-entries.txt"
        pj.append(rec)
    (pkg / "patches.json").write_text(json.dumps(pj, indent=1), encoding="utf-8")
    binary = binary_spec()
    if binary["omni"]["gre"] or binary["omni"]["browser"] or binary["loose"]:
        for e, rec in binary_records():
            dest = pkg / "binary" / e["name"] / rec["file"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / e["dir"] / rec["file"], dest)
        (pkg / "binary.json").write_text(json.dumps(binary, indent=1), encoding="utf-8")
    # helper: the pinned build (helper/helper.json; a release run on GitHub names its own pin
    # file in SWIFTLET_HELPER_PIN, see CONTRIBUTING.md "The helper's hash")
    hx = pathlib.Path(CFG["helper_exe"])
    pin_file = pathlib.Path(os.environ.get("SWIFTLET_HELPER_PIN") or ROOT / "helper/helper.json")
    pin = json.loads(pin_file.read_text(encoding="utf-8"))
    if PLATFORM != "win":
        pin = pin.get(PLATFORM) or die(f"helper/helper.json has no pinned {PLATFORM} build")
    if not hx.exists():
        die(f"the helper {hx} (config.json helper_exe) is missing; build it with tools/ff.py helper")
    hb = hx.read_bytes()
    if sha(hb) != pin["sha256"]:
        die(f"{hx} is not the pinned helper build ({pin_file.name}); rebuild or update the pin on purpose")
    (src / HELPER_NAME).write_bytes(hb)
    status = [(" M" if p in head else "??", p) for p in pack]
    man = {
        "head": up["source"]["revision"], "tag": up["source"]["tag"], "tagCommit": up["source"]["revision"],
        "commitDate": up["source"]["commitDate"], "status": status, "tracked": tracked,
        "helper": {"from": "helper (pinned build)" if pin_file.name == "helper.json" else
                   f"helper (built in this run, pin {pin_file.name})", "sha256": sha(hb), "size": len(hb)},
        "written": time.strftime("%Y-%m-%d %H:%M:%S")}
    if PLATFORM != "win":
        man["platform"] = PLATFORM      # read by make_base.py (absent = win)
    (src / "manifest.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
    shutil.copyfile(ROOT / "adlist/adfilter.extra.txt", pkg / "adfilter.extra.txt")
    for n in ("make.py", "make_base.py", "adlist.py", "adlist-sources.json", "clear-startup-cache.ps1", "move.py", "move.ps1",
              "ownexe.py", "open.py"):
        shutil.copyfile(TOOLS / "pack" / n, pkg / n)
    files = {f.relative_to(pkg).as_posix(): sha(f.read_bytes()) for f in sorted(pkg.rglob("*")) if f.is_file()}
    (pkg / "package.json").write_text(json.dumps({
        "collected": time.strftime("%Y-%m-%d %H:%M:%S"), "from": "project",
        "patches": [e["name"] for e in series()], "files": files}, indent=1), encoding="utf-8")
    for new, old in ((pkg, WORK / "package"), (tree, tree_final)):
        if old.exists():
            rmtree(old)
        new.rename(old)
    print(f"assembled: {len(pack)} files to pack ({len(tracked)} changed, {len(pack) - len(tracked)} new), "
          f"{len(changed) - len(pack)} test files in {tree_final}")
    return WORK / "package"


def compare_trees(a, b):
    """Files only in a, only in b, and different. On Linux also a differing mode or link
    (a link counts as different when its target differs) makes a file different."""
    a, b = pathlib.Path(a), pathlib.Path(b)
    fa = {p.relative_to(a).as_posix(): p for p in a.rglob("*") if p.is_file() or p.is_symlink()}
    fb = {p.relative_to(b).as_posix(): p for p in b.rglob("*") if p.is_file() or p.is_symlink()}
    only_a, only_b = sorted(set(fa) - set(fb)), sorted(set(fb) - set(fa))

    def posix_same(x, y):
        if os.name != "posix":
            return True
        if x.is_symlink() or y.is_symlink():
            return x.is_symlink() and y.is_symlink() and os.readlink(x) == os.readlink(y)
        return x.lstat().st_mode == y.lstat().st_mode
    diff = [r for r in sorted(set(fa) & set(fb))
            if not posix_same(fa[r], fb[r]) or fa[r].stat().st_size != fb[r].stat().st_size
            or fa[r].read_bytes() != fb[r].read_bytes()]
    return len(fa), only_a, only_b, diff


def cmd_build():
    official = opt("--official", CFG["official"])
    # absolute: the packer's start check makes a file:// address from it (a relative --out
    # stopped the simulated-update build with "relative path can't be expressed as a file URI")
    out = pathlib.Path(opt("--out", str(WORK / "build"))).resolve()
    out.mkdir(parents=True, exist_ok=True)
    # A build into another folder (trials, loss proofs) keeps its own tree beside it, so
    # work/tree keeps the test files of the full series.
    pkg = assemble(opt("--upstream"), tree_dir=(out / "tree") if opt("--out") else None)
    if "--assemble-only" in sys.argv:
        print(f"assembled only (no packing): {pkg}")
        return
    a = [sys.executable, "-I", "-B", str(pkg / "make.py"), "--official", official, "--base", str(out)]
    if "--no-start" in sys.argv:
        a.append("--no-start")
    r = subprocess.run(a, env=env())
    if r.returncode:
        die(f"packing failed (exit {r.returncode}); {out / 'make-report.json'} has the checks")
    # The reference (config.json) is the browser this project must reproduce exactly: compared
    # only for the configured official Firefox with the project's own series and upstream.
    # Updates (--upstream), other officials and test series (--series) differ by design.
    plain = not opt("--upstream") and not opt("--series") and \
        pathlib.Path(official).resolve() == pathlib.Path(CFG["official"]).resolve()
    ref = opt("--compare", CFG.get("reference") if plain else None)
    if ref and pathlib.Path(ref).exists():
        n, oa, ob, diff = compare_trees(out / "firefox", ref)
        same = not oa and not ob and not diff
        # Differences the project made on purpose after the reference was built (config.json
        # "referenceDifferences": {archive: [entries]}): the build must differ in exactly those.
        allowed = dict(CFG.get("referenceDifferences") or {})
        # "onlyOurs": loose files the project adds on purpose (the brand's window icon)
        allowed_new = sorted(allowed.pop("onlyOurs", []))
        # "changedLoose": loose files that differ on purpose (distribution/policies.json)
        allowed_changed = sorted(allowed.pop("changedLoose", []))
        entries = {}
        for rel in diff:
            if rel.endswith("omni.ja"):
                ja, jb = read_jar(out / "firefox" / rel), read_jar(pathlib.Path(ref) / rel)
                entries[rel] = {"onlyOurs": sorted(set(ja.entries) - set(jb.entries)),
                                "onlyReference": sorted(set(jb.entries) - set(ja.entries)),
                                "different": sorted(x for x in set(ja.entries) & set(jb.entries)
                                                    if ja[x].read() != jb[x].read())}
        expected = (not same and (allowed or allowed_new) and sorted(oa) == allowed_new and not ob
                    and sorted(diff) == sorted(list(allowed) + allowed_changed)
                    and all(entries[r] == {"onlyOurs": [], "onlyReference": [], "different": sorted(v)}
                            for r, v in allowed.items()))
        rec = {"reference": ref, "files": n, "onlyOurs": oa, "onlyReference": ob, "different": diff,
               "differentEntries": entries, "expectedDifferencesOnly": bool(expected),
               "byteIdentical": same, "time": time.strftime("%Y-%m-%d %H:%M:%S")}
        (out / "compare.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
        print(f"compare with {ref}: {n} files, {'BYTE-IDENTICAL' if same else 'DIFFERENT'}"
              + ("" if same else f" (only ours {oa[:5]}, only reference {ob[:5]}, different {diff[:5]})"))
        for rel, d in entries.items():
            print(f"  {rel}: entries only ours {d['onlyOurs'][:5]}, only reference {d['onlyReference'][:5]}, "
                  f"different {d['different'][:8]}")
        if expected:
            print("  = exactly the differences listed in config.json referenceDifferences (made on purpose)")
        elif not same:
            sys.exit(2)


# ------------------------------------------------------------------ update
def read_jar(path):
    sys.path.insert(0, str(ROOT / "upstream/source/python/mozbuild"))
    from mozpack.mozjar import JarReader
    return JarReader(data=pathlib.Path(path).read_bytes())


def packed_entries(folder):
    folder = pathlib.Path(folder)
    return {k: read_jar(folder / rel) for k, rel in (("gre", "omni.ja"), ("browser", "browser/omni.ja"))}


def find_packed(jars, p, release_bytes):
    """Archive entry that is the packed form of source file p (same rule as make_base.find_entry)."""
    base = pathlib.PurePosixPath(p).name
    cands = [(k, n) for k in jars for n in jars[k].entries
             if n == f"moz-src/{p}" or n.endswith("/" + base) or n == base]
    exact = [(k, n) for k, n in cands if jars[k][n].read() == release_bytes]
    if len(exact) == 1:
        return exact[0], True
    direct = [(k, n) for k, n in cands if n == f"moz-src/{p}"]
    if len(direct) == 1:
        return direct[0], False
    if len(cands) == 1:
        return cands[0], False
    return None, False


def udiff(a, b, name, context=3):
    import difflib
    return "".join(difflib.unified_diff(a.decode("utf-8", "replace").splitlines(True),
                                        b.decode("utf-8", "replace").splitlines(True),
                                        f"a/{name} (official {upstream()['official']['version']})",
                                        f"b/{name} (new official)", n=context))


def hunk_ranges(rej_text):
    out = []
    for m in re.finditer(r"^@@ -(\d+)(?:,(\d+))? ", rej_text, re.M):
        s = int(m.group(1))
        out.append((s, s + int(m.group(2) or 1)))
    return out


def upstream_near(diff_text, ranges, margin=40):
    """The parts of upstream's diff of one file that lie near our rejected hunks."""
    parts = re.split(r"(?m)^(?=@@ )", diff_text)
    keep = []
    for part in parts[1:]:
        m = re.match(r"@@ -(\d+)(?:,(\d+))?", part)
        s = int(m.group(1))
        e = s + int(m.group(2) or 1)
        if any(s - margin <= re_ and e + margin >= rs for rs, re_ in ranges):
            keep.append(part)
    return "".join(keep) or "(no upstream change within 40 lines; the failure comes from an earlier change of ours or of upstream elsewhere in the file)"


def cmd_update():
    if opt("--accept"):
        return accept_update(opt("--accept"))
    new = opt("--official")
    if not new:
        die("update needs --official NEWDIR (an official Firefox folder already on this PC)")
    new = pathlib.Path(new)
    up = upstream()
    oldf = pathlib.Path(CFG["official"])
    old_rec = official_record(oldf)
    if old_rec["files"] != up["official"]["files"]:
        die(f"{oldf} (config.json official) is not the Firefox upstream.json describes")
    new_rec = official_record(new)
    name = f"{new_rec['version']}-{new_rec['buildID']}"
    out = WORK / "update" / name
    if out.exists():
        rmtree(out)
    (out / "source").mkdir(parents=True)
    src = ROOT / "upstream/source"
    shutil.copytree(src, out / "source", dirs_exist_ok=True)
    print(f"update: official {up['official']['version']} ({up['official']['buildID']}) -> "
          f"{new_rec['version']} ({new_rec['buildID']})")
    oj, nj = packed_entries(oldf), packed_entries(new)
    notes, upstream_diff = [], {}
    changed_files = 0
    for p in sorted(touched_files()):
        f = src / p
        if not f.exists():
            continue
        rel = f.read_bytes()
        where, exact = find_packed(oj, p, rel)
        if not where:
            special = p in ("browser/app/profile/firefox.js", "browser/components/BrowserComponents.manifest",
                            "browser/components/aiwindow/ui/aiwindow.manifest") \
                or p.endswith("moz.build")
            notes.append(f"{p}: " + ("packed in another form; the packer applies our added or removed lines to the "
                                     "new official's packed file and stops if they do not fit" if special else
                                     f"not packed (build or test file); kept at the {up['official']['version']} source"))
            continue
        k, n = where
        if n not in nj[k].entries:
            notes.append(f"{p}: GONE in the new official ({k} {n}); every change to it must be redone")
            (out / "source" / p).unlink()
            continue
        ob, nb = oj[k][n].read(), nj[k][n].read()
        if ob == nb:
            continue
        changed_files += 1
        upstream_diff[p] = udiff(ob, nb, p)
        if exact:
            (out / "source" / p).write_bytes(nb)
        else:
            notes.append(f"{p}: the packed file is not the plain source (preprocessed); upstream's change "
                         "is shown but the new source could not be derived, kept at the old source")
    for e, rec in binary_records():
        if rec["to"] == "loose":
            if (new / rec["path"]).exists():
                notes.append(f"BINARY {e['name']}: the new official ships its own {rec['path']}; ours may not "
                             "replace an official file (the build stops); rename ours or drop it with the user's yes")
            continue
        k, n = OMNI_KEY[rec["to"]], rec["entry"]
        if rec.get("new"):
            if n in nj[k].entries:
                notes.append(f"BINARY {e['name']}: the new official ships its own {n}; ours may not take its "
                             "place (the build stops); rename ours")
        elif n not in nj[k].entries:
            notes.append(f"BINARY {e['name']}: {rec['to']} {n} is GONE in the new official; find where the new "
                         "official keeps that picture and point the entry there (the build stops until then)")
        elif n in oj[k].entries and oj[k][n].read() != nj[k][n].read():
            notes.append(f"BINARY {e['name']}: upstream changed {rec['to']} {n} (size {len(oj[k][n].read())} -> "
                         f"{len(nj[k][n].read())} bytes); ours still replaces it; check that ours still fits "
                         "(size, format) by looking at the new official's file")
    for e, k, prefix in leave_out_entry_lines():
        hits = [n for n in nj[k].entries if n == prefix or (prefix.endswith("/") and n.startswith(prefix))]
        if not hits:
            notes.append(f"LEAVE-OUT {e['name']}: {prefix} ({k}) is GONE in the new official; take the line out "
                         f"of {e['dir']}/leave-out-entries.txt (the build stops until then)")
        elif prefix.endswith("/"):
            old = {n for n in oj[k].entries if n.startswith(prefix)}
            new_in = sorted(set(hits) - old)
            if new_in:
                notes.append(f"LEAVE-OUT {e['name']}: the new official has new entries in {prefix} ({k}), which "
                             f"are left out too: {new_in[:5]}; check that nothing kept uses them")
    (out / "upstream-changes.diff").write_text("".join(upstream_diff.values()), encoding="utf-8")
    # try the series, one change at a time, keeping every hunk that fits
    tree = out / "tree"
    for p in touched_files():
        f = out / "source" / p
        if f.exists():
            (tree / p).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, tree / p)
    tree.mkdir(exist_ok=True)
    tasks = []
    for e in series():
        f = patch_file(e)
        r = gitapply(tree, f, check=True)
        if r.returncode == 0:
            gitapply(tree, f)
            print(f"  fits: {e['name']}")
            continue
        for rej in tree.rglob("*.rej"):
            rej.unlink()
        gitapply(tree, f, reject=True)
        for rej in sorted(tree.rglob("*.rej")):
            p = rej.relative_to(tree).as_posix()[:-4]
            text = rej.read_text(encoding="utf-8", errors="replace")
            ranges = hunk_ranges(text)
            tasks.append({
                "change": e["name"], "dir": e["dir"], "group": e.get("group"), "purpose": e.get("purpose"),
                "achieves": e.get("achieves"), "tests": e.get("tests", []), "file": p,
                "parts": len(ranges), "ourRejectedParts": text,
                "upstreamChangeThere": upstream_near(upstream_diff.get(p, ""), ranges)
                if p in upstream_diff else "(upstream did not change this file; an earlier change of ours that did not fit leaves it different)"})
            rej.unlink()
        print(f"  DOES NOT FIT: {e['name']} ({sum(1 for t in tasks if t['change'] == e['name'])} file(s))")
    (out / "upstream.next.json").write_text(json.dumps({"official": new_rec}, indent=1), encoding="utf-8")
    (out / "tasks.json").write_text(json.dumps({"from": up["official"]["version"], "to": new_rec["version"],
                                                "upstreamFilesChanged": changed_files, "notes": notes,
                                                "tasks": tasks}, indent=1), encoding="utf-8")
    md = [f"# Update {up['official']['version']} -> {new_rec['version']} ({new_rec['buildID']})", "",
          f"Upstream changed {changed_files} of the files our changes touch. "
          f"{len(tasks)} task(s); repair each with `python -I -B tools/ff.py refit CHANGE --upstream {(out / 'source').as_posix()}` "
          "(UPDATE.md, step 4).", ""]
    md += [f"- note: {n}" for n in notes]
    for i, t in enumerate(tasks, 1):
        md += ["", f"## Task {i}: change `{t['change']}`, file `{t['file']}` ({t['parts']} part(s) do not fit)", "",
               f"Purpose: {t['purpose']}", "", f"What it achieves: {t['achieves']}", "",
               f"Tests that prove it (all must pass after the repair): {', '.join(t['tests'])}", "",
               "Upstream's change at that place:", "", "```diff", t["upstreamChangeThere"].rstrip(), "```", "",
               "Our parts that no longer fit:", "", "```diff", t["ourRejectedParts"].rstrip(), "```"]
    if not tasks:
        md += ["", "Every change fits. Next: `tools/ff.py build --official NEWDIR --upstream "
               f"{(out / 'source').as_posix()}`, then all of tests (a) and (b), then `update --accept {name}`."]
    (out / "TASKS.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\n{len(tasks)} task(s); list: {out / 'TASKS.md'}")
    sys.exit(3 if tasks else 0)


def accept_update(name):
    out = WORK / "update" / name
    nxt = json.loads((out / "upstream.next.json").read_text(encoding="utf-8"))
    t = json.loads((out / "tasks.json").read_text(encoding="utf-8"))
    r = WORK / "tree.check"
    if r.exists():
        rmtree(r)
    r.mkdir(parents=True)
    for p in touched_files():
        f = out / "source" / p
        if f.exists():
            (r / p).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, r / p)
    apply_series(r)          # stops if a change still does not fit
    rmtree(r)
    old = ROOT / "upstream"
    hist = ROOT / "upstream/previous" / upstream()["official"]["version"]
    if hist.exists():
        rmtree(hist)
    hist.mkdir(parents=True)
    shutil.copytree(old / "source", hist / "source")
    shutil.copyfile(ROOT / "upstream.json", hist / "upstream.json")
    rmtree(old / "source")
    shutil.copytree(out / "source", old / "source")
    up = upstream()
    up["previous"] = f"upstream/previous/{up['official']['version']}"
    up["official"] = nxt["official"]
    up["source"]["derivedFrom"] = (f"source {up['source']['tag']} with the new official's packed files "
                                   f"for the {t['upstreamFilesChanged']} files upstream changed")
    (ROOT / "upstream.json").write_text(json.dumps(up, indent=1), encoding="utf-8")
    print(f"upstream is now {nxt['official']['version']}; the old one is in {hist}. "
          "Set config.json official (and reference) as UPDATE.md step 7 says, build once more and commit.")


# ------------------------------------------------------------------- refit
def cmd_refit():
    name = sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else die("refit needs a change name")
    s = series()
    e = next((x for x in s if x["name"] == name), None) or die(f"no change named {name}")
    d = WORK / "refit" / name
    patch = patch_file(e)
    g = lambda *a, **k: subprocess.run([GIT, "-C", str(d), "-c", "core.autocrlf=false", "-c", "core.safecrlf=false",
                                        "-c", "user.name=refit", "-c", "user.email=refit@localhost", *a],
                                       capture_output=True, **k)
    if "--save" in sys.argv:
        g("add", "-A")
        diff = g("diff", "--cached", "--full-index", "--no-renames", "HEAD").stdout
        if not diff.strip():
            die("nothing changed in the refit folder")
        if list(d.rglob("*.rej")):
            die("there are still .rej files in the refit folder; finish those parts first")
        if opt("--save-to"):
            dest = ROOT / opt("--save-to")
            dest.write_bytes(diff)
            print(f"saved the variant to {dest} (sha256 {sha(diff)}); the series is unchanged")
            return
        patch.write_bytes(diff)
        s = json.loads((ROOT / "patches/series.json").read_text(encoding="utf-8"))   # both platforms' changes
        for x in s:
            if x["name"] == name:
                x["sha256"] = sha(diff)
                x.setdefault("history", []).append({"refit": time.strftime("%Y-%m-%d %H:%M")})
        (ROOT / "patches/series.json").write_text(json.dumps(s, indent=1), encoding="utf-8")
        print(f"saved {patch}; now run the later changes again (update, or build) and the tests (UPDATE.md)")
        return
    upd = pathlib.Path(opt("--upstream", str(ROOT / "upstream/source")))
    if d.exists():
        rmtree(d)
    d.mkdir(parents=True)
    for p in touched_files():
        f = upd / p
        if f.exists():
            (d / p).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, d / p)
    apply_series(d, upto=name, stop_on_fail=False)
    g("init", "-q")
    g("add", "-A")
    g("commit", "-q", "-m", f"state before {name}")
    r = gitapply(d, patch, reject=True)
    (d.parent / f"{name}.json").write_text(json.dumps({"upstream": str(upd)}), encoding="utf-8")
    rej = [p.relative_to(d).as_posix() for p in d.rglob("*.rej")]
    print(f"refit folder {d}: state before {name}, with every part of it that fits applied.")
    print("Parts that do not fit: " + (", ".join(rej) if rej else "none"))
    print(f"Edit the files there until the change does what its purpose says, delete the .rej files, then "
          f"run: python -I -B tools/ff.py refit {name} --save")


# --------------------------------------------------------------- ad list
def cmd_refresh_adlist():
    pkg = assemble()
    a = [sys.executable, "-I", "-B", str(pkg / "adlist.py")]
    if "--force" in sys.argv:
        a.append("--force")
    if opt("--from-dir"):
        a += ["--from-dir", opt("--from-dir")]
    r = subprocess.run(a, env=env())
    if r.returncode == 0:
        (ROOT / "adlist").mkdir(exist_ok=True)
        shutil.copyfile(pkg / "source/work" / ADLIST, ROOT / "adlist/adfilter-list.txt")
        print("new ad list in adlist/adfilter-list.txt (used by the next build); run build and tests a+b")
    sys.exit(r.returncode)


# ---------------------------------------------------------------- package
def cmd_package():
    """dist/swiftlet-<VERSION>-<platform>/ and its archive (.zip on Windows, .tar.xz on Linux),
    plus its line in dist/SHA256SUMS. The release holds no Mozilla program, no Mozilla picture
    and no ad list: the installer builds Swiftlet on the user's PC from the user's official
    Firefox, and makes the ad list there (package/adlist.py)."""
    import tarfile
    import zipfile
    ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    pkg = assemble(adlist_overlay=False)
    meta = json.loads((pkg / "package.json").read_text(encoding="utf-8"))
    meta["release"] = ver
    meta["firefox"] = upstream()["official"]["version"]   # the installers check it first
    (pkg / "package.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    name = f"swiftlet-{ver}-" + ("windows-x64" if PLATFORM == "win" else "linux-x86_64")
    dist = ROOT / "dist"
    out = dist / name
    if out.exists():
        rmtree(out)
    out.mkdir(parents=True)
    shutil.copytree(pkg, out / "package")
    if PLATFORM == "win":
        for n in ("install.ps1", "uninstall.ps1", "Swiftlet.cmd", "Swiftlet update.cmd",
                  "Swiftlet move from Firefox.cmd"):
            shutil.copyfile(TOOLS / "pack/win" / n, out / n)
        shutil.copyfile(ROOT / "patches/16-brand/files/loose/browser/chrome/icons/default/brand-window.ico",
                        out / "Swiftlet.ico")
    else:
        for n in ("install.sh", "update.sh", "uninstall.sh", "move-from-firefox.sh", "swiftlet", "swiftlet.desktop"):
            shutil.copy2(TOOLS / "pack/linux" / n, out / n)
    for n in ("README.md", "LICENSE", "THIRD-PARTY.md", "CHANGELOG.md", "SECURITY.md"):
        shutil.copyfile(ROOT / n, out / n)
    shutil.copytree(ROOT / "licenses", out / "licenses")
    files = sorted(p for p in out.rglob("*") if p.is_file())
    if PLATFORM == "win":
        arc = dist / f"{name}.zip"
        with zipfile.ZipFile(arc, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for p in files:
                z.write(p, f"{name}/{p.relative_to(out).as_posix()}")
    else:
        run = {"install.sh", "update.sh", "uninstall.sh", "move-from-firefox.sh", "swiftlet", "package/source/swiftlet-agent"}
        for p in [out, *out.rglob("*")]:
            os.chmod(p, 0o755 if p.is_dir() or p.relative_to(out).as_posix() in run else 0o644)
        arc = dist / f"{name}.tar.xz"

        def plain(ti):
            ti.uid = ti.gid = 0
            ti.uname = ti.gname = ""
            return ti
        with tarfile.open(arc, "w:xz", preset=9) as tz:
            tz.add(out, name, filter=plain)
    sums = dist / "SHA256SUMS"
    lines = [l for l in (sums.read_text(encoding="utf-8").splitlines() if sums.exists() else [])
             if not l.endswith("  " + arc.name)]
    lines.append(f"{sha(arc.read_bytes())}  {arc.name}")
    sums.write_text("\n".join(sorted(lines, key=lambda l: l.split("  ")[1])) + "\n", encoding="utf-8")
    print(f"release {arc} ({arc.stat().st_size:,} bytes), {len(files)} files; sha256 in {sums}")
    print("check it: python -I -B tools/check-release.py --words FILE " + str(arc))


# ------------------------------------------------------------------- tests
def cmd_test():
    sys.path.insert(0, str(ROOT / "tests"))
    import runner
    sys.exit(runner.main(sys.argv[2:], CFG, ROOT, env()))


def cmd_upstream_add():
    """Add release files that a new change touches (and upstream/source lacks) from a git
    clone that has upstream.json's source revision: git show REVISION:PATH, byte for byte."""
    repo = opt("--from-git") or die("upstream-add needs --from-git REPO (a Firefox git clone with the release commit)")
    up = upstream()
    rev = up["source"]["revision"]
    paths = [a for a in sys.argv[2:] if not a.startswith("--") and a != repo]
    if not paths:
        die("upstream-add needs one or more paths")
    for p in paths:
        r = subprocess.run([GIT, "-C", repo, "show", f"{rev}:{p}"], capture_output=True)
        if r.returncode:
            die(f"{p} is not in {repo} at {rev}: {r.stderr.decode(errors='replace')[:200]}")
        f = ROOT / "upstream/source" / p
        if f.exists() and f.read_bytes() != r.stdout:
            die(f"{f} exists with other bytes than the release file; not overwritten")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(r.stdout)
        up["source"]["files"][p] = sha(r.stdout)
        print(f"added {p} ({len(r.stdout)} bytes, release {up['source']['tag']})")
    up["source"]["files"] = dict(sorted(up["source"]["files"].items()))
    (ROOT / "upstream.json").write_text(json.dumps(up, indent=1), encoding="utf-8")


def cmd_add_files():
    """Fill a series entry's "files" from DIR/omni.ja/..., DIR/browser/omni.ja/..., DIR/loose/...:
    copies them to patches/NN-name/files/ and writes their hashes into patches/series.json."""
    args = [a for a in sys.argv[2:] if not a.startswith("--")]
    if len(args) != 2:
        die("add-files needs CHANGE DIR")
    name, src = args[0], pathlib.Path(args[1])
    s = json.loads((ROOT / "patches/series.json").read_text(encoding="utf-8"))
    e = next((x for x in s if x["name"] == name), None) or die(f"no change named {name} in patches/series.json")
    recs = []
    for f in sorted(p for p in src.rglob("*") if p.is_file()):
        full = f.relative_to(src).as_posix()
        rel = full.removeprefix("new/")
        if rel.startswith("browser/omni.ja/"):
            rec = {"to": "browser/omni.ja", "entry": rel[len("browser/omni.ja/"):]}
        elif rel.startswith("omni.ja/"):
            rec = {"to": "omni.ja", "entry": rel[len("omni.ja/"):]}
        elif rel.startswith("loose/"):
            rec = {"to": "loose", "path": rel[len("loose/"):]}
        else:
            die(f"{rel}: not under omni.ja/, browser/omni.ja/ or loose/")
        if rel != full:
            rec["new"] = True
        dest = ROOT / e["dir"] / "files" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, dest)
        rec.update(file=f"files/{rel}", sha256=sha(f.read_bytes()))
        recs.append(rec)
    e["files"] = recs
    (ROOT / "patches/series.json").write_text(json.dumps(s, indent=1), encoding="utf-8")
    print(f"{name}: {len(recs)} binary file(s) in {e['dir']}/files, listed in patches/series.json")


def cmd_add_change():
    """One step for a new change: patches/NN-NAME/change.patch, the release files it touches
    added to upstream/source (upstream-add), the series entry, its binary files (add-files) and
    its tests (entries of --tests-index appended to tests/index.json)."""
    name = sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else die("add-change needs NAME")
    o = {k: opt(f"--{k}") for k in ("patch", "group", "purpose", "achieves", "files", "from-git", "tests-index")}
    for k in ("patch", "group", "purpose", "achieves"):
        if not o[k]:
            die(f"add-change needs --{k}")
    opt_ = o.get
    s = json.loads((ROOT / "patches/series.json").read_text(encoding="utf-8"))
    if any(x["name"] == name for x in s):
        die(f"{name} is already in patches/series.json")
    src = pathlib.Path(o["patch"])
    text = src.read_bytes()
    paths = patch_paths(text.decode("utf-8", errors="replace"))
    up = upstream()
    new_files = set(re.findall(r"(?m)^diff --git a/\S+ b/(\S+)\n(?:new file mode)", text.decode("utf-8", "replace")))
    known = set(up["source"]["files"]) | set(up["source"].get("newInOurChanges", [])) | touched_files()
    missing = [p for p in paths if p not in known and p not in new_files and not (ROOT / "upstream/source" / p).exists()]
    if missing:
        if not opt_("from-git"):
            die(f"the change touches release files that upstream/source lacks: {missing}; give --from-git REPO")
        sys.argv = [sys.argv[0], "upstream-add", "--from-git", opt_("from-git"), *missing]
        cmd_upstream_add()
    d = ROOT / "patches" / f"{len(s):02d}-{name}"
    d.mkdir(parents=True, exist_ok=False)
    (d / "change.patch").write_bytes(text)
    tests = []
    if opt_("tests-index"):
        add = json.loads(pathlib.Path(opt_("tests-index")).read_text(encoding="utf-8"))["tests"]
        idx = json.loads((ROOT / "tests/index.json").read_text(encoding="utf-8"))
        have = {t_["id"] for t_ in idx["tests"]}
        idx["tests"] += [t_ for t_ in add if t_["id"] not in have]
        (ROOT / "tests/index.json").write_text(json.dumps(idx, indent=1), encoding="utf-8")
        tests = [t_["id"] for t_ in add]
    s.append({"name": name, "dir": d.relative_to(ROOT).as_posix(), "sha256": sha(text),
              "came_from": str(src), "group": o["group"],
              "purpose": o["purpose"],
              "achieves": o["achieves"], "tests": tests})
    (ROOT / "patches/series.json").write_text(json.dumps(s, indent=1), encoding="utf-8")
    print(f"added change {name} as {d.relative_to(ROOT).as_posix()} ({len(paths)} files, tests {tests})")
    if opt_("files"):
        sys.argv = [sys.argv[0], "add-files", name, opt_("files")]
        cmd_add_files()
    print("next: tools/ff.py build (all checks), tools/ff.py test a and b, then commit")


def cmd_upstream():
    print(json.dumps(official_record(opt("--official", CFG["official"])), indent=1))


def cmd_helper():
    """Build the AI helper offline against the crates vendored in a Firefox source tree
    (config "firefox_source"), with every local path taken out of the program
    (--remap-path-prefix; strip = true in Cargo.toml). Cargo from config "cargo" or PATH;
    on Windows "rust_home" (a folder with rustup/ and cargo/) may name a Rust of its own."""
    h = ROOT / "helper"
    src = CFG.get("firefox_source") or die('config.json "firefox_source" (a Firefox source tree with '
                                           'third_party/rust) is needed to build the helper')
    native = lambda p: str(pathlib.Path(p).resolve())   # noqa: E731  (the form rustc sees)
    t = (h / "cargo-config.template.toml").read_text(encoding="utf-8")
    toml = lambda p: native(p).replace("\\", "\\\\")  # noqa: E731
    t = (t.replace("@FIREFOX_SOURCE@", pathlib.Path(src).as_posix())
          .replace("@FIREFOX_SOURCE_NATIVE@", toml(src)).replace("@HELPER_NATIVE@", toml(h)))
    (h / ".cargo").mkdir(exist_ok=True)
    (h / ".cargo/config.toml").write_text(t, encoding="utf-8")
    e = env()
    args = [a for a in sys.argv[2:] if a not in ("--platform", "linux", "win")] or ["build", "--release"]
    if PLATFORM == "linux":
        sys.exit(subprocess.run(["nice", "-n", "10", CFG.get("cargo") or "cargo", *args, "--offline"],
                                cwd=h, env=e).returncode)
    if CFG.get("rust_home"):
        rust = pathlib.Path(CFG["rust_home"])
        e.update(RUSTUP_HOME=str(rust / "rustup"), CARGO_HOME=str(rust / "cargo"),
                 PATH=str(rust / "cargo/bin") + os.pathsep + e.get("PATH", ""))
        if CFG.get("rust_toolchain"):
            e["RUSTUP_TOOLCHAIN"] = CFG["rust_toolchain"]
    sys.exit(subprocess.run(["cmd", "/c", str(h / "build.cmd"), *args, "--offline"], env=e).returncode)


def cmd_helper_pin():
    """helper-pin OUT: write a pin file (helper/helper.json's form) for the helper built in this
    run (config helper_exe). Only for a release run on GitHub, whose linker may give other
    bytes than the pinned local build: SWIFTLET_HELPER_PIN=OUT then makes the build, the
    package, check-release and the build test take this pin (CONTRIBUTING.md)."""
    out = sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else die("helper-pin needs OUT")
    hb = pathlib.Path(CFG["helper_exe"]).read_bytes()
    rec = {"sha256": sha(hb), "size": len(hb), "about": "helper built in this run (not the local pin)"}
    pin = {"linux": rec} if PLATFORM == "linux" else rec
    pathlib.Path(out).write_text(json.dumps(pin, indent=1) + "\n", encoding="utf-8")
    print(f"{out}: {PLATFORM} helper {rec['sha256']} ({rec['size']:,} bytes)")


COMMANDS = {"build": cmd_build, "test": cmd_test, "update": cmd_update, "refit": cmd_refit,
            "refresh-adlist": cmd_refresh_adlist, "package": cmd_package, "upstream": cmd_upstream,
            "upstream-add": cmd_upstream_add, "add-files": cmd_add_files, "add-change": cmd_add_change,
            "helper": cmd_helper, "helper-pin": cmd_helper_pin}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        sys.exit(1)
    COMMANDS[sys.argv[1]]()
