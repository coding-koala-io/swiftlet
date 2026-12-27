#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
#
# Install Swiftlet for this Linux user, without root. Swiftlet is BUILT here from Mozilla's
# official Firefox for Linux (nothing of Mozilla's is in this download).
#
#   install.sh --official DIR [--python PROGRAM] [--home DIR] [--prefix DIR] [--profile DIR]
#              [--adlist-from http://127.0.0.1:PORT]
#
#   --official DIR  Mozilla's Firefox for Linux x86_64, unpacked from firefox-<version>.tar.xz
#                   (the folder with firefox, libxul.so, omni.ja), of the version this release
#                   is made for (package/package.json "firefox"); another version stops here
#   --python P      Python 3.12 or newer (default: python3 on PATH)
#   --home DIR      a stand-in home folder for tests: every default place below is under DIR
#   --prefix DIR    program folder (default ~/.local/opt/swiftlet)
#   --profile DIR   profile folder (default ~/.local/share/swiftlet/profile)
#   --adlist-from U tests only: the ad lists from a local stand-in server (U/<name>) instead
#                   of their public addresses
#
# What it does: checks the Firefox version and Python, makes the ad list from the public lists
# (package/adlist.py, needs the internet once), builds Swiftlet from the official folder
# (package/make.py: our changes applied, every Mozilla file byte for byte, modes and links
# kept, one headless start check), then puts it in place.
# What goes where (defaults):
#   ~/.local/opt/swiftlet/firefox/          the program (read-only for this user too)
#   ~/.local/opt/swiftlet/package/          the build package (for update.sh)
#   ~/.local/opt/swiftlet/{update,uninstall}.sh, install.json (marker: made by this script)
#   ~/.local/share/swiftlet/profile/        Swiftlet's own profile (mode 700)
#   ~/.local/bin/swiftlet                   the start command
#   ~/.local/share/applications/swiftlet.desktop
#   ~/.local/share/icons/hicolor/<size>/apps/swiftlet.png (16 32 48 64 128)
# Nothing outside these places is touched; Mozilla Firefox and its profiles are left alone.
# An existing program folder is replaced only if this script made it (install.json) and
# Swiftlet is not running; if the new build fails, the old one stays as it was.
set -eu
umask 022
HERE=$(cd "$(dirname "$0")" && pwd)
OFFICIAL=""; PY=""; H="$HOME"; PREFIX=""; PROFILE=""; ADFROM=""
while [ $# -gt 0 ]; do
  case "$1" in
    --official) OFFICIAL=$2; shift 2 ;;
    --python) PY=$2; shift 2 ;;
    --home) H=$2; shift 2 ;;
    --prefix) PREFIX=$2; shift 2 ;;
    --profile) PROFILE=$2; shift 2 ;;
    --adlist-from) ADFROM=$2; shift 2 ;;
    -h|--help) sed -n 5,36p "$0"; exit 0 ;;
    *) echo "STOPPED: unknown option $1 (see --help)"; exit 2 ;;
  esac
done
stop() { echo "STOPPED: $*"; exit 1; }
abs() { case "$1" in /*) printf '%s' "$1" ;; *) printf '%s/%s' "$(pwd)" "$1" ;; esac; }
[ -f "$HERE/package/make.py" ] && [ -f "$HERE/package/adlist.py" ] && [ -f "$HERE/package/package.json" ] \
  || stop "$HERE/package is incomplete; unpack the whole release again."

# 1. the Firefox version first: this release is made for exactly one version
NEED=$(sed -n 's/.*"firefox": *"\([^"]*\)".*/\1/p' "$HERE/package/package.json" | head -1)
[ -n "$OFFICIAL" ] || stop "give --official DIR: Mozilla's Firefox $NEED for Linux, unpacked from firefox-$NEED.tar.xz (mozilla.org)."
OFFICIAL=$(abs "$OFFICIAL")
HAVE=""
[ -f "$OFFICIAL/application.ini" ] && HAVE=$(sed -n 's/^Version=//p' "$OFFICIAL/application.ini" | head -1)
{ [ -n "$HAVE" ] && [ -x "$OFFICIAL/firefox" ] && [ -f "$OFFICIAL/libxul.so" ]; } \
  || stop "no official Firefox for Linux in $OFFICIAL: unpack Mozilla's firefox-$NEED.tar.xz and name its firefox folder with --official."
if [ "$HAVE" != "$NEED" ]; then
  if [ "$(printf '%s\n%s\n' "$HAVE" "$NEED" | sort -V | head -1)" = "$HAVE" ]; then
    stop "this Swiftlet release needs Firefox $NEED and the folder holds Firefox $HAVE: unpack Mozilla's firefox-$NEED.tar.xz and name that folder."
  fi
  stop "this Swiftlet release is made for Firefox $NEED and the folder holds Firefox $HAVE: a newer Swiftlet release made for Firefox $HAVE is needed."
fi
echo "Firefox $HAVE found in $OFFICIAL (the version this release is made for)."

# 2. Python 3.12 or newer
[ -n "$PY" ] || PY=$(command -v python3 || true)
{ [ -n "$PY" ] && "$PY" -I -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; } \
  || stop "Swiftlet needs Python 3.12 or newer to build itself and none was found: install python3 (3.12 or newer) with your system's package manager, then run this again, or name it with --python."
PY=$(abs "$PY")
echo "Python: $PY"
if [ -n "$ADFROM" ]; then
  case "$ADFROM" in http://127.0.0.1:*|http://localhost:*) ;; *) stop "--adlist-from is for a local test server only (http://127.0.0.1:PORT)" ;; esac
fi

H=$(abs "$H")
PREFIX=$(abs "${PREFIX:-$H/.local/opt/swiftlet}")
PROFILE=$(abs "${PROFILE:-$H/.local/share/swiftlet/profile}")
BIN="$H/.local/bin"; APPS="$H/.local/share/applications"; ICONS="$H/.local/share/icons/hicolor"
for p in "$PREFIX" "$PROFILE" "$BIN"; do
  # the paths are written into a shell script and a .desktop file: plain characters only
  printf '%s' "$p" | grep -Eq '^[A-Za-z0-9_./ +@:,-]+$' || stop "the path $p has a character that cannot be written into the start command; choose another place"
done
case "$PREFIX/" in "$OFFICIAL/"*) stop "the program folder must not be inside the Firefox folder" ;; esac
case "$OFFICIAL/" in "$PREFIX/"*) stop "the Firefox folder must not be inside the program folder" ;; esac

running() {  # processes started from the program folder
  local d="$1/" p exe
  for p in /proc/[0-9]*; do
    exe=$(readlink "$p/exe" 2>/dev/null) || continue
    case "$exe" in "$d"*) echo "${p#/proc/} $exe" ;; esac
  done
}
if [ -e "$PREFIX" ]; then
  [ -f "$PREFIX/install.json" ] || stop "$PREFIX exists and was not made by this script; it is left as it is"
  [ -z "$(running "$PREFIX")" ] || stop "Swiftlet is running from $PREFIX; close all its windows (and AI apps using its helper), then try again"
fi
mkdir -p "$(dirname "$PREFIX")" "$BIN" "$APPS"

# 3. build: a new folder first, then the switch, so a failed build leaves the old one
NEW="$PREFIX.new"
[ -e "$NEW" ] && { chmod -R u+w "$NEW"; rm -rf "$NEW"; }
mkdir -p "$NEW"
failed() { echo "STOPPED: $*"; chmod -R u+w "$NEW" 2>/dev/null; rm -rf "$NEW"
           [ -e "$PREFIX" ] && echo "The Swiftlet that was installed before stays as it was."; exit 1; }
cp -a "$HERE/package" "$NEW/package"
find "$NEW/package" -name __pycache__ -type d -prune -exec rm -rf {} +
for f in update.sh uninstall.sh move-from-firefox.sh README.md LICENSE THIRD-PARTY.md; do
  [ -f "$HERE/$f" ] && cp "$HERE/$f" "$NEW/$f"
done
chmod 755 "$NEW"/*.sh
echo
echo "Making the ad list from the public lists..."
if [ -n "$ADFROM" ]; then
  "$PY" -I -B "$NEW/package/adlist.py" --force --from-url "$ADFROM" || failed "the ad lists could not be made (the line above says why): check the internet connection and run this again."
else
  "$PY" -I -B "$NEW/package/adlist.py" --force || failed "the ad lists could not be made (the line above says why): check the internet connection and run this again."
fi
echo
echo "Building Swiftlet from Firefox $HAVE..."
"$PY" -I -B "$NEW/package/make.py" --official "$OFFICIAL" --base "$NEW" || failed "the build did not finish (the STOPPED line above says why)."
rm -rf "$NEW/work" "$NEW/firefox.old"
(cd "$NEW/firefox" && find . -type f -print0 | sort -z | xargs -0 sha256sum) > "$NEW/files.sha256"
cat > "$NEW/install.json" <<EOF2
{"madeBy": "Swiftlet install.sh", "user": "$(id -un)", "uid": $(id -u), "program": "$PREFIX",
 "profile": "$PROFILE", "launcher": "$BIN/swiftlet", "desktop": "$APPS/swiftlet.desktop",
 "icons": "$ICONS", "official": "$OFFICIAL", "python": "$PY", "installed": "$(date -u +%Y-%m-%dT%H:%M:%SZ)"}
EOF2
# read-only for this user too, as on Windows (update.sh opens it for the time it runs)
chmod -R a-w "$NEW/firefox"
if [ -e "$PREFIX" ]; then
  chmod -R u+w "$PREFIX"
  mv "$PREFIX" "$PREFIX.old"
fi
mv "$NEW" "$PREFIX"
[ -e "$PREFIX.old" ] && rm -rf "$PREFIX.old"

# 4. profile: Swiftlet's own, never Mozilla Firefox's
mkdir -p "$PROFILE"
chmod 700 "$PROFILE"
# compiled scripts of the browser that was here before (also in profiles copied from Firefox)
rm -rf "$PROFILE/startupCache" "$PROFILE from Firefox"/*/startupCache

# 5. start command, menu entry, icons
sed -e "s#@PROGRAM@#$PREFIX#g" -e "s#@PROFILE@#$PROFILE#g" "$HERE/swiftlet" > "$BIN/swiftlet.new"
chmod 755 "$BIN/swiftlet.new"; mv "$BIN/swiftlet.new" "$BIN/swiftlet"
sed -e "s#@LAUNCHER@#$BIN/swiftlet#g" "$HERE/swiftlet.desktop" > "$APPS/swiftlet.desktop.new"
chmod 644 "$APPS/swiftlet.desktop.new"; mv "$APPS/swiftlet.desktop.new" "$APPS/swiftlet.desktop"
for s in 16 32 48 64 128; do
  src="$PREFIX/firefox/browser/chrome/icons/default/brand-window$s.png"
  [ -f "$src" ] || stop "the build has no icon $src"
  mkdir -p "$ICONS/${s}x$s/apps"
  cp "$src" "$ICONS/${s}x$s/apps/swiftlet.png"; chmod 644 "$ICONS/${s}x$s/apps/swiftlet.png"
done
# tell the desktop about the new entry and icons (only if the tools are there; no root)
command -v update-desktop-database >/dev/null && update-desktop-database -q "$APPS" 2>/dev/null || true
command -v gtk-update-icon-cache >/dev/null && [ -f "$ICONS/index.theme" ] && gtk-update-icon-cache -q "$ICONS" 2>/dev/null || true

echo "OK: Swiftlet installed in $PREFIX, profile $PROFILE"
echo "Start it from the menu (Swiftlet) or with: $BIN/swiftlet"
echo "Copy your Firefox profiles into it with: $PREFIX/move-from-firefox.sh"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "Note: $BIN is not on PATH; start it with the full path or add $BIN to PATH." ;; esac
