# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Prove with a local listener what each switched-off setting does in the official compiled files.

usage: proof.py VARIANT [EXE]   VARIANT in base, hover, dns, spec, all
Writes raw/proof-VARIANT.json and prints a summary.
"""
import json, sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import s2, lsrv, ptr

VAR = {
    "base": {},
    "hover": {"network.predictor.enable-hover-on-ssl": True},
    "dns": {"dom.prefetch_dns_for_anchor_https_document": True},
    "spec": {"dom.speculation_rules.enabled": True},
}
VAR["all"] = {k: v for d in VAR.values() for k, v in d.items()}

OBS = r"""
const w = Services.wm.getMostRecentWindow("navigator:browser");
if (!w.__sc) { w.__sc = []; Services.obs.addObserver({observe(s, t, d) { w.__sc.push([Date.now(), d]); }}, "speculative-connect-request"); }
return 1;"""

INJECT = r"""
const [href, id] = arguments;
let a = document.getElementById(id);
if (!a) { a = document.createElement('a'); a.id = id; document.body.prepend(a); }
a.href = href; a.textContent = 'link ' + id;
a.style.cssText = 'display:block;font-size:40px;padding:20px;margin:20px;background:#ff0;position:relative;z-index:99999';
return 1;"""

DNSQ = r"""
const done = arguments[arguments.length - 1];
const d = Cc["@mozilla.org/network/dashboard;1"].getService(Ci.nsIDashboard);
d.requestDNSInfo(r => done(r.entries.map(e => e.hostname)));
"""


def main(var, exe=None):
    srv = lsrv.start()
    st = srv.st
    prefs = dict(VAR[var], **{"network.http.debug-observations": True})
    ff = s2.launch(prefs, from_template=False, **({"binary": exe} if exe else {}))
    out = {"variant": var, "prefs": prefs}
    try:
        ff.wait_for_idle_startup(90)
        time.sleep(1)
        ff.chrome(OBS)
        sc = lambda: ff.chrome("return Services.wm.getMostRecentWindow('navigator:browser').__sc.length;")
        # 1. https page (public, one load), hover and press on links to the local listener
        ff.navigate("https://example.com/")
        ff.script(INJECT, [f"http://127.0.0.1:{lsrv.PORT}/hov", "lsh"])
        ff.script(INJECT, [f"http://127.0.0.1:{lsrv.PORT}/md", "lsm"])
        time.sleep(0.5)
        c0, s0 = len(st.conns), sc()
        ptr.perform(ff, [ptr.move_xy(5, 600), ptr.move_to(ptr.find(ff, "#lsh"), 0), ptr.pause(300), ptr.move_xy(5, 600)])
        time.sleep(1.0)
        out["https_hover"] = {"tcp": len(st.conns) - c0, "spec_connect": sc() - s0}
        c0, s0 = len(st.conns), sc()
        ptr.perform(ff, [ptr.move_to(ptr.find(ff, "#lsm"), 0), ptr.down(), ptr.pause(80), ptr.move_xy(5, 600), ptr.up()])
        time.sleep(1.0)
        out["https_mousedown"] = {"tcp": len(st.conns) - c0, "spec_connect": sc() - s0}
        ptr.release(ff)
        # hash keys: which partition the two speculative connects used
        out["hashkeys"] = ff.chrome("return Services.wm.getMostRecentWindow('navigator:browser').__sc.map(x => x[1]);")
        # 2. DNS prefetch of an anchor on an https page (not hovered)
        ff.script(INJECT, ["https://www.iana.org/help/example-domains", "lsd"])
        time.sleep(1.5)
        hosts = ff.chrome(DNSQ, asynchronous=True)
        out["https_anchor_dns_cached"] = "www.iana.org" in hosts
        # 3. speculation rules on a local page
        r0 = len(st.reqs)
        ff.navigate(f"http://127.0.0.1:{lsrv.PORT}/spec.html")
        time.sleep(0.5)
        ptr.perform(ff, [ptr.move_xy(5, 700), ptr.move_to(ptr.find(ff, "#t1"), 0), ptr.pause(400)])
        time.sleep(0.8)
        pre = [r for r in st.reqs[r0:] if r["path"] == "/t1"]
        ptr.perform(ff, [ptr.down(), ptr.pause(80), ptr.up()])
        ptr.release(ff)
        time.sleep(1.5)
        allt1 = [r for r in st.reqs[r0:] if r["path"] == "/t1"]
        url = ff.protocol.call("WebDriver:GetCurrentURL", {})["value"]
        out["spec_rules"] = {"t1_before_click": len(pre), "t1_total": len(allt1),
                             "purposes": [r["purpose"] for r in allt1], "landed": url}
    finally:
        s2.finish(ff)
        srv.shutdown()
    s2.write_json(s2.RAW / f"proof-{var}.json", out) if hasattr(s2, "write_json") else None
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
