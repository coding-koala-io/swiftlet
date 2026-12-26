# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Put the test loader (runner.js, autoconfig) into a TEST COPY of the browser, or take it out.

  python -I rig.py on|off COPY [RUNNER]     (RUNNER default: runner.js beside this file)

Never on the product copy: tests/runner.py makes the test copies in work/tests and the
build checks that the product has no rig files.
"""
import os, pathlib, sys

if len(sys.argv) < 3 or sys.argv[1] not in ("on", "off"):
    sys.exit(__doc__)
COPY = pathlib.Path(sys.argv[2])
RUNNER = pathlib.Path(sys.argv[3]) if len(sys.argv) > 3 else pathlib.Path(__file__).resolve().parent / "runner.js"
if os.environ.get("FFP_FIREFOX") and COPY.resolve() == pathlib.Path(os.environ["FFP_FIREFOX"]).resolve():
    sys.exit("not on the product copy")
FILES = [COPY / "defaults/pref/autoconfig.js", COPY / "aicontrol-rig.cfg"]
if sys.argv[1] == "on":
    FILES[0].parent.mkdir(parents=True, exist_ok=True)
    FILES[0].write_text(
        'pref("general.config.filename", "aicontrol-rig.cfg");\n'
        'pref("general.config.obscure_value", 0);\n'
        'pref("general.config.sandbox_enabled", false);\n')
    FILES[1].write_text(
        "// ai-base rig loader (first line must be a comment)\n"
        "if (Services.env.get('AICONTROL_RIG_MODE')) {\n" +
        RUNNER.read_text(encoding="utf-8") + "\n}\n", encoding="utf-8")
    print("rig on", COPY)
else:
    for f in FILES:
        f.unlink(missing_ok=True)
    print("rig off", COPY)
