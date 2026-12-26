# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Set the limits of tests (b) from measured rounds, with a small written-down margin, and show
which other browser (official, a build without a change) breaks each limit.

  python -B tests/b/set_limits.py --ours R1.json R2.json R3.json [--other NAME R.json ...] [--write]
  (one round may be several files joined with "+", e.g. b.budgets-round1.json+b.aiview-round1.json)

Rule (written into limits.json "rule"):
  max-metrics: limit = worst of our rounds + margin, margin = the larger of the measured spread
    (max - min) and a floor: counts +1 (process counts: no floor, they are set by the process
    model and did not vary in any round of any build; network request counts +15 %: Firefox
    retries blocked connections, idle.requests45to165 went 66 -> 75 in a check run after ten
    runs of exactly 66), characters and bytes +1 %, memory (MiB) +5 %, processor
    time (s) +10 %; counts rounded up.
  min-metrics (tabsN.asleep): limit = lowest of our rounds - spread.
  fixed rules (hosts.partner 0, aiview.facts_missing 0) stay as they are.
Without --write it only prints. Changing limits needs the user's yes (UPDATE.md); this program
is how the first limits were set on 25 Dec 2026.
"""
import json, math, pathlib, sys, time

HERE = pathlib.Path(__file__).resolve().parent
MIN = {"tabs10.asleep", "tabs30.asleep"}
FIXED = {"hosts.partner", "aiview.facts_missing"}


def kind(m):
    if m.endswith(".processes") or m.endswith(".processes45"):
        return "count", 0
    if m.split(".")[1].startswith("requests"):
        return "count", 0.15
    if m.endswith("_mib"):
        return "memory", 0.05
    if m.endswith("_s"):
        return "time", 0.10
    if m.endswith(("chars", "bytes")):
        return "size", 0.01
    return "count", None


def metrics(arg):
    out = {}
    for f in arg.split("+"):
        out.update(json.loads(pathlib.Path(f).read_text(encoding="utf-8")).get("metrics", {}))
    return out


args = sys.argv[1:]
ours, others, cur = [], {}, None
for a in args:
    if a == "--ours":
        cur = ours
    elif a == "--other":
        cur = "name"
    elif a == "--write":
        continue
    elif cur == "name":
        others[a] = []
        cur = others[a]
    else:
        cur.append(metrics(a))
lim_file = HERE / "limits.json"
data = json.loads(lim_file.read_text(encoding="utf-8"))
names = sorted({m for r in ours for m in r})
report = {}
for m in names:
    vals = [r[m] for r in ours if m in r]
    if len(vals) != len(ours):
        print(f"{m}: missing in a round {vals}")
        continue
    lo, hi = min(vals), max(vals)
    spread = hi - lo
    k, floor = kind(m)
    entry = data["limits"].setdefault(m, {"reference": ""})
    if m in FIXED:
        limit = {"max": entry.get("max", 0)}
    elif m in MIN:
        limit = {"min": math.floor(lo - spread)}
    else:
        margin = max(spread, 1 if floor is None else hi * floor)
        if k == "count" and floor == 0:
            margin = spread
        elif k == "count" and floor:
            margin = max(spread, 1, hi * floor)
        v = hi + margin
        limit = {"max": math.ceil(v) if k in ("count", "size") else round(v, 2 if k == "time" else 1)}
    breaks = {}
    for name, rounds in others.items():
        ov = [r.get(m) for r in rounds]
        bad = [v for v in ov if v is None or ("max" in limit and v > limit["max"]) or ("min" in limit and v < limit["min"])]
        breaks[name] = {"values": ov, "breaks": bool(bad) and len(bad) == len(ov)}
    report[m] = {"ours": vals, "limit": limit, "others": breaks}
    told = [n for n, b in breaks.items() if b["breaks"]]
    print(f"{m:26} ours {vals} -> {limit}  broken by: {told or 'none'}  "
          + "; ".join(f"{n} {b['values']}" for n, b in breaks.items()))
    if "--write" in args and m not in FIXED:
        entry.pop("max", None)
        entry.pop("min", None)
        entry.update(limit)
        entry["set"] = f"{time.strftime('%Y-%m-%d')} from {len(vals)} rounds of ours {vals}"
        entry["brokenBy"] = {n: b["values"] for n, b in breaks.items() if b["breaks"]}
        entry["notBrokenBy"] = {n: b["values"] for n, b in breaks.items() if not b["breaks"]}
if "--write" in args:
    data["rule"] = __doc__.split("Rule (written into limits.json \"rule\"):")[1].split("Without --write")[0].strip()
    lim_file.write_text(json.dumps(data, indent=1), encoding="utf-8")
    print(f"written {lim_file}")
