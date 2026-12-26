# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Deterministic checks of a built browser folder, no browser start.

  python -B check_build.py FIREFOX_DIR

Checks what the changes promise in the files themselves:
  - lean: the left-out programs are absent, removed built-in add-ons absent from
    built_in_addons.json and from browser/omni.ja
  - no update, maintenance-service or uninstall programs (updates come only through this project)
  - distribution/policies.json switches app update and the default-browser agent off, and the
    first-start page (a new profile's about:welcome tab never finished loading with the lean
    about:home; automation waiting for it never got an answer)
  - swiftlet-agent.exe (Linux: swiftlet-agent, mode 755) is the pinned helper build (helper/helper.json)
  - a Linux build (libxul.so present) is checked by the Linux names of the same parts
  - no test-loader files (autoconfig rig) in the product
  - adblock: the ad list is packed and has at least 60,000 rules; sitefix's 104 exceptions are in it
  - every pref the changes add to firefox.js is in the packed firefox.js
Exit 0 = all pass.
"""
import hashlib, json, os, pathlib, re, sys

ROOT = pathlib.Path(os.environ.get("FFP_PROJECT", pathlib.Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(ROOT / "upstream/source/python/mozbuild"))
from mozpack.mozjar import JarReader  # noqa: E402

ff = pathlib.Path(sys.argv[1])
res = []


def check(name, ok, info=""):
    res.append(ok)
    print(f"{'PASS' if ok else 'FAIL'} {name}{': ' + str(info) if info and not ok else ''}")


LINUX = (ff / "libxul.so").exists()  # a Linux build (Mozilla's Linux program files)
lo_all = (ROOT / "patches/02-lean/leave-out.txt").read_text(encoding="utf-8")
lo = lo_all.split("Floor build only")[0]
files = re.findall(r"^([\w./-]+\.(?:exe|dll))\s{2,}", lo, re.M)
if LINUX:  # the same parts by their Linux names (section "Linux (" of leave-out.txt)
    files = re.findall(r"^([\w./-]+)\s{2,}", lo_all.split("\nLinux (")[1].split("\n", 1)[1], re.M)
addons = re.findall(r"^browser/omni\.ja:\s+chrome/browser/builtin-addons/([\w-]+)/", lo, re.M)
check("lean: left-out programs absent", not [f for f in files if (ff / f).exists()], files)
for f in (("updater", "updater.ini", "uninstall") if LINUX else ("updater.exe", "maintenanceservice.exe", "uninstall")):
    check(f"no {f}", not (ff / f).exists())
br = JarReader(data=(ff / "browser/omni.ja").read_bytes())
gre = JarReader(data=(ff / "omni.ja").read_bytes())
REMOVED = {"ipp-activator": "ipp-activator@mozilla.com", "newtab": "newtab@mozilla.org",
           "search-detection": "addons-search-detection@mozilla.com"}
bia = json.loads(br["chrome/browser/content/browser/built_in_addons.json"].read())
ids = [b["addon_id"] for b in bia["builtins"]]
for a in addons:
    check(f"lean: built-in add-on {a} removed",
          not any(n.startswith(f"chrome/browser/builtin-addons/{a}/") for n in br.entries)
          and REMOVED[a] not in ids, ids)
pol = json.loads((ff / "distribution/policies.json").read_text())["policies"]
check("policies: app update and default-browser agent off",
      pol.get("DisableAppUpdate") is True and pol.get("DisableDefaultBrowserAgent") is True, pol)
check("policies: no first-start page (OverrideFirstRunPage empty)", pol.get("OverrideFirstRunPage") == "", pol)
# the pin: helper/helper.json, or the pin file of a release run on GitHub (SWIFTLET_HELPER_PIN)
hj = json.loads(pathlib.Path(os.environ.get("SWIFTLET_HELPER_PIN") or ROOT / "helper/helper.json").read_text(encoding="utf-8"))
pin = hj["linux"]["sha256"] if LINUX else hj["sha256"]
hx = ff / ("swiftlet-agent" if LINUX else "swiftlet-agent.exe")
if LINUX:
    # 755 in a build; 555 once install.sh has made the program folder read-only (on purpose)
    check("helper can be run (mode 755, or 555 when installed)", hx.exists() and (hx.stat().st_mode & 0o777) in (0o755, 0o555), oct(hx.stat().st_mode) if hx.exists() else "missing")
check("helper is the pinned build", hx.exists() and hashlib.sha256(hx.read_bytes()).hexdigest() == pin)
check("no test loader in the product", not (ff / "defaults/pref/autoconfig.js").exists() and not (ff / "aicontrol-rig.cfg").exists())
lst = "moz-src/browser/components/protections/adfilter-list.txt"
if lst in gre.entries:
    text = gre[lst].read().decode("utf-8", "replace")
    rules = [l for l in text.splitlines() if l.strip() and not l.startswith("!")]
    check("adblock: ad list packed with at least 60,000 rules", len(rules) >= 60000, len(rules))
    check("sitefix: at least 104 exception rules (@@) in the list", sum(l.startswith("@@") for l in rules) >= 104,
          sum(l.startswith("@@") for l in rules))
else:
    check("adblock: ad list packed", False, "missing")
packed = br["defaults/preferences/firefox.js"].read().decode("utf-8")
tree = pathlib.Path(os.environ.get("FFP_TREE", ROOT / "work/tree"))
up = set((ROOT / "upstream/source/browser/app/profile/firefox.js").read_text(encoding="utf-8").splitlines())
want = {l.strip() for l in (tree / "browser/app/profile/firefox.js").read_text(encoding="utf-8").splitlines()
        if l.startswith("pref(") and l not in up}
missing = [p for p in sorted(want) if p not in packed]
check(f"every pref the changes add ({len(want)}) is packed", not missing, missing[:5])
print("TOTAL", "pass" if all(res) else "fail", sum(res), "of", len(res))
sys.exit(0 if all(res) else 1)
