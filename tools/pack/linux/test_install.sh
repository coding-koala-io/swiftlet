#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
#
# Test install.sh, update.sh and uninstall.sh of an unpacked release, with a stand-in home
# (nothing outside the test folder is touched). It really builds Swiftlet (package/make.py,
# with its own headless start check), so run it inside one turn of the slot program.
#
#   test_install.sh KIT OFFICIAL ADLIST_URL [TESTDIR]
#     KIT         the unpacked release folder (install.sh, package/, ...)
#     OFFICIAL    Mozilla's Firefox for Linux of the release's version, unpacked; not changed
#     ADLIST_URL  a local stand-in server for the ad lists (http://127.0.0.1:PORT)
#     TESTDIR     default: a new folder under /tmp
# Exit 0 = every check passed.
set -u
KIT=$(cd "$1" && pwd); OFFICIAL=$(cd "$2" && pwd); AD=$3
T=${4:-$(mktemp -d /tmp/swiftlet-install-test.XXXXXX)}
mkdir -p "$T"; T=$(cd "$T" && pwd)
pass=0; fail=0
# each check runs in a subshell, so an "exit 1" inside it ends only that check
ok() { if (eval "$2"); then pass=$((pass+1)); echo "PASS $1"; else fail=$((fail+1)); echo "FAIL $1"; fi; }
OFFLIST=$(cd "$OFFICIAL" && find . \( -type f -o -type l \) -printf '%P %m %l\n' | sort | sha256sum)

touch "$T/.start"
H="$T/home dir"                                        # a space in every path
rm -rf "$H"; mkdir -p "$H"
P="$H/.local/opt/swiftlet"; PROF="$H/.local/share/swiftlet/profile"

# --- refusals that come before anything is made
mkdir -p "$T/ff-new" "$T/ff-old"
for d in ff-new ff-old; do printf '#!/bin/sh\n' > "$T/$d/firefox"; chmod 755 "$T/$d/firefox"; : > "$T/$d/libxul.so"; done
printf '[App]\nVersion=999.0\n' > "$T/ff-new/application.ini"
printf '[App]\nVersion=1.0\n' > "$T/ff-old/application.ini"
out=$(bash "$KIT/install.sh" --home "$H" --official "$T/ff-new" 2>&1); rc=$?
ok "a newer Firefox: one sentence, a newer Swiftlet release is needed" "[ $rc != 0 ] && [ \$(echo \"\$out\" | wc -l) = 1 ] && echo \"\$out\" | grep -q 'a newer Swiftlet release made for Firefox 999.0 is needed'"
out=$(bash "$KIT/install.sh" --home "$H" --official "$T/ff-old" 2>&1); rc=$?
ok "an older Firefox: one sentence naming the needed version" "[ $rc != 0 ] && [ \$(echo \"\$out\" | wc -l) = 1 ] && echo \"\$out\" | grep -q 'needs Firefox'"
out=$(bash "$KIT/install.sh" --home "$H" 2>&1); rc=$?
ok "no --official: one sentence" "[ $rc != 0 ] && [ \$(echo \"\$out\" | wc -l) = 1 ] && echo \"\$out\" | grep -q -- '--official'"
out=$(bash "$KIT/install.sh" --home "$H" --official "$OFFICIAL" --python "$T/no-python" 2>&1); rc=$?
ok "no Python 3.12: one sentence" "[ $rc != 0 ] && echo \"\$out\" | tail -1 | grep -q 'needs Python 3.12 or newer'"
ok "nothing made by the refusals" "[ ! -e '$P' ] && [ ! -e '$PROF' ]"

# --- the install of the README
out=$(bash "$KIT/install.sh" --home "$H" --official "$OFFICIAL" --adlist-from "$AD" 2>&1); rc=$?
echo "$out" | grep -E 'Ad list|^OK|STOPPED|FAIL' | sed 's/^/  install: /'
ok "install exits 0" "[ $rc = 0 ]"
ok "the ad list was made from the lists (no list in the release)" "echo \"\$out\" | grep -q 'Ad list: new list with'"
ok "the build's own checks passed (no FAIL line)" "! echo \"\$out\" | grep -q '^FAIL'"
ok "content equal to the build (files.sha256)" "(cd '$P/firefox' && sha256sum --quiet -c '$P/files.sha256')"
ok "every official file byte for byte, mode and link kept, but omni.ja x2 and the left-out files of make-report.json" \
  "python3 -I - '$OFFICIAL' '$P' <<'PY'
import hashlib, json, os, pathlib, stat, sys
off, p = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
left = set(json.loads((p / 'make-report.json').read_text())['leftOutFiles']) | {'omni.ja', 'browser/omni.ja'}
bad = []
for f in off.rglob('*'):
    r = f.relative_to(off).as_posix()
    if f.is_dir() and not f.is_symlink() or r in left:
        continue
    g = p / 'firefox' / r
    if f.is_symlink():
        ok = g.is_symlink() and os.readlink(f) == os.readlink(g)
    else:
        m = lambda x: stat.S_IMODE(x.stat().st_mode) & 0o555
        ok = g.is_file() and not g.is_symlink() and m(f) == m(g) and f.read_bytes() == g.read_bytes()
    if not ok:
        bad.append(r)
print('differ:', bad) if bad else None
sys.exit(1 if bad else 0)
PY"
ok "program read-only for the user too" "[ -z \"\$(find '$P/firefox' -perm -u+w ! -type l)\" ]"
ok "package kept for update.sh, with the made ad list" "[ -f '$P/package/make.py' ] && grep -q '^||' '$P/package/source/work/browser/components/protections/adfilter-list.txt'"
ok "update.sh, uninstall.sh, README.md, install.json in the program folder" "[ -x '$P/update.sh' ] && [ -x '$P/uninstall.sh' ] && [ -f '$P/README.md' ] && [ -f '$P/install.json' ]"
ok "own profile folder, mode 700" "[ \"\$(stat -c %a '$PROF')\" = 700 ]"
ok "start command written" "[ -x '$H/.local/bin/swiftlet' ] && grep -q '$P/firefox/firefox' '$H/.local/bin/swiftlet' && grep -q -- '--profile \"$PROF\"' '$H/.local/bin/swiftlet'"
ok "menu entry: Exec, Icon, window class" "grep -qx 'Exec=\"$H/.local/bin/swiftlet\" %u' '$H/.local/share/applications/swiftlet.desktop' && grep -qx 'Icon=swiftlet' '$H/.local/share/applications/swiftlet.desktop' && grep -qx 'StartupWMClass=swiftlet' '$H/.local/share/applications/swiftlet.desktop'"
ok "icons 16 32 48 64 128 under hicolor" "for s in 16 32 48 64 128; do cmp -s '$P/firefox/browser/chrome/icons/default/brand-window'\$s.png '$H/.local/share/icons/hicolor/'\$s'x'\$s'/apps/swiftlet.png' || exit 1; done"
ok "nothing written outside the stand-in home" "[ -z \"\$(find '$T' -newer '$T/.start' ! -path '$H*' ! -path '$T' ! -path '$T/ff-*' ! -path '$T/firefox*' ! -name '*.list')\" ]"
ok "the official folder is unchanged" "[ \"\$(cd '$OFFICIAL' && find . \( -type f -o -type l \) -printf '%P %m %l\n' | sort | sha256sum)\" = '$OFFLIST' ]"

# --- refusals after the install
out=$(bash "$KIT/install.sh" --home "$H" --official "$OFFICIAL" --prefix "$T/bad\$name" 2>&1); rc=$?
ok "a path with \$ is refused" "[ $rc != 0 ] && echo \"\$out\" | grep -q 'cannot be written'"
mkdir -p "$T/foreign"; echo keep > "$T/foreign/keep.txt"
out=$(bash "$KIT/install.sh" --home "$H" --official "$OFFICIAL" --prefix "$T/foreign" 2>&1); rc=$?
ok "a folder not made by install.sh is refused and left as it is" "[ $rc != 0 ] && [ \"\$(cat '$T/foreign/keep.txt')\" = keep ] && [ \$(ls -A '$T/foreign' | wc -l) = 1 ]"
cp /bin/sleep "$T/sleep-copy"; chmod u+w "$P"; cp "$T/sleep-copy" "$P/sleeper"; "$P/sleeper" 30 & SPID=$!
sleep 0.3
out=$(bash "$KIT/install.sh" --home "$H" --official "$OFFICIAL" 2>&1); rc=$?
ok "reinstall refused while Swiftlet runs" "[ $rc != 0 ] && echo \"\$out\" | grep -q 'is running'"
out=$(bash "$P/uninstall.sh" 2>&1); rc=$?
ok "uninstall refused while Swiftlet runs" "[ $rc != 0 ] && [ -d '$P/firefox' ]"
kill "$SPID" 2>/dev/null; wait "$SPID" 2>/dev/null; rm -f "$P/sleeper"

# --- a failed rebuild keeps the old install (ad lists unreachable)
before=$(cd "$P/firefox" && sha256sum omni.ja browser/omni.ja)
out=$(bash "$KIT/install.sh" --home "$H" --official "$OFFICIAL" --adlist-from "http://127.0.0.1:9" 2>&1); rc=$?
ok "reinstall without the ad lists stops and keeps the old install" "[ $rc != 0 ] && echo \"\$out\" | grep -q 'stays as it was' && [ \"\$(cd '$P/firefox' && sha256sum omni.ja browser/omni.ja)\" = \"\$before\" ] && [ ! -e '$P.new' ]"

# --- reinstall over our own install keeps the profile
echo "user data" > "$PROF/places.sqlite"
out=$(bash "$KIT/install.sh" --home "$H" --official "$OFFICIAL" --adlist-from "$AD" 2>&1); rc=$?
ok "reinstall over our own install works" "[ $rc = 0 ]"
ok "reinstall keeps the profile" "[ \"\$(cat '$PROF/places.sqlite')\" = 'user data' ]"
ok "no .new or .old folder left" "[ ! -e '$P.new' ] && [ ! -e '$P.old' ]"

# --- move-from-firefox.sh (package/move.py; what arrives in the browser: tests/a/move)
F="$T/firefox"; mkdir -p "$F/Profiles/aa1.work" "$F/Profiles/bb2.home"
printf '[Profile0]\nName=Work & Co\nIsRelative=1\nPath=Profiles/aa1.work\n\n[Profile1]\nName=home\nIsRelative=1\nPath=Profiles/bb2.home\n' > "$F/profiles.ini"
for d in aa1.work bb2.home; do
  printf 'user_pref("toolkit.telemetry.cachedClientID", "x");\nuser_pref("intl.accept_languages", "fa, en");\n' > "$F/Profiles/$d/prefs.js"
  echo "logins of $d" > "$F/Profiles/$d/logins.json"; mkdir "$F/Profiles/$d/datareporting"
done
FLIST=$(cd "$F" && find . -type f -print0 | sort -z | xargs -0 sha256sum)
out=$(bash "$P/move-from-firefox.sh" --firefox-dir "$F" --choose all 2>&1); rc=$?
echo "$out" | sed 's/^/  move: /'
M="$PROF from Firefox"
ok "move exits 0 and names both start commands" "[ $rc = 0 ] && [ -x '$H/.local/bin/swiftlet-work-co' ] && [ -x '$H/.local/bin/swiftlet-home' ]"
ok "both profiles copied, folder only for this user" "grep -qx 'logins of aa1.work' '$M/aa1.work/logins.json' && [ -f '$M/bb2.home/logins.json' ] && [ \"\$(stat -c %a '$M')\" = 700 ]"
ok "own settings kept, report ids and folders left out" "grep -q 'fa, en' '$M/aa1.work/prefs.js' && ! grep -q telemetry '$M/aa1.work/prefs.js' && [ ! -e '$M/aa1.work/datareporting' ]"
ok "each start command opens its own copy" "grep -qF -- \"--profile '$M/aa1.work'\" '$H/.local/bin/swiftlet-work-co' && bash -n '$H/.local/bin/swiftlet-work-co'"
ok "each has a menu entry, and links still open in the first Swiftlet" "grep -qx 'Name=Swiftlet Work & Co' '$H/.local/share/applications/swiftlet-work-co.desktop' && grep -q '^Exec=\"$H/.local/bin/swiftlet-work-co\"' '$H/.local/share/applications/swiftlet-work-co.desktop' && ! grep -q MimeType '$H/.local/share/applications/swiftlet-work-co.desktop'"
ok "Firefox's own folder unchanged" "[ \"\$(cd '$F' && find . -type f -print0 | sort -z | xargs -0 sha256sum)\" = \"\$FLIST\" ]"
"$H/.local/bin/swiftlet-work-co" --headless --screenshot "$T/copy.png" about:blank >/dev/null 2>&1 & 
for i in $(seq 1 40); do [ -s "$T/copy.png" ] && break; sleep 1; done; sleep 3
ok "a copy starts with its start command" "[ -s '$T/copy.png' ] && [ -f '$M/aa1.work/compatibility.ini' ]"

# --- update.sh
out=$(bash "$P/update.sh" --official "$T/none" 2>&1); rc=$?
ok "update.sh with a missing folder stops and closes the folder again" "[ $rc != 0 ] && [ -z \"\$(find '$P/firefox' -perm -u+w ! -type l)\" ]"

# --- uninstall
out=$(bash "$P/uninstall.sh" 2>&1); rc=$?
echo "$out" | sed 's/^/  uninstall: /'
ok "uninstall exits 0" "[ $rc = 0 ]"
ok "program, start command, menu entry, icons removed" "[ ! -e '$P' ] && [ ! -e '$H/.local/bin/swiftlet' ] && [ ! -e '$H/.local/share/applications/swiftlet.desktop' ] && [ -z \"\$(find '$H/.local/share/icons' -name swiftlet.png)\" ]"
ok "profile kept" "[ -f '$PROF/places.sqlite' ]"
ok "copied profiles kept, their start commands and menu entries removed" "[ -f '$M/bb2.home/logins.json' ] && [ -z \"\$(ls '$H/.local/bin' | grep swiftlet)\" ] && [ -z \"\$(ls '$H/.local/share/applications' | grep swiftlet)\" ]"

ok "the real home's .local is untouched" "[ -z \"\$(find \"\$HOME/.local\" -newer '$T/.start' 2>/dev/null)\" ]"
echo "install test: $pass passed, $fail failed ($T)"
[ "$fail" = 0 ]
