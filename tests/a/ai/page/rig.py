# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Put the test rig into the ai-base copy (on) or take it out again (off).

  python -I rig.py on|off   (copy: FFP_PAGE_FIREFOX)

The rig is an autoconfig file that runs rig/runner.js only when the
AICONTROL_RIG_MODE environment variable is set. Not part of the product:
make.py --check fails while it is in.
"""
import pathlib, sys

import os
COPY = pathlib.Path(os.environ["FFP_PAGE_FIREFOX"])
RIG = pathlib.Path(__file__).resolve().parent
FILES = [COPY / "defaults/pref/autoconfig.js", COPY / "aicontrol-rig.cfg"]

if sys.argv[1:] == ["on"]:
    FILES[0].write_text(
        'pref("general.config.filename", "aicontrol-rig.cfg");\n'
        'pref("general.config.obscure_value", 0);\n'
        'pref("general.config.sandbox_enabled", false);\n')
    FILES[1].write_text(
        "// ai-base rig loader (first line must be a comment)\n"
        "if (Services.env.get('AICONTROL_RIG_MODE')) {\n" +
        # ai-page experiment only: permission isolation off at start.
        "if (Services.env.get('AICONTROL_RIG_ISOLATE_OFF') == '1') {\n"
        "  Services.prefs.unlockPref('permissions.isolateBy.userContext');\n"
        "  Services.prefs.getDefaultBranch('').setBoolPref('permissions.isolateBy.userContext', false);\n"
        "  dump('AICONTROL_RIG isolation off at start\\n');\n"
        "}\n" +
        # checks of Swiftlet's own pages, used by rig_person_view (change pagetidy)
        (RIG.parents[2] / "lib/pagecheck.js").read_text(encoding="utf-8") + "\n" +
        (RIG / "runner.js").read_text(encoding="utf-8") + "\n}\n", encoding="utf-8")
    print("rig on")
elif sys.argv[1:] == ["off"]:
    for f in FILES:
        f.unlink(missing_ok=True)
    print("rig off")
else:
    sys.exit(__doc__)
