# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""The facts of a release, checked first (standard library only; used by .github/workflows/release.yml).

  python -I -B tools/release-info.py [--tag TAG] [--notes OUT] [--github-output FILE]

Stops (exit 1, one sentence) when VERSION is not a plain version (0.1.0), when --tag is given
and is not "v" + VERSION, or when CHANGELOG.md has no "## <VERSION>" heading. Otherwise prints
version, the Firefox version it needs (upstream.json), whether it is a pre-release (0.x), and
the official download addresses; --notes writes the release text (the CHANGELOG section and
the Firefox version); --github-output appends the values as name=value lines.
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def stop(msg):
    print(f"STOPPED: {msg}")
    sys.exit(1)


def opt(a, name):
    return a[a.index(name) + 1] if name in a and a.index(name) + 1 < len(a) else None


def main():
    a = sys.argv[1:]
    ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", ver):
        stop(f"VERSION is {ver!r}; it must be a plain version like 0.1.0.")
    tag = opt(a, "--tag")
    if tag is not None and tag != f"v{ver}":
        stop(f"the tag {tag} does not match VERSION {ver}; the tag must be v{ver}.")
    lines = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
    head = [i for i, l in enumerate(lines) if re.match(rf"## {re.escape(ver)}(\s|$)", l)]
    if not head:
        stop(f"CHANGELOG.md has no heading '## {ver}'; add what changed in {ver}.")
    end = next((i for i in range(head[0] + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    section = "\n".join(lines[head[0] + 1:end]).strip()
    up = json.loads((ROOT / "upstream.json").read_text(encoding="utf-8"))
    ff = up["official"]["version"]
    if up.get("officialLinux", {}).get("version") != ff:
        stop(f"upstream.json: the Windows Firefox is {ff}, the Linux one {up.get('officialLinux', {}).get('version')}; "
             "a release is made for one Firefox version.")
    info = {
        "version": ver,
        "firefox": ff,
        "prerelease": "true" if ver.startswith("0.") else "false",
        "linux_url": up["officialLinux"]["download"]["url"],
        "windows_url": f"https://archive.mozilla.org/pub/firefox/releases/{ff}/win64/en-US/Firefox%20Setup%20{ff}.exe",
    }
    for k, v in info.items():
        print(f"{k}={v}")
    if opt(a, "--notes"):
        notes = (f"Swiftlet {ver} needs Mozilla Firefox {ff}.\n\n"
                 "Based on Mozilla Firefox source code. Not made by, affiliated with or endorsed by Mozilla.\n\n"
                 f"{section}\n\n"
                 "Check your download against SHA256SUMS (README.md, \"Check the download\").\n")
        pathlib.Path(opt(a, "--notes")).write_text(notes, encoding="utf-8")
    if opt(a, "--github-output"):
        with open(opt(a, "--github-output"), "a", encoding="utf-8") as f:
            for k, v in info.items():
                f.write(f"{k}={v}\n")


if __name__ == "__main__":
    main()
