# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Keeps one slot of the slot program (config.json "slots") while compare.py runs are made by hand
(debugging, the proof runs). Run as: slot.py --min-free 8 -- python -I hold.py FLAGFILE.
Writes FLAGFILE.held while it holds the slot; ends when FLAGFILE.stop exists or after 4 h."""
import sys, time
from pathlib import Path
f = Path(sys.argv[1])
Path(str(f) + ".held").write_text(str(time.time()))
t0 = time.time()
while not Path(str(f) + ".stop").exists() and time.time() - t0 < 4 * 3600:
    time.sleep(2)
Path(str(f) + ".held").unlink(missing_ok=True)
