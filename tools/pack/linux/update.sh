#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
#
# Rebuild the installed Swiftlet from a (newer) official Mozilla Firefox for Linux.
#
#   update.sh [--official DIR] [--python PROGRAM]
#
#   --official DIR  Mozilla's Linux Firefox, unpacked (the folder with firefox, libxul.so,
#                   omni.ja); for example from firefox-<version>.tar.xz (default: the folder
#                   install.sh was given)
#   --python P      the Python 3.12 or newer to run the build with (default: the one install.sh used)
#
# First refreshes the ad list from the public lists (at most once in 20 hours; the old list
# stays if a download fails). Then runs package/make.py of this install: it applies our changes to the new official files,
# checks every file (Mozilla's stay byte for byte, modes and links kept), starts the new copy
# once headless, and only then switches firefox.new into firefox. If anything does not fit,
# the old copy stays as it was. Swiftlet must be closed. After a switch with new archives the
# profile's startupCache (compiled scripts of the old archives) is removed, only that folder.
set -eu
umask 022
HERE=$(cd "$(dirname "$0")" && pwd)
OFFICIAL=""; PY=""
while [ $# -gt 0 ]; do
  case "$1" in
    --official) OFFICIAL=$2; shift 2 ;;
    --python) PY=$2; shift 2 ;;
    -h|--help) sed -n 5,22p "$0"; exit 0 ;;
    *) echo "STOPPED: unknown option $1 (see --help)"; exit 2 ;;
  esac
done
stop() { echo "STOPPED: $*"; exit 1; }
[ -f "$HERE/install.json" ] || stop "$HERE was not made by install.sh"
get() { sed -n "s/.*\"$1\": \"\([^\"]*\)\".*/\1/p" "$HERE/install.json"; }
[ -n "$OFFICIAL" ] || OFFICIAL=$(get official)
[ -n "$PY" ] || PY=$(get python)
[ -n "$PY" ] || PY=/usr/bin/python3
[ -n "$OFFICIAL" ] || stop "give --official DIR (Mozilla's Firefox for Linux, unpacked)"
[ -f "$HERE/package/make.py" ] || stop "$HERE/package is missing (installed without --package); install again with the package"
PROFILE=$(sed -n 's/.*"profile": "\([^"]*\)".*/\1/p' "$HERE/install.json")
before=$(sha256sum "$HERE/firefox/omni.ja" "$HERE/firefox/browser/omni.ja" | cut -d' ' -f1 | tr '\n' ' ')
# open the program folder for the time of the build, close it again in every case
chmod -R u+w "$HERE/firefox"
close() { [ -d "$HERE/firefox" ] && chmod -R a-w "$HERE/firefox"; }
trap close EXIT
"$PY" -I -B "$HERE/package/adlist.py" || true   # 0 new list, 10 no change, 11 kept the old one (the line says why)
"$PY" -I -B "$HERE/package/make.py" --official "$OFFICIAL" --base "$HERE"
rm -rf "$HERE/work"
after=$(sha256sum "$HERE/firefox/omni.ja" "$HERE/firefox/browser/omni.ja" | cut -d' ' -f1 | tr '\n' ' ')
(cd "$HERE/firefox" && find . -type f -print0 | sort -z | xargs -0 sha256sum) > "$HERE/files.sha256"
if [ "$before" != "$after" ] && [ -n "$PROFILE" ]; then
  rm -rf "$PROFILE/startupCache" "$PROFILE from Firefox"/*/startupCache
  echo "removed $PROFILE/startupCache (compiled scripts of the old archives)"
fi
echo "OK: Swiftlet in $HERE/firefox rebuilt from $OFFICIAL"
