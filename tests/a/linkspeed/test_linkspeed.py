# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Small tests for the kept linkspeed change. Each fails on a Firefox copy without the change.

usage: test_linkspeed.py FIREFOX_EXE {connect|prefetch|observe}   exit 0 = PASS, 1 = FAIL

prefetch: local page /plain.html without any speculation rules of its own (all pages no-store).
  1. The pointer rests 400 ms on a same-site link and leaves: NO request (hover alone fetches nothing).
  2. Press on a sign-out link and on a download link, drag away, release elsewhere: no request.
  3. Press on a same-site link, release after 80 ms: exactly ONE GET /p1, with
     "Sec-Purpose: prefetch", and the click lands on /p1 without a second request.
  Fails on the unchanged copy (no prefetch at 3) and on the earlier hover version (request at 1).
observe: no pass/fail; prints what a press without a click does: press then drag away, right
  button, middle button, and press + click on a link with "?".
connect: (dropped change, kept for the record) hover connection to 127.0.0.1:FFP_PORT_SERVER.
The profile is new and empty; no settings are changed by the test, so it checks the shipped defaults.
"""
import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import s2, lsrv, ptr, proof


def show(ff, css):
    ff.script("document.querySelector(arguments[0]).scrollIntoView({block:'center'}); return 1;", [css])
    return ptr.find(ff, css)


def paths(st, r0, path=None):
    return [(r["path"], r["purpose"]) for r in st.reqs[r0:] if path is None or r["path"] == path]


def connect(ff, st):
    ff.navigate("https://example.com/")
    ff.script(proof.INJECT, [f"http://127.0.0.1:{lsrv.PORT}/hov", "lsh"])
    time.sleep(0.5)
    c0, r0 = len(st.conns), len(st.reqs)
    ptr.perform(ff, [ptr.move_xy(5, 600), ptr.move_to(ptr.find(ff, "#lsh"), 0), ptr.pause(200), ptr.move_xy(5, 600)])
    ptr.release(ff)
    time.sleep(1.0)
    conns, reqs = len(st.conns) - c0, len(st.reqs) - r0
    print("connections on hover:", conns, "requests:", reqs)
    return conns >= 1 and reqs == 0


def press_away(ff, css, button=0):
    """Press on a link, move 300 px away (drag), release there: no click on the link."""
    ptr.perform(ff, [ptr.move_xy(5, 5), ptr.move_to(show(ff, css), 0), ptr.pause(50), ptr.down(button),
                     ptr.pause(80), ptr.move_xy(900, 5, 100), ptr.up(button)])
    ptr.release(ff)


def prefetch(ff, st):
    ff.navigate(f"http://127.0.0.1:{lsrv.PORT}/plain.html")
    time.sleep(0.8)
    r0 = len(st.reqs)
    ptr.perform(ff, [ptr.move_xy(5, 5), ptr.move_to(show(ff, "#t1"), 0), ptr.pause(400), ptr.move_xy(5, 5)])
    ptr.release(ff)
    time.sleep(0.8)
    hover = paths(st, r0)
    r1 = len(st.reqs)
    for bad in ("#out", "#dl"):
        press_away(ff, bad)
    time.sleep(0.8)
    bad_reqs = paths(st, r1)
    url0 = ff.protocol.call("WebDriver:GetCurrentURL", {})["value"]
    r2 = len(st.reqs)
    ptr.perform(ff, [ptr.move_xy(5, 5), ptr.move_to(show(ff, "#t1"), 0), ptr.pause(50), ptr.down(), ptr.pause(80), ptr.up()])
    ptr.release(ff)
    time.sleep(1.5)
    allp = paths(st, r2, "/p1")
    url = ff.protocol.call("WebDriver:GetCurrentURL", {})["value"]
    print("1 requests after resting 400 ms on a link (want none):", hover)
    print("2 requests after press+drag away on sign-out / download (want none):", bad_reqs, "still on:", url0)
    print("3 press+release on /p1 (want one prefetch):", allp, "landed:", url)
    return (not hover and not bad_reqs and url0.endswith("/plain.html") and len(allp) == 1
            and allp[0][1] == "prefetch" and url.endswith("/p1"))


def handles(ff):
    h = ff.protocol.call("WebDriver:GetWindowHandles", {})
    return h["value"] if isinstance(h, dict) else h


def observe(ff, st):
    out = {}
    for name, css, button in (("press, drag away, release elsewhere", "#t5", 0),
                              ("right button (context menu)", "#t6", 2)):
        ff.navigate(f"http://127.0.0.1:{lsrv.PORT}/plain.html")
        time.sleep(0.8)
        r0 = len(st.reqs)
        press_away(ff, css, button) if button == 0 else ptr.perform(ff, [
            ptr.move_to(show(ff, css), 0), ptr.pause(50), ptr.down(2), ptr.pause(80), ptr.up(2)])
        ptr.release(ff)
        time.sleep(1.0)
        out[name] = paths(st, r0)
        try:
            ff.protocol.call("WebDriver:ElementSendKeys", {"id": ptr.find(ff, "body")[ptr.EL], "text": "\ue00c"})
        except Exception:  # noqa: BLE001
            pass
    ff.navigate(f"http://127.0.0.1:{lsrv.PORT}/plain.html")
    time.sleep(0.8)
    r0 = len(st.reqs)
    h0 = handles(ff)
    ptr.perform(ff, [ptr.move_to(show(ff, "#t7"), 0), ptr.pause(50), ptr.down(1), ptr.pause(80), ptr.up(1)])
    ptr.release(ff)
    time.sleep(1.5)
    out["middle button (new tab)"] = paths(st, r0)
    out["middle: tabs before/after"] = [len(h0), len(handles(ff))]
    ff.protocol.call("WebDriver:SwitchToWindow", {"handle": h0[0]})
    ff.navigate(f"http://127.0.0.1:{lsrv.PORT}/plain.html")
    time.sleep(0.8)
    r0 = len(st.reqs)
    ptr.perform(ff, [ptr.move_to(show(ff, "#t4"), 0), ptr.pause(50), ptr.down(), ptr.pause(80), ptr.up()])
    ptr.release(ff)
    time.sleep(1.5)
    out["press+click on /p4?page=2"] = paths(st, r0)
    out["landed"] = ff.protocol.call("WebDriver:GetCurrentURL", {})["value"]
    for k, v in out.items():
        print(k, ":", v)
    return True


def main(exe, mode):
    srv = lsrv.start()
    ff = s2.launch({}, from_template=False, binary=exe)
    try:
        ff.wait_for_idle_startup(90)
        time.sleep(1)
        ok = {"connect": connect, "prefetch": prefetch, "observe": observe}[mode](ff, srv.st)
    finally:
        s2.finish(ff)
        srv.shutdown()
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
