# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""No needless trace of Mozilla (change "notrace"), in a new temporary profile, headless.

  python -B test_notrace.py FIREFOX_EXE

Mozilla's helper programs, lists and logo pictures that Swiftlet has no use for are not there;
no crash report is offered or fetched by default; no test connection from the certificate error
page and no backup addresses; no search address names Mozilla; no Mozilla bookmarks; Windows:
no write under Software\\Mozilla\\Firefox\\Installer. Sync's addresses stay.
"""
import os
import pathlib
import re
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests/lib/harness"))
sys.path.insert(0, str(ROOT / "upstream/source/python/mozbuild"))
import ffbench_browser as fb  # noqa: E402
from mozpack.mozjar import JarReader  # noqa: E402

exe = pathlib.Path(sys.argv[1]).resolve()
bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'} {name}{f' ({detail})' if detail != '' else ''}")


change = next(p for p in (ROOT / "patches").glob("*-notrace"))
listed = {m[1] for m in re.finditer(r"(?m)^([\w./-]+)\s{2,}", (change / "leave-out.txt").read_text(encoding="utf-8"))}
bird = change / "files/loose/browser/VisualElements/VisualElements_70.png"
ours = bird.relative_to(change / "files/loose").as_posix()
there = sorted(f for f in listed - {ours} if (exe.parent / f).exists())
check(f"files without a use are not there ({len(listed) - 1})", len(listed) > 10 and not there, there or "")
if os.name == "nt":
    here = exe.parent / ours
    check("Windows notifications show our bird", here.exists() and here.read_bytes() == bird.read_bytes())

# Every picture named after Mozilla, Firefox, its fox (Kit) or its VPN is one of ours. A new
# Firefox may bring new ones: replace them in this change (files/), or name them here if nobody sees them.
KEEP = {
    "addons-mozilla.png", "addons-mozilla@2x.png",  # the add-ons site's own icon
    "firefox.svg",  # web developer tools: "works in Firefox"
    "firefox-view.svg",  # a plain box, only its name says Firefox
    # plain drawings without a mark of Mozilla (a tick, a shield, a list)
    "cfr-vpn-bandwith-reset-dark.svg", "cfr-vpn-bandwith-reset-light.svg", "shield-vpn-exceptions.svg",
    "vpn-website-rules-icon.svg", "vpn-website-rules-settings-empty-state.svg",
    "kit.ico",  # the icon choice in Settings is off (checked below)
}
own = {p.read_bytes() for p in (ROOT / "patches").glob("*/files/**/*") if p.is_file()}
named = []
pictures = 0
for jar in ("omni.ja", "browser/omni.ja"):
    reader = JarReader(data=(exe.parent / jar).read_bytes())
    for n in reader.entries:
        base = n.rsplit("/", 1)[-1]
        if re.search(r"(mozilla|firefox|fenix|fox|moz-|vpn|focus-logo|pbm-logo|(^|-)kit[-.])", base, re.I) and base.endswith(
                (".svg", ".png", ".webp", ".gif", ".ico", ".jpg", ".avif")):
            pictures += 1
            if reader[n].read() not in own and base not in KEEP:
                named.append(n)
check(f"pictures with Mozilla's names are ours ({pictures})", pictures > 50 and not named, named or "")

LOOK = """
const done = arguments[arguments.length - 1];
(async () => {
  const r = {};
  const d = Services.prefs.getDefaultBranch("");
  r.off = ["browser.crashReports.onDemand", "browser.tabs.crashReporting.sendReport",
    "security.certerrors.mitm.priming.enabled", "browser.shell.customIcon.enabled", "network.essential_domains_fallback"].filter(p => d.getBoolPref(p, true));
  r.skip = d.getStringPref("services.settings.partner.skip", "").split(",");
  r.sync = [d.getStringPref("identity.fxaccounts.remote.root", ""), d.getStringPref("identity.sync.tokenserver.uri", "")];
  const { AppProvidedConfigEngine } = ChromeUtils.importESModule("moz-src:///toolkit/components/search/ConfigSearchEngine.sys.mjs");
  const text = async u => (await fetch(u)).text();
  const all = JSON.parse(await text("resource://app/defaults/settings/main/search-config-v2.json")).data;
  r.engines = 0;
  r.named = [];
  r.google = false;
  for (const e of all.filter(e => e.recordType == "engine")) {
    for (const extra of [{}, ...(e.variants ?? []).flatMap(v => [v, ...(v.subVariants ?? [])])]) {
      const urls = { ...e.base.urls };
      for (const [type, u] of Object.entries(extra.urls ?? {})) {
        urls[type] = { ...urls[type], ...u };
      }
      const config = { identifier: e.identifier, ...e.base, ...extra, urls };
      const engine = new AppProvidedConfigEngine({ config });
      r.engines++;
      for (const url of engine._urls) {
        for (const p of url.params) {
          const value = String(p.value ?? "");
          if (e.identifier == "google" && p.name == "client" && value == "firefox") r.google = true;
          else if (/^(moz|firefox)/i.test(value)) r.named.push(`${e.identifier} ${p.name}=${value}`);
        }
      }
    }
  }
  const marks = await text("chrome://browser/content/default-bookmarks.html");
  r.marks = marks.match(/href="[^"]*(mozilla|firefox)[^"]*"/gi) ?? [];
  if (Services.appinfo.OS == "WINNT") {
    r.hash = Cc["@mozilla.org/xre/directory-provider;1"].getService(Ci.nsIXREDirProvider).getInstallHash();
  }
  return r;
})().then(done, e => done({ error: String(e) + " " + (e.stack || "") }));"""



def written(install_hash):
    """When the installer key of this folder was last written (0: it is not there)."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Software\Mozilla\Firefox\Installer\{install_hash}") as k:
            return winreg.QueryInfoKey(k)[2] / 1e7 - 11644473600
    except FileNotFoundError:
        return 0


began = time.time()
with tempfile.TemporaryDirectory(prefix="notrace-", ignore_cleanup_errors=True) as t:
    f = fb.Firefox(exe, pathlib.Path(t).resolve(), {
        "browser.shell.checkDefaultBrowser": False, "termsofuse.bypassNotification": True,
        "browser.aboutwelcome.enabled": False, "datareporting.policy.dataSubmissionEnabled": False}, True)
    try:
        f.start()
        f.wait_for_idle_startup()
        r = f.chrome(LOOK, asynchronous=True, timeout=60)
    finally:
        f.close()
if "error" in r:
    check(f"the browser could be read: {r['error'][:300]}", False)
else:
    check("crash reports, certificate test connection, backup addresses and Firefox icons in Settings off", not r["off"], r["off"])
    want = {"ms-action-allowlists", "mfcdm-origins-list", "crash-reports-ondemand", "moz-essential-domain-fallbacks"}
    check("lists nobody needs are not fetched", want <= set(r["skip"]), sorted(want - set(r["skip"])))
    check(f"no search address names Mozilla ({r['engines']} engines)", r["engines"] > 50 and not r["named"],
          f"{len(r['named'])}: {r['named'][:3]}" if r["named"] else "")
    check("Google suggestions keep the value that selects the answer's form", r["google"])
    check("no Mozilla bookmarks", not r["marks"], r["marks"][:2] or "")
    check("Sync addresses kept", "accounts.firefox.com" in r["sync"][0] and "services.mozilla.com" in r["sync"][1], r["sync"])
    if os.name == "nt":
        check("this start wrote no key under Mozilla\\Firefox\\Installer", written(r["hash"]) < began, r["hash"])
print("no needless trace:", "FAILED" if bad else "ok")
sys.exit(1 if bad else 0)
