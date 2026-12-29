# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Tests (a) on Linux: the tests of tests/index.json, kind a, without PowerShell.

  python3 -I -B tests/linux/run_a.py --firefox DIR --tree DIR [--only ID,ID] [--official DIR]
                                     [--work DIR] [--steps N,N] [--list]

--steps: only these steps (0 = first) of the selected test, so that a long test (a.memory.tabsleep:
11 files) can be run in pieces of under 5 minutes; each step is judged on its own as in runner.py.

The same steps and pass rules as tests/runner.py (its judge() is used). Steps that call the
PowerShell rigs (tests/a/ai/rig/tests.ps1 and run.ps1, tests/a/memory/tests.ps1) run through the
Python versions below, which do what those scripts do: a test copy with the test loader on
(rig.py), a new profile with the same prefs (Mozilla's test profile prefs with -Automation), the
same environment for runner.js, the same totals printed. Tests marked "Visible" (and a.ai.visible,
which has no -Headless) run in a window on a virtual screen of their own (Xvfb), never on the
desktop: DISPLAY and WAYLAND_DISPLAY of the caller are removed.
No slot tool here: run it inside one turn of the slot program (on a Windows PC with WSL:
the Windows slot.py around the wsl call), one test or a few per call. Exit 0 only when every selected test passed.
Skipped on Linux, with the reason printed: see SKIP below.
"""
import contextlib, json, os, pathlib, re, shlex, shutil, signal, socket, subprocess, sys, time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import runner  # noqa: E402  (ports() and judge(); no Windows code runs on import)

for k in ("DISPLAY", "WAYLAND_DISPLAY"):
    os.environ.pop(k, None)
HOME = pathlib.Path.home()
# Mozilla's build tools' Node if this PC has them, else the one on PATH (GitHub's machines)
NODE = next((str(p) for p in [HOME / ".mozbuild/node/bin/node"] if p.exists()), None) or shutil.which("node")
SKIP = {  # test id -> reason it cannot run on Linux
    "a.windows.install": "it installs into Windows and reads the Windows registry (winreg)",
    "a.polish.checks": "its local test pages are made by tests/c/compare/tools/pages.py with Pillow (PIL) and the "
                       "Windows fonts georgia/segoeui/verdana; the test Linux has neither (Pillow = Ubuntu package "
                       "python3-pil, a download); the same three things it checks (removed built-in add-ons give no "
                       "error, light new tab page, prepared new tab) are covered on Linux by a.lean.smoke and the "
                       "daily-use check",
}


def opt(args, n, d=None):
    return args[args.index(n) + 1] if n in args else d


def free_gb():
    for line in open("/proc/meminfo"):
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) / 2**20
    return 0.0


def copy_with_rig(src, dst, rig_cmd, env):
    stamp = dst / ".made-from.json"
    want = {"from": str(src), "mtime": (src / "browser/omni.ja").stat().st_mtime}
    if stamp.exists() and json.loads(stamp.read_text()) == want:
        return
    if dst.exists():
        subprocess.run(["chmod", "-R", "u+w", str(dst)])
        shutil.rmtree(dst)
    subprocess.run(["cp", "-a", str(src), str(dst)], check=True)
    subprocess.run(["chmod", "-R", "u+w", str(dst)], check=True)
    r = subprocess.run(rig_cmd, env=env, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"rig on failed for {dst}: {r.stdout}{r.stderr}")
    stamp.write_text(json.dumps(want))


class Screen:
    """A virtual screen (Xvfb) of our own; only the process started here is stopped."""
    def __init__(self):
        self.n = next(n for n in range(95, 120) if not os.path.exists(f"/tmp/.X11-unix/X{n}")
                      and not os.path.exists(f"/tmp/.X{n}-lock"))
        self.p = subprocess.Popen(["Xvfb", f":{self.n}", "-screen", "0", "1600x1000x24", "-nolisten", "tcp"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            if os.path.exists(f"/tmp/.X11-unix/X{self.n}"):
                break
            time.sleep(0.1)
        self.display = f":{self.n}"

    def close(self):
        self.p.terminate()
        try:
            self.p.wait(10)
        except subprocess.TimeoutExpired:
            self.p.kill()


def run_browser(firefox, work, mode, name, env, user_prefs=(), automation=False, timeout=180,
                extra_args="", keep_profile=False, display=None):
    """tests/a/ai/rig/run.ps1 in Python."""
    scratch = work / "tests/run"
    scratch.mkdir(parents=True, exist_ok=True)
    prof = scratch / f"profile-{name}"
    if prof.exists() and not keep_profile:
        shutil.rmtree(prof)
    prof.mkdir(parents=True, exist_ok=True)
    out = scratch / f"result-{name}.json"
    for f in (out, pathlib.Path(f"{out}.port"), pathlib.Path(f"{out}.stop")):
        f.unlink(missing_ok=True)
    prefs = [
        'user_pref("browser.shell.checkDefaultBrowser", false);',
        'user_pref("browser.startup.homepage_override.mstone", "ignore");',
        'user_pref("browser.aboutwelcome.enabled", false);',
        'user_pref("startup.homepage_welcome_url", "about:blank");',
        'user_pref("browser.startup.page", 0);',
        'user_pref("datareporting.policy.dataSubmissionEnabled", false);',
        'user_pref("toolkit.telemetry.reportingpolicy.firstRun", false);',
        'user_pref("app.update.disabledForTesting", true);',
        'user_pref("browser.bypassAutoTriggerActions", true);',
        'user_pref("browser.privacySegmentation.createdShortcut", true);',
        'user_pref("browser.shell.customIcon.perUserStartMenuShortcutCreated", true);',
        'user_pref("browser.aicontrol.loglevel", "Debug");',
        'user_pref("devtools.console.stdout.chrome", true);',
        'user_pref("browser.dom.window.dump.enabled", true);',
    ]
    if automation:
        test_prefs = []
        for part in ("base", "common", "unittest-required", "unittest-features", "mochitest"):
            f = ROOT / "upstream/source/testing/profiles" / part / "user.js"
            if f.exists():
                test_prefs += f.read_text(encoding="utf-8").replace("{server}", "127.0.0.1:9").splitlines()
        prefs = test_prefs + prefs
        prefs.append('user_pref("security.turn_off_all_security_so_that_viruses_can_take_over_this_computer", true);')
    prefs += list(user_prefs)
    (prof / "user.js").write_text("\n".join(prefs) + "\n", encoding="ascii")
    penv = dict(env, AICONTROL_RIG_MODE=mode, AICONTROL_RIG_OUT=str(out), MOZ_CRASHREPORTER_DISABLE="1")
    if automation:
        penv["MOZ_DISABLE_NONLOCAL_CONNECTIONS"] = "1"
    if display:
        penv["DISPLAY"] = display
    cmd = [str(pathlib.Path(env.get("NEXT_FIREFOX") or firefox / "firefox")), "-no-remote", "-wait-for-browser",
           "-profile", str(prof), "-purgecaches"] + shlex.split(extra_args)
    log = open(scratch / f"log-{name}.txt", "w", encoding="utf-8", errors="replace")
    p = subprocess.Popen(["nice", "-n", "10"] + cmd, env=penv, stdout=log, stderr=subprocess.STDOUT,
                         start_new_session=True)
    (scratch / f"pid-{name}.txt").write_text(str(p.pid))
    lines = []
    try:
        p.wait(timeout)
    except subprocess.TimeoutExpired:
        lines.append(f"TIMEOUT: killed own process {p.pid}")
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
    try:  # child processes of our own start that outlived it (same session id)
        os.killpg(p.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    log.close()
    code = p.returncode
    lines.append(f"exit={code} (0x{code & 0xFFFFFFFF:08X})")
    if out.exists():
        j = json.loads(out.read_text(encoding="utf-8"))
        j["exitCode"], j["exitCodeHex"] = code, f"0x{code & 0xFFFFFFFF:08X}"
        out.write_text(json.dumps(j, indent=1), encoding="utf-8")
        return "\n".join(lines), j
    lines.append("NO RESULT FILE")
    return "\n".join(lines), None


def summarize(j, all_tasks, task_cut=None):
    out = []
    if j.get("fatal"):
        out.append(f"FATAL: {j['fatal']}")
    tp = tf = ts = 0
    for name, f in (j.get("files") or {}).items():
        tp += f.get("passed", 0); tf += len(f.get("failed", [])); ts += len(f.get("skipped", []))
        out.append(f"{name} passed={f.get('passed', 0)} failed={len(f.get('failed', []))} skipped={len(f.get('skipped', []))}")
        for t in f.get("tasks", []):
            if all_tasks or not re.search(r": pass \(", t):
                out.append(("  " if all_tasks else "") + t)
        out += ["  - " + x[:task_cut or 700] for x in f.get("failed", [])]
        out += ["  ~ " + x[:300] for x in f.get("skipped", [])]
    return out, tp, tf, ts


def ps_args(cmd):
    """-Name value / -Switch pairs of a PowerShell command line of index.json."""
    a = cmd[cmd.index("-File") + 2:]
    r, i = {}, 0
    while i < len(a):
        k = a[i].lstrip("-")
        if i + 1 < len(a) and not a[i + 1].startswith("-"):
            r[k] = a[i + 1]; i += 2
        else:
            r[k] = True; i += 1
    return r


def ai_tests(a, firefox, env, work):
    """tests/a/ai/rig/tests.ps1 in Python."""
    if free_gb() < 4:
        return f"Only {free_gb():.1f} GB free; not starting"
    folder = a.get("Folder", "xpcshell")
    tree = pathlib.Path(env["FFP_TREE"])
    root = tree / "browser/components/aicontrol/test" / folder
    tests = a.get("Tests", "")
    if not tests:
        toml = sorted(root.glob("*.toml"))[0]
        tests = ",".join(re.findall(r'(?m)^\["((?:test|browser)_.*\.js)"\]', toml.read_text(encoding="utf-8")))
    part = env.get("FFP_RIG_PART")  # "k/n": only the k-th of n equal parts of the files (turns under 5 minutes)
    timeout = int(a.get("Timeout", 900))
    if part:
        k, n = (int(x) for x in part.split("/"))
        names = tests.split(",")
        size = -(-len(names) // n)
        tests = ",".join(names[(k - 1) * size:k * size])
        timeout = min(timeout, 250)
        print(f"part {part}: {tests}", flush=True)
    envs = dict(env, AICONTROL_RIG_TESTS=tests, AICONTROL_RIG_SKIP=a.get("Skip", ""),
                AICONTROL_TEST_BASE=f"http://127.0.0.1:{env['FFP_PORT_SERVER']}/", MOZ_CRASHREPORTER_NO_REPORT="1",
                AICONTROL_RIG_TESTROOT=f"file://{tree}/browser/components/aicontrol/test/")
    if folder != "xpcshell":
        envs["AICONTROL_RIG_FOLDER"] = folder
    mode = "xpcshell" if folder == "xpcshell" else "browsertest"
    extra = " ".join((["-headless"] if a.get("Headless") else []) + (["-marionette"] if a.get("Marionette") else []))
    screen = None if a.get("Headless") else Screen()
    t0 = time.time()
    try:
        head, j = run_browser(firefox, work, mode, a.get("Name", "x"), envs, automation=True,
                              timeout=timeout, extra_args=extra, keep_profile=bool(a.get("Keep")),
                              display=screen and screen.display)
    finally:
        if screen:
            screen.close()
    out = [f"seconds={int(time.time() - t0)}", head] + ([f"(window on virtual screen {screen.display})"] if screen else [])
    if j is None:
        return "\n".join(out)
    body, tp, tf, ts = summarize(j, all_tasks=False)
    return "\n".join(out + body + [f"TOTAL passed={tp} failed={tf} skipped={ts}"])


def wait_port(port, s=60):
    end = time.time() + s
    while time.time() < end:
        try:
            socket.create_connection(("127.0.0.1", port), 0.5).close()
            return True
        except OSError:
            time.sleep(0.5)
    return False


def memory_tests(a, firefox, env, work):
    """tests/a/memory/tests.ps1 in Python."""
    if free_gb() < 4:
        return f"Only {free_gb():.1f} GB free; not starting"
    run = work / "tests/run"
    run.mkdir(parents=True, exist_ok=True)
    name = a.get("Name", "rs")
    port = int(env["FFP_PORT_SERVER"])
    srv = subprocess.Popen([NODE, str(ROOT / "tests/a/memory/server.mjs"), str(port)], env=env,
                           stdout=open(run / f"server-{name}.txt", "w"), stderr=open(run / f"server-{name}-err.txt", "w"))
    screen = None
    try:
        if not wait_port(port):
            return "server did not start"
        tree = pathlib.Path(env["FFP_TREE"])
        envs = dict(env, AICONTROL_RIG_TESTS=a.get("Tests", "browser_tabsleep_restart1.js"), AICONTROL_RIG_FOLDER="browser",
                    AICONTROL_RIG_TASK_MS=str(a.get("TaskMs", 60000)),
                    AICONTROL_RIG_TESTROOT=f"file://{tree}/browser/components/tabsleep/test/",
                    TABSLEEP_DOWNLOAD_DIR=str(run), TABSLEEP_TEST_BASE=f"http://127.0.0.1:{port}/",
                    MOZ_CRASHREPORTER_NO_REPORT="1")
        hosts = ["site-a.test", "site-b.test", "ads1.test", "ads2.test"] + [f"site{i:03d}.test" for i in range(1, 31)]
        prefs = [f'user_pref("network.dns.localDomains", "{",".join(hosts)}");',
                 'user_pref("browser.urlbar.speculativeConnect.enabled", false);',
                 'user_pref("network.http.speculative-parallel-limit", 0);',
                 'user_pref("browser.newtabpage.activity-stream.improvesearch.handoffToAwesomebar", false);']
        if a.get("RestoreSession"):
            prefs.append('user_pref("browser.startup.page", 3);')
        if a.get("Visible"):
            screen = Screen()
        t0 = time.time()
        head, j = run_browser(firefox, work, "browsertest", name, envs, user_prefs=prefs, automation=True,
                              timeout=int(a.get("Timeout", 300)), extra_args="" if a.get("Visible") else "-headless",
                              keep_profile=bool(a.get("KeepProfile")), display=screen and screen.display)
        out = [f"seconds={int(time.time() - t0)}", head] + ([f"(window on virtual screen {screen.display})"] if screen else [])
        if j is None:
            return "\n".join(out)
        body, tp, tf, ts = summarize(j, all_tasks=True, task_cut=500)
        body += ["  info: " + e for e in j.get("events", []) if "tabs after restart" in e]
        return "\n".join(out + body + [f"TOTAL passed={tp} failed={tf} skipped={ts} exit={j['exitCode']} ({j['exitCodeHex']})"])
    finally:
        if screen:
            screen.close()
        srv.terminate()
        try:
            srv.wait(10)
        except subprocess.TimeoutExpired:
            srv.kill()


def main(args):
    idx = json.loads((ROOT / "tests/index.json").read_text(encoding="utf-8"))["tests"]
    only = opt(args, "--only")
    sel = [t for t in idx if t["kind"] == "a" and (not only or t["id"] in only.split(","))]
    if "--list" in args:
        for t in sel:
            print(t["id"], "SKIP: " + SKIP[t["id"]] if t["id"] in SKIP else "")
        return 0
    if opt(args, "--rig-part"):
        os.environ["FFP_RIG_PART"] = opt(args, "--rig-part")
    ff = pathlib.Path(opt(args, "--firefox")).resolve()
    tree = pathlib.Path(opt(args, "--tree")).resolve()
    if not NODE:
        print("need Node.js: no node on PATH")
        return 1
    official = opt(args, "--official", str(HOME / "swiftlet/official/firefox"))
    work = pathlib.Path(opt(args, "--work", str(HOME / "swiftlet/p2/work"))).resolve()
    if not (ff / "firefox").exists() or not (tree / "browser").exists():
        print(f"need --firefox DIR (with firefox) and --tree DIR (work/tree of the build)")
        return 1
    rdir = work / "tests/results" / time.strftime("%Y%m%d-%H%M%S")
    rdir.mkdir(parents=True)
    tests_work = work / "tests"
    site = sorted(HOME.glob(".mozbuild/srcdirs/*/_virtualenvs/mach/lib/python3.*/site-packages"))
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    # config.json "ports", as tests/runner.py; "linux": {"ports": ...} may give Linux its own ten
    # (WSL forwards its listeners to Windows, so Linux and Windows runs at once need different ones)
    env = dict(os.environ, **runner.ports(dict(cfg, **{k: v for k, v in cfg.get("linux", {}).items() if k == "ports"})))
    env.update(FFP_FIREFOX=str(ff), FFP_TREE=str(tree), FFP_HELPER=str(ff / "swiftlet-agent"), FFP_OFFICIAL=official,
               FFP_HARNESS=str(ROOT / "tests/lib/harness"), FFP_LIB_PS=str(ROOT / "tests/lib"),
               FFP_RIG_FIREFOX=str(tests_work / "ff-rig"), FFP_PAGE_FIREFOX=str(tests_work / "ff-page"),
               FFP_FIREFOX_SOURCE=cfg.get("linux", {}).get("firefox_source") or str(HOME / "firefox"), FFP_PROJECT=str(ROOT), FFP_WORK=str(work),
               PYTHONDONTWRITEBYTECODE="1", MOZ_CRASHREPORTER_NO_REPORT="1", FFP_NODE=NODE,
               # the tests' own free-memory waits (8-12 GB, set for the Windows PC) would wait for ever in
               # WSL (16 GB in all); 4 GB is enough there. FFP_SLOTS: the tests' own turn
               # tool is never called here (the whole run is one turn taken from Windows)
               FFP_MIN_FREE_GB="4", FFP_SLOTS=str(HERE),
               PATH=f"{pathlib.Path(NODE).parent}:{os.environ.get('PATH', '')}")
    if site:
        env["PYTHONPATH"] = str(site[0])
    py = sys.executable
    summary = {"firefox": str(ff), "started": time.strftime("%Y-%m-%d %H:%M:%S"), "results": []}
    bad = 0
    for t in sel:
        t0 = time.time()
        if t["id"] in SKIP:
            print(f"SKIP     {t['id']}: {SKIP[t['id']]}", flush=True)
            summary["results"].append({"id": t["id"], "skipped": SKIP[t["id"]]})
            continue
        tenv = dict(env, FFP_TESTWORK=str(tests_work / t["id"]))
        for sub in ("", "tmp", "raw", "results"):
            (pathlib.Path(tenv["FFP_TESTWORK"]) / sub).mkdir(parents=True, exist_ok=True)
        if t.get("copy") == "rig":
            copy_with_rig(ff, tests_work / "ff-rig", [py, "-I", str(ROOT / "tests/a/ai/rig/rig.py"), "on",
                                                      str(tests_work / "ff-rig")], tenv)
        if t.get("copy") == "page":
            copy_with_rig(ff, tests_work / "ff-page", [py, "-I", str(ROOT / "tests/a/ai/page/rig.py"), "on"], tenv)
        srv = None
        if t.get("server"):
            sv = {"ai": ROOT / "tests/a/ai/rig/server.mjs"}[t["server"]]
            srv = subprocess.Popen([NODE, str(sv), env["FFP_PORT_SERVER"]], env=tenv,
                                   stdout=open(rdir / f"{t['id']}-server.log", "w"), stderr=subprocess.STDOUT)
            wait_port(int(env["FFP_PORT_SERVER"]), 20)
        outs, rcs = [], []
        steps = t["steps"]
        if opt(args, "--steps"):
            steps = [steps[int(i)] for i in opt(args, "--steps").split(",")]
        try:
            for step in steps:
                senv = dict(tenv, **step.get("env", {}))
                c0 = step["cmd"][0]
                if c0 == "powershell":
                    a = ps_args(step["cmd"])
                    script = step["cmd"][step["cmd"].index("-File") + 1]
                    fn = memory_tests if script.endswith("memory/tests.ps1") else ai_tests
                    out = fn(a, tests_work / "ff-rig", senv, work)
                    rc = 0
                else:
                    # the index names the Windows program file; on Linux the same program has no .exe
                    cmd = [x.replace("{firefox}/firefox.exe", "{firefox}/firefox").replace("{python}", py).replace("{node}", NODE).replace("{root}", str(ROOT))
                           .replace("{firefox}", str(ff)).replace("{official}", official).replace("{tree}", str(tree))
                           .replace("{rig}", str(tests_work / "ff-rig")).replace("{page}", str(tests_work / "ff-page"))
                           for x in step["cmd"]]
                    if cmd[0] == py:  # psutil comes from PYTHONPATH; -X faulthandler: a stack on timeout
                        cmd = [py, "-X", "faulthandler"] + [x for x in cmd[1:] if x != "-I"]
                    limit = float(opt(args, "--step-timeout", t.get("timeout", 1800)))
                    pr = subprocess.Popen(cmd, env=senv, cwd=ROOT / step.get("cwd", "."), stdout=subprocess.PIPE,
                                          stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                          start_new_session=True)
                    try:
                        out, _ = pr.communicate(timeout=limit)
                        rc = pr.returncode
                    except subprocess.TimeoutExpired:
                        with contextlib.suppress(ProcessLookupError):
                            os.kill(pr.pid, signal.SIGABRT)  # Python steps print where they waited
                        try:
                            out, _ = pr.communicate(timeout=5)
                        except subprocess.TimeoutExpired:
                            out = ""
                        with contextlib.suppress(ProcessLookupError):
                            os.killpg(pr.pid, signal.SIGKILL)  # and the browsers it started
                        out2, _ = pr.communicate()
                        out, rc = f"TIMEOUT after {limit:.0f} s\n{out or ''}{out2 or ''}", -1
                outs.append(out)
                rcs.append(rc)
        finally:
            if srv:
                srv.terminate()
                srv.wait()
        (rdir / f"{t['id']}.log").write_text("\n".join(outs), encoding="utf-8")
        oks = [runner.judge(dict(t, **{k: v for k, v in s.items() if k in ("pass", "minPassed", "regex", "mustSee")}), rc, o)
               for s, rc, o in zip(steps, rcs, outs)]
        ok = all(o for o, _ in oks)
        detail = "; ".join(d for _, d in oks)
        bad += not ok
        part = f" steps {opt(args, '--steps')}" if opt(args, "--steps") else ""
        print(f"{'PASS' if ok else 'FAIL':8} {t['id']}{part}: {detail} ({round(time.time() - t0)} s)", flush=True)
        summary["results"].append({"id": t["id"], "ok": ok, "detail": detail, "seconds": round(time.time() - t0)})
        (rdir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    summary["failed"] = bad
    (rdir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(f"{len(sel)} test(s), {bad} failure(s); results in {rdir}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
