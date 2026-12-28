# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Runs the tests listed in tests/index.json (called by tools/ff.py test).

  ff.py test [a|b|c|all ...] [--only ID,ID] [--firefox DIR] [--rounds N] [--window] [--list]
             [--series-note TEXT]

(a) pass/fail, (b) budgets (counts with a limit, tests/b/limits.json), (c) information.
Default: a and b, without the tests that need a visible window (--window adds them; they
wait until no other visible test browser of this PC is open). Every browser start goes
through slot.py (config.json "slots"). Ports: config.json "ports" only (see ports()).
Results: work/tests/results/<time>/ (one log per test, summary.json). Exit 0 only when
every selected (a) test passed and every (b) metric is within its limit.
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time

def ports(cfg):
    """The ten test ports, from config.json "ports" [first, last] (the only place they are set):
    server, proxy, AI page server, two extra, then five for Marionette."""
    lo, hi = (int(x) for x in cfg["ports"])
    if hi - lo != 9:
        raise SystemExit(f'config.json "ports" must name 10 ports in a row, not {lo}-{hi}')
    names = ["FFP_PORT_SERVER", "FFP_PORT_PROXY", "FFP_PORT_PAGE", "FFP_PORT_AUX", "FFP_CONTENT_PORT"]
    return dict({n: str(lo + i) for i, n in enumerate(names)}, FFP_MARIONETTE_PORTS=f"{lo + 5}-{hi}")


def log(msg):
    print(msg, flush=True)


def others_visible():
    """Visible test browsers of this PC (firefox.exe under this project's folder, not headless)."""
    under = str(pathlib.Path(__file__).resolve().parent.parent).replace("'", "''")
    ps = ("@(Get-CimInstance Win32_Process -Filter \"Name='firefox.exe' OR Name='swiftlet.exe'\" | Where-Object { "
          f"$_.ExecutablePath -like '{under}\\*' -and $_.CommandLine -notmatch '-contentproc' -and "
          "$_.CommandLine -notmatch '-headless' }).Count")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
    try:
        return int(r.stdout.strip() or 0)
    except ValueError:
        return 1


def make_copy(src, dst, rig_cmd, env):
    """A test copy of the browser under test with the test loader on (never the product)."""
    stamp = dst / ".made-from.json"
    # the loader and its test tools are inside the copy: a change of them makes a new copy too
    rig = pathlib.Path(next(a for a in rig_cmd if str(a).endswith(".py"))).parent
    want = {"from": str(src), "mtime": (src / "browser/omni.ja").stat().st_mtime,
            "rig": max(f.stat().st_mtime for f in rig.iterdir() if f.suffix in (".py", ".js"))}
    if stamp.exists() and json.loads(stamp.read_text()) == want:
        return
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    r = subprocess.run(rig_cmd, env=env, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"rig on failed for {dst}: {r.stdout}{r.stderr}")
    stamp.write_text(json.dumps(want))


def judge(t, rc, out):
    rule = t.get("pass", "exit0")
    if rule == "exit0":
        return rc == 0, f"exit {rc}"
    if rule == "total":
        tot = re.findall(r"TOTAL passed=(\d+) failed=(\d+)", out)
        if not tot:
            return False, f"exit {rc}, no TOTAL line"
        p, f = int(tot[-1][0]), int(tot[-1][1])
        mn = t.get("minPassed", 1)
        return f == 0 and p >= mn, f"passed {p} failed {f} (at least {mn} must pass)"
    if rule == "nofail":
        fails = re.findall(r"(?m)^FAIL\b.*", out)
        passes = re.findall(r"(?m)^PASS\b", out)
        return not fails and bool(passes), f"exit {rc}, {len(passes)} PASS, {len(fails)} FAIL {fails[:3]}"
    if rule == "absent":
        hits = re.findall(t["regex"], out)
        return rc == 0 and not hits and t["mustSee"] in out, f"exit {rc}, {len(hits)} error line(s)"
    if rule == "info":
        return True, f"exit {rc} (information only)"
    return False, f"unknown pass rule {rule}"


def budgets(t, rdir, root, env, slot, rounds, py):
    limits = json.loads((root / "tests/b/limits.json").read_text(encoding="utf-8"))["limits"]
    runs = []
    for i in range(rounds):
        out = rdir / f"{t['id']}-round{i + 1}.json"
        prog = [env["FFP_NODE"]] if t["script"].endswith(".mjs") else [py, "-B"]
        cmd = slot + prog + [str(root / t["script"]), env["FFP_FIREFOX"], str(out)] + t.get("args", [])
        with open(rdir / f"{t['id']}-round{i + 1}.log", "w", encoding="utf-8") as lf:
            subprocess.run(cmd, env=env, stdout=lf, stderr=subprocess.STDOUT, timeout=t.get("timeout", 1800))
        runs.append(json.loads(out.read_text(encoding="utf-8"))["metrics"] if out.exists() else {})
    results = []
    for m in t["metrics"]:
        vals = [r.get(m) for r in runs]
        lim = limits.get(m, {})
        if any(v is None for v in vals):
            results.append({"metric": m, "values": vals, "ok": False, "why": "not measured"})
            continue
        if "max" not in lim and "min" not in lim:
            results.append({"metric": m, "values": vals, "ok": None, "why": "no limit set yet"})
            continue
        ok = all(("max" not in lim or v <= lim["max"]) and ("min" not in lim or v >= lim["min"]) for v in vals)
        results.append({"metric": m, "values": vals, "limit": {k: lim[k] for k in ("min", "max") if k in lim},
                        "ok": ok})
    return results


def main(args, cfg, root, env):
    idx = json.loads((root / "tests/index.json").read_text(encoding="utf-8"))["tests"]
    kinds = [a for a in args if not a.startswith("--") and a in ("a", "b", "c", "all")] or ["a", "b"]
    if "all" in kinds:
        kinds = ["a", "b", "c"]

    def opt(n, d=None):
        return args[args.index(n) + 1] if n in args else d
    only = opt("--only")
    sel = [t for t in idx if t["kind"] in kinds and (not only or t["id"] in only.split(","))
           and (not t.get("window") or "--window" in args or only)
           and (not t.get("manual") or (only and t["id"] in only.split(",")))]
    if "--list" in args:
        for t in sel:
            log(f"{t['id']:28} {t['kind']} {'window ' if t.get('window') else ''}{t['achievement']}")
        return 0
    work = pathlib.Path(cfg["work"])
    ff = pathlib.Path(opt("--firefox", str(work / "build/firefox"))).resolve()
    if not (ff / "firefox.exe").exists():
        log(f"no browser at {ff}; run tools/ff.py build first")
        return 1
    py = sys.executable
    rdir = work / "tests/results" / time.strftime("%Y%m%d-%H%M%S")
    rdir.mkdir(parents=True)
    tests_work = work / "tests"
    env = dict(env, **ports(cfg))
    env.update(FFP_FIREFOX=str(ff), FFP_TREE=str(pathlib.Path(opt("--tree", str(work / "tree"))).resolve()),
               FFP_HELPER=cfg["helper_exe"],
               FFP_OFFICIAL=cfg["official"], FFP_HARNESS=str(root / "tests/lib/harness"),
               FFP_LIB_PS=str(root / "tests/lib"), FFP_RIG_FIREFOX=str(tests_work / "ff-rig"),
               FFP_PAGE_FIREFOX=str(tests_work / "ff-page"), FFP_FIREFOX_SOURCE=cfg.get("firefox_source", ""),
               PYTHONDONTWRITEBYTECODE="1", MOZ_CRASHREPORTER_NO_REPORT="1", FFP_NODE=cfg["node"])
    if cfg.get("profile_template"):
        env["FFP_PROFILE_TEMPLATE"] = cfg["profile_template"]
    if not pathlib.Path(env["FFP_TREE"]).exists():
        log("work/tree is missing (it holds the test files of the changes); run tools/ff.py build first")
        return 1
    slot = [py, "-I", str(pathlib.Path(cfg["slots"]) / "slot.py"), "--min-free", str(cfg.get("min_free_gb", 12)), "--"]
    node = cfg["node"]
    summary = {"firefox": str(ff), "started": time.strftime("%Y-%m-%d %H:%M:%S"), "results": []}
    bad = 0
    for t in sel:
        tenv = dict(env, FFP_TESTWORK=str(tests_work / t["id"]))
        for sub in ("", "tmp", "raw", "results"):
            (pathlib.Path(tenv["FFP_TESTWORK"]) / sub).mkdir(parents=True, exist_ok=True)
        if t.get("copy") == "rig":
            make_copy(ff, tests_work / "ff-rig", [py, "-I", str(root / "tests/a/ai/rig/rig.py"), "on",
                                                   str(tests_work / "ff-rig")], tenv)
        if t.get("copy") == "page":
            make_copy(ff, tests_work / "ff-page", [py, "-I", str(root / "tests/a/ai/page/rig.py"), "on"], tenv)
        t0 = time.time()
        if t["kind"] == "b":
            # budgets hold memory and time metrics: the whole run takes every slot (--exclusive),
            # so no other test browser of this PC runs at the same time
            bslot = slot[:-1] + ["--exclusive", "--"] if t.get("exclusive", True) else slot
            res = budgets(t, rdir, root, tenv, bslot, int(opt("--rounds", "1")), py)
            for r in res:
                state = "PASS" if r["ok"] else "NO LIMIT" if r["ok"] is None else "FAIL"
                log(f"{state:8} {r['metric']}: {r['values']} limit {r.get('limit', '-')} {r.get('why', '')}")
                bad += r["ok"] is False
            summary["results"].append({"id": t["id"], "metrics": res, "seconds": round(time.time() - t0)})
            continue
        if t.get("window"):
            while others_visible():
                log("waiting: another visible test browser is open")
                time.sleep(15)
        watch = None
        if t.get("window"):
            # keeps our own test window in front and uncovered (a covered window made panel
            # tests time out before); records what it saw (lib/winwatch.py)
            watch = subprocess.Popen([py, "-I", str(root / "tests/lib/winwatch.py"), str(tests_work / "ff-rig"),
                                      str(rdir / f"{t['id']}.watch.jsonl"), "--front"], env=tenv)
        srv = None
        if t.get("server"):
            sv = {"ai": root / "tests/a/ai/rig/server.mjs"}[t["server"]]
            srv = subprocess.Popen([node, str(sv), env["FFP_PORT_SERVER"]], env=tenv,
                                   stdout=open(rdir / f"{t['id']}-server.log", "w"), stderr=subprocess.STDOUT)
            time.sleep(2)
        outs, rcs = [], []
        try:
            for step in t["steps"]:
                cmd = [x.replace("{python}", py).replace("{node}", node).replace("{root}", str(root))
                       .replace("{firefox}", str(ff)).replace("{official}", cfg["official"]).replace("{tree}", env["FFP_TREE"])
                       .replace("{rig}", str(tests_work / "ff-rig")).replace("{page}", str(tests_work / "ff-page"))
                       for x in step["cmd"]]
                if t.get("browser", True):
                    cmd = slot + cmd
                senv = dict(tenv, **step.get("env", {}))
                cwd = root / step.get("cwd", ".")
                try:
                    r = subprocess.run(cmd, env=senv, cwd=cwd, capture_output=True, text=True,
                                       encoding="utf-8", errors="replace", timeout=t.get("timeout", 1800))
                    out, rc = r.stdout + r.stderr, r.returncode
                except subprocess.TimeoutExpired as e:
                    out, rc = f"TIMEOUT after {t.get('timeout', 1800)} s\n{e.stdout or ''}", -1
                outs.append(out)
                rcs.append(rc)
        finally:
            if srv:
                srv.terminate()
            if watch:
                watch.terminate()
        text = "\n".join(outs)
        (rdir / f"{t['id']}.log").write_text(text, encoding="utf-8")
        oks = [judge(dict(t, **{k: v for k, v in s.items() if k in ("pass", "minPassed", "regex", "mustSee")}), rc, o)
               for s, rc, o in zip(t["steps"], rcs, outs)]
        ok = all(o for o, _ in oks)
        detail = "; ".join(d for _, d in oks)
        if t["kind"] == "c":
            ok = True
        bad += not ok
        log(f"{'PASS' if ok else 'FAIL':8} {t['id']}: {detail} ({round(time.time() - t0)} s)")
        summary["results"].append({"id": t["id"], "ok": ok, "detail": detail, "seconds": round(time.time() - t0)})
        (rdir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    summary["failed"] = bad
    (rdir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    log(f"\n{len(sel)} test(s), {bad} failure(s); results in {rdir}")
    return 1 if bad else 0
