# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Make or refresh the ad list of this package (source/work/browser/components/protections/
adfilter-list.txt) from the public lists named in adlist-sources.json (network rules
only, no element-hiding and no 'redirect' rules), plus our own exceptions
(adfilter.extra.txt). The source project and the release hold no list: the first run
(install) makes it.

  python -I -B adlist.py [--force] [--from-dir DIR | --from-url BASE]

  --force         also when the last check was less than minHoursBetween hours ago
  --from-dir DIR  read the source files from DIR (named as in adlist-sources.json)
                  instead of downloading them (tests)
  --from-url BASE download BASE/<name> instead of the public addresses (tests with a
                  local stand-in server)

The old list is kept when a download fails, when a file does not look like a
filter list, when the new list has less than 80% or more than 150% of the old
rule count (first run: of "expectedRules" in adlist-sources.json), or when one of
our own exceptions would be missing.
Exit code: 0 = new list written (the browser must be rebuilt), 10 = old list kept
(nothing to do), 11 = old list kept because of a problem (the line says which).
Downloaded text is only read as text (never run) and is deleted afterwards.
"""
import hashlib
import json
import pathlib
import re
import sys
import time
import urllib.request

sys.dont_write_bytecode = True
PKG = pathlib.Path(__file__).resolve().parent
LIST = PKG / "source/work/browser/components/protections/adfilter-list.txt"
EXTRA = PKG / "adfilter.extra.txt"
CONF = json.loads((PKG / "adlist-sources.json").read_text(encoding="utf-8"))
STATE = PKG / "adlist-state.json"
COSMETIC = re.compile(r"#[@?$%]?#|#@[$?]#")                    # as build_lists.py
REDIRECT = re.compile(r"[$,](redirect|redirect-rule)(=|,|$)")   # as build_lists.py


def rules(text, keep_cosmetic=False):
    """build_lists.py's rules(): network rules only, no redirect rules."""
    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("!") or s.startswith("["):
            continue
        if not keep_cosmetic and COSMETIC.search(s):
            continue
        if REDIRECT.search(s):
            continue
        out.append(s)
    return out


def section(text, name):
    """The part of a combined EasyList file between '! *** easylist:.../NAME ***'
    and the next such line."""
    lines, inside, found = [], False, False
    for line in text.splitlines():
        if line.startswith("! *** "):
            inside = line.rstrip().endswith("/" + name + " ***") or line.rstrip().endswith(":" + name + " ***")
            found = found or inside
            continue
        if inside:
            lines.append(line)
    return "\n".join(lines) if found else None


def count(text):
    return sum(1 for l in text.splitlines() if l.strip() and not l.startswith("!"))


def state(result):
    STATE.write_text(json.dumps({"checked": time.strftime("%Y-%m-%d %H:%M:%S"),
                                 "checkedEpoch": time.time(), "result": result}, indent=1),
                     encoding="utf-8")


def keep(why, code=11):
    state("kept: " + why)
    print(f"Ad list: kept the old list ({why}).")
    sys.exit(code)


def fetch(src, from_dir, from_url=None):
    if from_dir:
        return (pathlib.Path(from_dir) / src["name"]).read_text(encoding="utf-8", errors="replace")
    url = from_url.rstrip("/") + "/" + src["name"] if from_url else src["url"]
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        if r.status != 200:
            raise OSError(f"HTTP {r.status}")
        data = r.read(30 * 2**20)
    return data.decode("utf-8", errors="replace")


def main():
    force = "--force" in sys.argv
    from_dir = sys.argv[sys.argv.index("--from-dir") + 1] if "--from-dir" in sys.argv else None
    from_url = sys.argv[sys.argv.index("--from-url") + 1] if "--from-url" in sys.argv else None
    if from_url and not from_url.startswith(("http://127.0.0.1:", "http://localhost:")):
        print("Ad list: --from-url is for a local test server only (http://127.0.0.1:PORT).")
        sys.exit(11)
    if STATE.exists() and not force and not from_dir:
        last = json.loads(STATE.read_text(encoding="utf-8")).get("checkedEpoch", 0)
        if time.time() - last < CONF["minHoursBetween"] * 3600:
            print(f"Ad list: checked less than {CONF['minHoursBetween']} hours ago; not downloaded again.")
            sys.exit(10)
    old = LIST.read_text(encoding="utf-8")
    old_n = count(old)
    first = old_n == 0
    if first:   # the list is made for the first time (install): compare with the tested count
        old_n = int(CONF["expectedRules"])
    texts = {}
    for src in CONF["sources"]:
        try:
            t = fetch(src, from_dir, from_url)
        except Exception as e:  # noqa: BLE001 - any failure keeps the old list
            keep(f"{src['url']} could not be downloaded: {str(e)[:120]}")
        if len(t) < 1000 or not t.lstrip().startswith(("!", "[Adblock")):
            keep(f"{src['url']} did not look like a filter list")
        if src.get("section"):
            t = section(t, src["section"])
            if t is None:
                keep(f"{src['url']} has no part {src['section']}")
        texts[src["name"]] = t
    seen, out = set(), []
    for src in CONF["sources"]:
        for r in rules(texts[src["name"]]):
            if r not in seen:
                seen.add(r)
                out.append(r)
    own = [r for r in EXTRA.read_text(encoding="utf-8").splitlines() if r.strip() and not r.startswith("!")]
    for r in own:
        if r not in seen:
            seen.add(r)
            out.append(r)
    missing = [r for r in own if r not in seen]
    if missing:
        keep(f"our own exceptions would be missing: {missing[:3]}")
    n = len(out)
    if not (CONF["minShare"] * old_n <= n <= CONF["maxShare"] * old_n):
        keep(f"the new list has {n} rules, the old one {old_n}: outside "
             f"{int(CONF['minShare'] * 100)}%-{int(CONF['maxShare'] * 100)}%")
    ver = re.search(r"^! Version: (\S+)", texts["easylist.txt"], re.M)
    header = [l for l in old.splitlines() if l.startswith("!")]
    header = [l for l in header if not l.startswith("! Lists downloaded")]
    i = next((k for k, l in enumerate(header) if l.startswith("! Plus our own exceptions")), len(header))
    header.insert(i, f"! Lists downloaded {time.strftime('%d %b %Y').lstrip('0')}"
                     + (f" (EasyList version {ver.group(1)})." if ver else "."))
    new = "\n".join(header) + "\n" + "\n".join(out) + "\n"
    if not first and rules(new) == rules(old):
        keep("the public lists have no new rules", 10)
    tmp = LIST.with_suffix(".new")
    tmp.write_text(new, encoding="utf-8", newline="\n")
    tmp.replace(LIST)
    meta = json.loads((PKG / "package.json").read_text(encoding="utf-8"))
    meta["files"]["source/work/browser/components/protections/adfilter-list.txt"] = \
        hashlib.sha256(LIST.read_bytes()).hexdigest()
    meta["adListRefreshed"] = time.strftime("%Y-%m-%d %H:%M:%S")
    (PKG / "package.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    state(f"new list: {n} rules (old {old_n})")
    print(f"Ad list: new list with {n} rules ({'expected about' if first else 'old'} {old_n}); "
          f"our {len(own)} own exceptions kept.")
    sys.exit(0)


if __name__ == "__main__":
    main()
