# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Tables for compare.py: medians, paired change with 95% range, number of runs.

Change = geometric mean of B/A over pairs. Pairs are grouped: by round (one launch of
each copy; all actions inside one launch share its luck) or, for real sites, by site.
The 95% range is the Student-t range of the group means, so few rounds give a wide,
honest range instead of a falsely narrow one. Counts that can be
zero (tabs asleep, requests in idle) are compared as a difference B - A instead.
"""
import json
import math
import random
import time
from pathlib import Path
from statistics import median

LABELS = {
    "paint_ms": "window painted (ms)", "page_ms": "start page shown (ms)", "ready_ms": "start-up jobs done (ms)",
    "cpu_s": "processor time (s)", "private_mb": "memory, all processes (MiB)", "write_mb": "disk writes (MiB)",
    "fcp": "first text/picture (ms)", "lcp": "largest picture/text (ms)", "load": "page load event (ms)",
    "requests": "requests", "bytes_mb": "bytes over the network (MB)", "mem_mb": "memory, all processes (MiB)",
    "ram_mb": "memory in RAM (MiB)", "asleep": "tabs asleep (count)",
    "newtab_ms": "new tab (ms)", "switch_ms": "tab switch (ms)", "sleeping_tab_ms": "back to a sleeping tab (ms)",
    "key_ms": "address bar, time per key (ms)", "back_ms": "back button (ms)",
    "requests_out": "network requests to the internet", "telemetry_to_local_sink": "telemetry sends (caught locally)",
    "write_ops": "disk write operations",
}
DIFF_METRICS = {"asleep", "requests_out", "telemetry_to_local_sink", "write_ops", "write_mb"}
HIGHER_BETTER = {"asleep"}


def load(jobs):
    res = {}
    for j in jobs:
        p = Path(j["out"])
        if p.exists():
            try:
                res[j["id"]] = json.loads(p.read_text(encoding="utf-8"))
            except ValueError:
                res[j["id"]] = {"status": "failed", "error": "unreadable result file"}
        else:
            res[j["id"]] = {"status": "not run"}
    return res


T975 = [None, 12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228, 2.201, 2.179, 2.160,
        2.145, 2.131, 2.120, 2.110, 2.101, 2.093, 2.086, 2.080, 2.074, 2.069, 2.064, 2.060, 2.056, 2.052,
        2.048, 2.045, 2.042]


def t_range(xs):
    """95% range of the mean of xs (Student t; honest for few groups)."""
    n = len(xs)
    m = sum(xs) / n
    if n < 2:
        return m, None, None
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    t = T975[n - 1] if n - 1 < len(T975) else 1.96
    h = t * sd / math.sqrt(n)
    return m, m - h, m + h


def summarize(pairs, metric):
    """pairs: list of (group, a, b). Group = a round (one launch of each copy) or a site."""
    v = [(g, a, b) for g, a, b in pairs if isinstance(a, (int, float)) and isinstance(b, (int, float))]
    out = {"n": len(v), "missing": len(pairs) - len(v)}
    if not v:
        return out
    out["a"] = round(median(a for _, a, _ in v), 3)
    out["b"] = round(median(b for _, _, b in v), 3)
    groups = {}
    for g, a, b in v:
        groups.setdefault(g, []).append((a, b))
    out["groups"] = len(groups)
    use_diff = metric in DIFF_METRICS or any(a <= 0 or b <= 0 for _, a, b in v)
    if use_diff:
        per = [sum(b - a for a, b in x) / len(x) for x in groups.values()]
        m, lo, hi = t_range(per)
        out["diff"] = round(m, 3)
        if lo is not None:
            out["diff_lo"], out["diff_hi"] = round(lo, 3), round(hi, 3)
    else:
        per = [sum(math.log(b / a) for a, b in x) / len(x) for x in groups.values()]
        m, lo, hi = t_range(per)
        out["ratio"] = round(math.exp(m), 4)
        if lo is not None:
            out["lo"], out["hi"] = round(math.exp(lo), 4), round(math.exp(hi), 4)
    return out


def fmt_num(x):
    if x is None:
        return "-"
    if abs(x) >= 100:
        return f"{x:.0f}"
    if abs(x) >= 10:
        return f"{x:.1f}"
    return f"{x:.2f}"


def fmt_change(s):
    if "ratio" in s:
        c = (s["ratio"] - 1) * 100
        if "lo" in s:
            return f"{c:+.0f}% [{(s['lo'] - 1) * 100:+.0f}, {(s['hi'] - 1) * 100:+.0f}]"
        return f"{c:+.0f}% (no range: 1 group)"
    if "diff" in s:
        if "diff_lo" in s:
            return f"{s['diff']:+.2f} [{s['diff_lo']:+.2f}, {s['diff_hi']:+.2f}]"
        return f"{s['diff']:+.2f} (no range: 1 group)"
    return "-"


def zero_in(s):
    if "lo" in s:
        return s["lo"] <= 1 <= s["hi"]
    if "diff_lo" in s:
        return s["diff_lo"] <= 0 <= s["diff_hi"]
    return None


def verdict(s, metric):
    z = zero_in(s)
    if z is None:
        return "too few runs"
    if z:
        return "no clear difference"
    better = (s.get("hi", 0) < 1) if "ratio" in s else (s["diff_hi"] < 0)
    if metric in HIGHER_BETTER:
        better = not better
    return "B better" if better else "B WORSE"


def times(s, metric):
    if "ratio" not in s:
        return "-"
    t = 1 / s["ratio"]
    if "lo" in s:
        return f"{t:.2f}x [{1 / s['hi']:.2f}, {1 / s['lo']:.2f}]"
    return f"{t:.2f}x (no range)"


def build(run_dir, jobs, meta):
    res = load(jobs)
    rows = {}  # key -> list of (group, a, b)
    status = {"ok": 0, "failed": [], "skipped": [], "not run": []}
    by = {}
    for j in jobs:
        r = res[j["id"]]
        st = r.get("status", "not run")
        if st == "ok":
            status["ok"] += 1
        else:
            status.setdefault(st, []).append(f"{j['id']}: {r.get('error') or (r.get('data') or {}).get('skipped') or st}")
        by[(j["case"], j["key"], j["round"], j["side"])] = r.get("data") if st == "ok" else None

    def pair(case, key, rnd):
        return by.get((case, key, rnd, "a")), by.get((case, key, rnd, "b"))

    rounds = sorted({j["round"] for j in jobs})
    keys = {}
    for j in jobs:
        keys.setdefault(j["case"], [])
        if j["key"] not in keys[j["case"]]:
            keys[j["case"]].append(j["key"])

    def add(k, g, a, b):
        rows.setdefault(k, []).append((g, a, b))

    for kind in keys.get("start", []):
        for r in rounds:
            a, b = pair("start", kind, r)
            for m in ("paint_ms", "page_ms", "ready_ms", "cpu_s", "private_mb"):
                add(("start", kind, m), r, (a or {}).get(m), (b or {}).get(m))
    site_errors = []
    for r in rounds:
        a, b = pair("sites", "all", r)
        if a is None and b is None:
            continue
        names = set(((a or {}).get("sites") or {})) | set(((b or {}).get("sites") or {}))
        for name in sorted(names):
            sa = ((a or {}).get("sites") or {}).get(name, {})
            sb = ((b or {}).get("sites") or {}).get(name, {})
            grp = sa.get("group") or sb.get("group")
            for visit in ("first", "repeat"):
                va, vb = sa.get(visit) or {}, sb.get(visit) or {}
                limit = ((a or b or {}).get("pageload_ms") or 25000)
                for side, v in (("A", va), ("B", vb)):
                    if v.get("error") or v.get("timed_out"):
                        site_errors.append(f"round {r} {side} {name} {visit}: "
                                           f"{v.get('error') or f'load not finished within {limit / 1000:.0f} s (counted as {limit / 1000:.0f} s)'}")
                for m, f in (("fcp", 1), ("lcp", 1), ("load", 1), ("cpu_s", 1), ("requests", 1),
                             ("bytes_mb", 1e-6), ("mem_mb", 1 / 2 ** 20)):
                    src = {"bytes_mb": "bytes", "mem_mb": "mem_private"}.get(m, m)

                    def val(v):
                        if v.get("error") or not v:
                            return None
                        if v.get("timed_out") and m == "load":
                            return float(limit)
                        x = v.get(src)
                        return x * f if isinstance(x, (int, float)) else None
                    for g in ("all", grp):
                        add(("sites", visit, g, m), name, val(va), val(vb))
    sleep_info = {}
    for sc in keys.get("memory", []):
        for r in rounds:
            a, b = pair("memory", sc, r)
            for side, d in (("a", a), ("b", b)):
                if d:
                    sleep_info[sc] = d.get("sleep_s")
            ca = {c["name"]: c for c in (a or {}).get("checkpoints", [])}
            cb = {c["name"]: c for c in (b or {}).get("checkpoints", [])}
            for cp in ("looked_at", "sleep_time", "plus3min"):
                if cp not in ca and cp not in cb:
                    continue
                for m in ("private_mb", "ram_mb", "asleep"):
                    add(("memory", sc, cp, m), r, ca.get(cp, {}).get(m), cb.get(cp, {}).get(m))
    react_errors = []
    for r in rounds:
        a, b = pair("react", "all", r)
        if a is not None or b is not None:
            def samples(d, m):
                d = d or {}
                if m == "key_ms":
                    return list((d.get("typing") or {}).get("times") or [])
                src = {"newtab_ms": "newtab", "switch_ms": "switch", "sleeping_tab_ms": "return_sleeping",
                       "back_ms": "back"}[m]
                return [None if (x.get("timeout") or x.get("error")) else x.get("ms") for x in d.get(src) or []]
            for m in ("newtab_ms", "switch_ms", "sleeping_tab_ms", "key_ms", "back_ms"):
                xa, xb = samples(a, m), samples(b, m)
                for i in range(max(len(xa), len(xb))):
                    add(("react", m), r, xa[i] if i < len(xa) else None, xb[i] if i < len(xb) else None)
        for side, d in (("A", a), ("B", b)):
            if d and (d.get("typing") or {}).get("error"):
                react_errors.append(f"round {r} {side} typing: {d['typing']['error']}")
    for r in rounds:
        a, b = pair("idle", "5tabs", r)
        if a is None and b is None:
            continue
        for m in ("cpu_s", "write_mb", "write_ops", "requests_out", "telemetry_to_local_sink"):
            add(("idle", m), r, (a or {}).get(m), (b or {}).get(m))

    summ = {" | ".join(map(str, k)): summarize(v, k[-1]) for k, v in rows.items()}

    # works
    works = {}
    errs = {"a": set(), "b": set()}
    for r in rounds:
        for side in ("a", "b"):
            d = by.get(("works", "all", r, side))
            if not d:
                continue
            for k, v in (d.get("checks") or {}).items():
                if isinstance(v, dict):
                    works.setdefault(k, {}).setdefault(side, []).append(bool(v.get("ok")))
            for s in ("session1", "session2"):
                for e in (d.get("errors") or {}).get(s) or []:
                    errs[side].add(normalize(e))
    new_errors = sorted(errs["b"] - errs["a"])
    gone_errors = sorted(errs["a"] - errs["b"])

    results = {"meta": meta, "made": time.strftime("%Y-%m-%d %H:%M"), "status": status, "summary": summ,
               "works": works, "new_console_errors_in_b": new_errors, "console_errors_only_in_a": gone_errors,
               "site_problems": site_errors, "react_problems": react_errors, "sleep_seconds": sleep_info,
               "pairs": {" | ".join(map(str, k)): v for k, v in rows.items()}}
    (run_dir / "results.json").write_text(json.dumps(results, indent=1, default=str), encoding="utf-8")
    (run_dir / "report.md").write_text(markdown(results, keys), encoding="utf-8")


def normalize(e):
    import re
    return re.sub(r"\d+", "N", e)[:160]


def table(summ, prefix, metrics, title_of=lambda m: LABELS.get(m, m)):
    out = ["| | A median | B median | change B vs A [95% range] | pairs |", "|---|---|---|---|---|"]
    any_row = False
    for m in metrics:
        k = prefix + " | " + m
        s = summ.get(k)
        if not s:
            continue
        any_row = True
        n = f"{s['n']} in {s.get('groups', 0)} groups" + (f" ({s['missing']} missing)" if s.get("missing") else "")
        out.append(f"| {title_of(m)} | {fmt_num(s.get('a'))} | {fmt_num(s.get('b'))} | {fmt_change(s)} | {n} |")
    return out if any_row else []


def markdown(R, keys):
    m = R["meta"]
    s = R["summary"]
    L = [f"# Comparison: A = `{m['a']}`, B = `{m['b']}`", "",
         f"Made {R['made']}. Mode: {'quick' if m['quick'] else 'full'}, {'visible windows' if m['visible'] else 'headless (no window on screen)'}. "
         f"Copies: A id {m['a_hash']}, B id {m['b_hash']}.", "",
         "How to read: every row compares runs of A and B made in turn (pairs). 'change' is how much B differs "
         "from A (minus = B smaller/faster), with the range in which the true difference lies with 95% "
         "certainty. If the range includes 0 the two copies are not shown to differ. Medians are of single runs.", ""]
    st = R["status"]
    L += ["## Runs", "", f"- finished: {st['ok']}"]
    for k in ("failed", "skipped", "not run"):
        if st.get(k):
            L.append(f"- {k}: {len(st[k])}")
            L += [f"  - {x}" for x in st[k]]
    L.append("")
    if "start" in keys:
        L += ["## 1. Start", "", "From the launch to: the first window paint, the start page (a local page) shown, and Firefox's "
              "own signal that its start-up jobs are done. Processor time = all Firefox processes until then.", ""]
        for kind in keys["start"]:
            t = table(s, f"start | {kind}", ["paint_ms", "page_ms", "ready_ms", "cpu_s", "private_mb"])
            if t:
                L += [f"**{'used profile (copy of a profile used before)' if kind == 'used' else 'new empty profile'}**", ""] + t + [""]
    if "sites" in keys:
        L += ["## 2. Real sites", "", "Each site is opened in the same tab (first visit), then about:blank, then again "
              "(repeat visit, from cache). Values are taken over a window of at least 6 s (4 s quick) or load + 1 s. "
              "A load that did not finish within the limit (25 s, quick 15 s) counts as the limit. Memory is all Firefox processes after the visit. 'heavy' = sites with many ads and trackers, "
              "'light' = documentation and similar sites. Range: over sites (each site's rounds averaged first).", ""]
        for visit in ("first", "repeat"):
            for g in ("all", "heavy", "light"):
                t = table(s, f"sites | {visit} | {g}", ["fcp", "lcp", "load", "cpu_s", "requests", "bytes_mb", "mem_mb"])
                if t:
                    L += [f"**{visit} visit, {g} sites**", ""] + t + [""]
        if R["site_problems"]:
            L += ["Loads that failed (left out) or did not finish in time (counted as the limit):", ""] + [f"- {x}" for x in R["site_problems"]] + [""]
    if "memory" in keys:
        secs = sorted(set(R["sleep_seconds"].values()) - {None})
        L += ["## 3. Memory and sleeping tabs", "",
              f"Tabs opened one after the other, each looked at. Then the first tab stays in front. Checkpoints: "
              f"'looked_at' (all tabs looked at, memory steady), 'sleep_time' (the time after which unused tabs may "
              f"sleep, plus Firefox's 1-minute check), 'plus3min' (3 minutes later). **For this test the sleep time "
              f"is set to {secs} seconds instead of the normal 10 minutes** (setting browser.tabs.sleep.*). "
              "Official Firefox has no time-based sleeping (only when memory runs low), so it is expected to show 0.", ""]
        for sc in keys["memory"]:
            for cp in ("looked_at", "sleep_time", "plus3min"):
                t = table(s, f"memory | {sc} | {cp}", ["private_mb", "ram_mb", "asleep"])
                if t:
                    L += [f"**{sc.replace('-', ' ')} tabs, {cp}**", ""] + t + [""]
    if "react" in keys:
        L += ["## 4. Reacting", "", "Single actions, the i-th action of A paired with the i-th of B in the same round: opening a new tab until it is shown, switching to a background tab "
              "(Firefox's own 'tab switched' signal), returning to a tab that was put to sleep (until loaded), typing "
              "in the address bar (each key until the suggestions are updated and painted), back to the previous "
              "page.", ""] + table(s, "react", ["newtab_ms", "switch_ms", "sleeping_tab_ms", "key_ms", "back_ms"]) + [""]
        if R["react_problems"]:
            L += [f"- {x}" for x in R["react_problems"]] + [""]
    if "idle" in keys:
        L += ["## 5. Idle", "", "5 local tabs, nobody uses the browser for 10 minutes: processor time of all Firefox "
              "processes, disk writes, requests to the internet made by the browser itself (the pages are local), "
              "telemetry sends (sent to a local catcher instead of Mozilla).", ""] + \
             table(s, "idle", ["cpu_s", "write_mb", "write_ops", "requests_out", "telemetry_to_local_sink"]) + [""]
    elif m["quick"]:
        L += ["## 5. Idle", "", "Not run in quick mode (it takes 10 minutes per browser).", ""]
    if R["works"]:
        L += ["## 6. Works at all", "", "| check | A | B |", "|---|---|---|"]
        for k, v in R["works"].items():
            f = lambda xs: "-" if not xs else ("works" if all(xs) else f"FAILED {xs.count(False)} of {len(xs)}")  # noqa: E731
            L.append(f"| {k.replace('_', ' ')} | {f(v.get('a'))} | {f(v.get('b'))} |")
        L += ["", f"Browser console errors (browser's own code) seen only in B: {len(R['new_console_errors_in_b'])}"]
        L += [f"- `{x}`" for x in R["new_console_errors_in_b"][:30]]
        L += [f"Seen only in A: {len(R['console_errors_only_in_a'])}", ""]
    # last table
    L += ["## How many times faster / less memory", "",
          "Shown as A divided by B: 1.00x = same, 2.00x = B needs half the time / memory / requests, 0.80x = B needs 25% more. "
          "The range is the 95% range. 'no clear difference' = the range includes 1.00x. Counts that can be zero are shown as a difference B - A.", "",
          "| case | measure | B against A | verdict |", "|---|---|---|---|"]
    heads = [("start | used", ["ready_ms", "paint_ms", "page_ms", "cpu_s", "private_mb"]),
             ("start | new", ["ready_ms", "cpu_s"]),
             ("sites | first | all", ["load", "lcp", "fcp", "cpu_s", "requests", "bytes_mb", "mem_mb"]),
             ("sites | first | heavy", ["load", "cpu_s", "requests", "mem_mb"]),
             ("sites | first | light", ["load", "cpu_s", "requests", "mem_mb"]),
             ("sites | repeat | all", ["load", "cpu_s"])]
    for sc in keys.get("memory", []):
        heads.append((f"memory | {sc} | looked_at", ["private_mb"]))
        last = "plus3min" if f"memory | {sc} | plus3min | private_mb" in s else "sleep_time"
        heads.append((f"memory | {sc} | {last}", ["private_mb", "asleep"]))
    heads += [("react", ["newtab_ms", "switch_ms", "sleeping_tab_ms", "key_ms", "back_ms"]),
              ("idle", ["cpu_s", "write_mb", "requests_out", "telemetry_to_local_sink"])]
    for pre, ms in heads:
        for mm in ms:
            x = s.get(pre + " | " + mm)
            if not x or not x.get("n"):
                continue
            shown = times(x, mm) if "ratio" in x else fmt_change(x) + " (difference)"
            L.append(f"| {pre.replace(' | ', ', ')} | {LABELS.get(mm, mm)} | {shown} | {verdict(x, mm)} |")
    L += ["", "## What this does not measure", "",
          "- Signed-in use, extensions, a profile used for months, slow or mobile networks, battery.",
          "- Public sites change from minute to minute (ads, news); pairs taken minutes apart reduce, not remove, this.",
          "- Other agents use the same PC; runs take turns through the slot tool and pairs alternate the order.",
          "- Headless runs have no real screen: 'window painted' and key times are without the screen compositor.",
          "- Video: only a short muted clip made in the page is played; no streaming site.",
          ""]
    return "\n".join(L)
