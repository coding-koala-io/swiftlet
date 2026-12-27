# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Checks a source folder or a release file before it is published (Python standard library only).

  python -I -B tools/check-release.py [--words FILE] [--fingerprints FILE] PATH...
  python -I -B tools/check-release.py --make-fingerprints OUT OFFICIAL_DIR...

PATH: a folder, a .zip or a .tar.xz (read in memory, never unpacked to disk). Archives inside
(omni.ja, .zip, .xpi, .jar) are read too. It fails (exit 1) on:
  private   a word of the --words FILE (one per line, case does not matter; "re:" = a regular
            expression; "#" lines are comments) in a file's path, its text, or the printable
            strings of a program (swiftlet-agent included, in ASCII and UTF-16). The words come
            from a file outside the project, so they are never published themselves.
  program   a program file (Windows .exe/.dll, Linux ELF, macOS Mach-O) other than our helper
            swiftlet-agent, whose hash must be one of helper/helper.json's pins (a release run
            on GitHub adds the pin file of the helper it built: SWIFTLET_HELPER_PIN).
  mozilla   a file that is one of Mozilla's official files, a Mozilla picture (logo, mascot,
            branding), or holds a line of one of Mozilla's logo pictures (fingerprints: hashes
            only, tools/mozilla-fingerprints.json, made from the official folders with
            --make-fingerprints); a git binary patch (pictures must be whole files of our own).
  adlist    a file with 300 or more lines that look like ad-filter rules (third-party ad lists
            are made at install time and never published here; our own exceptions,
            adlist/adfilter.extra.txt, are about 100).
"""
import hashlib
import io
import json
import os
import pathlib
import re
import sys
import tarfile
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
PICTURE = re.compile(r"\.(png|svg|gif|ico|jpe?g|webp|avif|bmp|icns)$", re.I)
ARTWORK = re.compile(r"(?i)(branding|logo|wordmark|firefox|mozilla|fox|kit-|mascot|about\.png|icon\d*\.png|default\d+\.png)")
# ad-filter rules: "||host^...", "@@||host^", "|https://...", "host##selector", "/path/*$options"
RULE = re.compile(r"^(@@)?\|\|?[\w*.-]+[\^/:]|^@@|^[\w.,*~-]*#[@?$]?#\S|^/[\w*./-]+\$[\w~,=-]+$")
GIT_BINARY = re.compile(rb"^GIT binary patch\r?\n(literal|delta) \d+", re.M)
MIN_LINE = 40
ARCHIVES = (".ja", ".zip", ".xpi", ".jar")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def strings(data):
    """Printable ASCII and UTF-16LE strings (4 or more characters) of a binary file."""
    a = re.findall(rb"[\x20-\x7e]{4,}", data)
    u = [m.decode("utf-16le") for m in re.findall(rb"(?:[\x20-\x7e]\x00){4,}", data)]
    return "\n".join([x.decode("ascii") for x in a] + u)


def is_program(data):
    return data[:2] == b"MZ" or data[:4] == b"\x7fELF" or data[:4] in (
        b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe")


def read_jar(data):
    """Entries of an omni.ja (Mozilla's optimized layout too) or a zip: [(name, bytes)]."""
    try:
        return [(i.filename, z.read(i)) for z in [zipfile.ZipFile(io.BytesIO(data))] for i in z.infolist()
                if not i.is_dir()]
    except (zipfile.BadZipFile, ValueError, OSError):
        pass
    for base in (ROOT / "upstream/source/python/mozbuild", ROOT / "package/source/work/python/mozbuild"):
        if (base / "mozpack/mozjar.py").exists():
            sys.path.insert(0, str(base))
            break
    try:
        from mozpack.mozjar import JarReader
    except ImportError:
        return None
    return [(e.filename, e.read()) for e in JarReader(data=data)]


def walk(path):
    """(shown name, bytes) of every file under path; archives opened in memory."""
    p = pathlib.Path(path)
    if p.is_dir():
        for f in sorted(p.rglob("*")):
            if f.is_file():
                yield from expand(f.relative_to(p).as_posix(), f.read_bytes())
    elif p.name.endswith((".tar.xz", ".tar.gz", ".tgz", ".tar")):
        with tarfile.open(p) as t:
            for m in t.getmembers():
                if m.isfile():
                    yield from expand(m.name, t.extractfile(m).read())
    elif p.name.endswith(".zip"):
        with zipfile.ZipFile(p) as z:
            for i in z.infolist():
                if not i.is_dir():
                    yield from expand(i.filename, z.read(i))
    else:
        yield from expand(p.name, p.read_bytes())


def expand(name, data):
    yield name, data
    if name.lower().endswith(ARCHIVES) or data[:4] == b"PK\x03\x04" and not name.endswith(".docx"):
        entries = read_jar(data)
        if entries is None and name.lower().endswith(ARCHIVES):
            yield name, b"\x00CHECK-RELEASE: archive not readable"
        for n, d in entries or []:
            yield from expand(f"{name}!{n}", d)


def load_words(f):
    out = []
    for line in pathlib.Path(f).read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        out.append(re.compile(s[3:], re.I) if s.startswith("re:") else re.compile(re.escape(s), re.I))
    return out


def helper_pins():
    pins = set()
    run_pin = os.environ.get("SWIFTLET_HELPER_PIN")
    for f in (ROOT / "helper/helper.json", *([pathlib.Path(run_pin)] if run_pin else [])):
        if f.exists():
            h = json.loads(f.read_text(encoding="utf-8"))
            pins |= {h.get("sha256"), h.get("linux", {}).get("sha256")}
    return pins - {None}


def check(path, words, fp, pins):
    bad = []
    files = set(fp.get("files", []))
    pictures = set(fp.get("pictures", []))
    lines = set(fp.get("lines", []))
    n = 0
    for name, data in walk(path):
        n += 1
        prog = is_program(data)
        text = strings(data) if prog or b"\x00" in data[:4096] else data.decode("utf-8", "replace")
        for w in words:
            for where, s in (("path", name), ("content", text)):
                m = w.search(s)
                if m:
                    bad.append(f"private  {name}: {where} has a private word ({w.pattern[:20]!r}...)")
        h = sha(data)
        if prog and not (pathlib.PurePath(name.split("!")[-1]).stem == "swiftlet-agent" and h in pins):
            bad.append(f"program  {name}: a program file that is not our pinned helper ({h[:12]})")
        if h in files and data:
            bad.append(f"mozilla  {name}: is one of Mozilla's official files")
        if h in pictures:
            bad.append(f"mozilla  {name}: is one of Mozilla's pictures")
        if not prog:
            if GIT_BINARY.search(data):
                bad.append(f"mozilla  {name}: holds a git binary patch")
            hit = sum(1 for l in text.splitlines() if len(l.strip()) >= MIN_LINE
                      and sha(l.strip().lstrip("+- ").encode())[:16] in lines)
            if hit:
                bad.append(f"mozilla  {name}: holds {hit} line(s) of Mozilla's logo pictures")
        if not prog:
            rules = sum(1 for l in text.splitlines() if RULE.search(l.strip().lstrip("+")))
            if rules >= 300:
                bad.append(f"adlist   {name}: {rules} lines look like ad-filter rules")
        if data.startswith(b"\x00CHECK-RELEASE"):
            bad.append(f"unread   {name}: archive could not be read")
    return n, bad


def make_fingerprints(out, folders):
    files, pictures, lines = set(), set(), set()
    for d in map(pathlib.Path, folders):
        for f in d.rglob("*"):
            if not f.is_file():
                continue
            rel = f.relative_to(d).as_posix()
            data = f.read_bytes()
            files.add(sha(data))
            todo = [(rel, data)]
            if rel.endswith("omni.ja"):
                todo += [(f"{rel}!{n}", b) for n, b in read_jar(data) or []]
            for n, b in todo:
                inner = n.split("!")[-1]
                if PICTURE.search(inner) and (ARTWORK.search(inner) or "!" not in n):
                    pictures.add(sha(b))
                    if inner.lower().endswith(".svg"):
                        for l in b.decode("utf-8", "replace").splitlines():
                            if len(l.strip()) >= MIN_LINE:
                                lines.add(sha(l.strip().encode())[:16])
    # Mozilla's licence header and the SVG namespace line are in our own pictures too
    # and one setting's ordinary CSS line, which stands in one picture, is in style files too
    common = {sha(l.encode())[:16] for l in (
        "<!-- This Source Code Form is subject to the terms of the Mozilla Public",
        "- License, v. 2.0. If a copy of the MPL was not distributed with this",
        "- file, You can obtain one at http://mozilla.org/MPL/2.0/. -->",
        "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"16\" height=\"16\" viewBox=\"0 0 16 16\">",
        "@media -moz-pref(\"browser.nova.enabled\") {")}
    rec = {"about": "Hashes (sha256) of Mozilla's official files and pictures, and 16-digit hashes of the "
                    "lines of its SVG pictures, made from the official Firefox folders by "
                    "tools/check-release.py --make-fingerprints. Hashes only: no Mozilla content.",
           "files": sorted(files), "pictures": sorted(pictures), "lines": sorted(lines - common)}
    pathlib.Path(out).write_text(json.dumps(rec, indent=0) + "\n", encoding="utf-8")
    print(f"{out}: {len(files)} files, {len(pictures)} pictures, {len(rec['lines'])} picture lines")


def main():
    a = sys.argv[1:]
    if "--make-fingerprints" in a:
        i = a.index("--make-fingerprints")
        return make_fingerprints(a[i + 1], a[i + 2:])
    words, fpf, paths = [], ROOT / "tools/mozilla-fingerprints.json", []
    i = 0
    while i < len(a):
        if a[i] == "--words":
            words = load_words(a[i + 1]); i += 2
        elif a[i] == "--fingerprints":
            fpf = pathlib.Path(a[i + 1]); i += 2
        else:
            paths.append(a[i]); i += 1
    if not paths:
        sys.exit(__doc__)
    fp = json.loads(pathlib.Path(fpf).read_text(encoding="utf-8")) if pathlib.Path(fpf).exists() else {}
    if not fp:
        print(f"WARNING: no fingerprints ({fpf}): Mozilla files and pictures are found only as programs")
    if not words:
        print("WARNING: no --words file: private words are not checked")
    pins = helper_pins()
    total = 0
    for p in paths:
        n, bad = check(p, words, fp, pins)
        for b in bad:
            print(b)
        print(f"{p}: {n} files read, {len(bad)} problems")
        total += len(bad)
    sys.exit(1 if total else 0)


if __name__ == "__main__":
    main()
