# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Every AI tool has a plain name for people, in a built browser folder (no browser start).

  python -B check_tool_names.py FIREFOX_DIR

The tools: those the browser registers (TOOL_MODULES of AIControl.sys.mjs, each module's
`name: "..."`, packed in omni.ja) and those the helper offers (helper/src/tools.json of this
project). Each must have its own variant in both Fluent selects, packed in browser/omni.ja:
  - ai-control-tool-now in aiControlUI.ftl (the AI menu: "Codex: Clicking")
  - aicontrol-setup-tool-done in aiControlSetup.ftl (the history: "Clicked")
A new tool without a plain name fails here, so people never see a raw tool name by accident.
Exit 0 = all pass.
"""
import json, os, pathlib, re, sys

ROOT = pathlib.Path(os.environ.get("FFP_PROJECT", pathlib.Path(__file__).resolve().parents[4]))
sys.path.insert(0, str(ROOT / "upstream/source/python/mozbuild"))
from mozpack.mozjar import JarReader  # noqa: E402

ff = pathlib.Path(sys.argv[1])
gre = JarReader(data=(ff / "omni.ja").read_bytes())
br = JarReader(data=(ff / "browser/omni.ja").read_bytes())
res = []


def check(name, ok, info=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}{': ' + str(info)[:400] if info and not ok else ''}")


def text(jar, name):
    return jar[name].read().decode("utf-8") if name in jar.entries else ""


main = text(gre, "moz-src/browser/components/aicontrol/AIControl.sys.mjs")
block = re.search(r"const TOOL_MODULES = \[(.*?)\];", main, re.S)
check("the browser's list of tool modules is found", block)
browser_tools = []
for url in re.findall(r'"moz-src:///([^"]+)"', block.group(1) if block else ""):
    source = text(gre, "moz-src/" + url)
    check(f"tool module packed: {url}", source)
    browser_tools += re.findall(r'(?m)^\s*name: "([a-z_]+)",\s*$', source)
helper_tools = [t["name"] for t in json.loads((ROOT / "helper/src/tools.json").read_text(encoding="utf-8"))]
check("tools found in the browser and the helper", len(browser_tools) >= 10 and len(helper_tools) >= 10,
      f"{browser_tools} / {helper_tools}")
tools = sorted(set(browser_tools) | set(helper_tools))
print(f"{len(tools)} tools: {', '.join(tools)}")


def variants(ftl, message):
    m = re.search(rf"(?ms)^{re.escape(message)} =.*?\n(?=\S)", ftl + "\n_")
    check(f"{message} is packed", m)
    body = m.group(0) if m else ""
    return set(re.findall(r"(?m)^\s+\*?\[([a-z_]+)\]", body)) - {"other"}


for file, message in [("aiControlUI.ftl", "ai-control-tool-now"), ("aiControlSetup.ftl", "aicontrol-setup-tool-done")]:
    known = variants(text(br, f"localization/en-US/preview/{file}"), message)
    missing = [t for t in tools if t not in known]
    check(f"{message}: a plain name for every tool", not missing, f"missing: {missing}")

print(f"{sum(res)} of {len(res)} pass")
sys.exit(0 if all(res) else 1)
