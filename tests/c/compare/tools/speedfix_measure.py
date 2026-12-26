# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Paired start-up and new-window measurement of the speed fixes against the
unchanged official Firefox 162.0.2 copy. Resumable; waits for a quiet PC.

  python -B measure.py --build [VARIANT ...]     make the copies (copies/<variant>) with apply.py
  python -B measure.py --templates [VARIANT ...] make a warmed used-profile template per copy
  python -B measure.py --run ROUNDS [VARIANT ...] [--out NAME] [--max-cpu P] [--max-wait S]
  python -B measure.py --report [--out NAME]     medians and paired differences (95% range)

Variants are listed in tools/sflib.py VARIANTS ("base" is the unchanged copy and is
always measured). One round = one launch of every variant, for each profile kind
(used, then new profile, or the other way round in odd rounds), in an order rotated
each round, so every fix is paired with the unchanged copy of the same round.

Every launch: visible window (1000x720), new temporary profile (a fresh copy of the
variant's warmed used-profile template, or an empty new profile), start page given
on the command line (local test server), network otherwise blocked (harness prefs).
Before each launch the script waits until the PC is quiet: at most --max-cpu percent
processor load (default 15), 8 GB free memory, 4 s without keyboard or mouse use; it
gives up after --max-wait seconds (default 180) and marks the trial "not quiet".

Measured per launch (ms from launch):
  first_paint     Firefox's first window paint (startup info firstPaint2)
  page_shown      load event of the start page
  input_ready     first moment after the first paint from which every posted key
                  press (F13-F24, posted to this Firefox window only, every ~30 ms)
                  reached the window within 50 ms for at least 1 s
  key_max, key_over50   worst key delay, and summed delay above 50 ms, between the
                  first paint and 10 s
  idle_done       browser-startup-idle-tasks-finished
  longest_block   longest main-thread block seen by the worker probe after page shown
  newwin_*        median of 3 new windows opened 12 s after launch:
                  before_show, first_paint (window's first MozAfterPaint),
                  delayed (browser-delayed-startup-finished)
"""
import json
import random
import statistics as st
import sys
import time
import traceback
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import sflib as s  # noqa: E402
import ffbench_content as fc  # noqa: E402

RESULTS = s.HERE / "results"


def opt(name, default):
    if name in sys.argv:
        i = sys.argv.index(name)
        v = sys.argv[i + 1]
        del sys.argv[i:i + 2]
        return type(default)(v) if default is not None else v
    return default


def variants_from(args):
    vs = [a for a in args if not a.startswith("-")] or [v for v in s.VARIANTS]
    for v in vs:
        if v not in s.VARIANTS:
            sys.exit(f"unknown variant {v}; known: {', '.join(s.VARIANTS)}")
    return (["base"] + [v for v in vs if v != "base"])


def build(vs):
    for v in vs:
        if v == "base" and s.copy_dir(v).exists() and "base" not in sys.argv[2:]:
            continue  # the unchanged copy is only remade when named
        s.build_copy(v, s.VARIANTS[v])
        print("built", v, flush=True)


def templates(vs):
    s.TEMPLATES.mkdir(parents=True, exist_ok=True)
    with fc.serve() as port:
        url = f"http://127.0.0.1:{port}/startup"
        for v in vs:
            dest = s.TEMPLATES / v
            if dest.exists():
                s.shutil.rmtree(dest)
            s.shutil.copytree(s.TEMPLATE_USED_SRC, dest, ignore=s.shutil.ignore_patterns(
                "lock", "parent.lock", ".parentlock", "user.js"))
            # two warm-up starts with this copy: caches, compatibility.ini and
            # per-profile state then match this copy, as for a user of it.
            for _ in range(2):
                ff = s.launch(v, "used", url=url, profile=dest)
                try:
                    ff.first_paint()
                    ff.completed_page(url)
                    ff.wait_for_idle_startup()
                    time.sleep(8)
                finally:
                    s.finish(ff, keep=True)
            (dest / "user.js").unlink(missing_ok=True)
            print("template", v, flush=True)


def input_ready(lat, from_ms, limit=50, span=1000):
    """lat: [(post_ms, delay_ms)] relative to launch, in post order."""
    run_start = None
    for t, d in lat:
        if t < from_ms:
            continue
        if d <= limit:
            if run_start is None:
                run_start = t
            if t - run_start >= span:
                return run_start
        else:
            run_start = None
    return None


def trial(port, v, kind):
    url = f"http://127.0.0.1:{port}/startup"
    load = s.quiet(True, max_cpu=MAX_CPU, max_wait_s=MAX_WAIT)
    ff = s.launch(v, kind, url=url, keys_until_ms=10000, probe_ms=12000)
    rec = {"variant": v, "kind": kind, "load": {k: load.get(k) for k in (
        "quiet", "cpu_percent", "waited_s", "why_not_quiet", "available_memory_bytes")}}
    L = ff.launch_epoch_ms
    try:
        rec["first_paint"] = ff.first_paint()
        timing = ff.completed_page(url)
        rec["page_shown"] = timing["end_epoch_ms"] - L
        ff.check_clock()
        ff.wait_for_idle_startup()
        p = s.wait_probe(ff, timeout=30)
        time.sleep(0.3)
        p = s.probe(ff)
        topics = {k: [x - L for x in xs] for k, xs in p.get("topics", {}).items()}
        rec["topics"] = topics
        idle = topics.get("browser-startup-idle-tasks-finished")
        rec["idle_done"] = idle[0] if idle else None
        bl = [(a - L, ln) for a, ln in s.blocks(p)]
        after = [ln for a, ln in bl if a + ln > rec["page_shown"]]
        rec["longest_block"] = max(after) if after else 0
        rec["blocks_over50"] = [(round(a), ln) for a, ln in bl if ln > 50]
        kl = s.key_latencies(ff.poster.posts, p) if ff.poster else None
        if kl:
            lat = [(a - L, d) for a, d in kl]
            rec["input_ready"] = input_ready(lat, rec["first_paint"])
            win = [d for t, d in lat if rec["first_paint"] <= t <= 10000]
            rec["key_max"] = max(win) if win else None
            rec["key_over50"] = sum(max(0, d - 50) for d in win)
            rec["keys"] = [(round(t), round(d)) for t, d in lat]
        else:
            rec["input_error"] = "keys did not line up" if ff.poster else "no poster"
        rec["state"] = ff.chrome(s.STATE, asynchronous=True, timeout=20)
        wins = []
        for _ in range(3):
            w = ff.chrome(s.NEW_WINDOW, asynchronous=True, timeout=20)
            wins.append(w)
            time.sleep(0.4)
            ff.chrome(s.CLOSE_NEW_WINDOWS)
            time.sleep(0.6)
        rec["windows"] = wins
        good = [w for w in wins if "error" not in w]
        for k, name in (("before_show_ms", "newwin_before_show"),
                        ("first_chrome_paint_ms", "newwin_first_paint"),
                        ("delayed_startup_ms", "newwin_delayed")):
            vals = [w[k] for w in good if w.get(k) is not None]
            rec[name] = st.median(vals) if vals else None
    finally:
        s.finish(ff)
    return rec


def run(rounds, vs, out):
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{out}.json"
    trials = json.loads(path.read_text()) if path.exists() else []
    done = {t["tag"] for t in trials if "error" not in t}
    others = vs[:]
    with fc.serve() as port:
        for r in range(rounds):
            kinds = ("used", "cold") if r % 2 == 0 else ("cold", "used")
            for kind in kinds:
                k = r % len(others)
                order = others[k:] + others[:k]
                if r % 2:
                    order = order[::-1]
                for v in order:
                    tag = f"{kind}-{v}-{r}"
                    if tag in done:
                        continue
                    try:
                        rec = trial(port, v, kind)
                    except s.fq.BuildRunning as e:
                        print("STOP (resume later):", e, flush=True)
                        return
                    except Exception as e:
                        rec = {"variant": v, "kind": kind, "error": repr(e),
                               "trace": traceback.format_exc()[-1500:]}
                    rec.update(tag=tag, round=r, t=time.time())
                    trials = [t for t in trials if t["tag"] != tag] + [rec]
                    write_json(path, trials)
                    print(tag, {m: round(rec[m]) for m in METRICS if isinstance(rec.get(m), (int, float))},
                          "" if rec.get("load", {}).get("quiet", True) else "NOT QUIET",
                          rec.get("error", ""), flush=True)


def write_json(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=0), encoding="utf-8")
    tmp.replace(path)


METRICS = ["first_paint", "page_shown", "input_ready", "key_max", "key_over50", "idle_done",
           "longest_block", "newwin_before_show", "newwin_first_paint", "newwin_delayed"]


def median_ci(diffs, n_boot=10000, seed=1):
    rnd = random.Random(seed)
    m = st.median(diffs)
    boots = sorted(st.median(rnd.choices(diffs, k=len(diffs))) for _ in range(n_boot))
    return m, boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot) - 1]


def report(out):
    trials = json.loads((RESULTS / f"{out}.json").read_text())
    ok = [t for t in trials if "error" not in t]
    print(f"{len(trials)} trials, {len(trials) - len(ok)} failed, "
          f"{sum(1 for t in ok if not t['load'].get('quiet', True))} not quiet")
    by = {(t["kind"], t["variant"], t["round"]): t for t in ok}
    variants = sorted({t["variant"] for t in ok}, key=lambda v: list(s.VARIANTS).index(v))
    res = {}
    for kind in ("used", "cold"):
        print(f"\n== {kind} profile ==")
        for m in METRICS:
            line = [f"{m:20s}"]
            base = [t[m] for t in ok if t["kind"] == kind and t["variant"] == "base" and t.get(m) is not None]
            line.append(f"base {st.median(base):7.0f} (n={len(base)})" if base else "base -")
            for v in variants:
                if v == "base":
                    continue
                pairs = [(by[(kind, v, r)][m], by[(kind, "base", r)][m]) for (k2, v2, r) in by
                         if k2 == kind and v2 == v and (kind, "base", r) in by
                         and by[(kind, v, r)].get(m) is not None and by[(kind, "base", r)].get(m) is not None]
                if len(pairs) < 3:
                    continue
                d = [a - b for a, b in pairs]
                md, lo, hi = median_ci(d)
                res.setdefault(kind, {}).setdefault(m, {})[v] = {
                    "n": len(d), "median_variant": st.median(a for a, _ in pairs),
                    "median_base": st.median(b for _, b in pairs),
                    "median_diff": md, "ci95": [lo, hi]}
                line.append(f"{v}: {md:+6.0f} [{lo:+.0f},{hi:+.0f}] n={len(d)}")
            print("  ".join(line))
    write_json(RESULTS / f"{out}-report.json", res)


if __name__ == "__main__":
    out = opt("--out", "trials")
    MAX_CPU = opt("--max-cpu", 15.0)
    MAX_WAIT = opt("--max-wait", 180.0)
    a = sys.argv[1:]
    if not a:
        print(__doc__)
    elif a[0] == "--build":
        build(variants_from(a[1:]))
    elif a[0] == "--templates":
        templates(variants_from(a[1:]))
    elif a[0] == "--run":
        run(int(a[1]), variants_from(a[2:]), out)
    elif a[0] == "--report":
        report(out)
    else:
        print(__doc__)
