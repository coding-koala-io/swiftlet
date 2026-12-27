#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
#
# Remove Swiftlet installed by install.sh (this script lies in its program folder).
#
#   uninstall.sh [--remove-profile]
#
# Removes the program folder, the start command, the menu entry and the icons that
# install.json names. The profile (bookmarks, history, passwords) is kept unless
# --remove-profile is given. Swiftlet must be closed. Nothing else is touched.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
RMPROFILE=0
while [ $# -gt 0 ]; do
  case "$1" in
    --remove-profile) RMPROFILE=1; shift ;;
    -h|--help) sed -n 6,12p "$0"; exit 0 ;;
    *) echo "STOPPED: unknown option $1 (see --help)"; exit 2 ;;
  esac
done
stop() { echo "STOPPED: $*"; exit 1; }
J="$HERE/install.json"
[ -f "$J" ] || stop "$HERE was not made by install.sh; nothing removed"
get() { sed -n "s/.*\"$1\": \"\([^\"]*\)\".*/\1/p" "$J"; }
PROGRAM=$(get program); PROFILE=$(get profile); LAUNCHER=$(get launcher); DESKTOP=$(get desktop); ICONS=$(get icons)
[ "$PROGRAM" = "$HERE" ] || stop "install.json names $PROGRAM, not this folder $HERE; nothing removed"
for p in /proc/[0-9]*; do
  exe=$(readlink "$p/exe" 2>/dev/null) || continue
  case "$exe" in "$HERE/"*) stop "Swiftlet is running ($exe); close it first" ;; esac
done
# only our own files: the start command and menu entry must still be the ones we wrote
grep -q "$HERE/firefox/firefox" "$LAUNCHER" 2>/dev/null && rm -f "$LAUNCHER"
grep -q "$LAUNCHER" "$DESKTOP" 2>/dev/null && rm -f "$DESKTOP"
# the start commands and menu entries of profiles copied from Firefox (move-from-firefox.sh)
for f in "$LAUNCHER"-*; do
  grep -q "$HERE/firefox/firefox" "$f" 2>/dev/null || continue
  d="$(dirname "$DESKTOP")/$(basename "$f").desktop"
  grep -qF "\"$f\"" "$d" 2>/dev/null && rm -f "$d"
  rm -f "$f"
done
for s in 16 32 48 64 128; do
  f="$ICONS/${s}x$s/apps/swiftlet.png"
  [ -f "$f" ] && cmp -s "$f" "$HERE/firefox/browser/chrome/icons/default/brand-window$s.png" && rm -f "$f"
done
if [ "$RMPROFILE" = 1 ] && [ -n "$PROFILE" ] && [ -d "$PROFILE" ]; then
  rm -rf "$PROFILE"; echo "removed the profile $PROFILE"
else
  echo "kept the profile $PROFILE (remove it with --remove-profile)"
fi
[ -d "$PROFILE from Firefox" ] && echo "kept $PROFILE from Firefox (the profiles you copied from Firefox, with their passwords; delete that folder if you do not need them)"
command -v update-desktop-database >/dev/null && update-desktop-database -q "$(dirname "$DESKTOP")" 2>/dev/null || true
chmod -R u+w "$HERE"
rm -rf "$HERE"
echo "OK: Swiftlet removed from $HERE"
