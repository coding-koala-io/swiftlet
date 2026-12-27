# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""One small test per removed group plus a normal-use check. Run on lean (tests of
removals must FAIL there) and on partner (all must pass).

  python -B ptest.py VARIANT
"""
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import json, time
import pm, lm

SEARCH = """
const done = arguments[arguments.length - 1];
(async () => {
  const { SearchService } = ChromeUtils.importESModule("moz-src:///toolkit/components/search/SearchService.sys.mjs");
  await SearchService.init();
  const e = await SearchService.getDefault();
  done({id: e.id, url: e.getSubmission("weather in paris").uri.spec});
})().catch(e => done(String(e)));
"""
# Every built-in engine (leftovers, 28 Dec 2026): the exact address of a search and of a
# suggestion, so that no source code (Google's channel=entpr/fen/ftr, Bing's form=OSDJAS),
# partner code or partner engine (Perplexity) goes unnoticed. client=firefox on Google's
# suggestions stays: it selects the form of the answer, which the address bar reads.
ENGINES = """
const done = arguments[arguments.length - 1];
(async () => {
  const { SearchService } = ChromeUtils.importESModule("moz-src:///toolkit/components/search/SearchService.sys.mjs");
  await SearchService.init();
  const out = {};
  for (const e of await SearchService.getVisibleEngines()) {
    const sub = t => e.getSubmission("abc def", t)?.uri.spec ?? null;
    out[e.id] = [sub(), sub("application/x-suggestions+json")];
  }
  done(out);
})().catch(e => done(String(e)));
"""
EXACT = {
    "google": ["https://www.google.com/search?q=abc+def",
               "https://www.google.com/complete/search?client=firefox&q=abc+def"],
    "bing": ["https://www.bing.com/search?q=abc+def", "https://www.bing.com/osjson.aspx?query=abc+def"],
    "ddg": ["https://duckduckgo.com/?q=abc+def", "https://ac.duckduckgo.com/ac/?type=list&q=abc+def"],
    "wikipedia": ["https://en.wikipedia.org/wiki/Special:Search?search=abc+def",
                  "https://en.wikipedia.org/w/api.php?action=opensearch&search=abc+def"],
}
STATE = """
const { BrowserUsageTelemetry } = ChromeUtils.importESModule("resource:///modules/BrowserUsageTelemetry.sys.mjs");
const { SearchSERPTelemetry } = ChromeUtils.importESModule("moz-src:///browser/components/search/SearchSERPTelemetry.sys.mjs");
let actor = "absent";
try { ChromeUtils.registerWindowActor("SearchSERPTelemetry", {child: {esModuleURI: "resource:///actors/SearchSERPTelemetryChild.sys.mjs"}, matches: ["https://nothing.invalid/*"]});
      ChromeUtils.unregisterWindowActor("SearchSERPTelemetry"); } catch (e) { actor = "registered"; }
return {usage: BrowserUsageTelemetry._inited, serp: SearchSERPTelemetry._initialized, actor};
"""
RSGET = """
const done = arguments[arguments.length - 1];
(async () => {
  const { RemoteSettings } = ChromeUtils.importESModule("resource://services-settings/remote-settings.sys.mjs");
  const out = {};
  for (const c of ["top-sites", "search-config-v2", "nimbus-desktop-experiments"]) {
    try { out[c] = (await RemoteSettings(c).get({syncIfEmpty: false})).length; } catch (e) { out[c] = String(e); }
  }
  done(out);
})().catch(e => done(String(e)));
"""
SUBSCRIBE = """
const done = arguments[arguments.length - 1];
const ps = Cc["@mozilla.org/push/Service;1"].getService(Ci.nsIPushService);
const p = Services.scriptSecurityManager.createContentPrincipal(Services.io.newURI("https://example.com/"), {});
ps.subscribe("https://example.com/sw", p, (status, sub) => done({status}));
setTimeout(() => done("timeout"), 8000);
"""
ADDONS = """
const done = arguments[arguments.length - 1];
const w = Services.wm.getMostRecentWindow("navigator:browser");
const tab = w.gBrowser.addTrustedTab("about:addons");
w.gBrowser.selectedTab = tab;
const b = tab.linkedBrowser;
let n = 0;
const iv = w.setInterval(() => {
  const d = b.contentDocument;
  if (d && d.readyState == "complete" && d.querySelector("addon-list, addon-card, recommended-addon-list, h1, main")) { w.clearInterval(iv); done({ok: true, title: d.title}); }
  if (++n > 80) { w.clearInterval(iv); done({ok: false}); }
}, 100);
"""


# The used profile already did today's plug-in check; make it due so that the
# start-up check would run (as on a first start or once a day).
# The automatic remote-settings poll waits 120 s after start in partner; this run
# shortens that to 30 s so the security-list check fits in its 75 s window (the
# 120 s wait itself is tested online by rstest.py).
EXTRA = {"media.gmp-manager.lastCheck": 0, "services.settings.partner.minDelaySec": 30}


def tried(call):
    """A browser call that does not answer in time (seen on a build without partner: the
    remote-settings read waits for the network) is recorded as that check's failure, so the
    remaining checks still run and the result names what failed."""
    try:
        return call()
    except Exception as e:  # noqa: BLE001
        return {"error": repr(e)[:300]}


def run(variant):
    proxy = lm.Proxy()
    res = {}
    with pm.serve() as port:
        lm.wait_mem()
        t0 = time.time()
        ff = lm.launch(variant, proxy, f"http://127.0.0.1:{port}/startup", extra_prefs=EXTRA)
        try:
            ff.chrome(pm.NETLOG)
            ff.wait_for_idle_startup()
            while time.time() < t0 + 75:
                time.sleep(0.5)
            hosts = {h for _, _, h in proxy.take(t0)}
            net = ff.chrome(pm.NETDUMP)
            urls = [r["u"] for r in net if r["k"] == "o"]
            # group tests
            s = pm.chrome_args(ff, SEARCH, [], timeout=20)
            res["search_no_partner_code"] = ("client=firefox-b" not in s["url"] and "q=weather" in s["url"], s)
            en = tried(lambda: pm.chrome_args(ff, ENGINES, [], timeout=20))
            res["search_engines_exact_addresses"] = (en == EXACT, {"got": en, "wrong": sorted(
                k for k in set(en if isinstance(en, dict) else {}) | set(EXACT)
                if (en.get(k) if isinstance(en, dict) else None) != EXACT.get(k))})
            st = ff.chrome(STATE)
            res["no_serp_or_usage_counting"] = (st["usage"] is False and st["serp"] is False and st["actor"] == "absent", st)
            res["no_push_connection_at_start"] = ("push.services.mozilla.com:443" not in hosts, sorted(hosts))
            skipped = [u for u in urls if any(f"/collections/{c}/" in u for c in ("nimbus-desktop-experiments", "top-sites", "search-telemetry-v2", "search-config-v2"))]
            security = [u for u in urls if "/collections/cert-revocations/" in u or "/collections/onecrl/" in u or "security-state" in u]
            res["rs_partner_collections_not_downloaded"] = (not skipped, skipped[:5])
            res["rs_security_lists_still_update"] = (bool(security), len(security))
            res["rs_shipped_copy_used"] = (lambda g: (all(isinstance(v, int) and v > 0 for k, v in g.items() if k != "nimbus-desktop-experiments"), g))(tried(lambda: pm.chrome_args(ff, RSGET, [], timeout=20)))
            res["no_captive_region_addon_meta"] = (not hosts & {"firefox-portal-detection.com", "location.services.mozilla.com:443", "services.addons.mozilla.org:443"}, sorted(hosts & {"firefox-portal-detection.com", "location.services.mozilla.com:443", "services.addons.mozilla.org:443"}))
            gmp_start = [u for u in urls if "/GMP/" in u or "openh264" in u or "gvt1.com" in u]
            res["no_drm_plugin_check_at_start"] = (not gmp_start, gmp_start[:3])
            # normal use
            t1 = time.time()
            if __import__("os").name != "nt":
                # Linux: DRM is off until the user turns it on (official Firefox's default, media.eme.enabled
                # false); a DRM page then fetches nothing in either browser. Normal use there = turned on.
                ff.chrome("Services.prefs.setBoolPref('media.eme.enabled', true);")
            ff.navigate(f"http://127.0.0.1:{port}/drm")
            time.sleep(6)
            drm_urls = [r["u"] for r in ff.chrome(pm.NETDUMP) if r["k"] == "o"]
            res["drm_page_still_fetches_plugin"] = (any("/GMP/" in u or "gvt1.com" in u or "update.googleapis.com" in u for u in drm_urls), [u[:80] for u in drm_urls][:4])
            ff.chrome(pm.URLBAR_ENTER.replace("arguments[0]", json.dumps("weather in paris")))
            time.sleep(3)
            su = [r["u"] for r in ff.chrome(pm.NETDUMP) if r["k"] == "o" and "/search?" in r["u"]]
            res["use_search_goes_to_engine"] = (bool(su) and "q=weather+in+paris" in su[0], su[:1])
            res["typed_search_exact_address"] = (su[:1] == ["https://www.google.com/search?q=weather+in+paris"], su[:1])
            ff.navigate(f"http://127.0.0.1:{port}/article")
            res["use_page_loads"] = (lambda t: (t["duration_ms"] > 0, t["duration_ms"]))(ff.completed_page(f"http://127.0.0.1:{port}/article"))
            d = tried(lambda: pm.chrome_args(ff, pm.DOWNLOAD, [f"http://127.0.0.1:{port}/dl/setup.exe", ""], timeout=40))
            res["use_download"] = (d.get("succeeded") is True and d.get("target", "").startswith(__import__("os").path.join(__import__("os").environ["FFP_TESTWORK"], "tmp")), d)
            ff.navigate(f"http://127.0.0.1:{port}/notify")
            np = ff.script("return [window.np, window.sw];")
            res["use_notifications_api"] = (np[0] in ("default", "denied", "granted"), np)
            res["use_addons_manager"] = (lambda a: (a.get("ok") is True, a))(tried(lambda: pm.chrome_args(ff, ADDONS, [], timeout=15)))
            t2 = time.time()
            sub = tried(lambda: pm.chrome_args(ff, SUBSCRIBE, [], timeout=12))
            time.sleep(2)
            ph = {h for _, _, h in proxy.take(t2)}
            res["use_push_subscribe_opens_connection"] = ("push.services.mozilla.com:443" in ph, {"sub": sub, "hosts": sorted(ph)})
            res["errors"] = (True, ff.chrome(lm.ERRORS)[:25])
        finally:
            lm.finish(ff)
    ok = {k: bool(v[0]) for k, v in res.items()}
    out = {"variant": variant, "ok": ok, "detail": res}
    lm.write(pm.RES2 / "tests" / f"{variant}{sys.argv[2] if len(sys.argv) > 2 else ''}.json", out)
    for k, v in ok.items():
        print(("PASS" if v else "FAIL"), k)
    return out


if __name__ == "__main__":
    run(sys.argv[1])
