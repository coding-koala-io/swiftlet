# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Is a folder Mozilla's official Firefox that upstream.json describes? (standard library only)

  python -I -B tools/check-official.py [--platform win|linux] DIR
  python -I -B tools/check-official.py --archive FILE          (Linux: the firefox-<v>.tar.xz)

DIR: Windows: the installed Firefox (or the files of Mozilla's installer); Linux: the unpacked
firefox folder. Every file upstream.json lists ("official" on Windows, "officialLinux" on Linux)
must be there with that SHA-256. Exceptions, Windows only: installation_telemetry.json and
update_telemetry.json (written on the PC, not in Mozilla's installer) and
distribution/policies.json (not Mozilla's program; Swiftlet's build writes its own) may be
missing or differ; Mozilla's updater, its maintenance service and the installer's leftovers are
not counted as extra (LEFT_OUT: Swiftlet's build never copies them, tools/pack/make_base.py).
Any other missing, changed or extra file fails.
--archive checks the download itself against officialLinux.download (size and SHA-256).
Exit 0 = the same Firefox, 1 = not.
"""
import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
MADE_AT_INSTALL = {"installation_telemetry.json", "update_telemetry.json",
                   "distribution/policies.json"}
# LEAVE_OUT of tools/pack/make_base.py for Windows; upstream.json does not list these files
LEFT_OUT = ("updater.exe", "updater.ini", "maintenanceservice.exe",
            "maintenanceservice_installer.exe", "uninstall", "tobedeleted", "install.log")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main():
    a = sys.argv[1:]
    up = json.loads((ROOT / "upstream.json").read_text(encoding="utf-8"))
    if "--archive" in a:
        f = pathlib.Path(a[a.index("--archive") + 1])
        d = up["officialLinux"]["download"]
        ok = f.stat().st_size == d["size"] and sha(f) == d["sha256"]
        print(f"{f.name}: {'the' if ok else 'NOT the'} {d['file']} upstream.json names "
              f"({d['size']:,} bytes, sha256 {d['sha256'][:16]}...)")
        sys.exit(0 if ok else 1)
    plat = a[a.index("--platform") + 1] if "--platform" in a else ("win" if sys.platform == "win32" else "linux")
    rest = [x for i, x in enumerate(a) if x != "--platform" and (i == 0 or a[i - 1] != "--platform")]
    if len(rest) != 1:
        sys.exit(__doc__)
    folder = pathlib.Path(rest[0])
    rec = up["official"] if plat == "win" else up["officialLinux"]
    allowed = MADE_AT_INSTALL if plat == "win" else set()
    have = {p.relative_to(folder).as_posix(): p for p in folder.rglob("*") if p.is_file()}
    bad = []
    for rel, h in rec["files"].items():
        if rel in allowed:
            continue
        if rel not in have:
            bad.append(f"missing  {rel}")
        elif sha(have[rel]) != h:
            bad.append(f"changed  {rel}")
    extra = sorted(r for r in have if r not in rec["files"]
                   and not (plat == "win" and r.split("/")[0] in LEFT_OUT))
    bad += [f"extra    {r}" for r in extra]
    for b in bad:
        print(b)
    n = len([r for r in rec["files"] if r not in allowed])
    print(f"{folder}: {'official' if not bad else 'NOT the official'} Firefox {rec['version']} ({plat}): "
          f"{n - len([b for b in bad if not b.startswith('extra')])} of {n} files as upstream.json gives"
          + (f", {len(bad)} problems" if bad else ""))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
