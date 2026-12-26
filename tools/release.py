# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""One command for a release (standard library and git only; RELEASING.md).

  python -I -B tools/release.py VERSION [--rehearse] [--words FILE]

  1. checks this PC's project: branch main, nothing uncommitted, not behind GitHub, CHANGELOG.md
     has "## VERSION", the tag vVERSION is not used yet; the release check and the series check
     on a clean copy of the commit (--words: also the private words, kept outside the project);
  2. writes VERSION if it is another one, and commits that one file;
  3. pushes main, then the same commit to the branch "release". That starts the workflow
     "release" on GitHub: build, install and test on Windows and Linux. Only when every test
     passed does it make the tag vVERSION and the GitHub release;
  4. waits for it, then downloads the published files and checks them against SHA256SUMS.

--rehearse: the same on the branch "release-test"; GitHub never tags or publishes from there.
A failed test ends it with exit 1: nothing is tagged or published. Fix, commit, run it again.
"""
import hashlib
import io
import json
import pathlib
import re
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
PY = [sys.executable, "-I", "-B"]
WAIT_MINUTES = 90


def stop(msg):
    print(f"\nSTOPPED: {msg}", flush=True)
    sys.exit(1)


def git(*a, ok=False):
    r = subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True, encoding="utf-8")
    if r.returncode and not ok:
        stop(f"git {' '.join(a)}: {r.stderr.strip()}")
    return r.stdout.strip()


def remote(ref):
    """The commit a ref of origin points at (an annotated tag: its commit), or None."""
    lines = dict(reversed(l.split("\t")) for l in git("ls-remote", "origin", ref, ref + "^{}").splitlines())
    return lines.get(ref + "^{}") or lines.get(ref)


def fetch(url):
    q = urllib.request.Request(url, headers={"User-Agent": "swiftlet-release"})
    with urllib.request.urlopen(q, timeout=60) as r:
        return r.read()


def api(path):
    """GitHub's public API; None when it does not answer now (or its hourly limit is used up)."""
    try:
        return json.loads(fetch("https://api.github.com/repos/" + path))
    except (urllib.error.URLError, TimeoutError, ValueError):
        return None


def local_checks(words):
    with tempfile.TemporaryDirectory() as d:
        data = subprocess.run(["git", "-C", str(ROOT), "archive", "HEAD"], capture_output=True, check=True).stdout
        tarfile.open(fileobj=io.BytesIO(data)).extractall(d, filter="data")
        for cmd in (["tools/check-release.py", *(["--words", words] if words else []), "."],
                    ["tests/check_series.py"], ["tools/release-info.py"]):
            r = subprocess.run(PY + cmd, cwd=d, capture_output=True, text=True, encoding="utf-8")
            if r.returncode:
                stop(f"{cmd[0]} found a problem:\n{(r.stdout + r.stderr).strip()[-3000:]}")
            print(f"ok   {cmd[0]}", flush=True)
    if not words:
        print("note private words not checked (give --words FILE)")


def wait_for(slug, branch, sha):
    """Prints each job as it ends; returns the run when it is over."""
    end, run, seen = time.time() + WAIT_MINUTES * 60, None, set()
    while time.time() < end:
        time.sleep(15 if run is None else 90)   # GitHub answers 60 questions an hour
        if run is None:
            got = api(f"{slug}/actions/workflows/release.yml/runs?branch={branch}&head_sha={sha}")
            if not got or not got["workflow_runs"]:
                continue
            run = got["workflow_runs"][0]
            print(f"GitHub is testing it: {run['html_url']}", flush=True)
            continue
        jobs = api(f"{slug}/actions/runs/{run['id']}/jobs")
        for j in (jobs or {}).get("jobs", []):
            if j["status"] == "completed" and j["id"] not in seen:
                seen.add(j["id"])
                bad = [s["name"] for s in j["steps"] if s["conclusion"] == "failure"]
                print(f"{j['conclusion']:8} {j['name'].split(',')[0]}{': ' + '; '.join(bad) if bad else ''}", flush=True)
        if jobs and jobs["jobs"] and all(j["status"] == "completed" for j in jobs["jobs"]):
            now = api(f"{slug}/actions/runs/{run['id']}")
            if now and now["status"] == "completed":
                return now
    stop(f"no result from GitHub after {WAIT_MINUTES} minutes; look at https://github.com/{slug}/actions")


def check_published(slug, tag, sha):
    if remote(f"refs/tags/{tag}") != sha:
        stop(f"the tag {tag} on GitHub is not at {sha}")
    base = f"https://github.com/{slug}/releases/download/{tag}/"
    sums = [l.split() for l in fetch(base + "SHA256SUMS").decode().splitlines() if l.strip()]
    if len(sums) != 2:
        stop(f"SHA256SUMS names {len(sums)} files, not 2")
    for want, name in sums:
        name = name.lstrip("*")
        if hashlib.sha256(fetch(base + name)).hexdigest() != want:
            stop(f"{name} on the release page is not the file SHA256SUMS names")
        print(f"ok   {name}: downloaded, SHA-256 as in SHA256SUMS")


def main():
    a = sys.argv[1:]
    words = None
    if "--words" in a:
        i = a.index("--words")
        words = str(pathlib.Path(a[i + 1]).resolve()) if i + 1 < len(a) else stop("--words needs a file")
        del a[i:i + 2]
    rehearse = "--rehearse" in a
    a = [x for x in a if x != "--rehearse"]
    if len(a) != 1 or not re.fullmatch(r"\d+\.\d+\.\d+", a[0]):
        sys.exit(__doc__)
    ver, tag = a[0], f"v{a[0]}"
    branch = "release-test" if rehearse else "release"

    m = re.search(r"github\.com[/:]([^/]+/[^/]+?)(?:\.git)?$", git("remote", "get-url", "origin"))
    slug = m[1] if m else stop("the remote origin is not on github.com")
    if git("rev-parse", "--abbrev-ref", "HEAD") != "main":
        stop("not on the branch main")
    if git("status", "--porcelain"):
        stop("there are changes that are not committed")
    git("fetch", "-q", "origin", "main")
    if git("rev-list", "--count", "HEAD..origin/main") != "0":
        stop("GitHub's main has commits this PC does not have; git pull first")
    if remote(f"refs/tags/{tag}"):
        stop(f"{tag} is released already; a release is never changed, take the next version")
    if not re.search(rf"(?m)^## {re.escape(ver)}(\s|$)", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")):
        stop(f"CHANGELOG.md has no heading '## {ver}'; write what changed first")
    if (ROOT / "VERSION").read_text(encoding="utf-8").strip() != ver:
        (ROOT / "VERSION").write_text(ver + "\n", encoding="utf-8", newline="\n")
        git("commit", "-q", "-m", f"Version {ver}", "--", "VERSION")
        print(f"ok   VERSION is now {ver} (committed)")
    local_checks(words)

    sha = git("rev-parse", "HEAD")
    if remote(f"refs/heads/{branch}") == sha:
        stop(f"GitHub had this commit on {branch} already. To repeat its run: "
             f"https://github.com/{slug}/actions, the run, Re-run jobs")
    git("push", "-q", "origin", "main")
    git("push", "-q", "origin", f"{sha}:refs/heads/{branch}")
    print(f"ok   {sha[:7]} pushed to main and {branch}", flush=True)

    run = wait_for(slug, branch, sha)
    if run["conclusion"] != "success":
        stop(f"the run ended with {run['conclusion']}; {run['html_url']}\n"
             + ("" if remote(f"refs/tags/{tag}") else "Nothing was tagged or published."))
    if rehearse:
        print(f"\nREHEARSED: {ver} passes every test; nothing was tagged or published")
        return
    check_published(slug, tag, sha)
    print(f"\nRELEASED: https://github.com/{slug}/releases/tag/{tag}")


if __name__ == "__main__":
    main()
