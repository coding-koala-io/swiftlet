# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Checks the series without a browser, a Firefox folder or the helper (used by CI):
every change file and binary file has the hash series.json gives, and the changes apply in
order on upstream/source, for Windows and for Linux.   python -I -B tests/check_series.py"""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
bad = 0
series = json.loads((ROOT / "patches/series.json").read_text(encoding="utf-8"))


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


for e in series:
    f = ROOT / e["dir"] / "change.patch"
    if sha(f) != e["sha256"]:
        print(f"FAIL {e['name']}: change.patch hash differs from series.json"); bad += 1
    for r in e.get("files", []):
        if sha(ROOT / e["dir"] / r["file"]) != r["sha256"]:
            print(f"FAIL {e['name']}: {r['file']} hash differs"); bad += 1
for plat in ("win", "linux"):
    with tempfile.TemporaryDirectory() as t:
        tree = pathlib.Path(t) / "tree"
        shutil.copytree(ROOT / "upstream/source", tree)
        env = dict(os.environ, GIT_CEILING_DIRECTORIES=t)
        for e in series:
            if plat not in e.get("platforms", [plat]):
                continue
            r = subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "--whitespace=nowarn",
                                str(ROOT / e["dir"] / "change.patch")], cwd=tree, capture_output=True, env=env)
            if r.returncode:
                print(f"FAIL {plat}: {e['name']} does not apply: {r.stderr.decode(errors='replace')[:300]}"); bad += 1
                break
        else:
            print(f"PASS {plat}: {sum(plat in e.get('platforms', [plat]) for e in series)} changes apply in order")
print("series check:", "FAILED" if bad else "ok")
sys.exit(1 if bad else 0)
