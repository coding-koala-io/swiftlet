#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
#
# Copy Firefox profiles (passwords, bookmarks, history, sign-ins, add-ons) into Swiftlet.
#
#   move-from-firefox.sh [--choose "1 3" | --choose all]
#
# Lists your Firefox profiles and asks which ones. Each copy becomes a Swiftlet profile of its
# own with its own menu entry and start command; Firefox keeps everything (package/move.py).
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
[ -f "$HERE/install.json" ] || { echo "STOPPED: start this from the installed Swiftlet (install.sh first)"; exit 1; }
get() { sed -n "s/.*\"$1\": \"\([^\"]*\)\".*/\1/p" "$HERE/install.json"; }
exec "$(get python)" -I -B "$HERE/package/move.py" menu --store "$(get profile) from Firefox" \
  --patches "$HERE/package/patches" --version "$(sed -n 's/^Version=//p' "$HERE/firefox/application.ini" | head -1)" \
  --launcher "$(get launcher)" --desktop "$(get desktop)" "$@"
